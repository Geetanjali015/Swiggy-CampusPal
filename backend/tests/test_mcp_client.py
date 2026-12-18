"""Swiggy MCP client: registry, argument validation, confirmation, result
parsing, retry policy. All against FakeTransport - these are NOT live tests."""
import httpx
import pytest

from app.integrations.swiggy_mcp.client import SwiggyMcpClient, max_attempts_for
from app.integrations.swiggy_mcp.exceptions import (
    ConfirmationRequired,
    SwiggyAuthError,
    SwiggyBadInput,
    SwiggyDomainError,
    SwiggyUpstreamError,
    ToolArgumentError,
    ToolNotAdvertised,
    ToolNotDocumented,
)
from app.integrations.swiggy_mcp.schemas import read_tool_data
from app.integrations.swiggy_mcp.tool_registry import REGISTRY, LiveCatalogue, compare_with_live
from tests.fakes import FakeTransport, fail, no_sleep, ok, token_provider

ALL_TOOLS = {
    "create_address", "delete_address", "get_addresses", "get_restaurant_menu", "search_menu", "search_restaurants",
    "apply_food_coupon", "fetch_food_coupons", "flush_food_cart", "get_food_cart", "update_food_cart",
    "check_payment_status", "confirm_order", "get_payment_options", "place_food_order",
    "get_food_delivery_status", "get_food_order_details", "get_food_orders", "track_food_order", "report_error",
}


def make(handlers, catalogue=None):
    t = FakeTransport(handlers)
    return t, SwiggyMcpClient(t, token_provider(), sleep=no_sleep)


def test_registry_has_exactly_the_20_documented_tools():
    assert set(REGISTRY) == ALL_TOOLS
    assert REGISTRY["report_error"].category == "Support"
    assert REGISTRY["place_food_order"].never_retry
    assert {n for n, s in REGISTRY.items() if s.requires_user_confirmation} == {
        "create_address", "delete_address", "flush_food_cart", "place_food_order"}


def test_compare_with_live_flags_missing_and_extra():
    tools = {n: {"inputSchema": {}} for n in ALL_TOOLS - {"report_error"}} | {"new_tool": {}}
    cmp = compare_with_live(LiveCatalogue(tools=tools))
    assert cmp["documented_not_advertised"] == ["report_error"]
    assert cmp["advertised_not_documented"] == ["new_tool"]
    assert len(cmp["matched"]) == 19


async def test_unknown_tool_is_refused():
    _, c = make({})
    with pytest.raises(ToolNotDocumented):
        await c.call(1, "get_restaurants_nearby", {})


async def test_unadvertised_tool_is_refused():
    _, c = make({})
    with pytest.raises(ToolNotAdvertised):
        await c.call(1, "report_error", {"tool": "x", "domain": "food", "errorMessage": "m"},
                     catalogue={"get_addresses": {"inputSchema": {"type": "object"}}})


@pytest.mark.parametrize("tool,args", [
    ("place_food_order", {"addressId": "a1"}),
    ("flush_food_cart", {}),
    ("delete_address", {"addressId": "a1"}),
    ("create_address", {"fullAddress": "x"}),
])
async def test_confirmation_required_before_any_call(tool, args):
    t, c = make({})
    with pytest.raises(ConfirmationRequired):
        await c.call(1, tool, args)
    assert t.calls == []


async def test_undocumented_argument_rejected():
    t, c = make({"get_addresses": ok({"addresses": []})})
    with pytest.raises(ToolArgumentError):
        await c.call(1, "get_addresses", {"pageSize": 50})
    assert t.calls == []


async def test_menu_needs_address_or_coordinates():
    _, c = make({"get_restaurant_menu": ok({})})
    with pytest.raises(ToolArgumentError):
        await c.call(1, "get_restaurant_menu", {"restaurantId": "123"})


async def test_none_arguments_are_dropped():
    t, c = make({"get_addresses": ok({"addresses": []})})
    await c.call(1, "get_addresses", {"page": None, "selectedAddressId": None})
    assert t.calls == [("get_addresses", {})]


def test_read_tool_data_variants():
    assert read_tool_data(ok({"data": {"x": 1}, "addressId": "a"})) == {"data": {"x": 1}, "addressId": "a"}
    assert read_tool_data(ok({"success": True, "data": {"x": 1}})) == {"x": 1}
    env = {"content": [{"type": "text", "text": '{"success": true, "data": {"y": 2}}'}]}
    assert read_tool_data(env) == {"y": 2}
    with pytest.raises(SwiggyBadInput):
        read_tool_data(fail("Invalid addressId"))
    with pytest.raises(SwiggyDomainError) as e:
        read_tool_data(fail("Restaurant is closed", "R-42"))
    assert e.value.report_id == "R-42"
    with pytest.raises(SwiggyUpstreamError):
        read_tool_data({"content": [{"type": "text", "text": "just prose"}]})


def _http_error(status: int) -> httpx.HTTPStatusError:
    req = httpx.Request("POST", "https://mcp.swiggy.com/food")
    return httpx.HTTPStatusError("x", request=req, response=httpx.Response(status, request=req))


async def test_reads_retry_on_upstream_errors():
    t, c = make({"get_addresses": [_http_error(503), _http_error(502), ok({"addresses": [1]})]})
    assert await c.call(1, "get_addresses", {}) == {"addresses": [1]}
    assert t.names() == ["get_addresses"] * 3


async def test_place_food_order_is_never_retried():
    t, c = make({"place_food_order": [_http_error(503), ok({"orderId": "1"})]})
    with pytest.raises(SwiggyUpstreamError):
        await c.call(1, "place_food_order", {"addressId": "a", "paymentMethod": "Cash"}, confirmed=True)
    assert t.names() == ["place_food_order"]


@pytest.mark.parametrize("tool,args", [
    ("create_address", {"fullAddress": "1 Main Rd", "addressLine": "Hostel B", "addressLine2": "", "city": "Bengaluru",
                        "postalCode": "560001", "addressCategory": "OTHER", "userName": "Test", "userPhone": "9000000000"}),
    ("confirm_order", {"orderId": "o", "addressId": "a", "lat": 1.0, "lng": 2.0}),
])
async def test_non_idempotent_writes_are_not_retried(tool, args):
    spec = REGISTRY[tool]
    assert max_attempts_for(spec) == 1
    t, c = make({tool: [_http_error(503), ok({})]})
    with pytest.raises(SwiggyUpstreamError):
        await c.call(1, tool, args, confirmed=True)
    assert len(t.calls) == 1


async def test_cart_update_may_retry():
    assert max_attempts_for(REGISTRY["update_food_cart"]) == 4


async def test_auth_error_refreshes_token_once():
    provider = token_provider(["old", "new"])
    t = FakeTransport({"get_addresses": [_http_error(401), ok({"addresses": []})]})
    c = SwiggyMcpClient(t, provider, sleep=no_sleep)
    await c.call(1, "get_addresses", {})
    assert t.tokens == ["old", "new"] and provider.state["forced"] == 1


async def test_auth_error_twice_surfaces():
    t, c = make({"get_addresses": [_http_error(401), _http_error(401), ok({})]})
    with pytest.raises(SwiggyAuthError):
        await c.call(1, "get_addresses", {})


async def test_domain_error_not_retried():
    t, c = make({"search_restaurants": [fail("No restaurants found"), ok({})]})
    with pytest.raises(SwiggyDomainError):
        await c.call(1, "search_restaurants", {"query": "pizza", "addressId": "a"})
    assert len(t.calls) == 1
