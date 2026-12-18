"""Read-through cache for public, non-personal data (the sample catalogue and
campus list). Never used for anything user-specific, payment-related or for
authorization decisions.

Invalidation is by namespace version: bumping ``catalog`` makes every cached
catalogue key unreachable at once (old keys then expire by TTL). If Redis is
unavailable the loader simply runs every time.
"""
from __future__ import annotations

import json
import logging
from typing import Any, Callable

from app.core import redis as rds

log = logging.getLogger("campal.cache")


def _version(client, namespace: str) -> str:
    return client.get(rds.key("cachever", namespace)) or "0"


def cached(namespace: str, name: str, ttl_seconds: int, loader: Callable[[], Any]) -> Any:
    client = rds.get_sync()
    if client is None:
        return loader()
    try:
        k = rds.key("cache", namespace, _version(client, namespace), name)
        hit = client.get(k)
        if hit is not None:
            return json.loads(hit)
    except rds.ERRORS as exc:
        rds.mark_down(exc)
        return loader()
    value = loader()
    try:
        client.set(k, json.dumps(value, default=str), ex=ttl_seconds)
    except rds.ERRORS as exc:
        rds.mark_down(exc)
    return value


def invalidate(namespace: str) -> None:
    client = rds.get_sync()
    if client is None:
        return
    try:
        client.incr(rds.key("cachever", namespace))
    except rds.ERRORS as exc:
        # Entries then live until their TTL; catalogue TTLs are short for this reason.
        rds.mark_down(exc)
        log.warning("cache invalidation for %s skipped: Redis unavailable", namespace)
