from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.common import demo_item, resolve_item
from starlette.concurrency import run_in_threadpool
from app.api.deps import get_current_user
from app.api.swiggy_common import swiggy_tools
from app.db.session import get_db
from app.models import User
from app.services import shared_items as rooms
from app.services import squads as svc

router = APIRouter(prefix="/api/squads/{squad_id}/shared", tags=["shared items"])


class RoomCreateIn(BaseModel):
    item_id: str
    item_name: str | None = None
    quantity: int = Field(default=1, ge=1, le=10)
    invitee_ids: list[int]
    split_method: str = Field(default="equal", pattern="^(equal|percentage|quantity)$")
    total_units: int | None = Field(default=None, ge=2, le=50)
    note: str | None = Field(default=None, max_length=300)
    source_cart_item_id: int | None = None


@router.post("")
async def create(squad_id: int, body: RoomCreateIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    def prepare():
        squad, _ = svc.require_member(db, squad_id, user)
        svc.ensure_cart_editable(squad)
        if squad.restaurant_source == "swiggy":
            return squad, swiggy_tools(db, squad.organizer), None
        return squad, None, demo_item(db, squad.restaurant_ref, body.item_id)

    squad, tools, item = await run_in_threadpool(prepare)
    if item is None:
        item = await resolve_item(db, source=squad.restaurant_source, restaurant_id=squad.restaurant_ref,
                                  item_id=body.item_id, item_name=body.item_name, tools=tools,
                                  address_id=squad.swiggy_address_id)

    def save():
        db.refresh(squad)
        room = rooms.create_room(db, squad, user, item, quantity=body.quantity, invitee_ids=body.invitee_ids,
                                 split_method=body.split_method, total_units=body.total_units, note=body.note,
                                 source_cart_item_id=body.source_cart_item_id)
        return rooms.room_dict(room, user.id)

    return await run_in_threadpool(save)


@router.get("/{room_id}")
def get(squad_id: int, room_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    squad, _ = svc.require_member(db, squad_id, user)
    return rooms.room_dict(rooms.get_room(db, squad, room_id), user.id)


class RespondIn(BaseModel):
    accept: bool


@router.post("/{room_id}/respond")
def respond(squad_id: int, room_id: int, body: RespondIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    squad, _ = svc.require_member(db, squad_id, user)
    room = rooms.get_room(db, squad, room_id)
    rooms.respond(db, squad, room, user, body.accept)
    return rooms.room_dict(room, user.id)


class PreferenceIn(BaseModel):
    selection: dict
    note: str | None = Field(default=None, max_length=300)


@router.post("/{room_id}/preference")
def preference(squad_id: int, room_id: int, body: PreferenceIn, user: User = Depends(get_current_user),
               db: Session = Depends(get_db)):
    squad, _ = svc.require_member(db, squad_id, user)
    room = rooms.get_room(db, squad, room_id)
    rooms.set_preference(db, squad, room, user, body.selection, body.note)
    return rooms.room_dict(room, user.id)


class ProposalIn(BaseModel):
    selection: dict | None = None
    split_method: str | None = Field(default=None, pattern="^(equal|percentage|quantity)$")
    weights: dict[int, int] | None = None
    total_units: int | None = Field(default=None, ge=2, le=50)


@router.post("/{room_id}/proposal")
def proposal(squad_id: int, room_id: int, body: ProposalIn, user: User = Depends(get_current_user),
             db: Session = Depends(get_db)):
    squad, _ = svc.require_member(db, squad_id, user)
    room = rooms.get_room(db, squad, room_id)
    if body.selection is None and body.split_method is None and body.weights is None:
        raise HTTPException(422, "Nothing to change")
    rooms.propose(db, squad, room, user, body.selection, body.split_method, body.weights, body.total_units)
    return rooms.room_dict(room, user.id)


class ConfirmIn(BaseModel):
    version: int


@router.post("/{room_id}/confirm")
def confirm(squad_id: int, room_id: int, body: ConfirmIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    squad, _ = svc.require_member(db, squad_id, user)
    room = rooms.get_room(db, squad, room_id)
    rooms.confirm(db, squad, room, user, body.version)
    return rooms.room_dict(room, user.id)


@router.post("/{room_id}/add-to-cart")
def add_to_cart(squad_id: int, room_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    squad, _ = svc.require_member(db, squad_id, user)
    room = rooms.get_room(db, squad, room_id)
    rooms.add_to_cart(db, squad, room, user)
    return rooms.room_dict(room, user.id)


@router.post("/{room_id}/cancel")
def cancel(squad_id: int, room_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    squad, _ = svc.require_member(db, squad_id, user)
    room = rooms.get_room(db, squad, room_id)
    rooms.cancel(db, squad, room, user)
    return rooms.room_dict(room, user.id)
