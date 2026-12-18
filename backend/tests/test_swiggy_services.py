"""Swiggy service layer over FakeTransport (mocked - not live integration)."""
import httpx
import pytest

from app.integrations.swiggy_mcp import auth, payment_service, tools as tools_mod
from app.integrations.swiggy_mcp.cart_service import build_cart_items, compare_cart, normalize_cart, push_cart
from app.integrations.swiggy_mcp.exceptions import (
    CustomizationSchemaUnverified,
    OrderCapExceeded,
    OrderOutcomeUnknown,
    SwiggyBadInput,
    SwiggyDomainError,
)
from app.integrations.swiggy_mcp.tool_registry import REGISTRY
from app.integrations.swiggy_mcp.tools import FoodTools
from app.models import Order
from tests.fakes import FakeTransport, no_sleep, ok


@pytest.fixture()
def fake(monkeypatch):
    async def _token(db, uid, force_refresh=False):
        return "test-token"

    monkeypatch.setattr(auth, "get_access_token", _token)
    t = FakeTransport({})
    tools_mod.set_transport(t)
    return t


def make_tools(db, catalogue=None) -> FoodTools:
    return FoodTools(db, 1, catalogue, sleep=no_sleep)


CART = {
    "data": {
        "cart_id": "c-1",
        "restaurant": {"id": "R1", "name": "Test Kitchen"},
        "items": [{"menu_item_id": 11, "name": "Veg Roll", "quantity": 2, "total": 240, "subtotal": 240, "in_stock": True}],
        "item_count": 2,
        "pricing": {"item_total": 240, "delivery_charge": 30, "taxes_and_charges": 12.5, "packaging_fee": 10, "to_pay": 292.5},
        "offers": {"coupon_applied": "SAVE10", "coupon_discount": 0},
    },
    "addressId": "A1",
}


async def test_every_wrapper_sends_only_documented_arguments(db, fake):
    fake.handlers = {name: ok({"ok": True}) for name in REGISTRY}
    t = make_tools(db)
    await t.create_address(confirmed=True, fullAddress="1 Rd", addressLine="B", addressLine2="", city="Blr",
                           postalCode="560001", addressCategory="OTHER", userName="T", userPhone="9000000000",
                           notAField="dropped")
    await t.delete_address("A1", confirmed=True)
    await t.get_addresses()
    await t.get_restaurant_menu("R1", address_id="A1", page=1, page_size=8)
    await t.search_menu("roll", address_id="A1", veg_only=True)
    await t.search_restaurants("pizza", address_id="A1")
    await t.apply_food_coupon("SAVE10", "A1")
    await t.fetch_food_coupons("R1", "A1")
    await t.flush_food_cart(confirmed=True)
    await t.get_food_cart("A1")
    await t.update_food_cart("R1", [{"menu_item_id": "11", "quantity": 1}], address_id="A1")
    await t.get_payment_options("A1")
    await t.check_payment_status("P1", order_id="O1")
    await t.confirm_order("O1", address_id="A1", lat=12.9, lng=77.6)
    await t.place_food_order("A1", payment_method="Cash", confirmed=True)
    await t.get_food_delivery_status("O1")
    await t.get_food_order_details("O1")
    await t.get_food_orders("A1", active_only=True)
    await t.track_food_order("O1")
    await t.report_error("get_food_cart", "boom")
    assert set(fake.names()) == set(REGISTRY) and len(fake.calls) == 20
    assert "notAField" not in dict(fake.calls)["create_address"]
    assert dict(fake.calls)["report_error"]["domain"] == "food"


def test_build_cart_items_plain_and_merge():
    lines = [{"item_ref": "11", "name": "Roll", "quantity": 1, "customizations": None},
             {"item_ref": "11", "name": "Roll", "quantity": 2, "customizations": {}}]
    assert build_cart_items(lines, None) == [{"menu_item_id": "11", "quantity": 3}]


def test_build_cart_items_refuses_to_guess_customisation_fields():
    lines = [{"item_ref": "7", "name": "Pizza", "quantity": 1,
              "customizations": {"format": "variantsV2", "variants": [{"groupId": "size", "variationId": "L"}]}}]
    with pytest.raises(CustomizationSchemaUnverified):
        build_cart_items(lines, None)
    live = {"properties": {"cartItems": {"items": {"properties": {
        "menu_item_id": {}, "quantity": {},
        "variantsV2": {"items": {"properties": {"group_id": {}, "variation_id": {}}}}}}}}}
    assert build_cart_items(lines, live) == [
        {"menu_item_id": "7", "quantity": 1, "variantsV2": [{"group_id": "size", "variation_id": "L"}]}]


def test_normalize_cart_coupon_applied_only_with_discount():
    cart = normalize_cart(CART)
    assert cart["pricing"]["toPay"] == 29250
    assert cart["coupon"]["applied"] is False
    diffs = compare_cart([{"item_ref": "11", "name": "Veg Roll", "quantity": 2, "unit_price_paise": 11000}], cart)
    assert [d["type"] for d in diffs] == ["price"]


async def test_push_cart_asks_before_replacing_other_restaurant(db, fake):
    other = {"data": {**CART["data"], "restaurant": {"id": "R9", "name": "Other"}}, "addressId": "A1"}
    fake.handlers = {"get_food_cart": ok(other)}
    res = await push_cart(make_tools(db), restaurant_id="R1", restaurant_name="Test Kitchen", address_id="A1",
                          lines=[{"item_ref": "11", "name": "Veg Roll", "quantity": 2}], allow_replace_other_restaurant=False)
    assert res["needsConfirmation"] and "update_food_cart" not in fake.names()


