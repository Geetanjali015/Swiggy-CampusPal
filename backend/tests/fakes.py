"""An in-memory MCP transport that records calls. It returns canned payloads
shaped like the documented Swiggy responses; it is NOT a Swiggy simulator."""
from __future__ import annotations

from typing import Any, Callable


def ok(payload: dict) -> dict:
    return {"structuredContent": payload, "content": [{"type": "text", "text": "ok"}]}


def fail(message: str, report_id: str | None = None) -> dict:
    return {"isError": True, "structuredContent": {"success": False, "error": {"message": message, "reportId": report_id}}}


class FakeTransport:
    def __init__(self, handlers: dict[str, Any] | None = None, tools: list[dict] | None = None):
        self.handlers = handlers or {}
        self.calls: list[tuple[str, dict]] = []
        self.tokens: list[str] = []
        self._tools = tools or []

    async def call_tool(self, access_token: str, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        self.calls.append((name, dict(arguments)))
        self.tokens.append(access_token)
        h = self.handlers.get(name)
        if h is None:
            raise AssertionError(f"unexpected tool call {name}")
        if isinstance(h, list):
            h = h.pop(0) if len(h) > 1 else h[0]
        if isinstance(h, BaseException):
            raise h
        if callable(h):
            return h(arguments)
        return h

    async def list_tools(self, access_token: str) -> list[dict]:
        return self._tools

    def names(self) -> list[str]:
        return [n for n, _ in self.calls]


async def no_sleep(_s: float) -> None:
    return None


def token_provider(tokens: list[str] | None = None) -> Callable:
    seq = list(tokens or ["tok-1", "tok-2", "tok-3"])
    state = {"i": 0, "forced": 0}

    async def provide(uid: int, force: bool) -> str:
        if force:
            state["forced"] += 1
            state["i"] = min(state["i"] + 1, len(seq) - 1)
        return seq[state["i"]]

    provide.state = state  # type: ignore[attr-defined]
    return provide
