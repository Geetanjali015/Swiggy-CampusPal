"""Production infrastructure: Redis-backed rate limits, cache, locks and
realtime fan-out (against an in-memory Redis), the transactional outbox and
its worker handlers, payment audit trail, health endpoints and config checks.

Redis is emulated with fakeredis; nothing here needs a running Redis server.
"""
import asyncio

import fakeredis
import pytest
from sqlalchemy import select

from app.core import ratelimit
from app.core import redis as rds
from app.core.config import Settings
from app.core.locks import LockTimeout, distributed_lock
from app.models import Notification, OutboxEvent, PaymentAuditEvent, Squad
from app.services import cache
from tests.conftest import login
from tests.test_pay_first_and_groups import _add, _squad_with


@pytest.fixture()
def fake_redis(monkeypatch):
    """Point app.core.redis at a shared in-memory Redis for the test."""
    server = fakeredis.FakeServer()
    a = fakeredis.FakeAsyncRedis(server=server, decode_responses=True)
    s = fakeredis.FakeRedis(server=server, decode_responses=True)
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "redis_url", "redis://fake")
    monkeypatch.setattr(rds, "_async_client", a)
    monkeypatch.setattr(rds, "_sync_client", s)
    monkeypatch.setattr(rds, "_down_until", 0.0)
    yield s
    monkeypatch.setattr(rds, "_async_client", None)
    monkeypatch.setattr(rds, "_sync_client", None)


class FakeArq:
    """Stands in for ARQ's Redis pool: records enqueued jobs, dedupes by job id."""

    def __init__(self):
        self.jobs: dict[str, tuple] = {}

    async def enqueue_job(self, name, *args, _job_id=None, _defer_by=None, **kw):
        if _job_id in self.jobs:
            return None
        self.jobs[_job_id] = (name, args, _defer_by)
        return object()


@pytest.fixture()
def users(client, demo_users):
    regular = [u for u in demo_users if not u["isAdmin"]]
    return {"ids": [u["id"] for u in regular], "h": [login(client, u["id"]) for u in regular]}


# --------------------------------------------------------------- redis pieces


@pytest.fixture
def frozen_window(monkeypatch):
    """Fixed windows reset on the minute: freeze the limiter's clock so a test
    never straddles a boundary (a refused connect takes ~2 s on Windows)."""
    import types

    monkeypatch.setattr(ratelimit, "time", types.SimpleNamespace(time=lambda: 1_800_000_030.0))


def test_rate_limit_shared_counter(fake_redis, frozen_window):
    async def run():
        results = [await ratelimit.hit("auth", "1.2.3.4", 3, 60) for _ in range(5)]
        return [ok for ok, _ in results]

    assert asyncio.run(run()) == [True, True, True, False, False]


def test_rate_limit_falls_back_when_redis_down(monkeypatch, frozen_window):
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "redis_url", "redis://127.0.0.1:1")  # nothing listens here
    monkeypatch.setattr(rds, "_async_client", None)
    monkeypatch.setattr(rds, "_down_until", 0.0)

    async def run():
        return [(await ratelimit.hit("auth", "down-test", 2, 60))[0] for _ in range(3)]

    assert asyncio.run(run()) == [True, True, False]  # still enforced, per process
    assert not rds.available()  # circuit breaker opened
    monkeypatch.setattr(rds, "_down_until", 0.0)


def test_cache_read_through_and_invalidate(fake_redis):
    calls = []

    def load():
        calls.append(1)
        return {"n": len(calls)}

    assert cache.cached("catalog", "x", 60, load) == {"n": 1}
    assert cache.cached("catalog", "x", 60, load) == {"n": 1}  # served from Redis
    cache.invalidate("catalog")
    assert cache.cached("catalog", "x", 60, load) == {"n": 2}


def test_cache_without_redis_just_loads():
    assert cache.cached("catalog", "y", 60, lambda: [1, 2]) == [1, 2]


