from __future__ import annotations

from fastapi import Depends, Header, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import decode_local_token, decode_supabase_token
from app.db.session import get_db
from app.models import User


def user_from_token(db: Session, token: str) -> User | None:
    s = get_settings()
    if s.auth_provider == "supabase":
        claims = decode_supabase_token(token)
        if not claims:
            return None
        uid = claims.get("sub")
        user = db.scalar(select(User).where(User.supabase_uid == uid))
        if user is None:
            email = (claims.get("email") or "").lower()
            user = db.scalar(select(User).where(User.email == email)) if email else None
            meta = claims.get("user_metadata") or {}
            if user is None:
                user = User(email=email or f"{uid}@supabase.local", name=meta.get("name") or email.split("@")[0] or "Student")
                db.add(user)
            user.supabase_uid = uid
            db.commit()
        return user
    user_id = decode_local_token(token)
    return db.get(User, user_id) if user_id else None


def get_current_user(authorization: str | None = Header(default=None), db: Session = Depends(get_db)) -> User:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "Not authenticated")
    user = user_from_token(db, authorization.split(" ", 1)[1].strip())
    if user is None:
        raise HTTPException(401, "Session expired. Please log in again.")
    return user


def get_optional_user(authorization: str | None = Header(default=None), db: Session = Depends(get_db)) -> User | None:
    if not authorization or not authorization.lower().startswith("bearer "):
        return None
    return user_from_token(db, authorization.split(" ", 1)[1].strip())


def require_admin(user: User = Depends(get_current_user)) -> User:
    if not user.is_admin:
        raise HTTPException(403, "Admins only")
    return user
