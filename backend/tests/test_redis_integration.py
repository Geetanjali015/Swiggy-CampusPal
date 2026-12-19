"""Integration tests against a REAL Redis server (CI runs these with a Redis
service container). Skipped unless INTEGRATION_REDIS_URL is set, so they
never pass by accident on a machine without Redis."""
import asyncio
import os

import pytest

URL = os.getenv("INTEGRATION_REDIS_URL")
pytestmark = pytest.mark.skipif(not URL, reason="INTEGRATION_REDIS_URL not set (needs a real Redis)")


@pytest.fixture()
def real_redis(monkeypatch):
    from app.core import redis as rds
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "redis_url", URL)
    monkeypatch.setattr(get_settings(), "redis_key_prefix", "campal-it")
    monkeypatch.setattr(rds, "_async_client", None)
    monkeypatch.setattr(rds, "_sync_client", None)
    monkeypatch.setattr(rds, "_down_until", 0.0)
    rds.get_sync().flushdb()
    loop = asyncio.new_event_loop()

    class RedisHarness:
        def __getattr__(self, name):
            return getattr(rds, name)

        def run(self, coroutine):
            return loop.run_until_complete(coroutine)

    harness = RedisHarness()
    try:
        yield harness
    finally:
        loop.run_until_complete(rds.close())
        loop.close()


def test_pubsub_fan_out_between_connections(real_redis):
    from app.services.events import Hub

    class Sock:
        def __init__(self):
            self.sent = []

        async def send_text(self, t):
            self.sent.append(t)

    async def run():
        receiver, publisher = Hub(), Hub()  # two "instances"
        s = Sock()
        await receiver.join("squad:1", s)
        task = asyncio.create_task(receiver.listen())
        await asyncio.sleep(0.3)
        publisher.publish("squad:1", {"type": "squad.invalidate", "squadId": 1})  # async path
        await asyncio.to_thread(publisher.publish, "squad:1", {"type": "x"})    # threadpool path
        for _ in range(60):
            if len(s.sent) >= 2:
                break
            await asyncio.sleep(0.05)
        task.cancel()
        return s.sent

    assert len(real_redis.run(run())) == 2


def test_rate_limit_and_lock_on_real_redis(real_redis, monkeypatch):
    import types

    from app.core import ratelimit
    from app.core.locks import LockTimeout, distributed_lock

    # Freeze the clock so the three hits can't straddle a fixed-window boundary.
    monkeypatch.setattr(ratelimit, "time", types.SimpleNamespace(time=lambda: 1_800_000_030.0))

    async def run():
        hits = [(await ratelimit.hit("it", "ip", 2, 60))[0] for _ in range(3)]
        key = real_redis.key("lock", "it-lock")
        async with distributed_lock("it-lock", ttl_seconds=5, wait_seconds=0):
            assert real_redis.get_sync().get(key) is not None  # held in Redis, visible to other instances
        assert real_redis.get_sync().get(key) is None  # released
        real_redis.get_sync().set(key, "another-instance", px=5000)
        with pytest.raises(LockTimeout):
            async with distributed_lock("it-lock", ttl_seconds=5, wait_seconds=0.3):
                pass
        return hits

    assert real_redis.run(run()) == [True, True, False]


def test_arq_worker_runs_outbox_job_end_to_end(real_redis, client, db):
    """Enqueue through ARQ on real Redis and run a burst worker: the event ends up done.

    Only this test's event is enqueued. Dispatching every pending event would
    also pick up earlier tests' "cart locked" events, which schedule payment
    reminders 30 minutes ahead, and a burst worker only stops once the queue,
    delayed jobs included, is empty."""
    from arq import create_pool
    from arq.connections import RedisSettings
    from arq.worker import Worker

    from app.models import OutboxEvent
    from app.core.time import utcnow
    from app.worker import WorkerSettings

    ev = OutboxEvent(event_type="payment.acknowledged", aggregate_type="squad", aggregate_id=999999,
                     payload={"kind": "self"}, status="dispatched", dispatched_at=utcnow(), attempts=0)
    db.add(ev)
    db.commit()

    async def run():
        pool = await create_pool(RedisSettings.from_dsn(URL))
        await pool.enqueue_job("process_outbox_event", ev.id, _job_id=f"outbox:{ev.id}:0")
        w = Worker(functions=WorkerSettings.functions, redis_pool=pool, burst=True, poll_delay=0.1,
                   handle_signals=False)
        try:
            await asyncio.wait_for(w.main(), timeout=60)  # never let a stray job hang CI
        finally:
            await w.close()  # also closes the pool

    real_redis.run(run())
    db.refresh(ev)
    assert ev.status == "done" and ev.processed_at is not None
