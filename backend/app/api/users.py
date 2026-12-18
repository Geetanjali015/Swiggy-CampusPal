from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.time import utcnow
from app.db.session import get_db
from app.models import Campus, Notification, User
from app.schemas import campus_dict, notification_dict, user_dict
from app.services.campuses import resolve_campus_id, supported_campuses

router = APIRouter(prefix="/api", tags=["users"])


class ProfileIn(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    phone: str | None = Field(default=None, pattern=r"^\d{10}$")
    avatar_url: str | None = Field(default=None, max_length=500)
    campus_id: int | None = None
    food_preferences: list[str] | None = None
    mute_non_essential: bool | None = None


@router.get("/me")
def me(user: User = Depends(get_current_user)):
    return user_dict(user)


@router.patch("/me")
def update_me(body: ProfileIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    data = body.model_dump(exclude_unset=True)
    if "campus_id" in data and data["campus_id"] is not None and data["campus_id"] != user.campus_id:
        data["campus_id"] = resolve_campus_id(db, data["campus_id"])
    if "food_preferences" in data:
        allowed = {"veg", "non-veg", "vegan", "jain", "egg", "spicy", "no-onion-garlic", "healthy"}
        data["food_preferences"] = [p for p in data["food_preferences"] or [] if p in allowed]
    for k, v in data.items():
        setattr(user, k, v)
    db.commit()
    db.refresh(user)
    return user_dict(user)


@router.get("/campuses")
def campuses(db: Session = Depends(get_db)):
    return [campus_dict(c) for c in supported_campuses(db)]


@router.get("/campuses/{campus_id}")
def campus(campus_id: int, db: Session = Depends(get_db)):
    c = db.get(Campus, campus_id)
    if c is None:
        raise HTTPException(404, "Campus not found")
    return campus_dict(c)


@router.get("/notifications")
def notifications(before: int | None = Query(None, ge=1), limit: int = Query(50, ge=1, le=100),
                  user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Newest first. Page with ``before`` = the last id you received (keyset pagination)."""
    q = select(Notification).where(Notification.user_id == user.id)
    if before is not None:
        q = q.where(Notification.id < before)
    rows = list(db.scalars(q.order_by(Notification.id.desc()).limit(limit + 1)))
    unread = db.scalar(select(func.count(Notification.id)).where(Notification.user_id == user.id,
                                                                 Notification.read_at.is_(None)))
    return {"items": [notification_dict(n) for n in rows[:limit]], "unread": unread,
            "nextBefore": rows[limit - 1].id if len(rows) > limit else None}


@router.post("/notifications/read-all")
def read_all(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    db.execute(
        update(Notification).where(Notification.user_id == user.id, Notification.read_at.is_(None)).values(read_at=utcnow())
    )
    db.commit()
    return {"ok": True}


@router.post("/notifications/{nid}/read")
def read_one(nid: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    n = db.get(Notification, nid)
    if n is None or n.user_id != user.id:
        raise HTTPException(404, "Not found")
    n.read_at = n.read_at or utcnow()
    db.commit()
    return {"ok": True}
