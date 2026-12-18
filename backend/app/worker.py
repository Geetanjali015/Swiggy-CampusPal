"""ARQ worker: ``arq app.worker.WorkerSettings`` (same image as the API).

Runs the outbox dispatcher, scheduled jobs and deferred jobs. Cron jobs get a
per-tick job id, so with several worker replicas each tick still runs once.
On SIGTERM the worker stops taking jobs and waits up to JOB_COMPLETION_WAIT
seconds for running ones; anything interrupted is retried (handlers are idempotent).
"""
from __future__ import annotations

import logging

from arq import cron, func
from arq.connections import RedisSettings

from app.core import redis as rds
from app.core.config import get_settings
from app.core.logging import configure_logging, request_id_var
from app.core.observability import init_otel, init_sentry
from app.jobs.outbox import dispatch_outbox, process_outbox_event
from app.jobs.scheduled import (
    cleanup,
    deadline_reminders,
    heartbeat,
    payment_reminder,
    refresh_live_orders,
    refresh_order_tracking,
)

_s = get_settings()
configure_logging(_s.log_level, _s.json_logs)
log = logging.getLogger("campal.worker")
EVERY_5S = set(range(0, 60, 5))


async def startup(ctx) -> None:
    problems = get_settings().problems()
    if problems:
        raise RuntimeError("Unsafe configuration: " + "; ".join(problems))
    init_sentry("worker")
    from app.db.session import engine

    init_otel("worker", engine=engine)
    log.info("worker started")


async def shutdown(ctx) -> None:
    from app.db.session import engine

    await rds.close()
    engine.dispose()
    log.info("worker stopped")


async def on_job_start(ctx) -> None:
    request_id_var.set(f"job:{ctx.get('job_id')}")


async def after_job_end(ctx) -> None:
    request_id_var.set(None)


def _redis_settings() -> RedisSettings:
    url = get_settings().redis_url
    if not url:
        raise RuntimeError("REDIS_URL is required to run the worker")
    rs = RedisSettings.from_dsn(url)
    rs.conn_timeout = int(get_settings().redis_timeout_seconds) or 2
    rs.conn_retries = 10
    rs.conn_retry_delay = 2
    return rs


class WorkerSettings:
    functions = [
        func(process_outbox_event, max_tries=3, timeout=60),
        func(payment_reminder, max_tries=3, timeout=30),
        func(refresh_order_tracking, max_tries=2, timeout=90),
    ]
    cron_jobs = [
        cron(dispatch_outbox, second=EVERY_5S, run_at_startup=True, timeout=30, max_tries=1),
        cron(heartbeat, second={0, 30}, run_at_startup=True, timeout=15, max_tries=1),
        cron(refresh_live_orders, second={15, 45}, timeout=120, max_tries=1),
        cron(deadline_reminders, minute=set(range(0, 60, 5)), second=10, timeout=60, max_tries=1),
        cron(cleanup, minute=17, second=20, timeout=300, max_tries=1),
    ]
    on_startup = startup
    on_shutdown = shutdown
    on_job_start = on_job_start
    after_job_end = after_job_end
    redis_settings = _redis_settings() if _s.redis_url else None
    max_jobs = 20
    job_timeout = 120
    keep_result = 3600
    job_completion_wait = 25
    health_check_interval = 30
    max_tries = 3
