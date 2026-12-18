"""Background refresh of live Swiggy orders so every squad member gets order
status notifications even when nobody has the order page open.

Respects Swiggy's guidance: tracking is never read more often than every
``MIN_POLL_SECONDS`` per order (this loop uses a longer interval), and only
orders Swiggy has placed are tracked. Simulated orders are never tracked.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta

from sqlalchemy import select

from app.core.time import utcnow
from app.db.session import SessionLocal
from app.integrations.swiggy_mcp import tracking_service
from app.integrations.swiggy_mcp.exceptions import SwiggyError
from app.integrations.swiggy_mcp.tools import FoodTools
from app.models import Order, Squad, User
from app.services.events import notify_tracking_update, publish_squad

log = logging.getLogger("campal.order_watch")
INTERVAL_SECONDS = 45
WATCH_WINDOW = timedelta(hours=6)


def _due(order: Order) -> bool:
    fetched = (order.tracking or {}).get("fetchedAt")
    if not fetched:
        return True
    try:
        last = datetime.fromisoformat(str(fetched).rstrip("Z"))
    except ValueError:
        return True
    return (utcnow() - last).total_seconds() >= INTERVAL_SECONDS


def live_order_ids(db) -> list[int]:
    return list(db.scalars(select(Order.id).where(
        Order.source == "swiggy", Order.is_simulated.is_(False), Order.status == "placed",
        Order.swiggy_order_id.is_not(None), Order.created_at >= utcnow() - WATCH_WINDOW)))


async def refresh_order(db, order_id: int, *, force: bool = False) -> bool:
    """Read Swiggy tracking for one placed order and notify on real changes.
    Returns False when the order isn't due / isn't trackable."""
    o = db.get(Order, order_id)
    if o is None or o.source != "swiggy" or o.is_simulated or o.status != "placed" or not o.swiggy_order_id:
        return False
    if not force and not _due(o):
        return False
    owner = db.get(User, o.user_id)
    try:
        await tracking_service.refresh_tracking(FoodTools.for_user(db, owner.id), o)
    except SwiggyError as exc:  # not connected / upstream issue: try again next round
        log.info("tracking refresh skipped for order %s: %s", o.id, exc.message)
        db.rollback()
        return False
    squad = db.get(Squad, o.squad_id) if o.squad_id else None
    notify_tracking_update(db, o, squad.name if squad else o.restaurant_name)
    db.commit()
    if squad is not None:
        if o.status == "delivered" and squad.status == "ordered":
            from app.api.squads import _after_order_update

            _after_order_update(db, squad, o, owner)
        publish_squad(squad.id, "order")
    return True


async def refresh_once() -> int:
    db = SessionLocal()
    refreshed = 0
    try:
        for oid in live_order_ids(db):
            refreshed += await refresh_order(db, oid)
    finally:
        db.close()
    return refreshed


async def run_forever() -> None:
    while True:
        try:
            await refresh_once()
        except Exception:  # noqa: BLE001 - the watcher must never take the app down
            log.exception("order watch failed")
        await asyncio.sleep(INTERVAL_SECONDS)