def test_distributed_lock_excludes_and_releases(fake_redis):
    async def run():
        async with distributed_lock("t", ttl_seconds=5, wait_seconds=1):
            # another holder can't get it while we have it
            other = asyncio.create_task(_try())
            await asyncio.sleep(0.05)
            assert fake_redis.get(rds.key("lock", "t")) is not None
        await other
        assert fake_redis.get(rds.key("lock", "t")) is None  # released

    async def _try():
        async with distributed_lock("t", ttl_seconds=5, wait_seconds=2):
            return True

    asyncio.run(run())


def test_lock_wait_is_bounded_within_one_process():
    async def run():
        async with distributed_lock("same", wait_seconds=0):
            with pytest.raises(LockTimeout):
                async with distributed_lock("same", wait_seconds=0.2):
                    pass

    asyncio.run(run())  # must raise, never hang


def test_distributed_lock_times_out(fake_redis):
    fake_redis.set(rds.key("lock", "busy"), "someone-else", px=5000)

    async def run():
        async with distributed_lock("busy", wait_seconds=0):
            pass

    with pytest.raises(LockTimeout):
        asyncio.run(run())


def test_realtime_publish_goes_through_redis(fake_redis):
    from app.services.events import hub

    p = fake_redis.pubsub()
    p.subscribe(rds.key("realtime"))
    p.get_message(timeout=1)  # subscribe confirmation
    hub.publish("squad:42", {"type": "squad.invalidate", "squadId": 42})  # from a sync context (threadpool)
    msg = p.get_message(timeout=1)
    assert msg and '"room": "squad:42"' in msg["data"]


# --------------------------------------------------------------- outbox + audit


def _lock_and_pay(client, users):
    sq, hs, ids, plain = _squad_with(client, users, 3)
    sid = sq["id"]
    _add(client, sid, hs[0], plain[0])
    _add(client, sid, hs[1], plain[1])
    _add(client, sid, hs[2], plain[2])
    assert client.post(f"/api/squads/{sid}/lock", headers=hs[0]).status_code == 200
    for i in (1, 2):
        assert client.post(f"/api/squads/{sid}/payments/me/report", headers=hs[i], json={"reference": "UPI"}).status_code == 200
        assert client.post(f"/api/squads/{sid}/payments/{ids[i]}/verify", headers=hs[0], json={"received": True}).status_code == 200
    return sid, hs, ids


def test_outbox_events_written_with_the_change(client, users, db):
    sid, hs, ids = _lock_and_pay(client, users)
    types = [e.event_type for e in db.scalars(select(OutboxEvent).where(
        OutboxEvent.aggregate_type == "squad", OutboxEvent.aggregate_id == sid))]
    assert types.count("squad.locked") == 1
    assert types.count("payment.verified") == 2
    assert types.count("contributions.cleared") == 1  # exactly once, after the last payment

    audit = db.scalars(select(PaymentAuditEvent).where(PaymentAuditEvent.squad_id == sid)).all()
    actions = sorted(a.action for a in audit)
    assert actions.count("reported") == 2 and actions.count("verified") == 2
    assert all(a.actor_id is not None for a in audit if a.action in ("reported", "verified"))

    # the phase of the checkout state machine is derived, never stored separately
    phase = client.get(f"/api/squads/{sid}", headers=hs[0]).json()["phase"]
    assert phase == "CHECKOUT_READY"


def test_outbox_dispatch_and_process_are_idempotent(client, users, db):
    from app.jobs import outbox as job

    sid, hs, ids = _lock_and_pay(client, users)
    arq = FakeArq()
    ctx = {"redis": arq}
    while asyncio.run(job.dispatch_outbox(ctx)):
        pass  # drain everything pending (other tests may have left events too)
    mine = db.scalars(select(OutboxEvent).where(OutboxEvent.aggregate_id == sid,
                                                OutboxEvent.aggregate_type == "squad")).all()
    assert all(e.status == "dispatched" for e in mine)
    for e in mine:
        assert f"outbox:{e.id}:0" in arq.jobs
        assert asyncio.run(job.process_outbox_event(ctx, e.id)) == "done"
        assert asyncio.run(job.process_outbox_event(ctx, e.id)) == "skipped"  # duplicate delivery is a no-op
    db.expire_all()
    assert all(e.status == "done" and e.processed_at for e in db.scalars(
        select(OutboxEvent).where(OutboxEvent.aggregate_id == sid, OutboxEvent.aggregate_type == "squad")))
    # the lock event scheduled a single deduplicated payment reminder
    reminders = [k for k in arq.jobs if k.startswith(f"payreminder:{sid}:")]
    assert len(reminders) == 1


