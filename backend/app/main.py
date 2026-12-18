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
from app.core.config import get_settings
from app.integrations.swiggy_mcp.exceptions import SwiggyError
from app.services.events import hub

# All stored datetimes are naive UTC: serialise them with an explicit "Z".
fastapi.encoders.ENCODERS_BY_TYPE[datetime] = lambda d: (
    d.isoformat(timespec="seconds") + "Z" if d.tzinfo is None else d.isoformat(timespec="seconds")
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(app: FastAPI):
    hub.loop = asyncio.get_running_loop()
    s = get_settings()
    if s.seed_demo_data:
        from app.db.seed import seed_if_empty

        seed_if_empty()
    from app.db.session import SessionLocal
    from app.services.campuses import ensure_supported_campus

    with SessionLocal() as db:
        ensure_supported_campus(db)
    watcher = None
    if s.swiggy_enabled and s.environment != "test":
        from app.services.order_watch import run_forever

        watcher = asyncio.create_task(run_forever())
    yield
    if watcher is not None:
        watcher.cancel()


def create_app() -> FastAPI:
    s = get_settings()
    app = FastAPI(title="CamPal API", version="1.0.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=s.cors_origin_list,
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(SwiggyError)
    async def swiggy_error(_: Request, exc: SwiggyError):
        return JSONResponse(status_code=exc.http_status, content={"detail": exc.message, "swiggy": exc.to_dict()})

    for r in (auth, users, discovery, personal, squads, shared, swiggy, admin):
        app.include_router(r.router)
    app.include_router(ws.router)

    @app.get("/api/health")
    def health():
        return {"ok": True, "app": s.app_name, "swiggyEnabled": s.swiggy_enabled}

    return app


app = create_app()
