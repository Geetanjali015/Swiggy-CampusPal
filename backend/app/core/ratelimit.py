"""Fixed-window rate limiting.

Redis is the shared counter, so the limit holds across API instances. If Redis
is down the limiter falls back to a per-process window: limits still apply,
but per instance rather than globally. Requests are never failed just because
Redis is unavailable.
"""
from __future__ import annotations

import time
from collections import OrderedDict

from app.core import redis as rds

_local: OrderedDict[str, tuple[int, int]] = OrderedDict()  # key -> (window, count)
_LOCAL_MAX_KEYS = 10_000


def _local_hit(k: str, window: int, limit: int) -> bool:
    cur = _local.get(k)
    count = cur[1] + 1 if cur and cur[0] == window else 1
    _local[k] = (window, count)
    _local.move_to_end(k)
    while len(_local) > _LOCAL_MAX_KEYS:
        _local.popitem(last=False)
    return count <= limit


async def hit(scope: str, who: str, limit: int, period: int) -> tuple[bool, int]:
    """Count one request. Returns (allowed, seconds until the window resets)."""
    now = int(time.time())
    window = now // period
    retry_after = period - (now % period)
    k = rds.key("rl", scope, who, window)
    client = rds.get_async()
    if client is not None:
        try:
            async with client.pipeline(transaction=True) as p:
                p.incr(k)
                p.expire(k, period + 5)
                count, _ = await p.execute()
            return int(count) <= limit, retry_after
        except rds.ERRORS as exc:
            rds.mark_down(exc)
    return _local_hit(k, window, limit), retry_after
