from __future__ import annotations

from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.time import utcnow
from app.integrations.swiggy_mcp import food_service
from app.integrations.swiggy_mcp.food_service import SelectionError, price_selection
from app.integrations.swiggy_mcp.tools import FoodTools
from app.models import Order, User
from app.services import catalog

DEMO_PAYMENT_OPTIONS = {
    "options": [
        {"key": "demo_upi", "kind": "demo", "label": "UPI", "enabled": True, "args": {}},
        {"key": "demo_card", "kind": "demo", "label": "Card", "enabled": True, "args": {}},
        {"key": "demo_cod", "kind": "demo", "label": "Cash on delivery", "enabled": True, "args": {}},
    ],
    "otherMethods": [],
    "simulated": True,
    "notice": "Demo only: each member can simulate paying their share. No payment is sent and nothing is charged.",
}


def require_demo_catalogue() -> None:
    """Sample restaurants exist for development and demos only. Production
    (DEMO_CATALOGUE_ENABLED=false) serves live Swiggy data exclusively."""
    from app.core.config import get_settings

    if not get_settings().demo_catalogue_enabled:
        raise HTTPException(404, "Sample restaurants aren't available. Connect Swiggy to order.")


def demo_item(db: Session, restaurant_id: str, item_id: str) -> dict:
    item = catalog.get_item(db, restaurant_id, item_id)
    if item is None:
        raise HTTPException(404, "Item not found on this restaurant's menu")
    return item


async def resolve_item(
    db: Session, *, source: str, restaurant_id: str, item_id: str, item_name: str | None,
    tools: FoodTools | None, address_id: str | None,
) -> dict:
    if source == "demo":
        return demo_item(db, restaurant_id, item_id)
    if tools is None or not address_id or not item_name:
        raise HTTPException(422, "Swiggy items need the item name and a Swiggy address")
    return await food_service.fetch_item_details(tools, restaurant_id, item_id, item_name, address_id)


def price_or_422(item: dict, selection: dict | None) -> tuple[int, dict]:
    if not item.get("inStock", True):
        raise HTTPException(422, f"'{item['name']}' is out of stock")
    try:
        return price_selection(item, selection)
    except SelectionError as exc:
        raise HTTPException(422, str(exc)) from exc


def start_order(db: Session, user: User, *, source: str, restaurant_ref: str, restaurant_name: str,
                squad_id: int | None, simulated: bool, commit: bool = True) -> Order:
    """Create the 'placing' row that acts as a single-flight lock against double submits."""
    recent = db.scalar(
        select(Order).where(
            Order.user_id == user.id, Order.status == "placing", Order.created_at >= utcnow() - timedelta(minutes=3)
        )
    )
    if recent:
        raise HTTPException(409, "An order is already being placed. Wait for it to finish.")
    if squad_id is not None:
        existing = db.scalar(
            select(Order).where(Order.squad_id == squad_id, Order.status.in_(["placing", "pending_payment", "placed", "delivered", "unknown"]))
        )
        if existing:
            raise HTTPException(409, "This squad already has an order in progress or placed.")
    order = Order(user_id=user.id, squad_id=squad_id, source=source, is_simulated=simulated,
                  restaurant_ref=restaurant_ref, restaurant_name=restaurant_name, status="placing")
    db.add(order)
    # Real (Swiggy) orders commit the lock row before calling the tool. Simulated
    # orders finish in the same transaction, so a failure leaves no stuck row.
    if commit:
        db.commit()
    else:
        db.flush()
    return order
