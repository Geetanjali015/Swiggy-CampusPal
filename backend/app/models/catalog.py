"""Demo-mode restaurant catalogue. Every row here is SAMPLE data and is labelled as
such in the API (``source = "demo"``). Live Swiggy data is never stored here."""

from __future__ import annotations

from sqlalchemy import JSON, Boolean, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base


class Restaurant(Base):
    __tablename__ = "restaurants"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(160), index=True)
    image_url: Mapped[str | None] = mapped_column(String(500))
    cuisines: Mapped[list] = mapped_column(JSON, default=list)
    area: Mapped[str | None] = mapped_column(String(120))
    rating: Mapped[float] = mapped_column(Float, default=4.0)
    rating_count: Mapped[str] = mapped_column(String(20), default="1K+")
    delivery_minutes: Mapped[int] = mapped_column(Integer, default=30)
    cost_for_two_paise: Mapped[int] = mapped_column(Integer, default=30000)
    is_veg_only: Mapped[bool] = mapped_column(Boolean, default=False)
    offer_text: Mapped[str | None] = mapped_column(String(120))
    is_open: Mapped[bool] = mapped_column(Boolean, default=True)
    campus_id: Mapped[int | None] = mapped_column(ForeignKey("campuses.id", ondelete="SET NULL"), index=True)

    categories = relationship(
        "MenuCategory", cascade="all, delete-orphan", order_by="MenuCategory.position", lazy="selectin"
    )


class MenuCategory(Base):
    __tablename__ = "menu_categories"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    restaurant_id: Mapped[int] = mapped_column(ForeignKey("restaurants.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    position: Mapped[int] = mapped_column(Integer, default=0)

    items = relationship("MenuItem", cascade="all, delete-orphan", order_by="MenuItem.id", lazy="selectin")


class MenuItem(Base):
    __tablename__ = "menu_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    restaurant_id: Mapped[int] = mapped_column(ForeignKey("restaurants.id", ondelete="CASCADE"), index=True)
    category_id: Mapped[int] = mapped_column(ForeignKey("menu_categories.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(160), index=True)
    description: Mapped[str | None] = mapped_column(Text)
    price_paise: Mapped[int] = mapped_column(Integer)
    is_veg: Mapped[bool] = mapped_column(Boolean, default=True)
    is_bestseller: Mapped[bool] = mapped_column(Boolean, default=False)
    image_url: Mapped[str | None] = mapped_column(String(500))
    in_stock: Mapped[bool] = mapped_column(Boolean, default=True)
    serves: Mapped[int] = mapped_column(Integer, default=1)
    # Same shape as Swiggy search_menu so the UI has one customization renderer:
    # {"variantsV2": [{groupId, name, variations: [{id, name, price}]}],
    #  "addons": [{groupId, groupName, minAddons, maxAddons, choices: [{id, name, price}]}]}
    # Demo prices inside are in RUPEES like Swiggy; converted to paise on use.
    customizations: Mapped[dict] = mapped_column(JSON, default=dict)
