"""Checkout per the official docs:
get_food_cart -> get_payment_options -> (explicit confirmation) -> place_food_order
-> [UPI] check_payment_status (capped, at the returned interval) -> confirm_order (only if needed).

Never fakes success, never retries place_food_order, never confirms after a
terminal failure.
"""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.time import utcnow
from app.integrations.swiggy_mcp.cart_service import get_cart
from app.integrations.swiggy_mcp.exceptions import (
    OrderCapExceeded,
    OrderOutcomeUnknown,
    SwiggyBadInput,
    SwiggyDomainError,
    SwiggyError,
)
from app.integrations.swiggy_mcp.tools import FoodTools
from app.models import Order
from app.services.allocation import rupees_to_paise

log = logging.getLogger("campusbite.swiggy.payment")


def normalize_payment_options(data: dict) -> dict:
    """Only methods returned by Swiggy, mapped to the documented place_food_order args."""
    options: list[dict] = []
    platforms = data.get("platforms") or {}
    for m in (platforms.get("mobile") or {}).get("methods") or []:
        options.append({
            "key": f"upi_intent:{m.get('id')}", "kind": "upi_intent", "label": m.get("displayName") or m.get("id"),
            "group": (platforms.get("mobile") or {}).get("groupName"), "iconUrl": m.get("iconUrl"),
            "enabled": m.get("enabled", True),
            "args": {"paymentMethod": "UPI", "intentApp": m.get("id")},
        })
    for m in (platforms.get("desktop") or {}).get("methods") or []:
        options.append({
            "key": f"upi_qr:{m.get('id')}", "kind": "upi_qr", "label": m.get("displayName") or "Scan UPI QR",
            "group": (platforms.get("desktop") or {}).get("groupName"), "iconUrl": m.get("iconUrl"),
            "enabled": m.get("enabled", True),
            "args": {"paymentMethod": "UPI", "generateUPIQR": True},
        })
    cod = data.get("cod") or {}
    if cod.get("available"):
        options.append({
            "key": "cod", "kind": "cod", "label": cod.get("displayName") or "Cash on Delivery", "enabled": True,
            "args": {"paymentMethod": cod.get("id")},
        })
    sm = data.get("swiggyMoney") or {}
    if sm.get("available"):
        options.append({
            "key": "swiggy_money", "kind": "swiggy_money", "label": sm.get("displayName") or "Swiggy Money",
            "enabled": True, "args": {"paymentMethod": sm.get("id") or "SwiggyPay"},
        })
    mapped_ids = {o["args"].get("intentApp") for o in options} | {o["args"].get("paymentMethod") for o in options}
    unsupported = [
        {"id": m.get("id"), "label": m.get("displayName"), "group": m.get("groupName")}
        for m in data.get("allMethods") or []
        if m.get("id") not in mapped_ids and m.get("groupName") not in ("UPI",) and m.get("kind") not in ("intent", "qr")
    ]
    return {
        "options": options,
        "otherMethods": unsupported,  # returned by Swiggy but no documented CampusBite mapping
        "paymentAmount": data.get("paymentAmount"),
        "addressId": data.get("addressId"),
    }


async def get_payment_options(tools: FoodTools, address_id: str) -> dict:
    return normalize_payment_options(await tools.get_payment_options(address_id))


def resolve_choice(options: dict, key: str) -> dict:
    for o in options["options"]:
        if o["key"] == key:
            if not o.get("enabled", True):
                raise SwiggyBadInput("That payment method is currently disabled.")
            return o
    raise SwiggyBadInput("Pick a payment method from the options Swiggy returned.")


def check_cap(to_pay_paise: int) -> None:
    cap = get_settings().swiggy_order_cap_rupees * 100
    if to_pay_paise > cap:
        raise OrderCapExceeded(
            f"Swiggy Builders Club orders are capped at Rs {cap // 100}. This cart is Rs {to_pay_paise / 100:.2f}. "
            "Remove some items, or place this order in the official Swiggy app.",
            tool="place_food_order",
        )




async def place_order(
    db: Session, tools: FoodTools, *, order: Order, address_id: str, choice_key: str,
    expected_total_paise: int | None, note: str | None,
) -> Order:
    """``order`` is a freshly created row in status 'placing' (single-flight lock)."""
    cart = await get_cart(tools, address_id, order.restaurant_name)
    if not cart["items"]:
        raise SwiggyDomainError("Your Swiggy cart is empty.", tool="get_food_cart")
    to_pay = cart["pricing"]["toPay"]
    check_cap(to_pay)
    if expected_total_paise is not None and to_pay != expected_total_paise:
        raise SwiggyDomainError(
            f"The Swiggy total changed to Rs {to_pay / 100:.2f}. Review the cart again before placing.",
            tool="get_food_cart",
        )
    options = await get_payment_options(tools, address_id)
    choice = resolve_choice(options, choice_key)
    args = choice["args"]
    order.payment_method = args.get("paymentMethod")
    order.payment_method_label = choice["label"]
    order.total_paise = to_pay
    order.pricing_snapshot = cart["pricing"] | {"coupon": cart["coupon"]}
    order.items_snapshot = cart["items"]
    order.address_id = address_id
    db.commit()

    started = utcnow()
    try:
        data = await tools.place_food_order(
            address_id,
            payment_method=args.get("paymentMethod"),
            intent_app=args.get("intentApp"),
            generate_upi_qr=args.get("generateUPIQR"),
            note_to_restaurant=note,
            confirmed=True,
        )
    except SwiggyError as err:
        if err.kind in ("upstream", "rate_limited"):
            # Lost response: the order may exist. Never retry blindly (Ship to production).
            await _resolve_unknown_outcome(db, tools, order, address_id, started)
            raise OrderOutcomeUnknown(
                "Swiggy did not confirm whether the order was placed. Do NOT place it again; check the Swiggy app "
                "(recent orders) first.",
                tool="place_food_order",
            ) from err
        order.status = "failed"
        order.status_text = err.message
        db.commit()
        raise
    apply_place_response(order, data)
    db.commit()
    return order


