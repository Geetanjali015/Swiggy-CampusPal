from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.time import utcnow
from app.db.session import Base


class SquadGroup(Base):
    """The persistent group of people ("MG Groups"). Each ``Squad`` row is one
    ordering session (a squad order) that belongs to a group, so a group can
    order again, from any restaurant, without being recreated."""

    __tablename__ = "squad_groups"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    organizer_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Squad(Base):
    """One squad ORDER (an ordering session) of a ``SquadGroup``."""

    __tablename__ = "squads"
    __table_args__ = (Index("ix_squads_status_deadline", "status", "order_deadline"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    group_id: Mapped[int | None] = mapped_column(ForeignKey("squad_groups.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    campus_id: Mapped[int | None] = mapped_column(ForeignKey("campuses.id", ondelete="SET NULL"), index=True)
    organizer_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)

    # Restaurant: "demo" (sample catalogue) or "swiggy" (live MCP ids, preserved exactly)
    restaurant_source: Mapped[str] = mapped_column(String(10))
    restaurant_ref: Mapped[str] = mapped_column(String(64))
    restaurant_name: Mapped[str] = mapped_column(String(160))
    restaurant_image: Mapped[str | None] = mapped_column(String(500))

    pickup_location_id: Mapped[int | None] = mapped_column(ForeignKey("pickup_locations.id", ondelete="SET NULL"))
    location_note: Mapped[str | None] = mapped_column(String(300))
    order_window_id: Mapped[int | None] = mapped_column(ForeignKey("order_windows.id", ondelete="SET NULL"))
    join_deadline: Mapped[datetime] = mapped_column(DateTime)
    order_deadline: Mapped[datetime] = mapped_column(DateTime)
    member_limit: Mapped[int | None] = mapped_column(Integer)
    is_private: Mapped[bool] = mapped_column(Boolean, default=True)

    # open -> locked -> ordering -> ordered -> completed ; cancelled
    status: Mapped[str] = mapped_column(String(20), default="open", index=True)
    locked_at: Mapped[datetime | None] = mapped_column(DateTime)
    cart_snapshot: Mapped[dict | None] = mapped_column(JSON)  # immutable once locked

    # Real-mode: the organizer's Swiggy address used for menu reads + checkout
    swiggy_address_id: Mapped[str | None] = mapped_column(String(64))
    swiggy_address_label: Mapped[str | None] = mapped_column(String(300))

    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    organizer = relationship("User", foreign_keys=[organizer_id], lazy="joined")
    pickup_location = relationship("PickupLocation", lazy="joined")
    order_window = relationship("OrderWindow", lazy="joined")
    campus = relationship("Campus", lazy="joined")
    members = relationship("SquadMember", cascade="all, delete-orphan", lazy="selectin")
    group = relationship("SquadGroup", lazy="joined")


class SquadMember(Base):
    __tablename__ = "squad_members"
    __table_args__ = (
        UniqueConstraint("squad_id", "user_id", name="uq_squad_member"),
        Index("ix_squad_members_user_status", "user_id", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    squad_id: Mapped[int] = mapped_column(ForeignKey("squads.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(12), default="member")  # organizer | member
    status: Mapped[str] = mapped_column(String(12), default="active")  # active | left | removed
    selections_done: Mapped[bool] = mapped_column(Boolean, default=False)
    joined_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    user = relationship("User", lazy="joined")


class Invitation(Base):
    __tablename__ = "invitations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    squad_id: Mapped[int] = mapped_column(ForeignKey("squads.id", ondelete="CASCADE"), index=True)
    token: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    join_code: Mapped[str] = mapped_column(String(12), unique=True, index=True)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime)
    use_count: Mapped[int] = mapped_column(Integer, default=0)


class SquadCartItem(Base):
    __tablename__ = "squad_cart_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    squad_id: Mapped[int] = mapped_column(ForeignKey("squads.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    item_ref: Mapped[str] = mapped_column(String(64))  # demo MenuItem.id or Swiggy menu_item_id (exact)
    name: Mapped[str] = mapped_column(String(160))
    is_veg: Mapped[bool | None] = mapped_column(Boolean)
    unit_price_paise: Mapped[int] = mapped_column(Integer)
    quantity: Mapped[int] = mapped_column(Integer, default=1)
    # {"format": "variantsV2"|"variations"|None, "variants": [...], "addons": [...]} with exact ids
    customizations: Mapped[dict] = mapped_column(JSON, default=dict)
    note: Mapped[str | None] = mapped_column(String(200))
    shared_room_id: Mapped[int | None] = mapped_column(ForeignKey("shared_item_rooms.id", ondelete="SET NULL"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    user = relationship("User", lazy="joined")


class SharedItemRoom(Base):
    __tablename__ = "shared_item_rooms"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    squad_id: Mapped[int] = mapped_column(ForeignKey("squads.id", ondelete="CASCADE"), index=True)
    creator_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    item_ref: Mapped[str] = mapped_column(String(64))
    item_name: Mapped[str] = mapped_column(String(160))
    # Snapshot of the menu item as returned by the source: base price (rupees),
    # isVeg, priceModel, variantsV2/variations/addons with exact ids.
    item_snapshot: Mapped[dict] = mapped_column(JSON)
    quantity: Mapped[int] = mapped_column(Integer, default=1)
    # open | agreed | added | cancelled
    status: Mapped[str] = mapped_column(String(12), default="open")
    proposal: Mapped[dict] = mapped_column(JSON, default=dict)  # selected customization
    proposal_version: Mapped[int] = mapped_column(Integer, default=1)
    proposal_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    split_method: Mapped[str] = mapped_column(String(12), default="equal")  # equal|percentage|quantity
    total_units: Mapped[int | None] = mapped_column(Integer)  # for quantity split, e.g. 6 slices
    cart_item_id: Mapped[int | None] = mapped_column(Integer)
    # The creator's own cart line this shared item replaces once it is added,
    # so the dish is never billed twice (once individually, once shared).
    source_cart_item_id: Mapped[int | None] = mapped_column(Integer)
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    participants = relationship("SharedItemParticipant", cascade="all, delete-orphan", lazy="selectin")
    creator = relationship("User", foreign_keys=[creator_id], lazy="joined")


class SharedItemParticipant(Base):
    __tablename__ = "shared_item_participants"
    __table_args__ = (UniqueConstraint("room_id", "user_id", name="uq_room_participant"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    room_id: Mapped[int] = mapped_column(ForeignKey("shared_item_rooms.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(12), default="invited")  # invited|joined|declined
    preference: Mapped[dict | None] = mapped_column(JSON)  # this participant's own suggestion
    preference_note: Mapped[str | None] = mapped_column(String(300))
    confirmed_version: Mapped[int | None] = mapped_column(Integer)
    share_weight: Mapped[int | None] = mapped_column(Integer)  # percent points or units

    user = relationship("User", lazy="joined")
