"""Reading Swiggy MCP tool results.

Implements the documented ``read_tool_data`` contract
(https://mcp.swiggy.com/builders/docs/build/read-tool-results/): prefer
``structuredContent``; fall back to the JSON envelope in the first text block;
raise on ``isError`` or ``{"success": false, "error": ...}``.
"""

from __future__ import annotations

import json
import re
from typing import Any

from app.integrations.swiggy_mcp.exceptions import (
    SwiggyBadInput,
    SwiggyDomainError,
    SwiggyError,
    SwiggyUpstreamError,
)

_BAD_INPUT = re.compile(r"^\s*(invalid|missing)\b", re.IGNORECASE)


def _failed(payload: Any) -> bool:
    return isinstance(payload, dict) and payload.get("success") is False and payload.get("error") is not None


def _first_text(result: dict) -> str | None:
    for block in result.get("content") or []:
        if isinstance(block, dict) and block.get("type") == "text":
            return block.get("text")
    return None


def classify_failure(message: str, *, tool: str | None, report_id: str | None) -> SwiggyError:
    if _BAD_INPUT.match(message or ""):
        return SwiggyBadInput(message, tool=tool, report_id=report_id)
    if "timeout" in (message or "").lower():
        return SwiggyUpstreamError(message, tool=tool, report_id=report_id)
    return SwiggyDomainError(message, tool=tool, report_id=report_id)


def read_tool_data(result: dict, *, tool: str | None = None) -> Any:
    structured = result.get("structuredContent")
    text = _first_text(result)
    envelope: Any = None
    if text:
        try:
            envelope = json.loads(text)
        except (json.JSONDecodeError, TypeError):
            envelope = None  # prose summary

    if result.get("isError") or _failed(structured) or _failed(envelope):
        error = (structured or {}).get("error") if isinstance(structured, dict) else None
        if error is None and isinstance(envelope, dict):
            error = envelope.get("error")
        if isinstance(error, dict):
            message = error.get("message") or text or "Tool call failed"
            report_id = error.get("reportId") or (structured or {}).get("reportId")
        else:
            message = error if isinstance(error, str) else (text or "Tool call failed")
            report_id = None
        raise classify_failure(str(message), tool=tool, report_id=report_id)

    if isinstance(structured, dict) and structured:
        # structuredContent is normally the tool's data payload itself (the
        # documented helper returns it as-is). Only unwrap when it is exactly
        # the {success, data, message} envelope, never a payload that merely
        # contains a `data` field (e.g. get_food_cart -> {data, addressId}).
        if isinstance(structured.get("success"), bool) and set(structured) <= {"success", "data", "message"}:
            return _unwrap(structured)
        return structured
    if isinstance(envelope, dict):
        return _unwrap(envelope)
    raise SwiggyUpstreamError("Tool result has no machine-readable payload", tool=tool)


def _unwrap(envelope: dict) -> Any:
    siblings = {k: v for k, v in envelope.items() if k not in ("success", "message", "data")}
    if "data" not in envelope:
        return siblings
    data = envelope["data"]
    if isinstance(data, dict):
        out = {**siblings, **data}
        if envelope.get("message") and "message" not in out:
            out["message"] = envelope["message"]
        return out
    return data
