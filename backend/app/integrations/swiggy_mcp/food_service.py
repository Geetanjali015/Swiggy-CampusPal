"""Discovery: normalises search_restaurants / get_restaurant_menu / search_menu
responses into CampusBite's UI shape, and prices/validates customization
selections strictly against what the menu returned."""

from __future__ import annotations

from typing import Any

from app.integrations.swiggy_mcp.exceptions import SwiggyDomainError
from app.integrations.swiggy_mcp.tools import FoodTools
from app.services.allocation import rupees_to_paise


def _p(v: Any) -> int | None:
    return None if v is None else rupees_to_paise(v)


def normalize_restaurant(r: dict) -> dict:
    return {
        "source": "swiggy",
        "id": str(r.get("id")) if r.get("id") is not None else None,
        "name": r.get("name"),
        "imageUrl": r.get("imageUrl"),
        "cuisines": r.get("cuisines") or [],
        "rating": r.get("avgRating"),
        "ratingCount": r.get("totalRatings"),
        "deliveryMinutes": r.get("deliveryTimeMinutes"),
        "deliveryTimeRange": r.get("deliveryTimeRange"),
        "costForTwo": r.get("costForTwo"),
        "area": r.get("areaName"),
        "distanceKm": r.get("distanceKm"),
        "isVeg": r.get("veg"),
        "offer": r.get("offer"),
        "availability": r.get("availabilityStatus"),
        "nextOpenTime": r.get("nextOpenTime"),
    }


def normalize_customizations(item: dict) -> dict:
    variants_v2 = [
        {
            "groupId": g.get("groupId"),
            "name": g.get("name"),
            "variations": [
                {
                    "id": v.get("id"),
                    "name": v.get("name"),
                    "price": _p(v.get("price")),
                    "inStock": v.get("inStock"),
                    "default": v.get("default"),
                    "dependsOn": v.get("dependsOn"),
                }
                for v in g.get("variations") or []
            ],
        }
        for g in item.get("variantsV2") or []
    ]
    variations = [
        {
            "id": v.get("id"),
            "groupId": v.get("groupId"),
            "name": v.get("name"),
            "price": _p(v.get("price")),
            "isVeg": v.get("isVeg"),
            "inStock": v.get("inStock"),
            "default": v.get("default"),
        }
        for v in item.get("variations") or []
    ]
    addons = [
        {
            "groupId": g.get("groupId"),
            "groupName": g.get("groupName"),
            "minAddons": g.get("minAddons"),
            "maxAddons": g.get("maxAddons"),
            "maxFreeAddons": g.get("maxFreeAddons"),
            "choices": [{"id": c.get("id"), "name": c.get("name"), "price": _p(c.get("price"))} for c in g.get("choices") or []],
        }
        for g in item.get("addons") or []
    ]
    fmt = "variantsV2" if variants_v2 else ("variations" if variations else None)
    return {"format": fmt, "variantsV2": variants_v2, "variations": variations, "addons": addons}


def normalize_menu_item(i: dict, restaurant_id: str | None = None, restaurant_name: str | None = None) -> dict:
    in_stock = i.get("inStock")
    return {
        "source": "swiggy",
        "id": str(i.get("menu_item_id") or i.get("id")),
        "restaurantId": str(i.get("restaurant_id") or i.get("restaurantId") or restaurant_id or ""),
        "restaurantName": i.get("restaurant_name") or i.get("restaurantName") or restaurant_name,
        "name": i.get("name"),
        "description": i.get("description"),
        "price": _p(i.get("price")),
        "isVeg": i.get("isVeg"),
        "isBestseller": i.get("isBestseller"),
        "imageUrl": i.get("imageUrl"),
        "inStock": bool(in_stock) if in_stock is not None else True,
        "rating": i.get("rating"),
        "hasVariants": i.get("hasVariants"),
        "hasAddons": i.get("hasAddons"),
        "priceModel": i.get("priceModel"),
        "customizations": normalize_customizations(i),
        # Browse-view items do not carry customization details (docs): the UI
        # must fetch them through search_menu before adding to cart.
        "customizationsLoaded": bool(i.get("variantsV2") or i.get("variations") or i.get("addons"))
        or not (i.get("hasVariants") or i.get("hasAddons")),
    }


