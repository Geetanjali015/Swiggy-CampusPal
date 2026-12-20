"""Demo catalogue queries, normalised to the same shape as live Swiggy results
(``source: "demo"``) so the UI renders both, always labelled by source."""

from __future__ import annotations

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models import MenuItem, Restaurant
from app.services.allocation import rupees_to_paise


def demo_customizations(raw: dict | None) -> dict:
    raw = raw or {}
    v2 = [
        {
            "groupId": g["groupId"],
            "name": g["name"],
            "variations": [
                {"id": v["id"], "name": v["name"], "price": rupees_to_paise(v.get("price", 0)), "inStock": 1,
                 "default": v.get("default", 0), "dependsOn": None}
                for v in g["variations"]
            ],
        }
        for g in raw.get("variantsV2") or []
    ]
    addons = [
        {
            "groupId": g["groupId"],
            "groupName": g["groupName"],
            "minAddons": g.get("minAddons", 0),
            "maxAddons": g.get("maxAddons", 0),
            "maxFreeAddons": None,
            "choices": [{"id": c["id"], "name": c["name"], "price": rupees_to_paise(c.get("price", 0))} for c in g["choices"]],
        }
        for g in raw.get("addons") or []
    ]
    return {"format": "variantsV2" if v2 else None, "variantsV2": v2, "variations": [], "addons": addons}


def restaurant_dict(r: Restaurant) -> dict:
    return {
        "source": "demo",
        "id": str(r.id),
        "name": r.name,
        "imageUrl": r.image_url,
        "cuisines": r.cuisines or [],
        "rating": r.rating,
        "ratingCount": r.rating_count,
        "deliveryMinutes": r.delivery_minutes,
        "deliveryTimeRange": f"{r.delivery_minutes}-{r.delivery_minutes + 5} mins",
        "costForTwo": f"₹{r.cost_for_two_paise // 100} for two",
        "costForTwoPaise": r.cost_for_two_paise,
        "area": r.area,
        "distanceKm": None,
        "isVeg": r.is_veg_only,
        "offer": r.offer_text,
        "availability": "OPEN" if r.is_open else "CLOSED",
        "nextOpenTime": None,
    }


def item_dict(i: MenuItem, restaurant: Restaurant | None = None) -> dict:
    cz = demo_customizations(i.customizations)
    return {
        "source": "demo",
        "id": str(i.id),
        "restaurantId": str(i.restaurant_id),
        "restaurantName": restaurant.name if restaurant else None,
        "name": i.name,
        "description": i.description,
        "price": i.price_paise,
        "isVeg": i.is_veg,
        "isBestseller": i.is_bestseller,
        "imageUrl": i.image_url,
        "inStock": i.in_stock,
        "rating": None,
        "hasVariants": bool(cz["variantsV2"]),
        "hasAddons": bool(cz["addons"]),
        "priceModel": "additive" if cz["variantsV2"] else None,
        "serves": i.serves,
        "customizations": cz,
        "customizationsLoaded": True,
    }


