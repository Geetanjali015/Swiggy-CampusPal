"""Realtime fan-out (FastAPI WebSockets), activity feed and notifications.

Events are small "invalidate" hints; clients refetch through the authorised
REST API, so no private data travels over the socket.

Multi-instance: each API process keeps only its own open sockets. Every
publish goes through one Redis pub/sub channel and each process delivers it to
the sockets it holds, so it doesn't matter which instance (or the ARQ worker)
produced the event. Without Redis (local development) delivery is in-process.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections import defaultdict

from fastapi import WebSocket
from sqlalchemy.orm import Session

from app.core import redis as rds
from app.models import ActivityEvent, Notification, Squad, User

log = logging.getLogger("campusbite.realtime")


def _channel() -> str:
    return rds.key("realtime")


class Hub:
    def __init__(self) -> None:
        self.rooms: dict[str, set[WebSocket]] = defaultdict(set)
        self.loop: asyncio.AbstractEventLoop | None = None
        self._listener: asyncio.Task | None = None

    async def join(self, room: str, ws: WebSocket) -> None:
        self.rooms[room].add(ws)

    def leave(self, room: str, ws: WebSocket) -> None:
        self.rooms[room].discard(ws)
        if not self.rooms[room]:
            self.rooms.pop(room, None)

    @property
    def socket_count(self) -> int:
        return len({id(ws) for room in self.rooms.values() for ws in room})

    async def _send(self, room: str, payload: str) -> None:
        for ws in list(self.rooms.get(room, ())):
            try:
                await ws.send_text(payload)
            except Exception:  # noqa: BLE001 - drop dead sockets
                self.leave(room, ws)

    def _deliver_local(self, room: str, payload: str) -> None:
        try:
            asyncio.get_running_loop().create_task(self._send(room, payload))
        except RuntimeError:  # called from a threadpool (sync route)
            if self.loop and self.loop.is_running():
                asyncio.run_coroutine_threadsafe(self._send(room, payload), self.loop)

    async def _publish_async(self, room: str, payload: str, message: str) -> None:
        client = rds.get_async()
        try:
            if client is None:
                raise ConnectionError("redis unavailable")
            await client.publish(_channel(), message)
        except (*rds.ERRORS, ConnectionError) as exc:
            if client is not None:
                rds.mark_down(exc)
            await self._send(room, payload)  # degraded: this instance's sockets only

    def publish(self, room: str, event: dict) -> None:
        payload = json.dumps(event, default=str)
        if not rds.get_settings().redis_url:
            self._deliver_local(room, payload)
            return
        message = json.dumps({"room": room, "payload": payload})
        try:
            asyncio.get_running_loop().create_task(self._publish_async(room, payload, message))
            return
        except RuntimeError:
            pass
        client = rds.get_sync()  # sync route (threadpool) or the worker's thread
        try:
            if client is None:
                raise ConnectionError("redis unavailable")
            client.publish(_channel(), message)
        except (*rds.ERRORS, ConnectionError) as exc:
            if client is not None:
                rds.mark_down(exc)
            self._deliver_local(room, payload)

    async def listen(self) -> None:
        """Deliver fan-out messages to the sockets this process holds. Reconnects forever."""
        delay = 1.0
        while True:
            client = rds.get_async()
            if client is None:
                await asyncio.sleep(delay)
                continue
            try:
                async with client.pubsub() as ps:
                    await ps.subscribe(_channel())
                    delay = 1.0
                    while True:
                        msg = await ps.get_message(ignore_subscribe_messages=True, timeout=30)
                        if msg is None or msg.get("type") != "message":
                            continue
                        try:
                            data = json.loads(msg["data"])
                            if data["room"] in self.rooms:
                                await self._send(data["room"], data["payload"])
                        except (ValueError, KeyError, TypeError):
                            log.warning("dropped malformed realtime message")
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001
                rds.mark_down(exc)
                log.warning("realtime listener reconnecting in %ss", delay)
                await asyncio.sleep(delay)
                delay = min(delay * 2, 15.0)

    def start(self) -> None:
        self.loop = asyncio.get_running_loop()
        if rds.get_settings().redis_url and self._listener is None:
            self._listener = asyncio.create_task(self.listen(), name="realtime-listener")

    async def stop(self) -> None:
        if self._listener is not None:
            self._listener.cancel()
            try:
                await self._listener
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass
            self._listener = None
        for room in list(self.rooms):
            for ws in list(self.rooms.get(room, ())):
                try:
                    await ws.close(code=1012)  # service restart: clients reconnect elsewhere
                except Exception:  # noqa: BLE001
                    pass
        self.rooms.clear()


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
    dedupe_key: str | None = None,
) -> int:
    """Create notifications (in the caller's transaction) and push a realtime
    hint. With ``dedupe_key`` a user gets that notification at most once, which
    makes background reminders safe to re-run. Returns how many were created."""
    essential = type_ in ESSENTIAL_TYPES
    already: set[int] = set()
    if dedupe_key is not None and users:
        from sqlalchemy import select

        already = set(db.scalars(select(Notification.user_id).where(
            Notification.dedupe_key == dedupe_key, Notification.user_id.in_([u.id for u in users]))))
    created = 0
    for u in users:
        if exclude_user_id is not None and u.id == exclude_user_id:
            continue
        if u.mute_non_essential and not essential:
            continue
        if u.id in already:
            continue
        created += 1
        db.add(
            Notification(
                user_id=u.id, squad_id=squad_id, type=type_, title=title, body=body, link=link, is_essential=essential,
                dedupe_key=dedupe_key,
            )
        )
        hub.publish(user_room(u.id), {"type": "notification", "title": title})
    return created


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
    from app.services import outbox  # local import: outbox imports models

    event = {"placed": outbox.ORDER_CONFIRMED, "delivered": outbox.ORDER_DELIVERED}.get(key, outbox.ORDER_STATUS_CHANGED)
    outbox.emit(db, event, "order", order.id, {"status": key, "squadId": order.squad_id, "source": order.source},
                dedupe_key=f"order:{order.id}:{key}")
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
