"""Typed wrappers for all 20 documented Swiggy Food MCP tools.

Every wrapper passes ONLY documented argument names (see tool_registry.py).
``FoodTools.for_user`` binds the shared transport to a user's OAuth session
and to the live catalogue verified for that connection.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.integrations.swiggy_mcp import auth
from app.integrations.swiggy_mcp.client import McpTransport, SdkTransport, SwiggyMcpClient
from app.integrations.swiggy_mcp.exceptions import SwiggyNotConnected

_transport: McpTransport | None = None


def get_transport() -> McpTransport:
    global _transport
    if _transport is None:
        s = get_settings()
        _transport = SdkTransport(s.swiggy_mcp_endpoint, s.swiggy_http_timeout_seconds)
    return _transport


def set_transport(transport: McpTransport | None) -> None:
    """Test hook: replace the live transport with a mock."""
    global _transport
    _transport = transport


class FoodTools:
    def __init__(self, db: Session, user_id: int, catalogue: dict | None, *, sleep=None):
        self.db = db
        self.user_id = user_id
        self.catalogue = catalogue

        async def token_provider(uid: int, force: bool) -> str:
            return await auth.get_access_token(db, uid, force_refresh=force)

        kwargs = {"sleep": sleep} if sleep else {}
        self.client = SwiggyMcpClient(get_transport(), token_provider, **kwargs)

    @classmethod
    def for_user(cls, db: Session, user_id: int) -> FoodTools:
        conn = auth.get_connection(db, user_id)
        if conn is None:
            raise SwiggyNotConnected("Connect your Swiggy account to use live Swiggy features.")
        return cls(db, user_id, conn.catalogue)

    async def _call(self, name: str, args: dict[str, Any] | None = None, *, confirmed: bool = False) -> Any:
        return await self.client.call(self.user_id, name, args or {}, catalogue=self.catalogue, confirmed=confirmed)

    # ------------------------------------------------------------ Discover
    async def create_address(self, *, confirmed: bool, **fields: Any) -> dict:
        allowed = {
            "fullAddress", "addressLine", "addressLine2", "locality", "city", "postalCode", "latitude",
            "longitude", "addressCategory", "addressTag", "userName", "userPhone", "receiverName", "receiverPhone",
        }
        return await self._call("create_address", {k: v for k, v in fields.items() if k in allowed}, confirmed=confirmed)

    async def delete_address(self, address_id: str, *, confirmed: bool) -> dict:
        return await self._call("delete_address", {"addressId": address_id}, confirmed=confirmed)

    async def get_addresses(self, page: int | None = None, selected_address_id: str | None = None) -> dict:
        return await self._call("get_addresses", {"page": page, "selectedAddressId": selected_address_id})

    async def get_restaurant_menu(
        self, restaurant_id: str, *, address_id: str | None = None, lat: float | None = None,
        lng: float | None = None, page: int | None = None, page_size: int | None = None,
    ) -> dict:
        return await self._call(
            "get_restaurant_menu",
            {"restaurantId": restaurant_id, "addressId": address_id, "latitude": lat, "longitude": lng,
             "page": page, "pageSize": page_size},
        )

    async def search_menu(
        self, query: str, *, address_id: str | None = None, restaurant_id: str | None = None,
        veg_only: bool = False, offset: int | None = None,
    ) -> dict:
        return await self._call(
            "search_menu",
            {"query": query, "addressId": address_id, "restaurantIdOfAddedItem": restaurant_id,
             "vegFilter": 1 if veg_only else None, "offset": offset},
        )

    async def search_restaurants(
        self, query: str, *, address_id: str | None = None, offset: int | None = None,
        filters: list[str] | None = None, sort_key: str | None = None,
    ) -> dict:
        return await self._call(
            "search_restaurants",
            {"query": query, "addressId": address_id, "offset": offset, "filters": filters or None, "sortKey": sort_key},
        )

    # ---------------------------------------------------------------- Cart
    async def apply_food_coupon(self, coupon_code: str, address_id: str, cart_id: str | None = None) -> dict:
        return await self._call("apply_food_coupon", {"couponCode": coupon_code, "addressId": address_id, "cartId": cart_id})

    async def fetch_food_coupons(self, restaurant_id: str, address_id: str, coupon_code: str | None = None) -> dict:
        return await self._call(
            "fetch_food_coupons", {"restaurantId": restaurant_id, "addressId": address_id, "couponCode": coupon_code}
        )

    async def flush_food_cart(self, *, confirmed: bool) -> dict:
        return await self._call("flush_food_cart", {}, confirmed=confirmed)

    async def get_food_cart(self, address_id: str, restaurant_name: str | None = None) -> dict:
        return await self._call("get_food_cart", {"addressId": address_id, "restaurantName": restaurant_name})

    async def update_food_cart(
        self, restaurant_id: str, cart_items: list[dict], *, address_id: str | None,
        restaurant_name: str | None = None, cutlery_opt_in: bool | None = None,
    ) -> dict:
        return await self._call(
            "update_food_cart",
            {"restaurantId": restaurant_id, "cartItems": cart_items, "addressId": address_id,
             "restaurantName": restaurant_name, "cutleryOptIn": cutlery_opt_in},
        )

    # ------------------------------------------------------------- Payment
    async def get_payment_options(self, address_id: str | None) -> dict:
        return await self._call("get_payment_options", {"addressId": address_id})

    async def check_payment_status(
        self, paas_id: str, *, order_id: str | None = None, address_id: str | None = None,
        cart_id: str | None = None, lat: float | None = None, lng: float | None = None,
    ) -> dict:
        return await self._call(
            "check_payment_status",
            {"paasId": paas_id, "orderId": order_id, "addressId": address_id, "cartId": cart_id, "lat": lat, "lng": lng},
        )

    async def confirm_order(
        self, order_id: str, *, address_id: str, lat: float, lng: float, cart_id: str | None = None
    ) -> dict:
        return await self._call(
            "confirm_order", {"orderId": order_id, "addressId": address_id, "lat": lat, "lng": lng, "cartId": cart_id}
        )

    # --------------------------------------------------------------- Order
    async def place_food_order(
        self, address_id: str, *, payment_method: str | None, intent_app: str | None = None,
        generate_upi_qr: bool | None = None, note_to_restaurant: str | None = None, confirmed: bool,
    ) -> dict:
        return await self._call(
            "place_food_order",
            {"addressId": address_id, "paymentMethod": payment_method, "intentApp": intent_app,
             "generateUPIQR": generate_upi_qr, "noteToRestaurant": note_to_restaurant},
            confirmed=confirmed,
        )

    # --------------------------------------------------------------- Track
    async def get_food_delivery_status(self, order_id: str) -> dict:
        return await self._call("get_food_delivery_status", {"orderId": order_id})

    async def get_food_order_details(self, order_id: str) -> dict:
        return await self._call("get_food_order_details", {"orderId": order_id})

    async def get_food_orders(self, address_id: str, *, active_only: bool | None = None, order_count: int | None = None) -> dict:
        return await self._call(
            "get_food_orders", {"addressId": address_id, "activeOnly": active_only, "orderCount": order_count}
        )

    async def track_food_order(self, order_id: str | None = None) -> dict:
        return await self._call("track_food_order", {"orderId": order_id})

    # ------------------------------------------------------------- Support
    async def report_error(
        self, tool: str, error_message: str, *, flow_description: str | None = None,
        tool_context: dict | None = None, user_notes: str | None = None,
    ) -> dict:
        return await self._call(
            "report_error",
            {"tool": tool, "domain": "food", "errorMessage": error_message, "flowDescription": flow_description,
             "toolContext": tool_context, "userNotes": user_notes},
        )
