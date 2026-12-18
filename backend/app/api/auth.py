from __future__ import annotations

import logging
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import get_settings
from app.core.security import create_access_token, hash_password, random_token, sha256_hex, verify_password
from app.core.time import utcnow
from app.db.session import get_db
from app.models import PasswordResetToken, User
from app.schemas import user_dict

router = APIRouter(prefix="/api/auth", tags=["auth"])
log = logging.getLogger("campusbite.auth")


class SignupIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    campus_id: int | None = None


class LoginIn(BaseModel):
    email: EmailStr
    password: str


class ForgotIn(BaseModel):
    email: EmailStr


class ResetIn(BaseModel):
    token: str
    password: str = Field(min_length=8, max_length=128)


def _require_local() -> None:
    if get_settings().auth_provider != "local":
        raise HTTPException(400, "This server uses Supabase Auth; sign in through Supabase.")


@router.get("/config")
def auth_config():
    s = get_settings()
    return {
        "provider": s.auth_provider,
        "supabaseUrl": s.supabase_url if s.auth_provider == "supabase" else None,
        "supabaseAnonKey": s.supabase_anon_key if s.auth_provider == "supabase" else None,
        "demoLoginEnabled": s.seed_demo_data and s.environment != "production",
        "demoCatalogue": s.demo_catalogue_enabled,
    }


@router.post("/signup")
def signup(body: SignupIn, db: Session = Depends(get_db)):
    _require_local()
    email = body.email.lower()
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(409, "An account with this email already exists")
    from app.services.campuses import resolve_campus_id

    user = User(name=body.name.strip(), email=email, password_hash=hash_password(body.password),
                campus_id=resolve_campus_id(db, body.campus_id))
    db.add(user)
    db.commit()
    return {"token": create_access_token(user.id), "user": user_dict(user)}


@router.post("/login")
def login(body: LoginIn, db: Session = Depends(get_db)):
    _require_local()
    user = db.scalar(select(User).where(User.email == body.email.lower()))
    if user is None or not verify_password(body.password, user.password_hash):
        raise HTTPException(401, "Incorrect email or password")
    return {"token": create_access_token(user.id), "user": user_dict(user)}


@router.post("/logout")
def logout(_: User = Depends(get_current_user)):
    # Stateless JWT: the client discards it. (Swiggy connection is separate and unaffected.)
    return {"ok": True}


@router.post("/forgot-password")
def forgot_password(body: ForgotIn, db: Session = Depends(get_db)):
    _require_local()
    user = db.scalar(select(User).where(User.email == body.email.lower()))
    resp = {"ok": True, "message": "If that account exists, a reset link has been issued."}
    if user:
        token = random_token(32)
        db.add(PasswordResetToken(user_id=user.id, token_hash=sha256_hex(token), expires_at=utcnow() + timedelta(minutes=30)))
        db.commit()
        link = f"{get_settings().frontend_url}/reset-password?token={token}"
        # No email service in local mode: the link is written to the server log (development only).
        log.warning("PASSWORD RESET LINK for %s: %s", user.email, link)
        if get_settings().environment != "production":
            resp["devResetLink"] = link
    return resp


@router.post("/reset-password")
def reset_password(body: ResetIn, db: Session = Depends(get_db)):
    _require_local()
    row = db.scalar(select(PasswordResetToken).where(PasswordResetToken.token_hash == sha256_hex(body.token)))
    if row is None or row.used_at or row.expires_at < utcnow():
        raise HTTPException(400, "This reset link is invalid or has expired")
    user = db.get(User, row.user_id)
    user.password_hash = hash_password(body.password)
    row.used_at = utcnow()
    db.commit()
    return {"ok": True}


@router.get("/demo-users")
def demo_users(db: Session = Depends(get_db)):
    s = get_settings()
    if not (s.seed_demo_data and s.environment != "production"):
        return []
    return [{"id": u.id, "name": u.name, "email": u.email, "isAdmin": u.is_admin}
            for u in db.scalars(select(User).where(User.is_demo.is_(True)).order_by(User.id))]


class DemoLoginIn(BaseModel):
    user_id: int


@router.post("/demo-login")
def demo_login(body: DemoLoginIn, db: Session = Depends(get_db)):
    """One-click sign-in as a seeded DEMO user, so several people can test squads locally."""
    s = get_settings()
    if not (s.seed_demo_data and s.environment != "production"):
        raise HTTPException(404, "Not found")
    user = db.get(User, body.user_id)
    if user is None or not user.is_demo:
        raise HTTPException(404, "Demo user not found")
    return {"token": create_access_token(user.id), "user": user_dict(user)}
