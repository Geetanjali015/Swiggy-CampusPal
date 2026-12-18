from __future__ import annotations

from collections.abc import Iterator

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import get_settings


class Base(DeclarativeBase):
    pass


def _make_engine(url: str):
    """Pooled engine. PostgreSQL gets bounded pools, liveness checks, recycling
    and a server-side statement timeout; Supabase's transaction pooler also needs
    prepared statements turned off (psycopg ``prepare_threshold=None``)."""
    s = get_settings()
    kwargs: dict = {"pool_pre_ping": True}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
    else:
        connect_args: dict = {"connect_timeout": 10, "application_name": f"campal-{s.environment}"}
        if s.db_statement_timeout_ms:
            connect_args["options"] = f"-c statement_timeout={int(s.db_statement_timeout_ms)}"
        if s.db_transaction_pooler:
            connect_args["prepare_threshold"] = None
        kwargs.update(
            pool_size=s.db_pool_size,
            max_overflow=s.db_max_overflow,
            pool_timeout=s.db_pool_timeout_seconds,
            pool_recycle=s.db_pool_recycle_seconds,
            pool_use_lifo=True,  # idle connections age out instead of all staying warm
            connect_args=connect_args,
        )
    engine = create_engine(url, **kwargs)
    if url.startswith("sqlite"):

        @event.listens_for(engine, "connect")
        def _fk_on(dbapi_conn, _):  # enforce FKs on SQLite
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA foreign_keys=ON")
            cur.execute("PRAGMA busy_timeout=5000")
            cur.close()

    return engine


def pool_status() -> dict:
    pool = engine.pool
    out: dict = {"class": type(pool).__name__}
    for name in ("size", "checkedout", "overflow", "checkedin"):
        fn = getattr(pool, name, None)
        if callable(fn):
            out[name] = fn()
    return out


engine = _make_engine(get_settings().database_url)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
