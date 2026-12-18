"""Swiggy account connection (OAuth 2.1 + PKCE), live catalogue verification,
addresses, cart utilities, order history and error reporting."""

from __future__ import annotations

import logging
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.api.swiggy_common import address_for, swiggy_tools
from app.core.config import get_settings
from app.core.time import utcnow
from app.db.session import get_db
from app.integrations.swiggy_mcp import address_service, auth, cart_service, tracking_service
from app.integrations.swiggy_mcp.client import SwiggyMcpClient
from app.integrations.swiggy_mcp.exceptions import SwiggyError
from app.integrations.swiggy_mcp.tool_registry import (
    AUDIT_DATE,
    REGISTRY,
    LiveCatalogue,
    compare_with_live,
)
from app.integrations.swiggy_mcp.tools import get_transport
from app.models import User
from app.schemas import iso

router = APIRouter(prefix="/api/swiggy", tags=["swiggy"])
log = logging.getLogger("campusbite.swiggy")


@router.get("/status")
def status(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    s = get_settings()
    conn = auth.get_connection(db, user.id)
    catalogue = conn.catalogue if conn else None
    comparison = compare_with_live(LiveCatalogue(catalogue)) if catalogue else None
    return {
        "enabled": s.swiggy_enabled,
        "environment": s.swiggy_environment,
        "endpoint": s.swiggy_mcp_endpoint,
        "connected": bool(conn and conn.status == "connected"),
        "needsReauth": bool(conn and conn.status == "needs_reauth"),
        "connectedAt": iso(conn.connected_at) if conn else None,
        "expiresAt": iso(conn.expires_at) if conn else None,
        "lastError": conn.last_error if conn else None,
        "defaultAddress": {"id": conn.default_address_id, "label": conn.default_address_label}
        if conn and conn.default_address_id else None,
        "catalogueCheckedAt": iso(conn.catalogue_checked_at) if conn else None,
        "catalogueComparison": comparison,
        "orderCapRupees": s.swiggy_order_cap_rupees,
        "auditDate": AUDIT_DATE,
        "tools": [
            {"name": t.name, "category": t.category.value, "mutating": t.mutating, "docUrl": t.doc_url, "purpose": t.purpose,
             "advertised": (t.name in catalogue) if catalogue is not None else None}
            for t in REGISTRY.values()
        ],
    }


class ConnectIn(BaseModel):
    return_to: str | None = Field(default="/settings/swiggy", max_length=200)


@router.post("/connect")
async def connect(body: ConnectIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not get_settings().swiggy_enabled:
        raise HTTPException(503, "Swiggy integration is disabled on this server")
    return_to = body.return_to if (body.return_to or "").startswith("/") else "/settings/swiggy"
    url = await auth.start_authorization(db, user.id, return_to)
    return {"authorizeUrl": url}


@router.get("/oauth/callback")
async def oauth_callback(code: str | None = None, state: str | None = None, error: str | None = None,
                         error_description: str | None = None, db: Session = Depends(get_db)):
    """Browser lands here from Swiggy. Tokens are stored server-side only."""
    front = get_settings().frontend_url.rstrip("/")
    if error or not code or not state:
        msg = quote(error_description or error or "Swiggy sign-in was cancelled")
        return RedirectResponse(f"{front}/settings/swiggy?error={msg}")
    try:
        user_id, return_to = await auth.handle_callback(db, code, state)
    except SwiggyError as exc:
        return RedirectResponse(f"{front}/settings/swiggy?error={quote(exc.message)}")
    # Verify the live tool catalogue immediately (best effort).
    try:
        await _verify_catalogue(db, user_id)
    except SwiggyError as exc:
        log.warning("Catalogue verification after connect failed: %s", exc)
    return RedirectResponse(f"{front}{return_to or '/settings/swiggy'}?connected=1")


@router.post("/disconnect")
async def disconnect(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    await auth.disconnect(db, user.id)
    return {"ok": True}


async def _verify_catalogue(db: Session, user_id: int) -> dict:
    async def token_provider(uid: int, force: bool) -> str:
        return await auth.get_access_token(db, uid, force_refresh=force)

    client = SwiggyMcpClient(get_transport(), token_provider)
    tools = await client.list_tools(user_id)
    catalogue = {t["name"]: {"inputSchema": t.get("inputSchema"), "description": (t.get("description") or "")[:500]}
                 for t in tools if t.get("name")}
    conn = auth.get_connection(db, user_id)
    conn.catalogue = catalogue
    conn.catalogue_checked_at = utcnow()
    db.commit()
    return compare_with_live(LiveCatalogue(catalogue))


@router.post("/catalogue/verify")
async def verify_catalogue(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    swiggy_tools(db, user)
    return await _verify_catalogue(db, user.id)


# --------------------------------------------------------------- addresses


@router.get("/addresses")
async def addresses(page: int = 1, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    conn = auth.get_connection(db, user.id)
    res = await address_service.list_addresses(swiggy_tools(db, user), page,
                                               selected=conn.default_address_id if conn else None)
    res["selectedAddressId"] = conn.default_address_id if conn else None
    return res


class SelectAddressIn(BaseModel):
    address_id: str
    label: str | None = Field(default=None, max_length=300)


@router.post("/addresses/select")
def select_address(body: SelectAddressIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    conn = auth.get_connection(db, user.id)
    if conn is None:
        raise HTTPException(409, "Connect Swiggy first")
    conn.default_address_id, conn.default_address_label = body.address_id, body.label
    db.commit()
    return {"ok": True}


class AddressIn(BaseModel):
    fullAddress: str = Field(min_length=10, max_length=400)
    addressLine: str = Field(min_length=2, max_length=200)
    addressLine2: str = Field(default="", max_length=200)
    locality: str | None = Field(default=None, max_length=120)
    city: str = Field(min_length=2, max_length=80)
    postalCode: str = Field(pattern=r"^\d{6}$")
    addressCategory: str = Field(pattern="^(HOME|WORK|OFFICE|FRIENDS_AND_FAMILY|OTHER)$")
    addressTag: str | None = Field(default=None, max_length=60)
    userName: str = Field(min_length=2, max_length=120)
    userPhone: str = Field(pattern=r"^\d{10}$")
    receiverName: str | None = Field(default=None, max_length=120)
    receiverPhone: str | None = Field(default=None, pattern=r"^\d{10}$")
    confirm: bool = False


@router.post("/addresses")
async def create_address(body: AddressIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not body.confirm:
        raise HTTPException(428, "Confirm the address before saving it to your Swiggy account")
    fields = body.model_dump(exclude={"confirm"}, exclude_none=True)
    return await address_service.create_address(swiggy_tools(db, user), fields, confirmed=True)


class DeleteIn(BaseModel):
    confirm: bool = False


@router.post("/addresses/{address_id}/delete")
async def delete_address(address_id: str, body: DeleteIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not body.confirm:
        raise HTTPException(428, "Deleting a Swiggy address is permanent; confirm first")
    res = await address_service.delete_address(swiggy_tools(db, user), address_id, confirmed=True)
    conn = auth.get_connection(db, user.id)
    if conn and conn.default_address_id == address_id:
        conn.default_address_id = conn.default_address_label = None
        db.commit()
    return res


# -------------------------------------------------------------------- cart


@router.get("/cart")
async def live_cart(address_id: str | None = None, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return await cart_service.get_cart(swiggy_tools(db, user), address_for(db, user, address_id))


class FlushIn(BaseModel):
    confirm: bool = False


@router.post("/cart/flush")
async def flush(body: FlushIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not body.confirm:
        raise HTTPException(428, "Confirm before emptying your Swiggy cart")
    tools = swiggy_tools(db, user)
    data = await tools.flush_food_cart(confirmed=True)
    return {"ok": True, "message": data.get("statusMessage") or data.get("message")}


@router.get("/coupons")
async def coupons(restaurant_id: str, address_id: str | None = None, user: User = Depends(get_current_user),
                  db: Session = Depends(get_db)):
    return await cart_service.list_coupons(swiggy_tools(db, user), restaurant_id, address_for(db, user, address_id))


class CouponIn(BaseModel):
    code: str = Field(min_length=1, max_length=40)
    address_id: str | None = None
    cart_id: str | None = None


@router.post("/coupons/apply")
async def apply_coupon(body: CouponIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return await cart_service.apply_coupon(swiggy_tools(db, user), body.code, address_for(db, user, body.address_id), body.cart_id)


# ------------------------------------------------------------------ orders


@router.get("/orders")
async def swiggy_orders(active_only: bool = False, address_id: str | None = None, user: User = Depends(get_current_user),
                        db: Session = Depends(get_db)):
    return await tracking_service.order_history(swiggy_tools(db, user), address_for(db, user, address_id), active_only)


@router.get("/orders/{order_id}")
async def swiggy_order_details(order_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return await tracking_service.order_details(swiggy_tools(db, user), order_id)


# ------------------------------------------------------------------ support


class ReportIn(BaseModel):
    tool: str
    error_message: str = Field(max_length=500)
    flow_description: str | None = Field(default=None, max_length=300)
    tool_context: dict | None = None
    user_notes: str | None = Field(default=None, max_length=500)


@router.post("/report-error")
async def report_error(body: ReportIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Returns Swiggy's pre-filled mailto: link + summary. Nothing is sent until the user opens the link."""
    data = await swiggy_tools(db, user).report_error(
        body.tool, body.error_message, flow_description=body.flow_description, tool_context=body.tool_context,
        user_notes=body.user_notes,
    )
    return {"reportLink": data.get("reportLink"), "supportEmail": data.get("supportEmail"), "summary": data.get("summary")}