PAYMENT_OPTIONS = {
    "platforms": {"mobile": {"groupName": "UPI", "methods": [{"id": "gpay", "displayName": "GPay"}]}},
    "cod": {"available": True, "id": "Cash", "displayName": "Cash"},
    "swiggyMoney": {"available": False},
}


def test_payment_options_map_to_documented_args():
    opts = payment_service.normalize_payment_options(PAYMENT_OPTIONS)
    by_key = {o["key"]: o["args"] for o in opts["options"]}
    assert by_key == {"upi_intent:gpay": {"paymentMethod": "UPI", "intentApp": "gpay"}, "cod": {"paymentMethod": "Cash"}}
    with pytest.raises(SwiggyBadInput):
        payment_service.resolve_choice(opts, "card")


def test_order_cap_1000_rupees():
    payment_service.check_cap(100000)
    with pytest.raises(OrderCapExceeded):
        payment_service.check_cap(100001)


def _order(db) -> Order:
    o = Order(user_id=1, source="swiggy", is_simulated=False, restaurant_ref="R1", restaurant_name="Test Kitchen", status="placing")
    db.add(o)
    db.commit()
    return o


async def test_place_cod_order(db, fake):
    fake.handlers = {"get_food_cart": ok(CART), "get_payment_options": ok(PAYMENT_OPTIONS),
                     "place_food_order": ok({"orderId": 555, "normalizedStatus": "success", "status": "CONFIRMED", "totalAmount": 292.5})}
    order = await payment_service.place_order(db, make_tools(db), order=_order(db), address_id="A1", choice_key="cod",
                                              expected_total_paise=29250, note=None)
    assert order.status == "placed" and order.swiggy_order_id == "555" and order.payment_status == "pay_on_delivery"
    assert fake.names().count("place_food_order") == 1


async def test_place_refuses_when_total_changed(db, fake):
    fake.handlers = {"get_food_cart": ok(CART)}
    with pytest.raises(SwiggyDomainError):
        await payment_service.place_order(db, make_tools(db), order=_order(db), address_id="A1", choice_key="cod",
                                          expected_total_paise=20000, note=None)
    assert "place_food_order" not in fake.names()


async def test_lost_place_response_is_unknown_not_retried(db, fake):
    req = httpx.Request("POST", "https://mcp.swiggy.com/food")
    fake.handlers = {"get_food_cart": ok(CART), "get_payment_options": ok(PAYMENT_OPTIONS),
                     "place_food_order": httpx.ReadTimeout("timeout", request=req),
                     "get_food_orders": ok({"orders": [{"orderId": 777, "restaurantName": "Test Kitchen"}]})}
    order = _order(db)
    with pytest.raises(OrderOutcomeUnknown):
        await payment_service.place_order(db, make_tools(db), order=order, address_id="A1", choice_key="cod",
                                          expected_total_paise=None, note=None)
    assert fake.names().count("place_food_order") == 1
    assert fake.calls[-1] == ("get_food_orders", {"addressId": "A1", "activeOnly": True})
    db.refresh(order)
    assert order.status == "unknown" and order.swiggy_order_id == "777"


async def test_upi_flow_pending_then_confirm(db, fake):
    fake.handlers = {
        "get_food_cart": ok(CART), "get_payment_options": ok(PAYMENT_OPTIONS),
        "place_food_order": ok({"orderId": "O9", "status": "PENDING_PAYMENT", "normalizedStatus": "pending", "paasId": "P9",
                                "bridgeUrl": "https://pay.example/b", "pollingIntervalInMs": 3000, "maxTimeToPollForInMs": 600000,
                                "addressId": "A1", "lat": 12.9, "lng": 77.6}),
        "check_payment_status": [ok({"status": "PENDING"}), ok({"status": "SUCCESS", "isTerminalSuccess": True, "confirmed": False})],
        "confirm_order": ok({"result": "success", "orderStatus": "CONFIRMED"}),
    }
    t = make_tools(db)
    order = await payment_service.place_order(db, t, order=_order(db), address_id="A1", choice_key="upi_intent:gpay",
                                              expected_total_paise=None, note=None)
    assert order.status == "pending_payment" and order.payment_ref["bridgeUrl"]
    await payment_service.poll_payment(db, t, order)
    assert order.status == "pending_payment" and "confirm_order" not in fake.names()
    await payment_service.poll_payment(db, t, order)
    assert order.status == "placed" and order.payment_status == "paid"
    assert fake.names().count("confirm_order") == 1


async def test_upi_terminal_failure_never_confirms(db, fake):
    order = _order(db)
    order.status, order.swiggy_order_id = "pending_payment", "O1"
    order.payment_ref = {"paasId": "P1", "addressId": "A1", "lat": 1.0, "lng": 2.0}
    db.commit()
    fake.handlers = {"check_payment_status": ok({"status": "FAILED", "isTerminalFailure": True})}
    await payment_service.poll_payment(db, make_tools(db), order)
    assert order.status == "failed" and "confirm_order" not in fake.names()


async def test_already_confirmed_payment_skips_confirm(db, fake):
    order = _order(db)
    order.status, order.swiggy_order_id = "pending_payment", "O1"
    order.payment_ref = {"paasId": "P1", "addressId": "A1", "lat": 1.0, "lng": 2.0}
    db.commit()
    fake.handlers = {"check_payment_status": ok({"status": "SUCCESS", "isTerminalSuccess": True, "confirmed": True})}
    await payment_service.poll_payment(db, make_tools(db), order)
    assert order.status == "placed" and "confirm_order" not in fake.names()
