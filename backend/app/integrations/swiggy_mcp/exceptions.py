"""Error taxonomy for the Swiggy Food MCP integration.

Follows https://mcp.swiggy.com/builders/docs/reference/errors/ : there is no
symbolic error code, so failures are classified by HTTP status, JSON-RPC code
and message text.
"""

from __future__ import annotations


class SwiggyError(Exception):
    kind = "error"
    http_status = 502

    def __init__(self, message: str, *, tool: str | None = None, report_id: str | None = None):
        super().__init__(message)
        self.message = message
        self.tool = tool
        self.report_id = report_id

    def to_dict(self) -> dict:
        return {"kind": self.kind, "message": self.message, "tool": self.tool, "reportId": self.report_id}


class SwiggyDisabled(SwiggyError):
    kind = "disabled"
    http_status = 503


class SwiggyNotConnected(SwiggyError):
    kind = "not_connected"
    http_status = 409


class SwiggyAuthError(SwiggyError):
    """401 / JSON-RPC -32001 / 419: token expired or revoked; user must reconnect."""

    kind = "auth"
    http_status = 401


class SwiggyForbidden(SwiggyError):
    kind = "forbidden"
    http_status = 403


class SwiggyRateLimited(SwiggyError):
    kind = "rate_limited"
    http_status = 429

    def __init__(self, message: str, *, retry_after: float | None = None, **kw):
        super().__init__(message, **kw)
        self.retry_after = retry_after


class SwiggyBadInput(SwiggyError):
    kind = "bad_input"
    http_status = 400


class SwiggyUpstreamError(SwiggyError):
    """5xx / timeout / transport failure - retryable for reads and cart writes only."""

    kind = "upstream"
    http_status = 502


class SwiggyDomainError(SwiggyError):
    """Tool ran and reported success:false (out of stock, closed, ...). Not retried."""

    kind = "domain"
    http_status = 422


class ToolNotDocumented(SwiggyError):
    kind = "not_documented"
    http_status = 500


class ToolNotAdvertised(SwiggyError):
    kind = "not_advertised"
    http_status = 501


class ToolArgumentError(SwiggyError):
    kind = "invalid_arguments"
    http_status = 400


class ConfirmationRequired(SwiggyError):
    kind = "confirmation_required"
    http_status = 428


class OrderCapExceeded(SwiggyError):
    kind = "order_cap"
    http_status = 422


class CustomizationSchemaUnverified(SwiggyError):
    kind = "customization_unverified"
    http_status = 422


class OrderOutcomeUnknown(SwiggyError):
    """place_food_order timed out / lost response and history did not prove either way."""

    kind = "outcome_unknown"
    http_status = 504
