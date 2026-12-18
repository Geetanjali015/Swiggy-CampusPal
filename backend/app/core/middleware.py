"""Pure-ASGI middleware: request id + access log, request timeout, no-store
caching for API responses, and Redis-backed rate limiting.

Pure ASGI (not BaseHTTPMiddleware) so WebSockets and streaming pass through
untouched and the request id contextvar is visible inside handlers.
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid

from app.core.config import get_settings
from app.core.logging import request_id_var
from app.core import ratelimit

log = logging.getLogger("campal.access")


def _header(scope, name: bytes) -> str | None:
    for k, v in scope.get("headers", []):
        if k == name:
            return v.decode("latin-1")
    return None


def client_ip(scope) -> str:
    s = get_settings()
    if s.client_ip_header:
        val = _header(scope, s.client_ip_header.lower().encode())
        if val:
            return val.split(",")[0].strip()
    client = scope.get("client")
    return client[0] if client else "unknown"


async def _send_json(send, status: int, body: dict, extra_headers: list | None = None) -> None:
    payload = json.dumps(body).encode()
    headers = [(b"content-type", b"application/json"), (b"content-length", str(len(payload)).encode()),
               (b"cache-control", b"no-store")] + (extra_headers or [])
    await send({"type": "http.response.start", "status": status, "headers": headers})
    await send({"type": "http.response.body", "body": payload})


class RequestContextMiddleware:
    """Assigns X-Request-ID, logs one structured line per request, sets
    Cache-Control: no-store on API responses, and enforces a request timeout."""

    SKIP_LOG = {"/healthz", "/readyz"}

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        incoming = _header(scope, b"x-request-id")
        rid = incoming if incoming and len(incoming) <= 64 else uuid.uuid4().hex[:16]
        token = request_id_var.set(rid)
        start = time.perf_counter()
        status_holder = {"status": 500, "started": False}
        path = scope.get("path", "")

        async def send_wrapper(message):
            if message["type"] == "http.response.start":
                status_holder["status"] = message["status"]
                status_holder["started"] = True
                headers = list(message.get("headers", []))
                headers.append((b"x-request-id", rid.encode()))
                if path.startswith("/api/") and not any(k == b"cache-control" for k, _ in headers):
                    headers.append((b"cache-control", b"no-store"))
                message = {**message, "headers": headers}
            await send(message)

        timeout = get_settings().request_timeout_seconds
        try:
            await asyncio.wait_for(self.app(scope, receive, send_wrapper), timeout=timeout)
        except asyncio.TimeoutError:
            status_holder["status"] = 504
            log.error("request timed out", extra={"path": path, "timeout_s": timeout})
            if not status_holder["started"]:
                await _send_json(send, 504, {"detail": "The request took too long. Please try again."},
                                 [(b"x-request-id", rid.encode())])
        finally:
            if path not in self.SKIP_LOG:
                ms = round((time.perf_counter() - start) * 1000, 1)
                route = scope.get("route")
                log.info(
                    "request",
                    extra={"method": scope.get("method"), "path": path,
                           "route": getattr(route, "path", None), "status": status_holder["status"],
                           "duration_ms": ms},
                )
            request_id_var.reset(token)


class RateLimitMiddleware:
    """Fixed-window limits: sign-in endpoints per client IP, writes per caller.
    Uses Redis so limits hold across instances; see app/core/ratelimit.py for
    behaviour when Redis is unavailable."""

    AUTH_PATHS = ("/api/auth/login", "/api/auth/signup", "/api/auth/forgot-password",
                  "/api/auth/reset-password", "/api/auth/demo-login")

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        s = get_settings()
        if scope["type"] != "http" or not s.rate_limit_enabled or s.environment == "test":
            return await self.app(scope, receive, send)
        path, method = scope.get("path", ""), scope.get("method", "GET")
        rule = None
        if path in self.AUTH_PATHS and method == "POST":
            rule = ("auth", client_ip(scope), s.rate_limit_auth_per_minute)
        elif path.startswith("/api/") and method in ("POST", "PUT", "PATCH", "DELETE"):
            auth = _header(scope, b"authorization") or ""
            who = ("t:" + uuid.uuid5(uuid.NAMESPACE_OID, auth).hex) if auth else ("ip:" + client_ip(scope))
            rule = ("write", who, s.rate_limit_writes_per_minute)
        if rule is not None:
            allowed, retry_after = await ratelimit.hit(rule[0], rule[1], rule[2], 60)
            if not allowed:
                return await _send_json(send, 429, {"detail": "Too many requests. Please wait a moment and try again."},
                                        [(b"retry-after", str(retry_after).encode())])
        return await self.app(scope, receive, send)
