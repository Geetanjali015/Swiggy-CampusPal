"""Tracking: only real values returned by Swiggy are shown - nothing invented."""

from __future__ import annotations

from app.core.time import utcnow
from app.integrations.swiggy_mcp.exceptions import SwiggyError
from app.integrations.swiggy_mcp.tools import FoodTools
from app.models import Order

MIN_POLL_SECONDS = 10  # "Don't poll track_* faster than 10s"


async def refresh_tracking(tools: FoodTools, order: Order) -> dict:
    if not order.swiggy_order_id:
        return order.tracking or {}
    tracking = dict(order.tracking or {})
    tr = await tools.track_food_order(order.swiggy_order_id)
    entries = tr.get("orders") or []
    match = next((o for o in entries if str(o.get("orderId")) == order.swiggy_order_id), entries[0] if entries else None)
    tracking["track"] = match
    tracking["trackStatusMessage"] = tr.get("statusMessage")
    tracking["trackUrl"] = f"https://www.swiggy.com/track-order/{order.swiggy_order_id}"
    if not tracking.get("etaDisabled"):
        try:
            ds = await tools.get_food_delivery_status(order.swiggy_order_id)
            tracking["delivery"] = ds
            if ds.get("disabled"):
                tracking["etaDisabled"] = True  # stop polling this tool (docs)
            if ds.get("delivered"):
                order.status = "delivered"
            elif ds.get("cancelled"):
                order.status = "cancelled"
        except SwiggyError as exc:
            tracking["deliveryError"] = exc.message
    tracking["fetchedAt"] = utcnow().isoformat() + "Z"
    order.tracking = tracking
    if match and match.get("orderStatus"):
        order.status_text = match.get("title") or match.get("orderStatus")
    return tracking


async def order_history(tools: FoodTools, address_id: str, active_only: bool = False, count: int = 10) -> dict:
    return await tools.get_food_orders(address_id, active_only=active_only, order_count=min(count, 15))


async def order_details(tools: FoodTools, order_id: str) -> dict:
    return await tools.get_food_order_details(order_id)
