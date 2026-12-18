"""Short-lived distributed locks (Redis SET NX PX + compare-and-delete release).

Used where two instances must not do the same thing at once, e.g. rotating a
user's Swiggy refresh token. Holders always re-read the database after
acquiring, so the lock only prevents duplicate work; correctness never depends
on Redis keeping the lock. Without Redis it falls back to a per-process lock.
"""
from __future__ import annotations

import asyncio
import secrets
import time
from contextlib import asynccontextmanager
from weakref import WeakValueDictionary

from app.core import redis as rds

_RELEASE = """
if redis.call('get', KEYS[1]) == ARGV[1] then return redis.call('del', KEYS[1]) else return 0 end
"""
_local: WeakValueDictionary[str, asyncio.Lock] = WeakValueDictionary()


class LockTimeout(Exception):
    pass


@asynccontextmanager
async def distributed_lock(name: str, *, ttl_seconds: float = 30, wait_seconds: float = 25):
    deadline = time.monotonic() + wait_seconds
    local = _local.get(name)
    if local is None:
        local = asyncio.Lock()
        _local[name] = local
    # Serialise within this process first, honouring wait_seconds (never block forever).
    if local.locked() and wait_seconds <= 0:
        raise LockTimeout(name)
    try:
        await asyncio.wait_for(local.acquire(), timeout=max(wait_seconds, 0.01))
    except TimeoutError:
        raise LockTimeout(name) from None
    try:
        client = rds.get_async()
        if client is None:
            yield
            return
        k, token = rds.key("lock", name), secrets.token_hex(16)
        acquired = False
        try:
            while True:
                try:
                    if await client.set(k, token, nx=True, px=int(ttl_seconds * 1000)):
                        acquired = True
                        break
                except rds.ERRORS as exc:  # Redis down: the process lock is all we have
                    rds.mark_down(exc)
                    break
                if time.monotonic() >= deadline:
                    raise LockTimeout(name)
                await asyncio.sleep(0.1)
            yield
        finally:
            if acquired:
                try:
                    await client.eval(_RELEASE, 1, k, token)
                except rds.ERRORS as exc:
                    rds.mark_down(exc)  # it expires by itself after ttl_seconds
    finally:
        local.release()
