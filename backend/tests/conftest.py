"""Test setup: a throwaway SQLite database seeded with the demo data.

Environment variables are set BEFORE the app is imported because settings and
the SQLAlchemy engine are created at import time. No test talks to Swiggy:
MCP tests use an in-memory FakeTransport (see tests/fakes.py).
"""
import os
import tempfile
from pathlib import Path

_tmp = Path(tempfile.mkdtemp(prefix="campusbite-test-"))
# CI also runs the suite against PostgreSQL: TEST_DATABASE_URL points at an empty database.
os.environ.update({
    "DATABASE_URL": os.getenv("TEST_DATABASE_URL") or f"sqlite:///{(_tmp / 'test.db').as_posix()}",
    "REDIS_URL": "",
    "ENVIRONMENT": "test",
    "AUTH_PROVIDER": "local",
    "SEED_DEMO_DATA": "true",
    "SECRET_KEY": "test-secret-key-not-for-production-use-0123456789",
    "SWIGGY_ENABLED": "true",
})

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import app.models  # noqa: E402,F401
from app.db.seed import seed_if_empty  # noqa: E402
from app.db.session import Base, SessionLocal, engine  # noqa: E402
from app.integrations.swiggy_mcp import tools as swiggy_tools  # noqa: E402

Base.metadata.create_all(engine)
seed_if_empty()


@pytest.fixture(scope="session")
def client():
    from app.main import app

    with TestClient(app) as c:
        yield c


@pytest.fixture()
def db():
    s = SessionLocal()
    try:
        yield s
    finally:
        s.close()


@pytest.fixture(autouse=True)
def _no_live_swiggy():
    """Fail loudly if any test would reach the real Swiggy server."""
    class _Forbidden:
        async def call_tool(self, *a, **k):
            raise AssertionError("tests must not call the live Swiggy MCP server")

        async def list_tools(self, *a, **k):
            raise AssertionError("tests must not call the live Swiggy MCP server")

    swiggy_tools.set_transport(_Forbidden())
    yield
    swiggy_tools.set_transport(None)


def login(client, user_id: int) -> dict:
    r = client.post("/api/auth/demo-login", json={"user_id": user_id})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


@pytest.fixture()
def demo_users(client):
    return client.get("/api/auth/demo-users").json()
