"""Swiggy OAuth 2.1 + PKCE, per https://mcp.swiggy.com/builders/docs/start/authenticate/

* Dynamic Client Registration at POST /auth/register (no client id/secret to apply for)
* GET /auth/authorize (S256) -> user does phone + OTP in the browser
* POST /auth/token  {grant_type: authorization_code, code, code_verifier, redirect_uri}
* POST /auth/token  {grant_type: refresh_token, refresh_token} (refresh token rotates)
* POST /auth/logout to revoke
Tokens are stored Fernet-encrypted on the backend and never sent to the browser.
"""

from __future__ import annotations

import base64
import hashlib
import logging
import secrets
from datetime import timedelta
from urllib.parse import urlencode

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import decrypt_secret, encrypt_secret
from app.core.time import utcnow
from app.integrations.swiggy_mcp.exceptions import SwiggyAuthError, SwiggyNotConnected, SwiggyUpstreamError
from app.models import OAuthState, SwiggyConnection, SwiggyOAuthClient

log = logging.getLogger("campusbite.swiggy.auth")

SCOPE = "mcp:tools"
REFRESH_MARGIN = timedelta(seconds=60)


def _endpoints() -> dict[str, str]:
    base = get_settings().swiggy_auth_base.rstrip("/")
    return {
        "authorize": f"{base}/auth/authorize",
        "token": f"{base}/auth/token",
        "register": f"{base}/auth/register",
        "logout": f"{base}/auth/logout",
    }


def pkce_pair() -> tuple[str, str]:
    verifier = base64.urlsafe_b64encode(secrets.token_bytes(32)).rstrip(b"=").decode()
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return verifier, challenge


async def ensure_client_id(db: Session) -> str:
    s = get_settings()
    if s.swiggy_client_id:
        return s.swiggy_client_id
    redirect = s.swiggy_oauth_redirect_uri
    existing = db.scalar(select(SwiggyOAuthClient).where(SwiggyOAuthClient.redirect_uri == redirect))
    if existing:
        return existing.client_id
    body = {
        "client_name": "CamPal",
        "redirect_uris": [redirect],
        "grant_types": ["authorization_code", "refresh_token"],
        "response_types": ["code"],
        "token_endpoint_auth_method": "none",
        "scope": SCOPE,
    }
    async with httpx.AsyncClient(timeout=20) as http:
        resp = await http.post(_endpoints()["register"], json=body)
    if resp.status_code >= 400:
        raise SwiggyUpstreamError(f"Swiggy client registration failed ({resp.status_code}): {resp.text[:200]}")
    data = resp.json()
    client_id = data.get("client_id")
    if not client_id:
        raise SwiggyUpstreamError("Swiggy client registration returned no client_id")
    reg = {k: v for k, v in data.items() if k not in ("client_secret", "registration_access_token")}
    db.add(SwiggyOAuthClient(redirect_uri=redirect, client_id=client_id, registration=reg))
    db.commit()
    return client_id


async def start_authorization(db: Session, user_id: int, return_to: str | None) -> str:
    s = get_settings()
    client_id = await ensure_client_id(db)
    verifier, challenge = pkce_pair()
    state = secrets.token_urlsafe(32)
    db.add(
        OAuthState(
            state=state,
            user_id=user_id,
            code_verifier_enc=encrypt_secret(verifier),
            client_id=client_id,
            return_to=return_to,
            expires_at=utcnow() + timedelta(minutes=10),
        )
    )
    db.commit()
    query = urlencode(
        {
            "response_type": "code",
            "client_id": client_id,
            "redirect_uri": s.swiggy_oauth_redirect_uri,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "state": state,
            "scope": SCOPE,
        }
    )
    return f"{_endpoints()['authorize']}?{query}"


def _store_tokens(db: Session, user_id: int, token: dict) -> SwiggyConnection:
    access = token.get("access_token")
    if not access:
        raise SwiggyAuthError("Swiggy token response had no access_token")
    expires_in = int(token.get("expires_in") or 0) or 3600
    conn = db.scalar(select(SwiggyConnection).where(SwiggyConnection.user_id == user_id))
    if conn is None:
        conn = SwiggyConnection(user_id=user_id, access_token_enc="", expires_at=utcnow())
        db.add(conn)
        conn.connected_at = utcnow()
    conn.access_token_enc = encrypt_secret(access)
    if token.get("refresh_token"):
        conn.refresh_token_enc = encrypt_secret(token["refresh_token"])
    conn.expires_at = utcnow() + timedelta(seconds=expires_in)
    conn.scope = token.get("scope") or conn.scope
    conn.status = "connected"
    conn.last_error = None
    db.commit()
    return conn


