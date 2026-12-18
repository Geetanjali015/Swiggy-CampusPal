from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from datetime import datetime

import fastapi.encoders
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api import admin, auth, discovery, personal, shared, squads, swiggy, users, ws
from app.core import redis as redis_conn
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.core.middleware import RateLimitMiddleware, RequestContextMiddleware
from app.core.observability import init_otel, init_sentry
from app.integrations.swiggy_mcp.exceptions import SwiggyError
from app.services.events import hub

# All stored datetimes are naive UTC: serialise them with an explicit "Z".
fastapi.encoders.ENCODERS_BY_TYPE[datetime] = lambda d: (
    d.isoformat(timespec="seconds") + "Z" if d.tzinfo is None else d.isoformat(timespec="seconds")
)

_s = get_settings()
configure_logging(_s.log_level, _s.json_logs)
log = logging.getLogger("campal.app")


STARTUP_LOCK_ID = 74_210_001  # arbitrary constant for pg_advisory_lock


def _startup_data(seed: bool) -> None:
    """Idempotent startup data (supported campus; sample data in development).
    Several instances boot at once in production, so on PostgreSQL this runs
    under an advisory lock: one instance does it, the others then see it done."""
    from sqlalchemy import text

    from app.db.session import SessionLocal, engine
    from app.services.campuses import ensure_supported_campus

    def work():
        if seed:
            from app.db.seed import seed_if_empty

            seed_if_empty()
        with SessionLocal() as db:
            ensure_supported_campus(db)

    if engine.dialect.name != "postgresql":
        work()
        return
    with engine.connect() as conn:
        conn.execute(text("SELECT pg_advisory_lock(:k)"), {"k": STARTUP_LOCK_ID})
        try:
            work()
        finally:
            conn.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": STARTUP_LOCK_ID})
            conn.commit()


@asynccontextmanager
async def lifespan(app: FastAPI):
    s = get_settings()
    problems = s.problems()
    if problems:  # refuse to start a misconfigured production/staging instance
        for p in problems:
            log.critical("configuration error: %s", p)
        raise RuntimeError("Unsafe configuration: " + "; ".join(problems))
    hub.start()
    await asyncio.to_thread(_startup_data, s.seed_demo_data)
    watcher = None
    if s.swiggy_enabled and s.environment != "test" and not s.jobs_in_worker:
        # Single-process development only; in production the ARQ worker does this.
        from app.services.order_watch import run_forever

        watcher = asyncio.create_task(run_forever())
    log.info("api started", extra={"environment": s.environment, "jobs": "worker" if s.jobs_in_worker else "inprocess",
                                   "redis": bool(s.redis_url)})
    yield
    # Graceful shutdown: uvicorn has stopped accepting requests and drained
    # in-flight ones (--timeout-graceful-shutdown); close what we own.
    if watcher is not None:
        watcher.cancel()
    await hub.stop()
    await redis_conn.close()
    from app.db.session import engine

    engine.dispose()
    log.info("api stopped")


def create_app() -> FastAPI:
    s = get_settings()
    init_sentry("api")
    app = FastAPI(title="CamPal API", version="1.0.0", lifespan=lifespan,
                  docs_url=None if s.is_production else "/docs", redoc_url=None,
                  openapi_url=None if s.is_production else "/openapi.json")
    # Order matters: the last added runs first. Request context wraps everything.
    app.add_middleware(RateLimitMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=s.cors_origin_list,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
        expose_headers=["X-Request-ID", "Retry-After"],
        max_age=600,
    )
    app.add_middleware(RequestContextMiddleware)

    @app.exception_handler(SwiggyError)
    async def swiggy_error(_: Request, exc: SwiggyError):
        return JSONResponse(status_code=exc.http_status, content={"detail": exc.message, "swiggy": exc.to_dict()})

    for r in (auth, users, discovery, personal, squads, shared, swiggy, admin):
        app.include_router(r.router)
    app.include_router(ws.router)

    @app.get("/api/health")
    def health():
        return {"ok": True, "app": s.app_name, "swiggyEnabled": s.swiggy_enabled}

    @app.get("/healthz", include_in_schema=False)
    def liveness():
        """Liveness: the process is up. No dependency checks (restarts don't fix a DB outage)."""
        return {"ok": True}

    @app.get("/readyz", include_in_schema=False)
    async def readiness():
        """Readiness: can this instance serve traffic? Fails (503) if PostgreSQL is
        unreachable, or Redis when it is configured. Worker state is reported, not gating."""
        from app.services.ops import readiness_report

        report = await readiness_report()
        return JSONResponse(report, status_code=200 if report["ready"] else 503,
                            headers={"cache-control": "no-store"})

    from app.db.session import engine

    init_otel("api", app=app, engine=engine)
    return app


app = create_app()
