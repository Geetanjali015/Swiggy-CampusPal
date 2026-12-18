"""Supported campuses. This release supports one campus, SRM Institute of
Science and Technology; ``ALLOWED_CAMPUS_SLUGS`` (comma separated) keeps it
easy to add more later. Other campus rows stay in the database for history."""

from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import Campus, OrderWindow, PickupLocation, User

SRM_IST = {
    "slug": "srm-ist", "name": "SRM Institute of Science and Technology", "city": "Chennai",
    "latitude": 12.8231, "longitude": 80.0442,
    "pickups": [("Main Gate", "Security cabin at the main entrance"),
                ("Tech Park Entrance", "Ground floor, main lobby"),
                ("Central Library", "Front steps of the library"),
                ("Hostel Office", "Hostel administration block")],
    "windows": [("Breakfast", "07:30", "10:00"), ("Lunch", "12:00", "14:30"),
                ("Evening snacks", "16:30", "18:30"), ("Dinner", "19:30", "23:00")],
}


def allowed_slugs() -> list[str]:
    return [s.strip() for s in get_settings().allowed_campus_slugs.split(",") if s.strip()]


def supported_campuses(db: Session) -> list[Campus]:
    slugs = allowed_slugs()
    rows = {c.slug: c for c in db.scalars(select(Campus).where(Campus.slug.in_(slugs)))}
    return [rows[s] for s in slugs if s in rows]


def ensure_supported_campus(db: Session) -> Campus:
    """Create SRM IST (with pickup points and order windows) if it is missing,
    and move the sample demo accounts onto it. Idempotent."""
    campus = db.scalar(select(Campus).where(Campus.slug == SRM_IST["slug"]))
    if campus is None:
        campus = Campus(name=SRM_IST["name"], slug=SRM_IST["slug"], city=SRM_IST["city"],
                        latitude=SRM_IST["latitude"], longitude=SRM_IST["longitude"], settings={})
        db.add(campus)
        db.flush()
        for name, desc in SRM_IST["pickups"]:
            db.add(PickupLocation(campus_id=campus.id, name=name, description=desc))
        for name, start, end in SRM_IST["windows"]:
            db.add(OrderWindow(campus_id=campus.id, name=name, start_time=start, end_time=end))
    supported = {c.id for c in supported_campuses(db)} | {campus.id}
    for u in db.scalars(select(User).where(User.is_demo.is_(True))):
        if u.campus_id not in supported:
            u.campus_id = campus.id
    db.commit()
    return campus


def resolve_campus_id(db: Session, campus_id: int | None) -> int | None:
    """Validate a campus chosen at sign-up or in the profile (backend-enforced)."""
    supported = supported_campuses(db)
    if campus_id is None:
        return supported[0].id if supported else None
    if campus_id not in {c.id for c in supported}:
        raise HTTPException(422, "CamPal currently supports SRM Institute of Science and Technology only")
    return campus_id
