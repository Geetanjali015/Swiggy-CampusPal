from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.integrations.swiggy_mcp import auth
from app.integrations.swiggy_mcp.exceptions import SwiggyNotConnected
from app.integrations.swiggy_mcp.tools import FoodTools
from app.models import User


def swiggy_tools(db: Session, user: User) -> FoodTools:
    return FoodTools.for_user(db, user.id)


def address_for(db: Session, user: User, address_id: str | None) -> str:
    """Use an explicitly chosen address, else the one the user selected in settings.
    Never auto-picks among several saved addresses."""
    if address_id:
        return address_id
    conn = auth.get_connection(db, user.id)
    if conn is None:
        raise SwiggyNotConnected("Connect your Swiggy account first.")
    if not conn.default_address_id:
        raise HTTPException(409, "Choose a Swiggy delivery address first (Swiggy settings → Addresses).")
    return conn.default_address_id