def _normalize_category(c: dict, restaurant_id: str) -> dict:
    if "subcategories" in c:
        return {
            "title": c.get("title"),
            "id": c.get("categoryId"),
            "items": [],
            "subcategories": [_normalize_category(s, restaurant_id) for s in c.get("subcategories") or []],
            "totalSubcategories": c.get("totalSubcategories"),
        }
    return {
        "title": c.get("title"),
        "id": c.get("categoryId"),
        "items": [normalize_menu_item(i, restaurant_id) for i in c.get("items") or []],
        "subcategories": [],
        "totalItems": c.get("totalItems"),
        "hasMoreItems": c.get("hasMoreItems"),
    }


async def search_restaurants(tools: FoodTools, query: str, address_id: str, **kw: Any) -> dict:
    data = await tools.search_restaurants(query, address_id=address_id, **kw)
    return {
        "source": "swiggy",
        "query": data.get("query", query),
        "restaurants": [normalize_restaurant(r) for r in data.get("restaurants") or []],
        "dishes": [
            {
                "id": d.get("id"),
                "name": d.get("name"),
                "price": _p(d.get("price")),
                "isVeg": d.get("isVeg"),
                "imageUrl": d.get("imageUrl"),
                "restaurantId": d.get("restaurantId"),
                "restaurantName": d.get("restaurantName"),
                "inStock": d.get("inStock"),
            }
            for d in data.get("dishes") or []
        ],
        "nextOffset": data.get("nextOffset"),
        "hasMore": data.get("hasMore"),
        # echoed verbatim - never invented (search_restaurants docs)
        "availableFilters": data.get("availableFilters"),
        "sorts": data.get("sorts"),
    }


async def get_menu(tools: FoodTools, restaurant_id: str, address_id: str, page: int = 1) -> dict:
    data = await tools.get_restaurant_menu(restaurant_id, address_id=address_id, page=page, page_size=8)
    r = data.get("restaurant") or {}
    return {
        "source": "swiggy",
        "restaurant": {
            "source": "swiggy",
            "id": str(r.get("id") or restaurant_id),
            "name": r.get("name"),
            "imageUrl": r.get("imageUrl"),
            "cuisines": r.get("cuisines") or [],
            "rating": r.get("avgRating"),
            "ratingCount": r.get("totalRatingsString"),
            "deliveryMinutes": r.get("deliveryTime"),
            "deliveryTimeRange": r.get("slaString"),
            "costForTwo": r.get("costForTwoMessage"),
            "area": r.get("areaName"),
            "availability": "OPEN" if r.get("isOpen") else ("CLOSED" if r.get("isOpen") is False else None),
        },
        "categories": [_normalize_category(c, restaurant_id) for c in data.get("categories") or []],
        "page": data.get("page", page),
        "hasMore": data.get("hasMore", False),
        "totalCategories": data.get("totalCategories"),
    }


async def search_dishes(
    tools: FoodTools, query: str, address_id: str, restaurant_id: str | None = None,
    veg_only: bool = False, offset: int | None = None,
) -> dict:
    data = await tools.search_menu(query, address_id=address_id, restaurant_id=restaurant_id, veg_only=veg_only, offset=offset)
    return {
        "source": "swiggy",
        "items": [normalize_menu_item(i, restaurant_id) for i in data.get("items") or []],
        "hasMore": data.get("hasMore"),
        "nextOffset": data.get("nextOffset"),
        "totalItems": data.get("totalItems"),
    }


async def fetch_item_details(tools: FoodTools, restaurant_id: str, item_id: str, item_name: str, address_id: str) -> dict:
    """Authoritative item (with full customizations) via scoped search_menu."""
    offset = None
    for _ in range(3):
        res = await search_dishes(tools, item_name, address_id, restaurant_id=restaurant_id, offset=offset)
        for it in res["items"]:
            if it["id"] == str(item_id):
                return it
        if not res.get("hasMore") or res.get("nextOffset") is None:
            break
        offset = res["nextOffset"]
    raise SwiggyDomainError(f"'{item_name}' is no longer available on this restaurant's menu.", tool="search_menu")


# ------------------------------------------------------------ customization pricing


class SelectionError(ValueError):
    pass


