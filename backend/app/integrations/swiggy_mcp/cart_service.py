"""Swiggy cart operations: build ``cartItems`` from CampusBite lines, push the
absolute cart state, read the real cart back and compare it with what
CampusBite expected."""

from __future__ import annotations

from typing import Any

from app.integrations.swiggy_mcp.exceptions import CustomizationSchemaUnverified
from app.integrations.swiggy_mcp.tools import FoodTools
from app.services.allocation import rupees_to_paise

_GROUP_KEYS = ("group_id", "groupId")
_VARIATION_KEYS = ("variation_id", "variationId")
_CHOICE_KEYS = ("choice_id", "choiceId", "addon_id", "addonId", "id")


def _item_props(live_schema: dict | None) -> dict | None:
    try:
        return live_schema["properties"]["cartItems"]["items"]["properties"]
    except (KeyError, TypeError):
        return None


def _pick(props: dict, candidates: tuple[str, ...]) -> str | None:
    return next((k for k in candidates if k in props), None)


def build_cart_items(lines: list[dict], live_schema: dict | None) -> list[dict]:
    """lines: [{item_ref, name, quantity, customizations}]

    Plain items use the documented {menu_item_id, quantity}. Customised items
    use ONLY property names declared by the live update_food_cart inputSchema;
    if that is unavailable we refuse instead of guessing (audit section 3.2).
    """
    merged: dict[tuple, dict] = {}
    for ln in lines:
        cz = ln.get("customizations") or {}
        key = (
            str(ln["item_ref"]),
            tuple((v.get("groupId"), str(v.get("variationId"))) for v in cz.get("variants") or []),
            tuple(sorted((a.get("groupId"), str(a.get("choiceId"))) for a in cz.get("addons") or [])),
        )
        if key in merged:
            merged[key]["quantity"] += int(ln["quantity"])
        else:
            merged[key] = {"line": ln, "quantity": int(ln["quantity"])}

    out: list[dict] = []
    item_props = _item_props(live_schema)
    for (ref, variants, addons), entry in merged.items():
        item: dict[str, Any] = {"menu_item_id": ref, "quantity": entry["quantity"]}
        if variants or addons:
            fmt = (entry["line"].get("customizations") or {}).get("format")
            if not item_props:
                raise CustomizationSchemaUnverified(
                    f"'{entry['line']['name']}' has customizations, but the live update_food_cart schema has not "
                    "been verified yet. Run 'Verify tool catalogue' on the Swiggy settings page.",
                    tool="update_food_cart",
                )
            if variants:
                vkey = "variantsV2" if fmt == "variantsV2" else "variants"
                vprops = (item_props.get(vkey) or {}).get("items", {}).get("properties", {})
                g, v = _pick(vprops, _GROUP_KEYS), _pick(vprops, _VARIATION_KEYS)
                if vkey not in item_props or not g or not v:
                    raise CustomizationSchemaUnverified(
                        f"The live Swiggy schema does not describe '{vkey}' for cart items.", tool="update_food_cart"
                    )
                item[vkey] = [{g: gid, v: vid} for gid, vid in variants]
            if addons:
                aprops = (item_props.get("addons") or {}).get("items", {}).get("properties", {})
                g, c = _pick(aprops, _GROUP_KEYS), _pick(aprops, _CHOICE_KEYS)
                if "addons" not in item_props or not g or not c:
                    raise CustomizationSchemaUnverified(
                        "The live Swiggy schema does not describe 'addons' for cart items.", tool="update_food_cart"
                    )
                item["addons"] = [{g: gid, c: cid} for gid, cid in addons]
        out.append(item)
    return out


def normalize_cart(data: dict) -> dict:
    """get_food_cart / update_food_cart payload -> UI shape (money in paise)."""
    inner = data.get("data") or {}
    pricing = inner.get("pricing") or {}
    offers = inner.get("offers") or {}
    coupon_discount = rupees_to_paise(offers.get("coupon_discount") or pricing.get("coupon_discount"))
    return {
        "source": "swiggy",
        "cartId": inner.get("cart_id"),
        "restaurant": inner.get("restaurant"),
        "items": [
            {
                "menuItemId": str(it.get("menu_item_id")),
                "name": it.get("name"),
                "quantity": it.get("quantity"),
                "isVeg": it.get("is_veg"),
                "inStock": it.get("in_stock"),
                "subtotal": rupees_to_paise(it.get("subtotal")),
                "total": rupees_to_paise(it.get("total")),
                "finalPrice": rupees_to_paise(it.get("final_price")),
                "variants": it.get("variants") or [],
                "addons": it.get("addons") or [],
                "validAddons": it.get("valid_addons") or [],
            }
            for it in inner.get("items") or []
        ],
        "itemCount": inner.get("item_count"),
        "pricing": {
            "itemTotal": rupees_to_paise(pricing.get("item_total")),
            "deliveryCharge": rupees_to_paise(pricing.get("delivery_charge", pricing.get("delivery_fee"))),
            "deliveryChargeStrikeoff": rupees_to_paise(pricing.get("delivery_charge_strikeoff")),
            "taxesAndCharges": rupees_to_paise(pricing.get("taxes_and_charges", pricing.get("taxes"))),
            "packagingFee": rupees_to_paise(pricing.get("packaging_fee")),
            "toPay": rupees_to_paise(pricing.get("to_pay")),
        },
        # Applied ONLY when discount > 0 (get_food_cart COUPON NOTE)
        "coupon": {
            "code": offers.get("coupon_applied"),
            "discount": coupon_discount,
            "applied": bool(offers.get("coupon_applied")) and coupon_discount > 0,
        },
        "freeDeliveryApplied": offers.get("free_delivery_applied"),
        "modifierIssue": inner.get("modifier_issue"),
        "addressId": data.get("addressId"),
        "availablePaymentMethods": data.get("availablePaymentMethods"),
        "statusMessage": data.get("statusMessage") or data.get("message"),
    }


