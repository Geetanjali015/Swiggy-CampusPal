"""Restaurant / menu discovery for both sources. ``source=demo`` serves the
labelled sample catalogue; ``source=swiggy`` calls the official MCP tools with
the signed-in user's Swiggy session. There is never a silent fallback."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.api.common import require_demo_catalogue
from app.api.deps import get_current_user
from app.api.swiggy_common import address_for, swiggy_tools
from app.db.session import get_db
from app.integrations.swiggy_mcp import food_service
from app.models import Order, Squad, SquadMember, User
from app.schemas import order_dict
from app.services import catalog
from app.services.cache import cached
from app.services.squads import squad_summary

router = APIRouter(prefix="/api", tags=["discovery"])

# The sample catalogue is public and identical for every user; "open now" is
# computed per request time, so entries are kept short.
CATALOG_TTL = 60

CATEGORIES = [
    {"key": "biryani", "label": "Biryani"},
    {"key": "pizza", "label": "Pizza"},
    {"key": "burger", "label": "Burgers"},
    {"key": "rolls", "label": "Rolls"},
    {"key": "south indian", "label": "South Indian"},
    {"key": "chinese", "label": "Chinese"},
    {"key": "thali", "label": "Thali"},
    {"key": "desserts", "label": "Desserts"},
]


@router.get("/home")
def home(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    squads = db.scalars(
        select(Squad)
        .join(SquadMember, SquadMember.squad_id == Squad.id)
        .where(SquadMember.user_id == user.id, SquadMember.status == "active",
               Squad.status.in_(["open", "locked", "ordering", "ordered"]))
        .order_by(Squad.created_at.desc())
        .limit(3)
    ).unique()
    orders = db.scalars(select(Order).where(Order.user_id == user.id).order_by(Order.id.desc()).limit(4))
    campus_id = user.campus_id
    rests = cached("catalog", f"restaurants:campus:{campus_id}", CATALOG_TTL,
                   lambda: catalog.search_restaurants(db, campus_id=campus_id))
    return {
        "categories": CATEGORIES,
        "offers": [r for r in rests if r["offer"]][:6],
        "restaurants": rests,
        "popularDishes": cached("catalog", f"dishes:popular:{campus_id}", CATALOG_TTL,
                                 lambda: catalog.popular_dishes(db, campus_id=campus_id)),
        "activeSquads": [squad_summary(db, s, user.id) for s in squads],
        "recentOrders": [order_dict(o) for o in orders],
        "source": "demo",
    }


@router.get("/restaurants")
async def restaurants(
    source: str = Query("demo", pattern="^(demo|swiggy)$"),
    q: str | None = None,
    veg: bool | None = None,
    min_rating: float | None = None,
    max_delivery: int | None = None,
    max_cost_for_two: int | None = None,
    offers_only: bool = False,
    open_only: bool = False,
    cuisine: str | None = None,
    sort: str | None = None,
    offset: int | None = None,
    filters: list[str] | None = Query(None),
    sort_key: str | None = None,
    address_id: str | None = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if source == "demo":
        require_demo_catalogue()

        def load():
            return catalog.search_restaurants(
                db, q, campus_id=user.campus_id, veg=veg, min_rating=min_rating, max_delivery=max_delivery, max_cost_for_two=max_cost_for_two,
                offers_only=offers_only, open_only=open_only, cuisine=cuisine, sort=sort)

        # Sync DB work runs in the threadpool so it never blocks the event loop.
        # Free-text searches aren't cached (unbounded key space).
        key = f"restaurants:campus:{user.campus_id}:{veg}:{min_rating}:{max_delivery}:{max_cost_for_two}:{offers_only}:{open_only}:{cuisine}:{sort}"
        rows = await run_in_threadpool(load if q else (lambda: cached("catalog", key, CATALOG_TTL, load)))
        return {"source": "demo", "restaurants": rows, "dishes": []}
    if not q:
        raise HTTPException(422, "Swiggy search needs a query (restaurant name, dish or cuisine)")
    tools = swiggy_tools(db, user)
    addr = address_for(db, user, address_id)
    return await food_service.search_restaurants(tools, q, addr, offset=offset, filters=filters, sort_key=sort_key)


@router.get("/restaurants/{source}/{restaurant_id}/menu")
async def restaurant_menu(
    source: str,
    restaurant_id: str,
    page: int = 1,
    squad_id: int | None = None,
    address_id: str | None = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if source == "demo":
        require_demo_catalogue()
        try:
            rid = int(restaurant_id)
        except ValueError:
            raise HTTPException(404, "Restaurant not found") from None
        m = await run_in_threadpool(cached, "catalog", f"menu:{rid}", CATALOG_TTL, lambda: catalog.menu(db, rid))
        if m is None:
            raise HTTPException(404, "Restaurant not found")
        return m
    if source != "swiggy":
        raise HTTPException(404, "Unknown source")
    tools, addr = _swiggy_context(db, user, squad_id, address_id)
    return await food_service.get_menu(tools, restaurant_id, addr, page=page)


@router.get("/dishes/search")
async def dish_search(
    q: str = Query(min_length=1),
    source: str = Query("demo", pattern="^(demo|swiggy)$"),
    veg: bool = False,
    restaurant_id: str | None = None,
    offset: int | None = None,
    squad_id: int | None = None,
    address_id: str | None = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if source == "demo":
        require_demo_catalogue()
        rid = int(restaurant_id) if restaurant_id and restaurant_id.isdigit() else None
        items = await run_in_threadpool(catalog.search_dishes, db, q, veg, rid)
        return {"source": "demo", "items": items, "hasMore": False}
    tools, addr = _swiggy_context(db, user, squad_id, address_id)
    return await food_service.search_dishes(tools, q, addr, restaurant_id=restaurant_id, veg_only=veg, offset=offset)


@router.get("/items/{source}/{restaurant_id}/{item_id}")
async def item_details(
    source: str,
    restaurant_id: str,
    item_id: str,
    name: str | None = None,
    squad_id: int | None = None,
    address_id: str | None = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Full customization details. For Swiggy this uses search_menu scoped to
    the restaurant, as the get_restaurant_menu docs instruct."""
    if source == "demo":
        require_demo_catalogue()
        it = catalog.get_item(db, restaurant_id, item_id)
        if it is None:
            raise HTTPException(404, "Item not found")
        return it
    if not name:
        raise HTTPException(422, "Item name is required to look up Swiggy customizations")
    tools, addr = _swiggy_context(db, user, squad_id, address_id)
    return await food_service.fetch_item_details(tools, restaurant_id, item_id, name, addr)


def _swiggy_context(db: Session, user: User, squad_id: int | None, address_id: str | None):
    """Inside a Swiggy squad, members browse through the organizer's connection
    (read-only tools only) at the squad's delivery address."""
    if squad_id:
        from app.services.squads import require_member

        squad, _ = require_member(db, squad_id, user)
        if squad.restaurant_source != "swiggy" or not squad.swiggy_address_id:
            raise HTTPException(409, "This squad is not linked to a Swiggy address")
        return swiggy_tools(db, squad.organizer), squad.swiggy_address_id
    return swiggy_tools(db, user), address_for(db, user, address_id)
