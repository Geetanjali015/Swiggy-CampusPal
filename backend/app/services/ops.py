"""Operational status: readiness checks and background-job monitoring."""
from __future__ import annotations

import asyncio
import time
from datetime import timedelta

from sqlalchemy import func, select, text, update

from app.core import redis as rds
from app.core.config import get_settings
from app.core.time import utcnow
from app.db.session import SessionLocal, pool_status
from app.models import OutboxEvent

WORKER_HEARTBEAT_TTL = 90  # seconds; the worker refreshes it every 30 s
ARQ_QUEUE = "arq:queue"


def heartbeat_key() -> str:
    return rds.key("worker", "heartbeat")


def _db_check() -> tuple[bool, float | None, str | None]:
    t = time.perf_counter()
    try:
        with SessionLocal() as db:
            db.execute(text("SELECT 1"))
        return True, round((time.perf_counter() - t) * 1000, 2), None
    except Exception as exc:  # noqa: BLE001
        return False, None, type(exc).__name__


async def worker_status() -> dict:
    s = get_settings()
    if not s.jobs_in_worker:
        return {"mode": "inprocess"}
    client = rds.get_async()
    if client is None:
        return {"mode": "worker", "alive": None, "queued": None}
    try:
        beat = await client.get(heartbeat_key())
        queued = await client.zcard(ARQ_QUEUE)
        return {"mode": "worker", "alive": beat is not None, "lastHeartbeat": beat, "queued": queued}
    except rds.ERRORS as exc:
        rds.mark_down(exc)
        return {"mode": "worker", "alive": None, "queued": None}


async def readiness_report() -> dict:
    s = get_settings()
    db_ok, db_ms, db_err = await asyncio.wait_for(asyncio.to_thread(_db_check), timeout=5)
    checks: dict = {"database": {"ok": db_ok, "latencyMs": db_ms, **({"error": db_err} if db_err else {})}}
    ready = db_ok
    if s.redis_url:
        r_ok, r_ms = await rds.ping()
        checks["redis"] = {"ok": r_ok, "latencyMs": r_ms}
        ready = ready and r_ok
    else:
        checks["redis"] = {"ok": None, "configured": False}
    checks["worker"] = await worker_status()  # informative: a dead worker doesn't stop the API serving
    return {"ready": ready, "environment": s.environment, "release": s.release or None, "checks": checks}


def outbox_summary(db) -> dict:
    rows = dict(db.execute(select(OutboxEvent.status, func.count()).group_by(OutboxEvent.status)).all())
    oldest = db.scalar(select(func.min(OutboxEvent.created_at)).where(OutboxEvent.status.in_(["pending", "dispatched"])))
    failed = list(db.scalars(select(OutboxEvent).where(OutboxEvent.status == "failed")
                             .order_by(OutboxEvent.id.desc()).limit(20)))
    return {
        "counts": {k: rows.get(k, 0) for k in ("pending", "dispatched", "done", "failed")},
        "oldestUnprocessedAgeSeconds": int((utcnow() - oldest).total_seconds()) if oldest else 0,
        "recentFailures": [{"id": e.id, "type": e.event_type, "aggregate": f"{e.aggregate_type}:{e.aggregate_id}",
                            "attempts": e.attempts, "error": (e.last_error or "")[:300],
                            "createdAt": e.created_at.isoformat() + "Z"} for e in failed],
    }


def retry_failed(db, event_id: int | None = None) -> int:
    q = update(OutboxEvent).where(OutboxEvent.status == "failed")
    if event_id is not None:
        q = q.where(OutboxEvent.id == event_id)
    res = db.execute(q.values(status="pending", attempts=0, available_at=utcnow(), last_error=None))
    db.commit()
    return res.rowcount or 0


async def ops_report() -> dict:
    def _db_part():
        with SessionLocal() as db:
            return outbox_summary(db)

    return {
        "readiness": await readiness_report(),
        "outbox": await asyncio.to_thread(_db_part),
        "dbPool": pool_status(),
        "realtimeSockets": __import__("app.services.events", fromlist=["hub"]).hub.socket_count,
        "generatedAt": utcnow().isoformat() + "Z",
        "staleAfterSeconds": int(timedelta(minutes=5).total_seconds()),
    }
