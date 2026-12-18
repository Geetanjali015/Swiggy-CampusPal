"""Realtime fan-out (FastAPI WebSockets), activity feed and notifications.

Single-process hub: fine for the modular monolith (one uvicorn worker). Events
are small "invalidate" hints; clients refetch through the authorised REST API,
so no private data travels over the socket.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections import defaultdict

from fastapi import WebSocket
from sqlalchemy.orm import Session

from app.models import ActivityEvent, Notification, Squad, User

log = logging.getLogger("campusbite.realtime")


class Hub:
    def __init__(self) -> None:
        self.rooms: dict[str, set[WebSocket]] = defaultdict(set)
        self.loop: asyncio.AbstractEventLoop | None = None

    async def join(self, room: str, ws: WebSocket) -> None:
        self.rooms[room].add(ws)

    def leave(self, room: str, ws: WebSocket) -> None:
        self.rooms[room].discard(ws)
        if not self.rooms[room]:
            self.rooms.pop(room, None)

    async def _send(self, room: str, payload: str) -> None:
        for ws in list(self.rooms.get(room, ())):
            try:
                await ws.send_text(payload)
            except Exception:  # noqa: BLE001 - drop dead sockets
                self.leave(room, ws)

    def publish(self, room: str, event: dict) -> None:
        payload = json.dumps(event, default=str)
        try:
            loop = asyncio.get_running_loop()
            loop.create_task(self._send(room, payload))
        except RuntimeError:  # called from a threadpool (sync route)
            if self.loop and self.loop.is_running():
                asyncio.run_coroutine_threadsafe(self._send(room, payload), self.loop)


hub = Hub()


def squad_room(squad_id: int) -> str:
    return f"squad:{squad_id}"


def user_room(user_id: int) -> str:
    return f"user:{user_id}"


def publish_squad(squad_id: int, *scopes: str) -> None:
    hub.publish(squad_room(squad_id), {"type": "squad.invalidate", "squadId": squad_id, "scopes": list(scopes)})


def log_activity(
    db: Session, squad: Squad, actor: User | None, type_: str, message: str, data: dict | None = None
) -> ActivityEvent:
    ev = ActivityEvent(squad_id=squad.id, actor_id=actor.id if actor else None, type=type_, message=message, data=data or {})
    db.add(ev)
    return ev


ESSENTIAL_TYPES = {
    "payment_pending",
    "payment_completed",
    "order_confirmed",
    "order_status",
    "settlement_confirmed",
    "settlement_requested",
    "cart_locked",
}


def notify(
    db: Session,
    users: list[User],
    type_: str,
    title: str,
    body: str | None = None,
    link: str | None = None,
    squad_id: int | None = None,
    exclude_user_id: int | None = None,
) -> None:
    essential = type_ in ESSENTIAL_TYPES
    for u in users:
        if exclude_user_id is not None and u.id == exclude_user_id:
            continue
        if u.mute_non_essential and not essential:
            continue
        db.add(
            Notification(
                user_id=u.id, squad_id=squad_id, type=type_, title=title, body=body, link=link, is_essential=essential
            )
        )
        hub.publish(user_room(u.id), {"type": "notification", "title": title})


ESSENTIAL_TYPES |= {"payment_failed", "payment_initiated", "squad_new_order"}


def order_status_notify(
    db: Session,
    order,
    key: str,
    title: str,
    body: str | None = None,
    users: list[User] | None = None,
    link: str | None = None,
) -> bool:
    """Notify about one order status transition, at most once per (order, status).
    The record of what was sent lives on the order itself, so repeated polls,
    retries or duplicate callbacks never create a second notification."""
    from app.models import SquadMember  # local import: avoids a cycle with the models package

    tracking = dict(order.tracking or {})
    sent = list(tracking.get("notified") or [])
    if key in sent:
        return False
    tracking["notified"] = sent + [key]
    order.tracking = tracking
    if users is None:
        if order.squad_id:
            users = [m.user for m in db.query(SquadMember).filter_by(squad_id=order.squad_id, status="active")]
        else:
            users = [order.user]
    notify(db, users, "order_status", title, body, link or f"/orders/{order.id}", squad_id=order.squad_id)
    return True


def notify_tracking_update(db: Session, order, label: str) -> None:
    """Turn a real Swiggy tracking status into a notification (only statuses
    Swiggy actually returned; nothing is inferred)."""
    track = (order.tracking or {}).get("track") or {}
    status = track.get("orderStatus")
    if status:
        text = track.get("title") or str(status).replace("_", " ").capitalize()
        order_status_notify(db, order, f"track:{status}", f"{label}: {text}", track.get("subtitle"))
    if order.status == "delivered":
        order_status_notify(db, order, "delivered", f"{label}: delivered", f"Your order from {order.restaurant_name} has been delivered.")
    elif order.status == "cancelled":
        order_status_notify(db, order, "cancelled", f"{label}: cancelled", order.status_text)