def test_outbox_failure_backs_off_then_fails(db, monkeypatch):
    from app.jobs import outbox as job

    ev = OutboxEvent(event_type="test.boom", aggregate_type="test", aggregate_id=1, payload={}, status="dispatched",
                     attempts=0)
    db.add(ev)
    db.commit()

    async def boom(ctx, e):
        raise RuntimeError("downstream unavailable")

    monkeypatch.setitem(job.HANDLERS, "test.boom", boom)
    monkeypatch.setattr(job, "MAX_ATTEMPTS", 2)
    assert asyncio.run(job.process_outbox_event({"redis": FakeArq()}, ev.id)) == "pending"
    db.refresh(ev)
    assert ev.attempts == 1 and ev.available_at > ev.created_at and "downstream unavailable" in ev.last_error
    assert asyncio.run(job.process_outbox_event({"redis": FakeArq()}, ev.id)) == "failed"


def test_payment_reminder_is_deduplicated_and_state_checked(client, users, db):
    from app.jobs.scheduled import _payment_reminder

    sq, hs, ids, plain = _squad_with(client, users, 3)
    sid = sq["id"]
    for i in range(3):
        _add(client, sid, hs[i], plain[i])
    client.post(f"/api/squads/{sid}/lock", headers=hs[0])
    locked_at = db.get(Squad, sid).cart_snapshot["lockedAt"]
    assert _payment_reminder(sid, locked_at) == 2  # two members haven't paid
    assert _payment_reminder(sid, locked_at) == 0  # a re-run sends nothing new
    assert _payment_reminder(sid, "some-older-lock") == 0  # stale job after an unlock/relock
    n = db.scalar(select(Notification).where(Notification.dedupe_key == f"payreminder:{sid}:{locked_at}"))
    assert n is not None


def test_concurrent_lock_requests_only_one_wins(client, users):
    sq, hs, ids, plain = _squad_with(client, users, 2)
    sid = sq["id"]
    _add(client, sid, hs[0], plain[0])
    codes = [client.post(f"/api/squads/{sid}/lock", headers=hs[0]).status_code for _ in range(2)]
    assert codes == [200, 409]


# --------------------------------------------------------------- http + config


def test_health_endpoints_and_headers(client):
    assert client.get("/healthz").json() == {"ok": True}
    r = client.get("/readyz")
    assert r.status_code == 200
    body = r.json()
    assert body["ready"] is True and body["checks"]["database"]["ok"] is True
    assert body["checks"]["redis"]["configured"] is False
    api = client.get("/api/health", headers={"X-Request-ID": "abc123"})
    assert api.headers["x-request-id"] == "abc123"
    assert api.headers["cache-control"] == "no-store"  # authenticated data is never cached by a CDN


def test_admin_ops_requires_admin(client, demo_users):
    admin = next(u for u in demo_users if u["isAdmin"])
    regular = next(u for u in demo_users if not u["isAdmin"])
    assert client.get("/api/admin/ops", headers=login(client, regular["id"])).status_code == 403
    r = client.get("/api/admin/ops", headers=login(client, admin["id"]))
    assert r.status_code == 200
    assert set(r.json()["outbox"]["counts"]) == {"pending", "dispatched", "done", "failed"}


