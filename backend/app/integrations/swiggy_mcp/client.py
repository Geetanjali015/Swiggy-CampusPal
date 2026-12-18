"""Deterministic MCP client for the official Swiggy Food server.

* Transport: the official ``mcp`` Python SDK (1.x) over Streamable HTTP.
* One persistent MCP session per user (Swiggy rate-limit guidance: "one session
  per user, not one per request"). Each session lives in its own asyncio task,
  because the SDK's anyio task groups must be entered and exited in the same task.
* Every call is checked against the verified registry and, when available, the
  live ``tools/list`` catalogue + inputSchema (jsonschema).
* Retries follow "Ship to production": reads, cart writes and coupons get
  exponential backoff; ``place_food_order`` is never retried.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import random
import time
import uuid
from collections.abc import Awaitable, Callable
from datetime import timedelta
from typing import Any, Protocol

import jsonschema

from app.core.config import get_settings
from app.integrations.swiggy_mcp.exceptions import (
    ConfirmationRequired,
    SwiggyAuthError,
    SwiggyBadInput,
    SwiggyDisabled,
    SwiggyError,
    SwiggyForbidden,
    SwiggyRateLimited,
    SwiggyUpstreamError,
    ToolArgumentError,
    ToolNotAdvertised,
    ToolNotDocumented,
)
from app.integrations.swiggy_mcp.schemas import read_tool_data
from app.integrations.swiggy_mcp.tool_registry import REGISTRY, ToolSpec

log = logging.getLogger("campusbite.swiggy.mcp")


class McpTransport(Protocol):
    async def call_tool(self, access_token: str, name: str, arguments: dict[str, Any]) -> dict[str, Any]: ...

    async def list_tools(self, access_token: str) -> list[dict[str, Any]]: ...


# --------------------------------------------------------------------------- errors


def _iter_leaf_exceptions(exc: BaseException):
    if isinstance(exc, BaseExceptionGroup):
        for e in exc.exceptions:
            yield from _iter_leaf_exceptions(e)
    else:
        yield exc


def map_transport_exception(exc: BaseException, tool: str | None) -> SwiggyError:
    """Map SDK/httpx exceptions to the documented error buckets."""
    import httpx

    for leaf in _iter_leaf_exceptions(exc):
        if isinstance(leaf, SwiggyError):
            return leaf
        if isinstance(leaf, httpx.HTTPStatusError):
            code = leaf.response.status_code
            if code in (401, 419):
                return SwiggyAuthError("Swiggy session expired or revoked.", tool=tool)
            if code == 403:
                return SwiggyForbidden("Swiggy refused this request (forbidden).", tool=tool)
            if code == 429:
                ra = leaf.response.headers.get("Retry-After")
                return SwiggyRateLimited(
                    "Swiggy is rate-limiting requests.", retry_after=float(ra) if ra else None, tool=tool
                )
            if code == 400:
                return SwiggyBadInput(leaf.response.text[:300] or "Bad request", tool=tool)
            if code >= 500:
                return SwiggyUpstreamError(f"Swiggy upstream error ({code}).", tool=tool)
        if isinstance(leaf, (httpx.TimeoutException, TimeoutError, asyncio.TimeoutError)):
            return SwiggyUpstreamError("Swiggy did not respond in time.", tool=tool)
        if isinstance(leaf, httpx.TransportError):
            return SwiggyUpstreamError("Could not reach Swiggy.", tool=tool)
        # mcp.shared.exceptions.McpError carries JSON-RPC ErrorData
        err = getattr(leaf, "error", None)
        code = getattr(err, "code", None)
        msg = getattr(err, "message", None) or str(leaf)
        if code == -32001 or "401" in msg or "invalid_token" in msg:
            return SwiggyAuthError("Swiggy session expired or revoked.", tool=tool)
        if code == -32003:
            return SwiggyForbidden(msg, tool=tool)
        if code == -32000 and "too many" in msg.lower():
            return SwiggyRateLimited(msg, tool=tool)
        if code == -32603:
            return SwiggyUpstreamError(msg, tool=tool)
    return SwiggyUpstreamError(f"Swiggy MCP call failed: {exc}", tool=tool)


# ------------------------------------------------------------------ SDK transport


class _SessionWorker:
    IDLE_SECONDS = 300

    def __init__(self, url: str, token: str, timeout: float):
        self.url, self.token, self.timeout = url, token, timeout
        self.queue: asyncio.Queue = asyncio.Queue()
        loop = asyncio.get_running_loop()
        self.ready: asyncio.Future = loop.create_future()
        self.closed = False
        self.task = asyncio.create_task(self._run(), name="swiggy-mcp-session")

    async def _run(self) -> None:
        from mcp import ClientSession
        from mcp.client.streamable_http import streamablehttp_client

        pending: list[asyncio.Future] = []
        try:
            async with streamablehttp_client(
                self.url,
                headers={"Authorization": f"Bearer {self.token}"},
                timeout=self.timeout,
                sse_read_timeout=self.timeout + 30,
            ) as (read, write, _get_sid):
                async with ClientSession(read, write, read_timeout_seconds=timedelta(seconds=self.timeout)) as s:
                    await s.initialize()
                    if not self.ready.done():
                        self.ready.set_result(True)
                    while True:
                        try:
                            op, payload, fut = await asyncio.wait_for(self.queue.get(), timeout=self.IDLE_SECONDS)
                        except TimeoutError:
                            break
                        if op == "close":
                            fut.set_result(None)
                            break
                        pending.append(fut)
                        try:
                            if op == "call":
                                res = await s.call_tool(payload[0], payload[1])
                                fut.set_result(res.model_dump(by_alias=True, exclude_none=True, mode="json"))
                            elif op == "list":
                                tools, cursor = [], None
                                while True:
                                    page = await s.list_tools(cursor) if cursor else await s.list_tools()
                                    tools.extend(t.model_dump(by_alias=True, exclude_none=True, mode="json") for t in page.tools)
                                    cursor = page.nextCursor
                                    if not cursor:
                                        break
                                fut.set_result(tools)
                        except Exception as exc:  # surface to caller; keep session unless fatal
                            if not fut.done():
                                fut.set_exception(exc)
                            if isinstance(map_transport_exception(exc, None), SwiggyAuthError):
                                break
                        finally:
                            pending.remove(fut)
        except BaseException as exc:  # noqa: BLE001 - must not leak from task
            if not self.ready.done():
                self.ready.set_exception(exc if isinstance(exc, Exception) else RuntimeError(str(exc)))
            for fut in pending:
                if not fut.done():
                    fut.set_exception(exc if isinstance(exc, Exception) else RuntimeError(str(exc)))
            if isinstance(exc, asyncio.CancelledError):
                raise
        finally:
            self.closed = True
            while not self.queue.empty():
                _, _, fut = self.queue.get_nowait()
                if not fut.done():
                    fut.set_exception(SwiggyUpstreamError("Swiggy MCP session closed"))

    async def submit(self, op: str, payload: Any) -> Any:
        await self.ready
        fut = asyncio.get_running_loop().create_future()
        await self.queue.put((op, payload, fut))
        return await asyncio.wait_for(fut, timeout=self.timeout + 15)


class SdkTransport:
    """Pools one MCP session per access token (i.e. per user)."""

    def __init__(self, url: str, timeout: float):
        self.url, self.timeout = url, timeout
        self._workers: dict[str, _SessionWorker] = {}
        self._lock = asyncio.Lock()

    async def _worker(self, token: str) -> _SessionWorker:
        key = hashlib.sha256(token.encode()).hexdigest()
        async with self._lock:
            w = self._workers.get(key)
            if w is None or w.closed:
                w = _SessionWorker(self.url, token, self.timeout)
                self._workers[key] = w
            return w

    async def _submit(self, token: str, op: str, payload: Any) -> Any:
        w = await self._worker(token)
        try:
            return await w.submit(op, payload)
        except BaseException as exc:
            if w.closed:
                self._workers.pop(hashlib.sha256(token.encode()).hexdigest(), None)
            raise exc

    async def call_tool(self, access_token: str, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        return await self._submit(access_token, "call", (name, arguments))

    async def list_tools(self, access_token: str) -> list[dict[str, Any]]:
        return await self._submit(access_token, "list", None)


# ----------------------------------------------------------------------- client

TokenProvider = Callable[[int, bool], Awaitable[str]]  # (user_id, force_refresh) -> token

RETRYABLE_KINDS = {"upstream", "rate_limited"}
# Mutating tools that are safe to repeat: update_food_cart sets an absolute cart
# state, coupon apply / flush converge to the same state, and check_payment_status
# is one poll iteration. Every other mutating tool (create/delete address,
# confirm_order, place_food_order, report_error) gets exactly one attempt.
IDEMPOTENT_WRITES = {"update_food_cart", "apply_food_coupon", "flush_food_cart", "check_payment_status"}


def max_attempts_for(spec: ToolSpec) -> int:
    if spec.never_retry:
        return 1
    if spec.mutating and spec.name not in IDEMPOTENT_WRITES:
        return 1
    return 4


class SwiggyMcpClient:
    def __init__(self, transport: McpTransport, token_provider: TokenProvider, *, sleep=asyncio.sleep):
        self.transport = transport
        self.token_provider = token_provider
        self._sleep = sleep

    @staticmethod
    def validate_arguments(spec: ToolSpec, args: dict[str, Any], live_schema: dict | None) -> None:
        schema = live_schema or spec.input_schema
        try:
            jsonschema.validate(args, schema)
        except jsonschema.ValidationError as exc:
            path = ".".join(str(p) for p in exc.absolute_path) or "(root)"
            raise ToolArgumentError(f"{spec.name}: invalid argument {path}: {exc.message}", tool=spec.name) from exc
        if spec.location_one_of and not args.get("addressId") and not (
            args.get("latitude") is not None and args.get("longitude") is not None
        ):
            raise ToolArgumentError(f"{spec.name}: needs addressId or latitude+longitude", tool=spec.name)
        if ("latitude" in args) != ("longitude" in args):
            raise ToolArgumentError(f"{spec.name}: latitude and longitude must be passed together", tool=spec.name)

    async def call(
        self,
        user_id: int,
        name: str,
        arguments: dict[str, Any] | None = None,
        *,
        catalogue: dict[str, Any] | None = None,
        confirmed: bool = False,
    ) -> Any:
        if not get_settings().swiggy_enabled:
            raise SwiggyDisabled("Swiggy integration is disabled on this server.")
        spec = REGISTRY.get(name)
        if spec is None:
            raise ToolNotDocumented(f"{name} is not a documented Swiggy Food tool", tool=name)
        if catalogue is not None and name not in catalogue:
            raise ToolNotAdvertised(
                f"{name} is documented but not advertised by the connected Swiggy server", tool=name
            )
        if spec.requires_user_confirmation and not confirmed:
            raise ConfirmationRequired(f"{name} requires explicit user confirmation", tool=name)

        args = {k: v for k, v in (arguments or {}).items() if v is not None}
        live_schema = (catalogue or {}).get(name, {}).get("inputSchema") if catalogue else None
        self.validate_arguments(spec, args, live_schema)

        max_attempts = max_attempts_for(spec)
        attempt, refreshed = 0, False
        while True:
            attempt += 1
            cid = uuid.uuid4().hex[:12]
            started = time.perf_counter()
            try:
                token = await self.token_provider(user_id, False)
                raw = await self.transport.call_tool(token, name, args)
                data = read_tool_data(raw, tool=name)
                self._log(cid, user_id, name, started, "ok")
                return data
            except Exception as exc:  # noqa: BLE001
                err = exc if isinstance(exc, SwiggyError) else map_transport_exception(exc, name)
                err.tool = err.tool or name
                self._log(cid, user_id, name, started, err.kind)
                if isinstance(err, SwiggyAuthError) and not refreshed:
                    # 401 is rejected before the tool runs -> one refresh+retry is safe
                    refreshed = True
                    await self.token_provider(user_id, True)
                    attempt -= 1
                    continue
                if err.kind in RETRYABLE_KINDS and attempt < max_attempts:
                    if isinstance(err, SwiggyRateLimited) and err.retry_after:
                        delay = min(err.retry_after, 30)
                    else:
                        base = 0.5 * 2 ** (attempt - 1)
                        delay = min(base + random.random() * base * 0.3, 8)
                    await self._sleep(delay)
                    continue
                raise err from exc

    async def list_tools(self, user_id: int) -> list[dict[str, Any]]:
        token = await self.token_provider(user_id, False)
        try:
            return await self.transport.list_tools(token)
        except SwiggyError:
            raise
        except Exception as exc:  # noqa: BLE001
            err = map_transport_exception(exc, "tools/list")
            if isinstance(err, SwiggyAuthError):
                token = await self.token_provider(user_id, True)
                return await self.transport.list_tools(token)
            raise err from exc

    @staticmethod
    def _log(cid: str, user_id: int, tool: str, started: float, status: str) -> None:
        log.info(
            "mcp_tool_call",
            extra={
                "correlation_id": cid,
                "tool": tool,
                "user_id_hash": hashlib.sha256(str(user_id).encode()).hexdigest()[:16],
                "duration_ms": int((time.perf_counter() - started) * 1000),
                "status": status,
            },
        )
        from app.core.observability import count, record_ms

        record_ms("mcp.tool_latency", (time.perf_counter() - started) * 1000, tool=tool, status=status)
        if status != "ok":
            count("mcp.tool_errors", tool=tool, kind=status)
