"""Outbox dispatcher and event handlers.

Flow: a request commits a business change + an ``outbox_events`` row in one
transaction -> ``dispatch_outbox`` (cron, every 5 s) claims pending rows with
``FOR UPDATE SKIP LOCKED`` and enqueues one ARQ job per event, with a
deterministic job id so the same attempt is never queued twice ->
``process_outbox_event`` runs the handler and only then marks the row ``done``.

Failures go back to ``pending`` with exponential backoff (persisted in the
row, so it survives a Redis flush); after MAX_ATTEMPTS the event is ``failed``
and shows up in /api/admin/ops for an operator to inspect and retry.
Dispatched rows whose job vanished (Redis restarted, worker killed) are
re-queued after STALE_AFTER. Handlers are idempotent: they only send realtime
hints, schedule deduplicated jobs or create deduplicated notifications.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import timedelta

from sqlalchemy import select, update

from app.core.observability import count
from app.core.time import utcnow
from app.db.session import SessionLocal
from app.models import OutboxEvent
from app.services import outbox as ob
from app.services.events import hub, publish_squad, user_room

log = logging.getLogger("campal.jobs.outbox")

BATCH = 100
MAX_ATTEMPTS = 8
STALE_AFTER = timedelta(minutes=5)
PAYMENT_REMINDER_AFTER = timedelta(minutes=30)
TRACKING_FIRST_CHECK = timedelta(seconds=60)


def backoff(attempts: int) -> timedelta:
    return timedelta(seconds=min(15 * 2 ** (attempts - 1), 3600))


def _claim_batch() -> list[tuple[int, int]]:
    with SessionLocal() as db:
        now = utcnow()
        db.execute(update(OutboxEvent)
                   .where(OutboxEvent.status == "dispatched", OutboxEvent.dispatched_at < now - STALE_AFTER)
                   .values(status="pending"))
        q = (select(OutboxEvent).where(OutboxEvent.status == "pending", OutboxEvent.available_at <= now)
             .order_by(OutboxEvent.id).limit(BATCH))
        if db.get_bind().dialect.name == "postgresql":
            q = q.with_for_update(skip_locked=True)  # several workers never claim the same row
        rows = list(db.scalars(q))
        for r in rows:
            r.status, r.dispatched_at = "dispatched", now
        db.commit()
        return [(r.id, r.attempts) for r in rows]


def _unclaim(ids: list[int]) -> None:
    with SessionLocal() as db:
        db.execute(update(OutboxEvent).where(OutboxEvent.id.in_(ids), OutboxEvent.status == "dispatched")
                   .values(status="pending"))
        db.commit()


async def dispatch_outbox(ctx) -> int:
    claimed = await asyncio.to_thread(_claim_batch)
    sent: list[int] = []
    try:
        for event_id, attempts in claimed:
            await ctx["redis"].enqueue_job("process_outbox_event", event_id, _job_id=f"outbox:{event_id}:{attempts}")
            sent.append(event_id)
    finally:
        leftover = [eid for eid, _ in claimed if eid not in sent]
        if leftover:  # Redis failed mid-batch: hand them back now rather than after STALE_AFTER
            await asyncio.to_thread(_unclaim, leftover)
    if claimed:
        log.info("outbox dispatched", extra={"count": len(sent)})
    return len(sent)


def _load(event_id: int) -> dict | None:
    with SessionLocal() as db:
        ev = db.get(OutboxEvent, event_id)
        if ev is None or ev.status in ("done", "failed"):
            return None
        return {"id": ev.id, "type": ev.event_type, "aggregateType": ev.aggregate_type,
                "aggregateId": ev.aggregate_id, "payload": ev.payload or {}, "attempts": ev.attempts}


def _finish(event_id: int, error: str | None) -> str:
    with SessionLocal() as db:
        ev = db.get(OutboxEvent, event_id)
        if ev is None or ev.status == "done":
            return "done"
        now = utcnow()
        if error is None:
            ev.status, ev.processed_at, ev.last_error = "done", now, None
        else:
            ev.attempts += 1
            ev.last_error = error[:2000]
            if ev.attempts >= MAX_ATTEMPTS:
                ev.status = "failed"
            else:
                ev.status, ev.available_at = "pending", now + backoff(ev.attempts)
        db.commit()
        return ev.status


async def process_outbox_event(ctx, event_id: int) -> str:
    ev = await asyncio.to_thread(_load, event_id)
    if ev is None:
        return "skipped"
    handler = HANDLERS.get(ev["type"])
    try:
        if handler is not None:
            await handler(ctx, ev)
        else:
            log.warning("no handler for outbox event type %s", ev["type"])
    except Exception as exc:  # noqa: BLE001 - recorded on the row, retried with backoff
        status = await asyncio.to_thread(_finish, event_id, f"{type(exc).__name__}: {exc}")
        count("jobs.outbox_failures", type=ev["type"], final=status == "failed")
        log.warning("outbox event failed", extra={"event_id": event_id, "type": ev["type"], "status": status},
                    exc_info=True)
        return status
    await asyncio.to_thread(_finish, event_id, None)
    return "done"


# ------------------------------------------------------------------ handlers


async def _on_squad_locked(ctx, ev) -> None:
    squad_id, locked_at = ev["aggregateId"], ev["payload"].get("lockedAt")
    await ctx["redis"].enqueue_job("payment_reminder", squad_id, locked_at,
                                   _job_id=f"payreminder:{squad_id}:{locked_at}",
                                   _defer_by=PAYMENT_REMINDER_AFTER)
    publish_squad(squad_id, "squad", "payments")


async def _on_payment_verified(ctx, ev) -> None:
    count("payments.verified")
    publish_squad(ev["aggregateId"], "payments", "squad")


async def _on_payment_acknowledged(ctx, ev) -> None:
    count("payments.acknowledged", kind=ev["payload"].get("kind"))
    publish_squad(ev["aggregateId"], "payments", "squad")


async def _on_payments_reset(ctx, ev) -> None:
    count("payments.reset")
    publish_squad(ev["aggregateId"], "payments", "squad")


async def _on_contributions_cleared(ctx, ev) -> None:
    count("payments.collection_complete")
    publish_squad(ev["aggregateId"], "payments", "squad")


async def _on_order_event(ctx, ev) -> None:
    p = ev["payload"]
    count("orders.status", status=p.get("status"), source=p.get("source"))
    if ev["type"] == ob.ORDER_CONFIRMED and p.get("source") == "swiggy":
        await ctx["redis"].enqueue_job("refresh_order_tracking", ev["aggregateId"],
                                       _job_id=f"track:{ev['aggregateId']}:first", _defer_by=TRACKING_FIRST_CHECK)
    if p.get("squadId"):
        publish_squad(p["squadId"], "order", "squad")
    else:
        def owner():
            from app.models import Order

            with SessionLocal() as db:
                o = db.get(Order, ev["aggregateId"])
                return o.user_id if o else None

        uid = await asyncio.to_thread(owner)
        if uid:
            hub.publish(user_room(uid), {"type": "order.invalidate", "orderId": ev["aggregateId"]})


HANDLERS = {
    ob.SQUAD_LOCKED: _on_squad_locked,
    ob.PAYMENT_VERIFIED: _on_payment_verified,
    ob.PAYMENT_ACKNOWLEDGED: _on_payment_acknowledged,
    ob.PAYMENTS_RESET: _on_payments_reset,
    ob.CONTRIBUTIONS_CLEARED: _on_contributions_cleared,
    ob.ORDER_CONFIRMED: _on_order_event,
    ob.ORDER_STATUS_CHANGED: _on_order_event,
    ob.ORDER_DELIVERED: _on_order_event,
}