def apply_place_response(order: Order, data: dict) -> None:
    order.swiggy_order_id = str(data["orderId"]) if data.get("orderId") is not None else None
    if data.get("totalAmount") is not None:
        order.total_paise = rupees_to_paise(data["totalAmount"])
    if data.get("normalizedStatus") == "pending" or data.get("status") == "PENDING_PAYMENT":
        order.status = "pending_payment"
        order.payment_status = "pending"
        order.payment_ref = {
            k: data.get(k)
            for k in ("paasId", "transactionId", "upiIntentUrl", "bridgeUrl", "isQrFlow", "pollingIntervalInMs",
                      "maxTimeToPollForInMs", "addressId", "cartId", "lat", "lng")
        } | {"pollStartedAt": utcnow().isoformat()}
        order.status_text = "Complete the payment in your UPI app. The order is not placed until payment succeeds."
    elif data.get("normalizedStatus") == "success":
        order.status = "placed"
        order.payment_status = "pay_on_delivery" if order.payment_method and order.payment_method.lower() in ("cash", "cod") else "paid"
        order.status_text = data.get("status") or "CONFIRMED"
        order.tracking = {"estimatedDelivery": data.get("estimatedDelivery"), "deliveryAddress": data.get("deliveryAddress")}
    else:
        order.status = "unknown"
        order.status_text = str(data.get("status") or "Swiggy returned an unrecognised status")


async def _resolve_unknown_outcome(db: Session, tools: FoodTools, order: Order, address_id: str, started) -> None:
    order.status = "unknown"
    order.status_text = "Outcome unknown - check the Swiggy app before trying again."
    try:
        res = await tools.get_food_orders(address_id, active_only=True)
        active = [o for o in res.get("orders") or [] if o.get("restaurantName") == order.restaurant_name]
        order.tracking = {"activeOrdersAtCheck": active[:3]}
        if len(active) == 1:
            order.swiggy_order_id = str(active[0].get("orderId"))
            order.status_text = (
                "An active Swiggy order from this restaurant was found. It is probably this order - verify in the Swiggy app."
            )
    except SwiggyError as exc:
        log.warning("Could not check get_food_orders after lost place_food_order response: %s", exc)
    db.commit()


TERMINAL_FAILURE_STATUSES = {"failed", "cancelled", "cart_changed", "refund-initiated", "refund_initiated"}


async def poll_payment(db: Session, tools: FoodTools, order: Order) -> Order:
    """One check_payment_status iteration; confirm_order only when documented."""
    if order.status != "pending_payment":
        return order
    ref = order.payment_ref or {}
    data = await tools.check_payment_status(
        ref["paasId"], order_id=order.swiggy_order_id, address_id=ref.get("addressId"),
        cart_id=ref.get("cartId"), lat=ref.get("lat"), lng=ref.get("lng"),
    )
    status = str(data.get("status") or "").lower()
    ref = dict(ref) | {"lastStatus": status, "lastCheckedAt": utcnow().isoformat()}
    order.payment_ref = ref

    if data.get("isTerminalSuccess"):
        order.payment_status = "paid"
        if data.get("confirmed"):
            order.status, order.status_text = "placed", data.get("orderStatus") or "Order confirmed by Swiggy"
        else:
            await _confirm(order, tools, ref)
    elif data.get("isTerminalFailure") or (data.get("terminal") and status in TERMINAL_FAILURE_STATUSES):
        order.payment_status = status or "failed"
        if status in ("refund-initiated", "refund_initiated"):
            order.status, order.status_text = "refund_initiated", "Payment was debited and a refund has been initiated."
        elif status == "cart_changed":
            order.status, order.status_text = "failed", "The cart changed during payment, so the order was not placed. Review the cart and try again."
        elif status == "cancelled":
            order.status, order.status_text = "cancelled", "The order was cancelled."
        else:
            order.status, order.status_text = "failed", "Payment failed. You can try again with another method."
    else:
        started = ref.get("pollStartedAt")
        max_ms = int(ref.get("maxTimeToPollForInMs") or 0)
        from datetime import datetime

        if started and max_ms and (utcnow() - datetime.fromisoformat(started)).total_seconds() * 1000 > max_ms:
            # Cap reached while pending: confirm once to finalise (Pay-with-UPI recipe)
            await _confirm(order, tools, ref)
            if order.status == "pending_payment":
                order.status, order.status_text = "unknown", "Payment still pending after the time limit. Check the Swiggy app."
        else:
            order.status_text = "Waiting for payment confirmation from your UPI app."
    db.commit()
    return order


async def _confirm(order: Order, tools: FoodTools, ref: dict[str, Any]) -> None:
    if ref.get("lat") is None or ref.get("lng") is None or not ref.get("addressId"):
        order.status, order.status_text = "unknown", "Payment succeeded but confirmation details are missing. Check the Swiggy app."
        return
    res = await tools.confirm_order(
        order.swiggy_order_id, address_id=ref["addressId"], lat=ref["lat"], lng=ref["lng"], cart_id=ref.get("cartId")
    )
    result = str(res.get("result") or "").lower()
    if result == "success":
        order.status, order.status_text = "placed", res.get("orderStatus") or "Swiggy order placed successfully"
    elif result == "failed":
        order.status, order.status_text = "failed", "Swiggy could not complete the order after payment."
    else:
        order.status_text = "Swiggy is still finalising this order."
