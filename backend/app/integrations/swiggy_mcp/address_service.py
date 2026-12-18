"""Swiggy saved addresses (get_addresses / create_address / delete_address)."""

from __future__ import annotations

from app.integrations.swiggy_mcp.tools import FoodTools


async def list_addresses(tools: FoodTools, page: int = 1, selected: str | None = None) -> dict:
    data = await tools.get_addresses(page=page, selected_address_id=selected)
    pagination = data.get("pagination") or {}
    resolution = data.get("resolution") or {}
    addresses = data.get("addresses") or []
    # With several unconfirmed ranked addresses the user must choose (docs).
    must_choose = resolution.get("resolutionSource") == "ranked_saved_address" and len(addresses) > 1
    return {
        "addresses": [
            {
                "id": a.get("id"),
                "addressLine": a.get("addressLine"),
                "phoneNumber": a.get("phoneNumber"),
                "category": a.get("addressCategory"),
                "tag": a.get("addressTag"),
            }
            for a in addresses
        ],
        "pagination": pagination,
        "suggestedAddressId": resolution.get("defaultAddressId"),
        "resolutionSource": resolution.get("resolutionSource"),
        "mustChoose": must_choose or bool(resolution.get("needsUserClarification")),
        "noAddresses": pagination.get("total") == 0,
    }


async def create_address(tools: FoodTools, fields: dict, *, confirmed: bool) -> dict:
    data = await tools.create_address(confirmed=confirmed, **fields)
    return {"addressId": data.get("addressId")}


async def delete_address(tools: FoodTools, address_id: str, *, confirmed: bool) -> dict:
    data = await tools.delete_address(address_id, confirmed=confirmed)
    return {"statusCode": data.get("statusCode"), "statusMessage": data.get("statusMessage")}
