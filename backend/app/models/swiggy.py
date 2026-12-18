from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.time import utcnow
from app.db.session import Base


class SwiggyConnection(Base):
    """A user's Swiggy OAuth session. Tokens are Fernet-encrypted and never
    leave the backend."""

    __tablename__ = "swiggy_connections"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True)
    access_token_enc: Mapped[str] = mapped_column(Text)
    refresh_token_enc: Mapped[str | None] = mapped_column(Text)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    scope: Mapped[str | None] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(20), default="connected")  # connected | needs_reauth
    connected_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    last_error: Mapped[str | None] = mapped_column(String(400))
    # Live tools/list result: {name: {"inputSchema": {...}, "description": "..."}}
    catalogue: Mapped[dict | None] = mapped_column(JSON)
    catalogue_checked_at: Mapped[datetime | None] = mapped_column(DateTime)
    default_address_id: Mapped[str | None] = mapped_column(String(64))
    default_address_label: Mapped[str | None] = mapped_column(String(300))


class OAuthState(Base):
    __tablename__ = "swiggy_oauth_states"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    state: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    code_verifier_enc: Mapped[str] = mapped_column(Text)
    client_id: Mapped[str] = mapped_column(String(200))
    return_to: Mapped[str | None] = mapped_column(String(300))
    expires_at: Mapped[datetime] = mapped_column(DateTime)


class SwiggyOAuthClient(Base):
    """Client registered through Dynamic Client Registration (RFC 7591)."""

    __tablename__ = "swiggy_oauth_clients"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    redirect_uri: Mapped[str] = mapped_column(String(300), unique=True)
    client_id: Mapped[str] = mapped_column(String(200))
    registration: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
