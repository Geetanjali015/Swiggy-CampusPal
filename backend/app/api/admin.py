"""Minimal admin: campuses, pickup points, order windows, demo catalogue, users, squads, orders."""

from __future__ import annotations

import re

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import require_admin
from app.db.session import get_db
from app.models import Campus, MenuItem, Order, OrderWindow, PickupLocation, Restaurant, Squad, SquadMember, User
from app.schemas import campus_dict, iso, user_dict
from app.services.cache import invalidate
from app.services.catalog import restaurant_dict

router = APIRouter(prefix="/api/admin", tags=["admin"], dependencies=[Depends(require_admin)])

TIME = r"^([01]\d|2[0-3]):[0-5]\d$"


@router.get("/overview")
def overview(db: Session = Depends(get_db)):
    return {
        "users": db.scalar(select(func.count(User.id))),
        "squads": db.scalar(select(func.count(Squad.id))),
        "activeSquads": db.scalar(select(func.count(Squad.id)).where(Squad.status.in_(["open", "locked", "ordering"]))),
        "orders": db.scalar(select(func.count(Order.id))),
        "campuses": db.scalar(select(func.count(Campus.id))),
        "restaurants": db.scalar(select(func.count(Restaurant.id))),
    }


class CampusIn(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    city: str = Field(min_length=2, max_length=80)
    latitude: float | None = None
    longitude: float | None = None


@router.post("/campuses")
def create_campus(body: CampusIn, db: Session = Depends(get_db)):
    slug = re.sub(r"[^a-z0-9]+", "-", body.name.lower()).strip("-")[:70]
    if db.scalar(select(Campus).where(Campus.slug == slug)):
        raise HTTPException(409, "A campus with this name exists")
    c = Campus(name=body.name, city=body.city, slug=slug, latitude=body.latitude, longitude=body.longitude, settings={})
    db.add(c)
    db.commit()
    return campus_dict(c)


@router.patch("/campuses/{cid}")
def update_campus(cid: int, body: CampusIn, db: Session = Depends(get_db)):
    c = db.get(Campus, cid) or _404()
    c.name, c.city, c.latitude, c.longitude = body.name, body.city, body.latitude, body.longitude
    db.commit()
    return campus_dict(c)


class PickupIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=300)
    is_active: bool = True


@router.post("/campuses/{cid}/pickup-locations")
def add_pickup(cid: int, body: PickupIn, db: Session = Depends(get_db)):
    c = db.get(Campus, cid) or _404()
    db.add(PickupLocation(campus_id=c.id, name=body.name, description=body.description, is_active=body.is_active))
    db.commit()
    db.refresh(c)
    return campus_dict(c)


@router.patch("/pickup-locations/{pid}")
def update_pickup(pid: int, body: PickupIn, db: Session = Depends(get_db)):
    p = db.get(PickupLocation, pid) or _404()
    p.name, p.description, p.is_active = body.name, body.description, body.is_active
    db.commit()
    return {"ok": True}


class WindowIn(BaseModel):
    name: str = Field(min_length=2, max_length=60)
    start: str = Field(pattern=TIME)
    end: str = Field(pattern=TIME)
    is_active: bool = True


@router.post("/campuses/{cid}/order-windows")
def add_window(cid: int, body: WindowIn, db: Session = Depends(get_db)):
    c = db.get(Campus, cid) or _404()
    db.add(OrderWindow(campus_id=c.id, name=body.name, start_time=body.start, end_time=body.end, is_active=body.is_active))
    db.commit()
    db.refresh(c)
    return campus_dict(c)


@router.patch("/order-windows/{wid}")
def update_window(wid: int, body: WindowIn, db: Session = Depends(get_db)):
    w = db.get(OrderWindow, wid) or _404()
    w.name, w.start_time, w.end_time, w.is_active = body.name, body.start, body.end, body.is_active
    db.commit()
    return {"ok": True}


@router.delete("/order-windows/{wid}")
def delete_window(wid: int, db: Session = Depends(get_db)):
    w = db.get(OrderWindow, wid) or _404()
    db.delete(w)
    db.commit()
    return {"ok": True}


@router.get("/restaurants")
def restaurants(db: Session = Depends(get_db)):
    out = []
    for r in db.scalars(select(Restaurant).order_by(Restaurant.name)):
        d = restaurant_dict(r)
        d["items"] = [{"id": i.id, "name": i.name, "price": i.price_paise, "inStock": i.in_stock}
                      for c in r.categories for i in c.items]
        out.append(d)
    return out


class RestaurantPatch(BaseModel):
    is_open: bool | None = None
    offer_text: str | None = Field(default=None, max_length=120)
    delivery_minutes: int | None = Field(default=None, ge=5, le=120)


@router.patch("/restaurants/{rid}")
def update_restaurant(rid: int, body: RestaurantPatch, db: Session = Depends(get_db)):
    r = db.get(Restaurant, rid) or _404()
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(r, k, v or None if k == "offer_text" else v)
    db.commit()
    invalidate("catalog")
    return restaurant_dict(r)


class ItemPatch(BaseModel):
    in_stock: bool | None = None
    price_paise: int | None = Field(default=None, ge=100, le=500000)


@router.patch("/menu-items/{iid}")
def update_item(iid: int, body: ItemPatch, db: Session = Depends(get_db)):
    i = db.get(MenuItem, iid) or _404()
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(i, k, v)
    db.commit()
    invalidate("catalog")
    return {"ok": True}


@router.get("/users")
def users(db: Session = Depends(get_db)):
    return [user_dict(u) for u in db.scalars(select(User).order_by(User.id))]


class AdminFlag(BaseModel):
    is_admin: bool


@router.patch("/users/{uid}")
def set_admin(uid: int, body: AdminFlag, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    u = db.get(User, uid) or _404()
    if u.id == admin.id and not body.is_admin:
        raise HTTPException(409, "You cannot remove your own admin role")
    u.is_admin = body.is_admin
    db.commit()
    return user_dict(u)


@router.get("/squads")
def squads(db: Session = Depends(get_db)):
    rows = db.scalars(select(Squad).order_by(Squad.id.desc()).limit(100))
    return [{"id": s.id, "name": s.name, "status": s.status, "restaurant": s.restaurant_name, "source": s.restaurant_source,
             "organizer": s.organizer.name, "members": db.scalar(select(func.count(SquadMember.id)).where(
                 SquadMember.squad_id == s.id, SquadMember.status == "active")), "createdAt": iso(s.created_at)} for s in rows]


@router.get("/orders")
def orders(db: Session = Depends(get_db)):
    rows = db.scalars(select(Order).order_by(Order.id.desc()).limit(100))
    return [{"id": o.id, "source": o.source, "simulated": o.is_simulated, "status": o.status, "total": o.total_paise,
             "restaurant": o.restaurant_name, "user": o.user.name, "squadId": o.squad_id,
             "swiggyOrderId": o.swiggy_order_id, "createdAt": iso(o.created_at)} for o in rows]


def _404():
    raise HTTPException(404, "Not found")


# ----------------------------------------------------------------- operations


@router.get("/ops")
async def ops():
    """Readiness, worker heartbeat, ARQ queue depth, outbox backlog and failures, DB pool."""
    from app.services.ops import ops_report

    return await ops_report()


@router.post("/ops/outbox/retry")
def retry_outbox(event_id: int | None = None, db: Session = Depends(get_db)):
    """Put failed outbox events back in the queue (all, or one by id). Handlers
    are idempotent, so a retry never repeats a side effect that already happened."""
    from app.services.ops import retry_failed

    return {"requeued": retry_failed(db, event_id)}
