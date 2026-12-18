"""Shared response serializers."""

from __future__ import annotations

from app.core.time import utcnow
from app.models import Campus, Notification, Order, User


def iso(dt) -> str | None:
    return dt.isoformat(timespec="seconds") + "Z" if dt else None


def user_dict(u: User) -> dict:
    return {
        "id": u.id,
        "name": u.name,
        "email": u.email,
        "avatarUrl": u.avatar_url,
        "phone": u.phone,
        "campusId": u.campus_id,
        "campusName": u.campus.name if u.campus else None,
        "foodPreferences": u.food_preferences or [],
        "isAdmin": u.is_admin,
        "isDemo": u.is_demo,
        "muteNonEssential": u.mute_non_essential,
    }


def campus_dict(c: Campus) -> dict:
    return {
        "id": c.id,
        "name": c.name,
        "slug": c.slug,
        "city": c.city,
        "latitude": c.latitude,
        "longitude": c.longitude,
        "settings": c.settings or {},
        "pickupLocations": [{"id": p.id, "name": p.name, "description": p.description, "isActive": p.is_active}
                            for p in c.pickup_locations],
        "orderWindows": [{"id": w.id, "name": w.name, "start": w.start_time, "end": w.end_time, "isActive": w.is_active}
                         for w in c.order_windows],
    }


def notification_dict(n: Notification) -> dict:
    return {"id": n.id, "type": n.type, "title": n.title, "body": n.body, "link": n.link, "isEssential": n.is_essential,
            "read": n.read_at is not None, "createdAt": iso(n.created_at), "squadId": n.squad_id}


DEMO_STAGES = [
    (0, "confirmed", "Order confirmed"),
    (45, "preparing", "Restaurant is preparing your food"),
    (120, "out_for_delivery", "On the way"),
    (240, "delivered", "Delivered"),
]


def demo_tracking(o: Order) -> dict:
    elapsed = (utcnow() - o.created_at).total_seconds()
    reached = [s for s in DEMO_STAGES if elapsed >= s[0]]
    return {
        "simulated": True,
        "label": "Sample restaurant: progress is shown for practice. No real delivery.",
        "stages": [{"key": k, "title": t, "done": elapsed >= sec} for sec, k, t in DEMO_STAGES],
        "current": reached[-1][1],
        "currentTitle": reached[-1][2],
    }


def order_dict(o: Order) -> dict:
    status = o.status
    tracking = o.tracking or {}
    if o.is_simulated and o.status in ("placed", "delivered"):
        tracking = demo_tracking(o)
        status = "delivered" if tracking["current"] == "delivered" else "placed"
    return {
        "id": o.id,
        "squadId": o.squad_id,
        "source": o.source,
        "isSimulated": o.is_simulated,
        "swiggyOrderId": o.swiggy_order_id,
        "restaurant": {"id": o.restaurant_ref, "name": o.restaurant_name},
        "status": status,
        "statusText": o.status_text,
        "paymentMethod": o.payment_method,
        "paymentMethodLabel": o.payment_method_label,
        "paymentStatus": o.payment_status,
        "total": o.total_paise,
        "items": o.items_snapshot,
        "pricing": o.pricing_snapshot,
        "addressLabel": o.address_label,
        "payment": {k: (o.payment_ref or {}).get(k) for k in
                    ("bridgeUrl", "upiIntentUrl", "isQrFlow", "pollingIntervalInMs", "maxTimeToPollForInMs", "lastStatus")},
        "tracking": tracking,
        "placedBy": {"id": o.user.id, "name": o.user.name},
        "createdAt": iso(o.created_at),
        "updatedAt": iso(o.updated_at),
    }
