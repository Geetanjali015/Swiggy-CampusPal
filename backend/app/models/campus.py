from __future__ import annotations

from sqlalchemy import JSON, Boolean, Float, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base


class Campus(Base):
    __tablename__ = "campuses"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(160))
    slug: Mapped[str] = mapped_column(String(80), unique=True)
    city: Mapped[str] = mapped_column(String(80))
    latitude: Mapped[float | None] = mapped_column(Float)
    longitude: Mapped[float | None] = mapped_column(Float)
    settings: Mapped[dict] = mapped_column(JSON, default=dict)

    pickup_locations = relationship(
        "PickupLocation", cascade="all, delete-orphan", order_by="PickupLocation.id", lazy="selectin"
    )
    order_windows = relationship(
        "OrderWindow", cascade="all, delete-orphan", order_by="OrderWindow.start_time", lazy="selectin"
    )


class PickupLocation(Base):
    __tablename__ = "pickup_locations"
    __table_args__ = (UniqueConstraint("campus_id", "name"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    campus_id: Mapped[int] = mapped_column(ForeignKey("campuses.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str | None] = mapped_column(String(300))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class OrderWindow(Base):
    __tablename__ = "order_windows"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    campus_id: Mapped[int] = mapped_column(ForeignKey("campuses.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(60))  # Breakfast / Lunch / Evening snacks / Dinner
    start_time: Mapped[str] = mapped_column(String(5))  # "HH:MM" campus local time
    end_time: Mapped[str] = mapped_column(String(5))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
