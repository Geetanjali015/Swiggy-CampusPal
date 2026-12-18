"""Redis connections (pooled, with short timeouts) and graceful degradation.

Redis holds only temporary data: cache entries, rate-limit counters, locks,
realtime fan-out messages and the ARQ queue. PostgreSQL stays the source of
truth, so every caller must cope with Redis being unavailable:

* ``get_async()`` / ``get_sync()`` return ``None`` when REDIS_URL is unset.
* After a connection error Redis is treated as down for a few seconds (a
  small circuit breaker), so requests don't each wait for a timeout.
"""
from __future__ import annotations

import logging
import time

import redis as redis_sync
import redis.asyncio as redis_async

from app.core.config import get_settings

log = logging.getLogger("campal.redis")

_async_client: redis_async.Redis | None = None
_sync_client: redis_sync.Redis | None = None
_down_until = 0.0
BREAKER_SECONDS = 5.0


def key(*parts: object) -> str:
    return ":".join([get_settings().redis_key_prefix, *map(str, parts)])


def _kwargs() -> dict:
    s = get_settings()
    return {
        "socket_timeout": s.redis_timeout_seconds,
        "socket_connect_timeout": s.redis_timeout_seconds,
        "health_check_interval": 30,
        "retry_on_timeout": False,
        "decode_responses": True,
        "max_connections": 50,
    }


def available() -> bool:
    return bool(get_settings().redis_url) and time.monotonic() >= _down_until


def mark_down(exc: BaseException) -> None:
    global _down_until
    if time.monotonic() >= _down_until:
        log.warning("redis unavailable, degrading for %ss: %s", BREAKER_SECONDS, type(exc).__name__)
    _down_until = time.monotonic() + BREAKER_SECONDS


def get_async() -> redis_async.Redis | None:
    global _async_client
    if not available():
        return None
    if _async_client is None:
        _async_client = redis_async.Redis.from_url(get_settings().redis_url, **_kwargs())
    return _async_client


def get_sync() -> redis_sync.Redis | None:
    global _sync_client
    if not available():
        return None
    if _sync_client is None:
        _sync_client = redis_sync.Redis.from_url(get_settings().redis_url, **_kwargs())
    return _sync_client


async def ping() -> tuple[bool, float | None]:
    """(ok, latency_ms). Used by /readyz."""
    if not get_settings().redis_url:
        return False, None
    client = _async_client or redis_async.Redis.from_url(get_settings().redis_url, **_kwargs())
    t = time.perf_counter()
    try:
        await client.ping()
        return True, round((time.perf_counter() - t) * 1000, 2)
    except Exception as exc:  # noqa: BLE001
        mark_down(exc)
        return False, None


async def close() -> None:
    global _async_client, _sync_client
    if _async_client is not None:
        await _async_client.aclose()
        _async_client = None
    if _sync_client is not None:
        _sync_client.close()
        _sync_client = None


ERRORS = (redis_sync.RedisError, OSError, TimeoutError)