def compare_cart(expected: list[dict], actual: dict) -> list[dict]:
    """Differences between CampusBite's expected lines and the real Swiggy cart."""
    exp: dict[str, dict] = {}
    for ln in expected:
        e = exp.setdefault(str(ln["item_ref"]), {"name": ln["name"], "quantity": 0, "amount": 0})
        e["quantity"] += int(ln["quantity"])
        e["amount"] += int(ln["unit_price_paise"]) * int(ln["quantity"])
    act: dict[str, dict] = {}
    for it in actual.get("items") or []:
        a = act.setdefault(it["menuItemId"], {"name": it["name"], "quantity": 0, "amount": 0, "inStock": True})
        a["quantity"] += int(it.get("quantity") or 0)
        a["amount"] += int(it.get("total") or 0)
        if it.get("inStock") is False:
            a["inStock"] = False
    diffs: list[dict] = []
    for ref, e in exp.items():
        a = act.get(ref)
        if a is None:
            diffs.append({"type": "missing", "itemRef": ref, "name": e["name"], "expectedQuantity": e["quantity"],
                          "message": f"'{e['name']}' is not in the Swiggy cart (unavailable or rejected)."})
            continue
        if a["quantity"] != e["quantity"]:
            diffs.append({"type": "quantity", "itemRef": ref, "name": e["name"], "expectedQuantity": e["quantity"],
                          "actualQuantity": a["quantity"], "message": f"Quantity of '{e['name']}' differs."})
        if a["amount"] != e["amount"]:
            diffs.append({"type": "price", "itemRef": ref, "name": e["name"], "expectedAmount": e["amount"],
                          "actualAmount": a["amount"], "message": f"Price of '{e['name']}' changed on Swiggy."})
        if not a["inStock"]:
            diffs.append({"type": "out_of_stock", "itemRef": ref, "name": e["name"], "message": f"'{e['name']}' is out of stock."})
    for ref, a in act.items():
        if ref not in exp:
            diffs.append({"type": "unexpected", "itemRef": ref, "name": a["name"], "actualQuantity": a["quantity"],
                          "message": f"'{a['name']}' is in the Swiggy cart but not in this order."})
    return diffs


async def get_cart(tools: FoodTools, address_id: str, restaurant_name: str | None = None) -> dict:
    return normalize_cart(await tools.get_food_cart(address_id, restaurant_name))


async def push_cart(
    tools: FoodTools, *, restaurant_id: str, restaurant_name: str, address_id: str, lines: list[dict],
    allow_replace_other_restaurant: bool,
) -> dict:
    """Set the Swiggy cart to exactly ``lines``. Checks the current cart first:
    a different restaurant's cart is only replaced with explicit permission."""
    current = await get_cart(tools, address_id)
    cur_rest = (current.get("restaurant") or {}).get("id")
    if current["items"] and cur_rest and str(cur_rest) != str(restaurant_id) and not allow_replace_other_restaurant:
        return {"needsConfirmation": True, "currentCart": current}
    live_schema = (tools.catalogue or {}).get("update_food_cart", {}).get("inputSchema") if tools.catalogue else None
    cart_items = build_cart_items(lines, live_schema)
    await tools.update_food_cart(restaurant_id, cart_items, address_id=address_id, restaurant_name=restaurant_name)
    # update_food_cart renders nothing - always re-read the real cart (docs)
    return {"needsConfirmation": False, "cart": await get_cart(tools, address_id, restaurant_name)}


async def list_coupons(tools: FoodTools, restaurant_id: str, address_id: str) -> dict:
    data = await tools.fetch_food_coupons(restaurant_id, address_id)
    return {
        "sections": data.get("coupon_sections") or [],
        "summary": data.get("summary") or {},
        "statusMessage": data.get("status_message"),
    }


async def apply_coupon(tools: FoodTools, code: str, address_id: str, cart_id: str | None) -> dict:
    data = await tools.apply_food_coupon(code, address_id, cart_id)
    inner = data.get("data") or {}
    offers = inner.get("offers") or {}
    discount = rupees_to_paise(offers.get("coupon_discount") or (inner.get("pricing") or {}).get("coupon_discount"))
    return {
        "applied": bool(offers.get("coupon_applied")) and discount > 0,
        "code": offers.get("coupon_applied"),
        "discount": discount,
        "message": data.get("statusMessage") or inner.get("result"),
    }