async def handle_callback(db: Session, code: str, state: str) -> tuple[int, str | None]:
    s = get_settings()
    row = db.scalar(select(OAuthState).where(OAuthState.state == state))
    if row is None or row.expires_at < utcnow():
        raise SwiggyAuthError("Swiggy sign-in link expired or is invalid. Please start again.")
    verifier = decrypt_secret(row.code_verifier_enc)
    user_id, return_to, client_id = row.user_id, row.return_to, row.client_id
    db.delete(row)  # single use
    db.commit()
    body = {
        "grant_type": "authorization_code",
        "code": code,
        "code_verifier": verifier,
        "redirect_uri": s.swiggy_oauth_redirect_uri,
        "client_id": client_id,
    }
    async with httpx.AsyncClient(timeout=20) as http:
        resp = await http.post(_endpoints()["token"], json=body)
    if resp.status_code >= 400:
        raise SwiggyAuthError(f"Swiggy token exchange failed: {_oauth_error(resp)}")
    _store_tokens(db, user_id, resp.json())
    return user_id, return_to


def _oauth_error(resp: httpx.Response) -> str:
    try:
        data = resp.json()
        return f"{data.get('error')}: {data.get('error_description', '')}".strip()
    except ValueError:
        return f"HTTP {resp.status_code}"


async def refresh_connection(db: Session, conn: SwiggyConnection) -> SwiggyConnection:
    if not conn.refresh_token_enc:
        conn.status = "needs_reauth"
        db.commit()
        raise SwiggyAuthError("Swiggy session expired. Please reconnect Swiggy.")
    body = {"grant_type": "refresh_token", "refresh_token": decrypt_secret(conn.refresh_token_enc)}
    async with httpx.AsyncClient(timeout=20) as http:
        resp = await http.post(_endpoints()["token"], json=body)
    if resp.status_code == 400 or resp.status_code == 401:
        conn.status = "needs_reauth"
        conn.last_error = _oauth_error(resp)
        db.commit()
        raise SwiggyAuthError("Swiggy session expired. Please reconnect Swiggy.")
    if resp.status_code >= 500:
        raise SwiggyUpstreamError("Swiggy token service unavailable; try again shortly.")
    return _store_tokens(db, conn.user_id, resp.json())


def get_connection(db: Session, user_id: int) -> SwiggyConnection | None:
    return db.scalar(select(SwiggyConnection).where(SwiggyConnection.user_id == user_id))


async def get_access_token(db: Session, user_id: int, *, force_refresh: bool = False) -> str:
    conn = get_connection(db, user_id)
    if conn is None:
        raise SwiggyNotConnected("Swiggy is not connected for this account.")
    if conn.status == "needs_reauth":
        raise SwiggyAuthError("Swiggy session expired. Please reconnect Swiggy.")
    if force_refresh or conn.expires_at - utcnow() <= REFRESH_MARGIN:
        # Swiggy rotates refresh tokens: if two API instances (or the worker)
        # refreshed at once, the loser would send a spent token and force the
        # user to reconnect. One refresher at a time; the others re-read the
        # row and use the token it saved.
        seen = conn.access_token_enc
        from app.core.locks import distributed_lock

        async with distributed_lock(f"swiggy-refresh:{user_id}", ttl_seconds=30, wait_seconds=25):
            db.expire(conn)
            conn = get_connection(db, user_id)
            if conn is None:
                raise SwiggyNotConnected("Swiggy is not connected for this account.")
            if conn.status == "needs_reauth":
                raise SwiggyAuthError("Swiggy session expired. Please reconnect Swiggy.")
            already_rotated = conn.access_token_enc != seen and conn.expires_at - utcnow() > REFRESH_MARGIN
            if not already_rotated:
                conn = await refresh_connection(db, conn)
    return decrypt_secret(conn.access_token_enc)


async def disconnect(db: Session, user_id: int) -> None:
    conn = get_connection(db, user_id)
    if conn is None:
        return
    try:
        token = decrypt_secret(conn.access_token_enc)
        async with httpx.AsyncClient(timeout=10) as http:
            await http.post(_endpoints()["logout"], headers={"Authorization": f"Bearer {token}"})
    except Exception as exc:  # best effort - local deletion still happens
        log.info("Swiggy logout call failed (ignored): %s", exc)
    db.delete(conn)
    db.commit()
