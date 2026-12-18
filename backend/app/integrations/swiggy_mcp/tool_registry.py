"""Verified registry of the official Swiggy Food MCP tools.

Source of truth: the individual tool pages under
https://mcp.swiggy.com/builders/docs/reference/food/<tool>/ (inspected 2026-12-18).
See docs/SWIGGY_MCP_TOOL_AUDIT.md for the full audit.

Each entry records the exact documented argument names and types. No argument
here was inferred from a tool's name. Where the docs leave something open
(the element shape of ``update_food_cart.cartItems``), the registry says so,
and callers must defer to the *live* ``inputSchema`` advertised by the server.

At runtime the registry is combined with the live ``tools/list`` catalogue
(see ``LiveCatalogue``): a documented tool that the server does not advertise
is refused, and when the server advertises an ``inputSchema`` it is used for
validation in place of the documented schema below.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any

DOCS_BASE = "https://mcp.swiggy.com/builders/docs/reference/food"
FOOD_ENDPOINT_DEFAULT = "https://mcp.swiggy.com/food"
AUDIT_DATE = "2026-12-18"


class Category(str, Enum):
    DISCOVER = "Discover"
    CART = "Cart"
    PAYMENT = "Payment"
    ORDER = "Order"
    TRACK = "Track"
    SUPPORT = "Support"


@dataclass(frozen=True)
class ToolSpec:
    name: str
    category: Category
    purpose: str
    input_schema: dict[str, Any]
    mutating: bool
    depends_on: tuple[str, ...] = ()
    # Never retried automatically (non-idempotent per "Ship to production").
    never_retry: bool = False
    # Requires an explicit user confirmation recorded by CampusBite before the call.
    requires_user_confirmation: bool = False
    # Documented as requiring "addressId OR latitude+longitude".
    location_one_of: bool = False
    notes: tuple[str, ...] = field(default_factory=tuple)

    @property
    def doc_url(self) -> str:
        return f"{DOCS_BASE}/{self.name}/"

    @property
    def required(self) -> list[str]:
        return list(self.input_schema.get("required", []))


def _obj(properties: dict[str, Any], required: list[str] | None = None) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": properties,
        "required": required or [],
        "additionalProperties": False,
    }


S = {"type": "string"}
N = {"type": "number"}
B = {"type": "boolean"}

_LOCATION = {"addressId": S, "latitude": N, "longitude": N}

_TOOLS: list[ToolSpec] = [
    # ------------------------------------------------------------------ Discover
    ToolSpec(
        name="create_address",
        category=Category.DISCOVER,
        purpose="Create a new delivery address for the authenticated user.",
        input_schema=_obj(
            {
                "fullAddress": S,
                "addressLine": S,
                "addressLine2": S,
                "locality": S,
                "city": S,
                "postalCode": S,
                "latitude": N,
                "longitude": N,
                "addressCategory": {
                    "type": "string",
                    "enum": ["HOME", "WORK", "OFFICE", "FRIENDS_AND_FAMILY", "OTHER"],
                },
                "addressTag": S,
                "userName": S,
                "userPhone": {"type": "string", "pattern": r"^\d{10}$"},
                "receiverName": S,
                "receiverPhone": {"type": "string", "pattern": r"^\d{10}$"},
            },
            [
                "fullAddress",
                "addressLine",
                "addressLine2",
                "city",
                "postalCode",
                "addressCategory",
                "userName",
                "userPhone",
            ],
        ),
        mutating=True,
        requires_user_confirmation=True,
        notes=("addressLine2 must be \"\" when there is no apartment/floor detail.",),
    ),
    ToolSpec(
        name="delete_address",
        category=Category.DISCOVER,
        purpose="Permanently delete a saved delivery address.",
        input_schema=_obj({"addressId": S}, ["addressId"]),
        mutating=True,
        depends_on=("get_addresses",),
        requires_user_confirmation=True,
        notes=("Permanent. Always confirm with the user first.",),
    ),
    ToolSpec(
        name="get_addresses",
        category=Category.DISCOVER,
        purpose="List saved delivery addresses (10 per page) with a resolution hint.",
        input_schema=_obj(
            {
                "page": N,
                "pageSize": {"type": "number", "maximum": 10},
                "explicitAddressId": S,
                "selectedAddressId": S,
                "latitude": N,
                "longitude": N,
            }
        ),
        mutating=False,
    ),
    ToolSpec(
        name="get_restaurant_menu",
        category=Category.DISCOVER,
        purpose="Browse a restaurant menu as paginated categories.",
        input_schema=_obj(
            {**_LOCATION, "restaurantId": S, "page": N, "pageSize": {"type": "number", "maximum": 8}},
            ["restaurantId"],
        ),
        mutating=False,
        depends_on=("search_restaurants",),
        location_one_of=True,
        notes=("pageSize default 5, max 8; pagination is over categories.",),
    ),
    ToolSpec(
        name="search_menu",
        category=Category.DISCOVER,
        purpose="Search dishes; returns full variant/add-on details used by update_food_cart.",
        input_schema=_obj(
            {
                **_LOCATION,
                "query": {"type": "string", "minLength": 1},
                "restaurantIdOfAddedItem": S,
                "vegFilter": {"enum": [0, 1]},
                "offset": N,
            },
            ["query"],
        ),
        mutating=False,
        notes=("Items carry EITHER variations OR variantsV2, never both.",),
    ),
    ToolSpec(
        name="search_restaurants",
        category=Category.DISCOVER,
        purpose="Search restaurants (and dishes) for delivery.",
        input_schema=_obj(
            {
                **_LOCATION,
                "query": {"type": "string", "minLength": 1},
                "offset": N,
                "filters": {"type": "array", "items": S},
                "sortKey": S,
            },
            ["query"],
        ),
        mutating=False,
        notes=("filters/sortKey must be echoed verbatim from a prior response.",),
    ),
    # ---------------------------------------------------------------------- Cart
    ToolSpec(
        name="apply_food_coupon",
        category=Category.CART,
        purpose="Apply a coupon code to the cart.",
        input_schema=_obj({"couponCode": S, "addressId": S, "cartId": S}, ["couponCode", "addressId"]),
        mutating=True,
        depends_on=("update_food_cart", "fetch_food_coupons"),
    ),
    ToolSpec(
        name="fetch_food_coupons",
        category=Category.CART,
        purpose="List coupons for the cart (already filtered to COD-compatible).",
        input_schema=_obj({"restaurantId": S, "addressId": S, "couponCode": S}, ["restaurantId", "addressId"]),
        mutating=False,
    ),
    ToolSpec(
        name="flush_food_cart",
        category=Category.CART,
        purpose="Empty the Swiggy food cart.",
        input_schema=_obj({}),
        mutating=True,
        requires_user_confirmation=True,
    ),
    ToolSpec(
        name="get_food_cart",
        category=Category.CART,
        purpose="Read the live cart with valid_addons and payment hints.",
        input_schema=_obj({"addressId": S, "restaurantName": S}, ["addressId"]),
        mutating=False,
    ),
    ToolSpec(
        name="update_food_cart",
        category=Category.CART,
        purpose="Set cart contents (absolute state) for ONE restaurant.",
        input_schema=_obj(
            {
                **_LOCATION,
                "restaurantId": S,
                # Element shape is documented only as `object[]`; the order-food
                # recipe shows {menu_item_id, quantity}. Nested customisation
                # field names must come from the live inputSchema.
                "cartItems": {"type": "array", "items": {"type": "object"}},
                "restaurantName": S,
                "cutleryOptIn": B,
            },
            ["restaurantId", "cartItems"],
        ),
        mutating=True,
        depends_on=("search_menu",),
        location_one_of=False,
        notes=(
            "A different restaurantId replaces the whole cart - check get_food_cart first.",
            "cartItems element schema partially documented; see audit section 3.2.",
        ),
    ),
    # ------------------------------------------------------------------- Payment
    ToolSpec(
        name="check_payment_status",
        category=Category.PAYMENT,
        purpose="One long-poll iteration of an in-flight UPI payment.",
        input_schema=_obj(
            {"paasId": {"type": "string", "minLength": 1}, "orderId": S, "addressId": S, "cartId": S, "lat": N, "lng": N},
            ["paasId"],
        ),
        mutating=True,
        depends_on=("place_food_order",),
    ),
    ToolSpec(
        name="confirm_order",
        category=Category.PAYMENT,
        purpose="Finalize a UPI Food order after a successful terminal payment.",
        input_schema=_obj(
            {
                "orderId": S,
                "transactionId": S,
                "paasId": S,
                "addressId": S,
                "cartId": S,
                "lat": N,
                "lng": N,
            },
            # "yes for Food": addressId, lat, lng
            ["orderId", "addressId", "lat", "lng"],
        ),
        mutating=True,
        depends_on=("place_food_order", "check_payment_status"),
        notes=("Never after failed/cancelled/refund-initiated/cart_changed; not for Cash/SwiggyPay.",),
    ),
    ToolSpec(
        name="get_payment_options",
        category=Category.PAYMENT,
        purpose="Live payment methods currently available for the cart.",
        input_schema=_obj({"addressId": S}),
        mutating=False,
        depends_on=("get_food_cart",),
    ),
    # --------------------------------------------------------------------- Order
    ToolSpec(
        name="place_food_order",
        category=Category.ORDER,
        purpose="Place the order for the current cart.",
        input_schema=_obj(
            {
                "addressId": S,
                "paymentMethod": S,
                "intentApp": S,
                "generateUPIQR": B,
                "noteToRestaurant": S,
            },
            ["addressId"],
        ),
        mutating=True,
        depends_on=("get_food_cart", "get_payment_options"),
        never_retry=True,
        requires_user_confirmation=True,
        notes=(
            "Not idempotent; never retry. On timeout check get_food_orders(activeOnly=true).",
            "Builders Club v1 hard cap: to_pay must not exceed Rs 1000.",
        ),
    ),
    # --------------------------------------------------------------------- Track
    ToolSpec(
        name="get_food_delivery_status",
        category=Category.TRACK,
        purpose="Structured ETA / terminal delivery state for polling.",
        input_schema=_obj({"orderId": S}, ["orderId"]),
        mutating=False,
    ),
    ToolSpec(
        name="get_food_order_details",
        category=Category.TRACK,
        purpose="Full details of one order.",
        input_schema=_obj({"orderId": S}, ["orderId"]),
        mutating=False,
    ),
    ToolSpec(
        name="get_food_orders",
        category=Category.TRACK,
        purpose="Order history across addresses, or active orders.",
        input_schema=_obj(
            {"addressId": S, "activeOnly": B, "orderCount": {"type": "number", "maximum": 15}},
            ["addressId"],
        ),
        mutating=False,
    ),
    ToolSpec(
        name="track_food_order",
        category=Category.TRACK,
        purpose="Conversational tracking status / ETA / progress.",
        input_schema=_obj({"orderId": S}),
        mutating=False,
        notes=("Do not poll faster than every 10 s.",),
    ),
    # ------------------------------------------------------------------- Support
    ToolSpec(
        name="report_error",
        category=Category.SUPPORT,
        purpose="Generate a mailto: error report for the Swiggy MCP team.",
        input_schema=_obj(
            {
                "tool": S,
                "domain": S,
                "errorMessage": S,
                "flowDescription": S,
                "toolContext": {"type": "object"},
                "userNotes": S,
            },
            ["tool", "errorMessage"],
        ),
        mutating=True,
    ),
]

REGISTRY: dict[str, ToolSpec] = {t.name: t for t in _TOOLS}

assert len(REGISTRY) == 20, "Swiggy Food reference documents exactly 20 tools"


def get_spec(name: str) -> ToolSpec | None:
    return REGISTRY.get(name)


def documented_tool_names() -> list[str]:
    return list(REGISTRY.keys())


@dataclass
class LiveCatalogue:
    """Tools advertised by the authenticated server via ``tools/list``."""

    tools: dict[str, dict[str, Any]]  # name -> {"inputSchema": ..., "description": ...}

    def is_advertised(self, name: str) -> bool:
        return name in self.tools

    def input_schema(self, name: str) -> dict[str, Any] | None:
        entry = self.tools.get(name)
        return entry.get("inputSchema") if entry else None


def compare_with_live(live: LiveCatalogue) -> dict[str, Any]:
    documented = set(REGISTRY)
    advertised = set(live.tools)
    return {
        "documented_count": len(documented),
        "advertised_count": len(advertised),
        "documented_not_advertised": sorted(documented - advertised),
        "advertised_not_documented": sorted(advertised - documented),
        "matched": sorted(documented & advertised),
    }
