"""Scheduled and deferred jobs. Every job is safe to run twice: reminders use
notification dedupe keys, cleanup only removes rows that are already expired,
and overlapping runs of the order watcher are prevented with a lock."""
from __future__ import annotations

import asyncio
import logging
from datetime import timedelta

from sqlalchemy import delete, func, or_, select

from app.core.locks import LockTimeout, distributed_lock
from app.core.time import utcnow
from app.db.session import SessionLocal
from app.models import (
    MemberContribution,
    OAuthState,
    OutboxEvent,
    PasswordResetToken,
    PaymentTransaction,
    Squad,
    SquadMember,
)
from app.services import order_watch, payments
from app.services.events import notify, publish_squad
from app.services.ops import WORKER_HEARTBEAT_TTL, heartbeat_key

log = logging.getLogger("campal.jobs")

DEADLINE_WARNING = timedelta(minutes=30)
OUTBOX_RETENTION = timedelta(days=14)
UNPAID = ("pending", "failed", "expired")


async def heartbeat(ctx) -> None:
    """Liveness signal for /readyz and /api/admin/ops, plus a backlog log line for alerting."""
    await ctx["redis"].set(heartbeat_key(), utcnow().isoformat() + "Z", ex=WORKER_HEARTBEAT_TTL)

    def backlog():
        with SessionLocal() as db:
            return dict(db.execute(select(OutboxEvent.status, func.count())
                                   .where(OutboxEvent.status.in_(["pending", "dispatched", "failed"]))
                                   .group_by(OutboxEvent.status)).all())

    counts = await asyncio.to_thread(backlog)
    queued = await ctx["redis"].zcard("arq:queue")
    log.info("worker heartbeat", extra={"queue_depth": queued, "outbox_pending": counts.get("pending", 0),
                                        "outbox_dispatched": counts.get("dispatched", 0),
                                        "outbox_failed": counts.get("failed", 0)})


async def refresh_live_orders(ctx) -> int:
    try:
        async with distributed_lock("order-watch", ttl_seconds=110, wait_seconds=0):
            return await order_watch.refresh_once()
    except LockTimeout:
        return 0  # previous run still going


async def refresh_order_tracking(ctx, order_id: int) -> bool:
    with SessionLocal() as db:
        return await order_watch.refresh_order(db, order_id)


def _pending_members(db, squad: Squad) -> list:
    rows = db.scalars(select(MemberContribution).where(
        MemberContribution.squad_id == squad.id, MemberContribution.status.in_(UNPAID),
        MemberContribution.amount_due_paise > 0, MemberContribution.bill_id.is_not(None)))
    return [c.user for c in rows]


def _payment_reminder(squad_id: int, locked_at: str | None) -> int:
    with SessionLocal() as db:
        squad = db.get(Squad, squad_id)
        if squad is None or squad.status != "locked" or (squad.cart_snapshot or {}).get("lockedAt") != locked_at:
            return 0  # paid, unlocked, ordered or relocked since: nothing to remind about
        n = notify(db, _pending_members(db, squad), "payment_pending", f"{squad.name}: reminder to pay your share",
                   "The organizer can place the order once everyone has paid.",
                   link=f"/squads/{squad.id}/payments", squad_id=squad.id, dedupe_key=f"payreminder:{squad.id}:{locked_at}")
        db.commit()
        return n


async def payment_reminder(ctx, squad_id: int, locked_at: str | None) -> int:
    n = await asyncio.to_thread(_payment_reminder, squad_id, locked_at)
    if n:
        publish_squad(squad_id, "activity")
    return n


def _deadline_reminders() -> int:
    now = utcnow()
    sent = 0
    with SessionLocal() as db:
        squads = db.scalars(select(Squad).where(Squad.status.in_(["open", "locked"]),
                                                Squad.order_deadline > now,
                                                Squad.order_deadline <= now + DEADLINE_WARNING)).all()
        for s in squads:
            mins = max(1, int((s.order_deadline - now).total_seconds() // 60))
            key = f"deadline:{s.id}:{s.order_deadline.isoformat()}"
            if s.status == "open":
                users = [m.user for m in db.scalars(select(SquadMember).where(
                    SquadMember.squad_id == s.id, SquadMember.status == "active", SquadMember.selections_done.is_(False)))]
                sent += notify(db, users, "deadline_soon", f"{s.name}: ordering closes in {mins} min",
                               "Add your items and mark them done.", link=f"/squads/{s.id}", squad_id=s.id,
                               dedupe_key=key)
            else:
                sent += notify(db, _pending_members(db, s), "payment_pending",
                               f"{s.name}: pay your share, ordering closes in {mins} min",
                               "The order can't be placed until everyone has paid.",
                               link=f"/squads/{s.id}/payments", squad_id=s.id, dedupe_key=key)
        db.commit()
    return sent


async def deadline_reminders(ctx) -> int:
    return await asyncio.to_thread(_deadline_reminders)


def _cleanup() -> dict:
    now = utcnow()
    out: dict = {}
    with SessionLocal() as db:
        out["oauth_states"] = db.execute(delete(OAuthState).where(OAuthState.expires_at < now - timedelta(hours=1))).rowcount
        out["reset_tokens"] = db.execute(delete(PasswordResetToken).where(or_(
            PasswordResetToken.expires_at < now - timedelta(days=1),
            PasswordResetToken.used_at < now - timedelta(days=1)))).rowcount
        old = select(OutboxEvent.id).where(OutboxEvent.status == "done",
                                           OutboxEvent.processed_at < now - OUTBOX_RETENTION).limit(5000)
        out["outbox_done"] = db.execute(delete(OutboxEvent).where(OutboxEvent.id.in_(old))).rowcount
        db.commit()
        # Reported-but-unverified payments older than the claim window expire (audited).
        stale = db.scalars(select(PaymentTransaction.squad_id).where(
            PaymentTransaction.status == "initiated",
            PaymentTransaction.created_at < now - payments.CLAIM_TTL).distinct()).all()
        for sid in stale:
            squad = db.get(Squad, sid)
            if squad is not None and squad.status == "locked":
                payments.summary(db, squad, payments.collection_bill(db, squad))  # runs _expire_stale + commit
        out["stale_payment_squads"] = len(stale)
    return out


async def cleanup(ctx) -> dict:
    out = await asyncio.to_thread(_cleanup)
    log.info("cleanup", extra=out)
    return out

