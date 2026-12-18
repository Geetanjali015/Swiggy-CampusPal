"""Personal (individual) ordering: cart, checkout, orders, tracking."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import or_, select, union
from sqlalchemy.orm import Session

from app.api.common import DEMO_PAYMENT_OPTIONS, demo_item, price_or_422, require_demo_catalogue, resolve_item, start_order
from starlette.concurrency import run_in_threadpool
from app.api.deps import get_current_user
from app.api.swiggy_common import address_for, swiggy_tools
from app.db.session import get_db
from app.integrations.swiggy_mcp import cart_service, payment_service, tracking_service
from app.services.events import notify_tracking_update
from app.integrations.swiggy_mcp.exceptions import SwiggyError
from app.models import MemberContribution, Order, PersonalCart, PersonalCartItem, Squad, SquadMember, User
from app.schemas import order_dict
from app.services import squads as squad_svc
from app.services.allocation import estimate_demo_charges
from app.services.events import publish_squad

router = APIRouter(prefix="/api", tags=["personal"])


def _cart(db: Session, user: User) -> PersonalCart:
    cart = db.scalar(select(PersonalCart).where(PersonalCart.user_id == user.id))
    if cart is None:
        cart = PersonalCart(user_id=user.id)
        db.add(cart)
        db.commit()
    return cart


def _cart_dict(cart: PersonalCart) -> dict:
    item_total = sum(i.unit_price_paise * i.quantity for i in cart.items)
    out = {
        "source": cart.source,
        "restaurant": {"id": cart.restaurant_ref, "name": cart.restaurant_name} if cart.restaurant_ref else None,
        "swiggyAddressId": cart.swiggy_address_id,
        "items": [{"id": i.id, "itemRef": i.item_ref, "name": i.name, "isVeg": i.is_veg, "unitPrice": i.unit_price_paise,
                   "quantity": i.quantity, "subtotal": i.unit_price_paise * i.quantity, "customizations": i.customizations}
                  for i in cart.items],
        "itemTotal": item_total,
    }
    if cart.source == "demo" and cart.items:
        ch = estimate_demo_charges(item_total, len(cart.items))
        out["estimate"] = {"simulated": True, "tax": ch.tax, "packaging": ch.packaging, "delivery": ch.delivery,
                           "platformFee": ch.platform_fee, "total": item_total + ch.total_charges,
                           "note": "Taxes and fees use CamPal's standard schedule for this restaurant."}
    return out


@router.get("/cart")
def get_cart(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _cart_dict(_cart(db, user))


class AddIn(BaseModel):
    source: str = Field(pattern="^(demo|swiggy)$")
    restaurant_id: str
    restaurant_name: str | None = None
    item_id: str
    item_name: str | None = None
    quantity: int = Field(default=1, ge=1, le=20)
    selection: dict | None = None
    address_id: str | None = None
    replace_cart: bool = False


@router.post("/cart/items")
async def add_item(body: AddIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    # Database work runs in the threadpool; only the Swiggy lookup awaits on the event loop.
    def prepare():
        cart = _cart(db, user)
        if cart.items and (cart.source != body.source or cart.restaurant_ref != body.restaurant_id) and not body.replace_cart:
            raise HTTPException(409, f"Your cart has items from {cart.restaurant_name}. Replace them?")
        if body.source == "demo":
            require_demo_catalogue()
            return cart, None, None, demo_item(db, body.restaurant_id, body.item_id)
        return cart, swiggy_tools(db, user), address_for(db, user, body.address_id), None

    cart, tools, addr, item = await run_in_threadpool(prepare)
    if item is None:
        item = await resolve_item(db, source=body.source, restaurant_id=body.restaurant_id, item_id=body.item_id,
                                  item_name=body.item_name, tools=tools, address_id=addr)

    def save():
        unit, canonical = price_or_422(item, body.selection)
        if cart.items and (cart.source != body.source or cart.restaurant_ref != body.restaurant_id):
            cart.items.clear()
        cart.source = body.source
        cart.restaurant_ref = body.restaurant_id
        cart.restaurant_name = item.get("restaurantName") or body.restaurant_name or cart.restaurant_name
        cart.swiggy_address_id = addr
        same = next((i for i in cart.items if i.item_ref == item["id"] and i.customizations == canonical), None)
        if same:
            same.quantity = min(20, same.quantity + body.quantity)
        else:
            cart.items.append(PersonalCartItem(item_ref=item["id"], name=item["name"], is_veg=item.get("isVeg"),
                                               unit_price_paise=unit, quantity=body.quantity, customizations=canonical))
        db.commit()
        return _cart_dict(cart)

    return await run_in_threadpool(save)


class QtyIn(BaseModel):
    quantity: int = Field(ge=0, le=20)


@router.patch("/cart/items/{item_id}")
def set_qty(item_id: int, body: QtyIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    cart = _cart(db, user)
    it = next((i for i in cart.items if i.id == item_id), None)
    if it is None:
        raise HTTPException(404, "Item not found")
    if body.quantity == 0:
        cart.items.remove(it)
    else:
        it.quantity = body.quantity
    db.commit()
    return _cart_dict(cart)


@router.delete("/cart")
def clear(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    cart = _cart(db, user)
    cart.items.clear()
    cart.source = cart.restaurant_ref = cart.restaurant_name = None
    db.commit()
    return _cart_dict(cart)


# ---------------------------------------------------------------- checkout


class DemoCheckoutIn(BaseModel):
    choice_key: str
    confirm: bool


@router.get("/cart/demo/payment-options")
def demo_options(_: User = Depends(get_current_user)):
    return DEMO_PAYMENT_OPTIONS


@router.post("/cart/demo/place")
def demo_place(body: DemoCheckoutIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    cart = _cart(db, user)
    if cart.source != "demo" or not cart.items:
        raise HTTPException(409, "Your demo cart is empty")
    if not body.confirm:
        raise HTTPException(428, "Explicit confirmation is required")
    choice = next((o for o in DEMO_PAYMENT_OPTIONS["options"] if o["key"] == body.choice_key), None)
    if choice is None:
        raise HTTPException(422, "Choose a payment option")
    summary = _cart_dict(cart)
    order = start_order(db, user, source="demo", restaurant_ref=cart.restaurant_ref, restaurant_name=cart.restaurant_name,
                        squad_id=None, simulated=True, commit=False)
    order.status, order.status_text = "placed", "Practice order placed (sample restaurant, not sent to Swiggy)"
    order.payment_method, order.payment_method_label, order.payment_status = body.choice_key, choice["label"], "simulated"
    order.total_paise = summary["estimate"]["total"]
    order.items_snapshot = summary["items"]
    order.pricing_snapshot = summary["estimate"] | {"itemTotal": summary["itemTotal"]}
    order.address_label = user.campus.name if user.campus else None
    cart.items.clear()
    db.commit()
    return order_dict(order)


class SyncIn(BaseModel):
    address_id: str | None = None
    allow_replace_other_restaurant: bool = False


@router.post("/cart/swiggy/sync")
async def swiggy_sync(body: SyncIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    cart = _cart(db, user)
    if cart.source != "swiggy" or not cart.items:
        raise HTTPException(409, "Your Swiggy cart in CamPal is empty")
    tools = swiggy_tools(db, user)
    addr = address_for(db, user, body.address_id or cart.swiggy_address_id)
    lines = [{"item_ref": i.item_ref, "name": i.name, "quantity": i.quantity, "customizations": i.customizations,
              "unit_price_paise": i.unit_price_paise} for i in cart.items]
    res = await cart_service.push_cart(tools, restaurant_id=cart.restaurant_ref, restaurant_name=cart.restaurant_name,
                                       address_id=addr, lines=lines,
                                       allow_replace_other_restaurant=body.allow_replace_other_restaurant)
    if res["needsConfirmation"]:
        return {"needsConfirmation": True, "currentCart": res["currentCart"]}
    cart.swiggy_address_id = addr
    db.commit()
    return {"needsConfirmation": False, "cart": res["cart"], "differences": cart_service.compare_cart(lines, res["cart"]),
            "capRupees": payment_service.get_settings().swiggy_order_cap_rupees}


@router.get("/cart/swiggy/payment-options")
async def swiggy_payment_options(address_id: str | None = None, user: User = Depends(get_current_user),
                                 db: Session = Depends(get_db)):
    return await payment_service.get_payment_options(swiggy_tools(db, user), address_for(db, user, address_id))


class PlaceIn(BaseModel):
    address_id: str
    address_label: str | None = None
    choice_key: str
    expected_total: int
    confirm: bool
    note_to_restaurant: str | None = Field(default=None, max_length=200)


@router.post("/cart/swiggy/place")
async def swiggy_place(body: PlaceIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not body.confirm:
        raise HTTPException(428, "Explicit confirmation is required to place a Swiggy order")
    cart = _cart(db, user)
    if cart.source != "swiggy":
        raise HTTPException(409, "Your cart is not a Swiggy cart")
    tools = swiggy_tools(db, user)
    order = start_order(db, user, source="swiggy", restaurant_ref=cart.restaurant_ref, restaurant_name=cart.restaurant_name,
                        squad_id=None, simulated=False)
    order.address_label = body.address_label
    db.commit()
    try:
        await payment_service.place_order(db, tools, order=order, address_id=body.address_id, choice_key=body.choice_key,
                                          expected_total_paise=body.expected_total, note=body.note_to_restaurant)
    except SwiggyError:
        if order.status == "placing":
            order.status = "failed"
            db.commit()
        raise
    if order.status in ("placed", "pending_payment"):
        cart.items.clear()
        db.commit()
    return order_dict(order)


# ------------------------------------------------------------------ orders


def _visible_order(db: Session, order_id: int, user: User) -> Order:
    o = db.get(Order, order_id)
    if o is None:
        raise HTTPException(404, "Order not found")
    if o.user_id == user.id:
        return o
    if o.squad_id and db.scalar(select(Squad.id).where(Squad.id == o.squad_id,
                                                       Squad.id.in_(_participated_squads(user.id)))):
        return o
    raise HTTPException(404, "Order not found")


def _participated_squads(user_id: int):
    """Squads whose orders a user may see: current members, plus anyone who had
    a share of the bill (so leaving a squad later keeps their order history)."""
    return union(
        select(SquadMember.squad_id).where(SquadMember.user_id == user_id, SquadMember.status == "active"),
        select(MemberContribution.squad_id).where(MemberContribution.user_id == user_id,
                                                  MemberContribution.amount_due_paise > 0),
    )


@router.get("/orders")
def my_orders(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.scalars(
        select(Order).where(or_(Order.user_id == user.id, Order.squad_id.in_(_participated_squads(user.id))))
        .order_by(Order.id.desc()).limit(50)
    )
    return [order_dict(o) for o in rows]


@router.get("/orders/{order_id}")
def get_order(order_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    o = _visible_order(db, order_id, user)
    out = order_dict(o)
    if o.squad_id:
        squad = db.get(Squad, o.squad_id)
        final = squad_svc.latest_snapshot(db, squad, "final")
        out["squad"] = {"id": squad.id, "name": squad.name}
        out["bill"] = squad_svc.snapshot_dict(db, squad, final) if final else None
    return out


@router.post("/orders/{order_id}/payment/poll")
async def poll(order_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    o = _visible_order(db, order_id, user)
    if o.user_id != user.id:
        raise HTTPException(403, "Only the person who placed the order can check its payment")
    if o.is_simulated or o.status != "pending_payment":
        return order_dict(o)
    await payment_service.poll_payment(db, swiggy_tools(db, user), o)
    if o.squad_id:
        from app.api.squads import _after_order_update

        _after_order_update(db, db.get(Squad, o.squad_id), o, user)
    return order_dict(o)


@router.post("/orders/{order_id}/tracking/refresh")
async def refresh_tracking(order_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    o = _visible_order(db, order_id, user)
    if o.is_simulated or o.source != "swiggy":
        return order_dict(o)
    if o.status not in ("placed", "delivered"):
        return order_dict(o)
    fetched = (o.tracking or {}).get("fetchedAt")
    from datetime import datetime

    from app.core.time import utcnow

    if fetched and (utcnow() - datetime.fromisoformat(fetched.rstrip("Z"))).total_seconds() < tracking_service.MIN_POLL_SECONDS:
        return order_dict(o)  # respect Swiggy's 10 s minimum cadence
    owner = db.get(User, o.user_id)  # squad members see tracking via the organizer's session
    await tracking_service.refresh_tracking(swiggy_tools(db, owner), o)
    squad = db.get(Squad, o.squad_id) if o.squad_id else None
    notify_tracking_update(db, o, squad.name if squad else o.restaurant_name)
    db.commit()
    if o.squad_id:
        if o.status == "delivered" and squad.status == "ordered":
            from app.api.squads import _after_order_update

            _after_order_update(db, squad, o, user)
        publish_squad(o.squad_id, "order")
    return order_dict(o)


@router.post("/orders/{order_id}/reorder")
def reorder(order_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Demo orders: re-add the same items to the personal cart. Swiggy reorders go
    through the live menu again (prices/stock may have changed)."""
    o = _visible_order(db, order_id, user)
    if o.source != "demo":
        raise HTTPException(409, "Reorder Swiggy orders from the restaurant page so prices and stock are re-checked")
    cart = _cart(db, user)
    cart.items.clear()
    cart.source, cart.restaurant_ref, cart.restaurant_name = "demo", o.restaurant_ref, o.restaurant_name
    for it in o.items_snapshot or []:
        cart.items.append(PersonalCartItem(
            item_ref=str(it.get("itemRef")), name=it["name"], is_veg=it.get("isVeg"),
            unit_price_paise=int(it.get("unitPrice") or it.get("unitPricePaise") or 0), quantity=int(it.get("quantity") or 1),
            customizations=it.get("customizations") or {}))
    db.commit()
    return _cart_dict(cart)