def search_restaurants(
    db: Session,
    q: str | None = None,
    *,
    campus_id: int | None = None,
    veg: bool | None = None,
    min_rating: float | None = None,
    max_delivery: int | None = None,
    max_cost_for_two: int | None = None,
    offers_only: bool = False,
    open_only: bool = False,
    cuisine: str | None = None,
    sort: str | None = None,
) -> list[dict]:
    stmt = select(Restaurant)
    if campus_id is not None:
        stmt = stmt.where(Restaurant.campus_id == campus_id)
    if q:
        # Match restaurant name, dish name or cuisine, then apply the filters
        # below to every match (cuisine matches used to bypass them).
        like = f"%{q.lower()}%"
        ql = q.lower()
        dish_rest = select(MenuItem.restaurant_id).where(MenuItem.name.ilike(like))
        cuisine_stmt = select(Restaurant)
        if campus_id is not None:
            cuisine_stmt = cuisine_stmt.where(Restaurant.campus_id == campus_id)
        cuisine_ids = [r.id for r in db.scalars(cuisine_stmt) if any(ql in c.lower() for c in r.cuisines or [])]
        stmt = stmt.where(or_(Restaurant.name.ilike(like), Restaurant.id.in_(dish_rest), Restaurant.id.in_(cuisine_ids)))
    if veg is True:
        stmt = stmt.where(Restaurant.is_veg_only.is_(True))
    elif veg is False:  # explicit non-veg filter
        stmt = stmt.where(Restaurant.is_veg_only.is_not(True))
    if min_rating:
        stmt = stmt.where(Restaurant.rating >= min_rating)
    if max_delivery:
        stmt = stmt.where(Restaurant.delivery_minutes <= max_delivery)
    if max_cost_for_two:
        stmt = stmt.where(Restaurant.cost_for_two_paise <= max_cost_for_two)
    if offers_only:
        stmt = stmt.where(Restaurant.offer_text.is_not(None))
    if open_only:
        stmt = stmt.where(Restaurant.is_open.is_(True))
    rows = list(db.scalars(stmt))
    if cuisine:
        rows = [r for r in rows if any(cuisine.lower() == c.lower() for c in r.cuisines or [])]
    key = {
        "rating": lambda r: -r.rating,
        "delivery": lambda r: r.delivery_minutes,
        "cost_low": lambda r: r.cost_for_two_paise,
        "cost_high": lambda r: -r.cost_for_two_paise,
    }.get(sort or "", lambda r: (not r.is_open, -r.rating))
    return [restaurant_dict(r) for r in sorted(rows, key=key)]


def search_dishes(db: Session, q: str, veg: bool = False, restaurant_id: int | None = None, limit: int = 30) -> list[dict]:
    stmt = select(MenuItem).where(MenuItem.name.ilike(f"%{q}%"))
    if veg:
        stmt = stmt.where(MenuItem.is_veg.is_(True))
    if restaurant_id:
        stmt = stmt.where(MenuItem.restaurant_id == restaurant_id)
    items = list(db.scalars(stmt.limit(limit)))
    rests = {r.id: r for r in db.scalars(select(Restaurant).where(Restaurant.id.in_({i.restaurant_id for i in items})))}
    return [item_dict(i, rests.get(i.restaurant_id)) for i in items]


def popular_dishes(db: Session, limit: int = 12, campus_id: int | None = None) -> list[dict]:
    stmt = select(MenuItem).join(Restaurant, Restaurant.id == MenuItem.restaurant_id).where(MenuItem.is_bestseller.is_(True))
    if campus_id is not None:
        stmt = stmt.where(Restaurant.campus_id == campus_id)
    items = list(db.scalars(stmt.limit(limit)))
    rest_stmt = select(Restaurant)
    if campus_id is not None:
        rest_stmt = rest_stmt.where(Restaurant.campus_id == campus_id)
    rests = {r.id: r for r in db.scalars(rest_stmt)}
    return [item_dict(i, rests.get(i.restaurant_id)) for i in items]


def menu(db: Session, restaurant_id: int) -> dict | None:
    r = db.get(Restaurant, restaurant_id)
    if r is None:
        return None
    return {
        "source": "demo",
        "restaurant": restaurant_dict(r),
        "categories": [
            {"title": c.name, "id": str(c.id), "items": [item_dict(i, r) for i in c.items], "subcategories": [],
             "totalItems": len(c.items), "hasMoreItems": False}
            for c in r.categories
        ],
        "page": 1,
        "hasMore": False,
        "totalCategories": len(r.categories),
    }


def get_item(db: Session, restaurant_id: str, item_id: str) -> dict | None:
    try:
        i = db.get(MenuItem, int(item_id))
    except ValueError:
        return None
    if i is None or str(i.restaurant_id) != str(restaurant_id):
        return None
    return item_dict(i, db.get(Restaurant, i.restaurant_id))
