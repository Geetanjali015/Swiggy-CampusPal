from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.time import utcnow
from app.db.session import Base


class PersonalCart(Base):
    __tablename__ = "personal_carts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True)
    source: Mapped[str | None] = mapped_column(String(10))  # demo | swiggy
    restaurant_ref: Mapped[str | None] = mapped_column(String(64))
    restaurant_name: Mapped[str | None] = mapped_column(String(160))
    swiggy_address_id: Mapped[str | None] = mapped_column(String(64))
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    items = relationship("PersonalCartItem", cascade="all, delete-orphan", order_by="PersonalCartItem.id", lazy="selectin")


class PersonalCartItem(Base):
    __tablename__ = "personal_cart_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    cart_id: Mapped[int] = mapped_column(ForeignKey("personal_carts.id", ondelete="CASCADE"), index=True)
    item_ref: Mapped[str] = mapped_column(String(64))
    name: Mapped[str] = mapped_column(String(160))
    is_veg: Mapped[bool | None] = mapped_column(Boolean)
    unit_price_paise: Mapped[int] = mapped_column(Integer)
    quantity: Mapped[int] = mapped_column(Integer, default=1)
    customizations: Mapped[dict] = mapped_column(JSON, default=dict)


class Order(Base):
    """A personal or squad order. ``is_simulated`` orders come from demo mode and
    never involved Swiggy or money. Real orders store Swiggy ids exactly as returned."""

    __tablename__ = "orders"
    # The live-order watcher: source = swiggy, status = placed, recent first.
    __table_args__ = (Index("ix_orders_source_status_created", "source", "status", "created_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    squad_id: Mapped[int | None] = mapped_column(ForeignKey("squads.id", ondelete="SET NULL"), index=True)
    source: Mapped[str] = mapped_column(String(10))  # demo | swiggy
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=False)
    swiggy_order_id: Mapped[str | None] = mapped_column(String(64), index=True)
    restaurant_ref: Mapped[str] = mapped_column(String(64))
    restaurant_name: Mapped[str] = mapped_column(String(160))
    # placing | pending_payment | placed | failed | cancelled | refund_initiated | unknown | delivered
    status: Mapped[str] = mapped_column(String(20), default="placing", index=True)
    status_text: Mapped[str | None] = mapped_column(String(300))
    payment_method: Mapped[str | None] = mapped_column(String(40))
    payment_method_label: Mapped[str | None] = mapped_column(String(80))
    payment_status: Mapped[str | None] = mapped_column(String(30))
    total_paise: Mapped[int] = mapped_column(Integer, default=0)
    items_snapshot: Mapped[list] = mapped_column(JSON, default=list)
    pricing_snapshot: Mapped[dict] = mapped_column(JSON, default=dict)
    address_id: Mapped[str | None] = mapped_column(String(64))
    address_label: Mapped[str | None] = mapped_column(String(300))
    # paasId, transactionId, cartId, lat, lng, bridgeUrl, upiIntentUrl, polling hints - as returned
    payment_ref: Mapped[dict] = mapped_column(JSON, default=dict)
    tracking: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    user = relationship("User", lazy="joined")