def price_selection(item: dict, selection: dict | None) -> tuple[int, dict]:
    """Validate a selection against the item's returned customizations and
    compute the unit price (paise). Returns (unit_price, canonical_selection).

    selection: {"variants": [{"groupId", "variationId"}], "addons": [{"groupId", "choiceId"}]}
    """
    selection = selection or {}
    cz = item.get("customizations") or {}
    fmt = cz.get("format")
    base = item.get("price")
    if base is None:
        raise SelectionError("This item has no price in the menu response; it cannot be added.")
    unit = int(base)
    chosen_variants: list[dict] = []
    picked = {(v.get("groupId"), str(v.get("variationId"))) for v in selection.get("variants") or []}

    if fmt == "variantsV2":
        groups = cz.get("variantsV2") or []
        for g in groups:
            options = {str(v["id"]): v for v in g["variations"]}
            sel = [vid for (gid, vid) in picked if gid == g["groupId"] and vid in options]
            if len(sel) != 1:
                raise SelectionError(f"Choose one option for '{g['name']}'.")
            v = options[sel[0]]
            if v.get("inStock") == 0:
                raise SelectionError(f"'{v['name']}' is out of stock.")
            chosen_variants.append({"groupId": g["groupId"], "variationId": v["id"], "name": v["name"], "price": v.get("price") or 0})
        known = {(g["groupId"], str(v["id"])) for g in groups for v in g["variations"]}
        if not picked <= known:
            raise SelectionError("Selection contains a variant that is not on the menu.")
        # dependsOn pairs must match the selection
        sel_ids = {(c["groupId"], str(c["variationId"])) for c in chosen_variants}
        for g in groups:
            for v in g["variations"]:
                dep = v.get("dependsOn")
                if dep and (g["groupId"], str(v["id"])) in sel_ids and (dep["groupId"], str(dep["variationId"])) not in sel_ids:
                    raise SelectionError(f"'{v['name']}' is only available with a different option.")
    elif fmt == "variations":
        options = {str(v["id"]): v for v in cz.get("variations") or []}
        if picked:
            if len(picked) != 1 or next(iter(picked))[1] not in options:
                raise SelectionError("Selection contains a variant that is not on the menu.")
            v = options[next(iter(picked))[1]]
            chosen_variants.append({"groupId": v.get("groupId"), "variationId": v["id"], "name": v["name"], "price": v.get("price") or 0})
        elif options:
            raise SelectionError("Choose a variant.")
    elif picked:
        raise SelectionError("This item has no variants.")

    variant_total = sum(int(v["price"] or 0) for v in chosen_variants)
    if item.get("priceModel") == "combination" and chosen_variants:
        # combination: the selected variant combination sets the price
        combo = [v for v in chosen_variants if v["price"]]
        unit = int(combo[-1]["price"]) if combo else unit
    else:
        unit += variant_total

    chosen_addons: list[dict] = []
    groups = {g["groupId"]: g for g in cz.get("addons") or []}
    by_group: dict[str, list] = {}
    for a in selection.get("addons") or []:
        g = groups.get(a.get("groupId"))
        if g is None:
            raise SelectionError("Selection contains an add-on that is not on the menu.")
        choice = next((c for c in g["choices"] if str(c["id"]) == str(a.get("choiceId"))), None)
        if choice is None:
            raise SelectionError("Selection contains an add-on that is not on the menu.")
        by_group.setdefault(g["groupId"], []).append(choice)
    for gid, g in groups.items():
        n = len(by_group.get(gid, []))
        if g.get("minAddons") and n < g["minAddons"]:
            raise SelectionError(f"Pick at least {g['minAddons']} in '{g['groupName']}'.")
        if g.get("maxAddons") and g["maxAddons"] > 0 and n > g["maxAddons"]:
            raise SelectionError(f"Pick at most {g['maxAddons']} in '{g['groupName']}'.")
        for c in by_group.get(gid, []):
            chosen_addons.append({"groupId": gid, "choiceId": c["id"], "name": c["name"], "price": c.get("price") or 0})
            unit += int(c.get("price") or 0)

    canonical = {"format": fmt if chosen_variants else None, "variants": chosen_variants, "addons": chosen_addons}
    return unit, canonical


def describe_selection(sel: dict | None) -> str:
    if not sel:
        return ""
    parts = [v["name"] for v in sel.get("variants") or []] + [a["name"] for a in sel.get("addons") or []]
    return ", ".join(parts)