def test_notifications_paginate_with_exact_unread(client, demo_users):
    h = login(client, next(u for u in demo_users if not u["isAdmin"])["id"])
    first = client.get("/api/notifications", params={"limit": 1}, headers=h).json()
    assert len(first["items"]) <= 1 and isinstance(first["unread"], int)
    if first["nextBefore"]:
        nxt = client.get("/api/notifications", params={"limit": 1, "before": first["nextBefore"]}, headers=h).json()
        assert nxt["items"][0]["id"] < first["items"][0]["id"]


def test_production_config_is_validated():
    bad = Settings(environment="production", database_url="sqlite:///x.db", secret_key="dev-insecure-change-me",
                   redis_url="", cors_origins="*", frontend_url="http://x", _env_file=None)
    problems = " | ".join(bad.problems())
    for needle in ("SECRET_KEY", "TOKEN_ENCRYPTION_KEY", "PostgreSQL", "REDIS_URL", "CORS_ORIGINS", "FRONTEND_URL"):
        assert needle in problems
    good = Settings(environment="production", database_url="postgresql+psycopg://u:p@db/x", secret_key="x" * 40,
                    token_encryption_key="k", redis_url="redis://r:6379/0", cors_origins="https://campal.example",
                    frontend_url="https://campal.example", seed_demo_data=False, demo_catalogue_enabled=False,
                    _env_file=None)
    assert good.problems() == []
    assert Settings(environment="development", _env_file=None).problems() == []


def test_logs_redact_secrets():
    from app.core.logging import redact

    line = redact("auth Bearer eyJhbGciOi.abcdefghijk.lmnopqrstuv password=hunter2 postgresql://u:pw@h/db")
    assert "hunter2" not in line and "eyJhbGciOi" not in line and ":pw@" not in line


def test_realtime_listener_delivers_to_local_sockets(fake_redis):
    """What another instance (or the worker) publishes reaches this instance's sockets."""
    from app.services.events import Hub

    class FakeSocket:
        def __init__(self):
            self.sent = []

        async def send_text(self, text):
            self.sent.append(text)

    async def run():
        hub = Hub()
        ws_in, ws_other = FakeSocket(), FakeSocket()
        await hub.join("squad:7", ws_in)
        await hub.join("squad:8", ws_other)
        task = asyncio.create_task(hub.listen())
        await asyncio.sleep(0.2)  # subscribed
        # a different process publishes (sync client = threadpool route or the worker)
        fake_redis.publish(rds.key("realtime"), '{"room": "squad:7", "payload": "{\\"type\\": \\"squad.invalidate\\"}"}')
        for _ in range(50):
            if ws_in.sent:
                break
            await asyncio.sleep(0.05)
        task.cancel()
        return ws_in.sent, ws_other.sent

    mine, other = asyncio.run(run())
    assert mine == ['{"type": "squad.invalidate"}'] and other == []


def test_sentry_scrubber_removes_secrets_and_bodies():
    from app.core.observability import _before_send

    event = {
        "request": {"data": {"password": "x"}, "cookies": {"s": "1"},
                    "headers": {"Authorization": "Bearer abc.def.ghi", "Accept": "json"},
                    "query_string": "token=supersecretvalue"},
        "exception": {"values": [{"type": "RuntimeError", "value": "connect failed postgresql://u:hunter2@db/x"}]},
        "breadcrumbs": {"values": [{"message": "GET /ws?token=abcdefabcdef"}]},
        "extra": {"refresh_token": "r1"},
    }
    out = _before_send(event, None)
    blob = repr(out)
    assert "data" not in out["request"] and "cookies" not in out["request"]
    assert out["request"]["headers"]["Authorization"] == "[redacted]"
    for secret in ("hunter2", "abc.def.ghi", "supersecretvalue", "abcdefabcdef", "r1'"):
        assert secret not in blob, secret


def test_sentry_init_accepts_installed_sdk(monkeypatch):
    import sentry_sdk

    from app.core import observability
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "sentry_dsn", "http://key@127.0.0.1:9/1")
    try:
        assert observability.init_sentry("test") is True
    finally:
        sentry_sdk.init(dsn=None)
