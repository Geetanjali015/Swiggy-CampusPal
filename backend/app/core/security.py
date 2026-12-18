from __future__ import annotations

import base64
import hashlib
import logging
import secrets
from datetime import timedelta

import bcrypt
import jwt
from cryptography.fernet import Fernet, InvalidToken

from app.core.config import get_settings
from app.core.time import utcnow

log = logging.getLogger(__name__)


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, password_hash: str | None) -> bool:
    if not password_hash:
        return False
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
    except ValueError:
        return False


def create_access_token(user_id: int) -> str:
    s = get_settings()
    now = utcnow()
    payload = {
        "sub": str(user_id),
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=s.access_token_minutes)).timestamp()),
        "iss": "campusbite",
    }
    return jwt.encode(payload, s.secret_key, algorithm="HS256")


def decode_local_token(token: str) -> int | None:
    s = get_settings()
    try:
        payload = jwt.decode(token, s.secret_key, algorithms=["HS256"], issuer="campusbite")
        return int(payload["sub"])
    except (jwt.PyJWTError, KeyError, ValueError):
        return None


_jwks_client: jwt.PyJWKClient | None = None


def decode_supabase_token(token: str) -> dict | None:
    """Verify a Supabase Auth access token.

    Supports the asymmetric JWKS keys of current Supabase projects and the
    legacy shared HS256 JWT secret.
    """
    global _jwks_client
    s = get_settings()
    try:
        header = jwt.get_unverified_header(token)
        if header.get("alg") == "HS256":
            if not s.supabase_jwt_secret:
                return None
            return jwt.decode(token, s.supabase_jwt_secret, algorithms=["HS256"], audience="authenticated")
        if _jwks_client is None:
            _jwks_client = jwt.PyJWKClient(f"{s.supabase_url.rstrip('/')}/auth/v1/.well-known/jwks.json")
        key = _jwks_client.get_signing_key_from_jwt(token)
        return jwt.decode(token, key.key, algorithms=["RS256", "ES256"], audience="authenticated")
    except jwt.PyJWTError as exc:
        log.info("Supabase token rejected: %s", exc)
        return None


def _fernet() -> Fernet:
    s = get_settings()
    key = s.token_encryption_key
    if not key:
        if s.environment == "production":
            raise RuntimeError("TOKEN_ENCRYPTION_KEY must be set in production")
        # Development fallback: derive a stable key from SECRET_KEY.
        key = base64.urlsafe_b64encode(hashlib.sha256(("fernet:" + s.secret_key).encode()).digest()).decode()
    return Fernet(key.encode())


def encrypt_secret(value: str) -> str:
    return _fernet().encrypt(value.encode("utf-8")).decode("utf-8")


def decrypt_secret(value: str) -> str:
    try:
        return _fernet().decrypt(value.encode("utf-8")).decode("utf-8")
    except InvalidToken as exc:  # key rotated / tampered
        raise ValueError("Stored secret could not be decrypted") from exc


def random_token(nbytes: int = 24) -> str:
    return secrets.token_urlsafe(nbytes)


JOIN_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O/1/I


def random_join_code(length: int = 6) -> str:
    return "".join(secrets.choice(JOIN_CODE_ALPHABET) for _ in range(length))


def sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()
