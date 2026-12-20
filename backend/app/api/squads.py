from __future__ import annotations

from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.common import DEMO_PAYMENT_OPTIONS, demo_item, price_or_422, require_demo_catalogue, resolve_item, start_order
from starlette.concurrency import run_in_threadpool
from app.api.deps import get_current_user, get_optional_user
from app.api.swiggy_common import swiggy_tools
from app.core.time import to_naive_utc, utcnow
from app.db.session import get_db
from app.integrations.swiggy_mcp import cart_service, payment_service
from app.integrations.swiggy_mcp.exceptions import SwiggyError
from app.models import (
    ActivityEvent,
    BillSnapshot,
    Order,
    OrderWindow,
    PickupLocation,
    Restaurant,
    Settlement,
    SharedItemRoom,
    Squad,
    SquadCartItem,
    SquadGroup,
    SquadMember,
    SquadMessage,
    User,
)
from app.schemas import iso, order_dict
from app.services import outbox
from app.services import payments as pay
from app.services import squads as svc
from app.services.events import log_activity, notify, order_status_notify, publish_squad
from app.services.allocation import AllocationError, shared_weights, split_by_weights
from app.services.shared_items import room_dict

router = APIRouter(prefix="/api", tags=["squads"])


# ------------------------------------------------------------------ create


class SquadCreateIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    campus_id: int | None = None
    restaurant_source: str = Field(pattern="^(demo|swiggy)$")
    restaurant_id: str
    restaurant_name: str | None = None
    restaurant_image: str | None = None
    pickup_location_id: int | None = None
    location_note: str | None = Field(default=None, max_length=300)
    order_window_id: int | None = None
    join_deadline: datetime
    order_deadline: datetime
    member_limit: int | None = Field(default=None, ge=2, le=50)
    is_private: bool = True
    swiggy_address_id: str | None = None
    swiggy_address_label: str | None = None
    group_id: int | None = None  # start a new order for an existing squad


IN_PROGRESS = ("open", "locked", "ordering")


@router.post("/squads")
def create_squad(body: SquadCreateIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    join_dl, order_dl = to_naive_utc(body.join_deadline), to_naive_utc(body.order_deadline)
    now = utcnow()
    if join_dl <= now or order_dl <= now:
        raise HTTPException(422, "Deadlines must be in the future")
    if order_dl < join_dl:
        raise HTTPException(422, "The ordering deadline must be after the joining deadline")
    if body.restaurant_source == "demo":
        require_demo_catalogue()
        r = db.get(Restaurant, int(body.restaurant_id)) if body.restaurant_id.isdigit() else None
        if r is None:
            raise HTTPException(422, "Unknown demo restaurant")
        name, image = r.name, r.image_url
    else:
        swiggy_tools(db, user)  # raises if not connected
        if not body.swiggy_address_id:
            raise HTTPException(422, "Choose the Swiggy delivery address for this squad")
        if not body.restaurant_name:
            raise HTTPException(422, "Restaurant name is required")
        name, image = body.restaurant_name, body.restaurant_image
    group: SquadGroup | None = None
    previous_members: list[User] = []
    if body.group_id is not None:
        group = db.get(SquadGroup, body.group_id)
        if group is None or group.deleted_at is not None:
            raise HTTPException(404, "Squad not found")
        if group.organizer_id != user.id:
            raise HTTPException(403, "Only the squad's organizer can start a new order")
        orders = list(db.scalars(select(Squad).where(Squad.group_id == group.id).order_by(Squad.id)))
        if any(o.status in IN_PROGRESS for o in orders):
            raise HTTPException(409, "This squad already has an order in progress. Finish or cancel it first.")
        if orders:
            seen: dict[int, User] = {}
            for m in svc.active_members(orders[-1]):
                if m.user_id != user.id:
                    seen[m.user_id] = m.user
            previous_members = list(seen.values())
    campus_id = body.campus_id or user.campus_id
    if body.pickup_location_id:
        p = db.get(PickupLocation, body.pickup_location_id)
        if p is None or p.campus_id != campus_id:
            raise HTTPException(422, "Pickup location is not on this campus")
    if body.order_window_id:
        w = db.get(OrderWindow, body.order_window_id)
        if w is None or w.campus_id != campus_id:
            raise HTTPException(422, "Order window is not on this campus")
    if group is None:
        group = SquadGroup(name=body.name.strip(), organizer_id=user.id)
        db.add(group)
        db.flush()
    elif group.archived_at is not None:
        group.archived_at = None  # ordering again brings the squad back to Active
    squad = Squad(
        group_id=group.id, name=group.name, campus_id=campus_id, organizer_id=user.id, restaurant_source=body.restaurant_source,
        restaurant_ref=body.restaurant_id, restaurant_name=name, restaurant_image=image,
        pickup_location_id=body.pickup_location_id, location_note=body.location_note,
        order_window_id=body.order_window_id, join_deadline=join_dl, order_deadline=order_dl,
        member_limit=body.member_limit, is_private=body.is_private,
        swiggy_address_id=body.swiggy_address_id if body.restaurant_source == "swiggy" else None,
        swiggy_address_label=body.swiggy_address_label if body.restaurant_source == "swiggy" else None,
    )
    db.add(squad)
    db.flush()
    db.add(SquadMember(squad_id=squad.id, user_id=user.id, role="organizer"))
    for u in previous_members:  # the existing squad members are part of the new order
        db.add(SquadMember(squad_id=squad.id, user_id=u.id, role="member"))
    inv = svc.create_invitation(db, squad, user)
    if previous_members:
        log_activity(db, squad, user, "squad_created", f"{user.name} started a new order from {name}")
        notify(db, previous_members, "squad_new_order", f"{group.name}: new order from {name}",
               f"{user.name} started a new squad order. Add your food before the deadline.",
               link=f"/squads/{squad.id}", squad_id=squad.id)
    else:
        log_activity(db, squad, user, "squad_created", f"{user.name} created the squad for {name}")
    db.commit()
    db.refresh(squad)
    return {**svc.squad_summary(db, squad, user.id), "invite": svc.invite_urls(inv)}


@router.get("/squads")
def my_squads(limit: int = Query(50, ge=1, le=100), user: User = Depends(get_current_user),
              db: Session = Depends(get_db)):
    squads = db.scalars(
        select(Squad).join(SquadMember, SquadMember.squad_id == Squad.id)
        .where(SquadMember.user_id == user.id, SquadMember.status == "active")
        .order_by(Squad.id.desc())
    ).unique()
    latest: list[Squad] = []
    seen: set[int] = set()
    for s in squads:  # a squad with several orders shows once, as its latest order
        if s.group is not None and s.group.deleted_at is not None:
            continue
        key = s.group_id or -s.id
        if key in seen:
            continue
        seen.add(key)
        latest.append(s)
        if len(latest) >= limit:
            break
    return [svc.squad_summary(db, s, user.id) for s in latest]


@router.get("/squads/{squad_id}/history")
def squad_history(squad_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Every order of this squad that the viewer took part in, newest first."""
    squad, _ = svc.require_member(db, squad_id, user)
    if squad.group_id is None:
        rows = [squad]
    else:
        rows = list(db.scalars(
            select(Squad).join(SquadMember, SquadMember.squad_id == Squad.id)
            .where(Squad.group_id == squad.group_id, SquadMember.user_id == user.id)
            .order_by(Squad.id.desc())).unique())
    all_ids = [squad.id] if squad.group_id is None else list(db.scalars(
        select(Squad.id).where(Squad.group_id == squad.group_id).order_by(Squad.id)))
    out = []
    for s in rows:
        final = svc.latest_snapshot(db, s, "final")
        order = db.scalar(select(Order).where(Order.squad_id == s.id).order_by(Order.id.desc()))
        out.append({"id": s.id, "orderNumber": all_ids.index(s.id) + 1 if s.id in all_ids else None,
                    "restaurant": {"name": s.restaurant_name, "imageUrl": s.restaurant_image, "source": s.restaurant_source},
                    "status": s.status, "createdAt": iso(s.created_at), "total": final.total_paise if final else None,
                    "itemCount": sum(i.quantity for i in svc.cart_items(db, s)), "orderId": order.id if order else None,
                    "isCurrent": s.id == squad.id})
    return {"group": {"id": squad.group_id, "name": squad.group.name if squad.group else squad.name}, "orders": out}


def _group_for_member(db: Session, group_id: int, user: User) -> tuple[SquadGroup, list[Squad]]:
    """Any member of the squad (an active member of any of its orders) may
    leave, archive, restore or initiate deletion. Organizer-only actions
    (locking, deadlines, placing the order) are unaffected."""
    group = db.get(SquadGroup, group_id)
    if group is None or group.deleted_at is not None:
        raise HTTPException(404, "Squad not found")
    orders = list(db.scalars(select(Squad).where(Squad.group_id == group.id).order_by(Squad.id)))
    if not any(svc.active_member(o, user.id) for o in orders):
        raise HTTPException(403, "Only members of this squad can manage it")
    return group, orders


def _group_members(orders: list[Squad]) -> list[User]:
    seen: dict[int, User] = {}
    for o in orders:
        for m in svc.active_members(o):
            seen.setdefault(m.user_id, m.user)
    return list(seen.values())


def _publish_group(orders: list[Squad]) -> None:
    for o in orders:
        publish_squad(o.id, "squad", "payments", "activity")


def _active_order_problem(db: Session, orders: list[Squad]) -> str | None:
    if any(o.status == "ordering" for o in orders):
        return "An order is being placed for this squad right now. Try again once it's done."
    if any(svc._unfinished_real_order(db, o) for o in orders):
        return "This squad has a Swiggy order that is still being processed or delivered. You can do this once it's delivered."
    return None


@router.post("/squad-groups/{group_id}/archive")
def archive_group(group_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    group, orders = _group_for_member(db, group_id, user)
    problem = _active_order_problem(db, orders)
    if problem:
        raise HTTPException(409, problem)
    if any(o.status in IN_PROGRESS for o in orders):
        raise HTTPException(409, "This squad has an order in progress. Finish or cancel it before archiving.")
    group.archived_at = utcnow()
    latest = orders[-1]
    log_activity(db, latest, user, "squad_archived", f"{user.name} moved the squad to Past")
    notify(db, _group_members(orders), "squad_archived", f"{user.name} archived {group.name}",
           "It's in Past squads now, with every order and receipt. Any member can restore it.",
           link=f"/squads/{latest.id}", squad_id=latest.id, exclude_user_id=user.id)
    db.commit()
    _publish_group(orders)
    return {"ok": True}


@router.post("/squad-groups/{group_id}/restore")
def restore_group(group_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    group, orders = _group_for_member(db, group_id, user)
    group.archived_at = None
    log_activity(db, orders[-1], user, "squad_restored", f"{user.name} restored the squad")
    db.commit()
    _publish_group(orders)
    return {"ok": True}


def delete_problem(db: Session, orders: list[Squad]) -> str | None:
    """Deletion is soft (records are kept), but it must not disrupt an order
    that is being placed or delivered."""
    return _active_order_problem(db, orders)


def _delete_warnings(db: Session, orders: list[Squad]) -> list[str]:
    out: list[str] = []
    for o in orders:
        if o.status == "locked":
            s = pay.summary(db, o, pay.collection_bill(db, o))
            if s["open"] and s["covered"] > 0:
                out.append(f"{pay._rs(s['covered'])} of payment confirmations on the current order will be voided "
                           f"({s['paidCount']} of {s['memberCount']} members have paid).")
            elif s["open"]:
                out.append(f"The current order's payments are pending ({pay._rs(s['remaining'])} not yet covered); they will be cancelled.")
        if o.status in ("open", "locked"):
            out.append("The current squad order will be cancelled for every member.")
    if any(o.status in ("ordered", "completed") for o in orders):
        out.append("Past orders, bills and payment records are kept and stay in everyone's Orders history.")
    return out


@router.get("/squad-groups/{group_id}/delete-check")
def delete_check(group_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    group, orders = _group_for_member(db, group_id, user)
    problem = delete_problem(db, orders)
    return {"canDelete": problem is None, "reason": problem, "name": group.name,
            "warnings": _delete_warnings(db, orders), "memberCount": len(_group_members(orders))}


@router.delete("/squad-groups/{group_id}")
def delete_group(group_id: int, confirm_name: str = Query("", max_length=200), user: User = Depends(get_current_user),
                 db: Session = Depends(get_db)):
    """Soft delete, initiated by any member. Needs the squad's name typed back
    as a second confirmation; nothing financial is erased."""
    group, orders = _group_for_member(db, group_id, user)
    problem = delete_problem(db, orders)
    if problem:
        raise HTTPException(409, problem)
    if " ".join(confirm_name.split()).casefold() != " ".join(group.name.split()).casefold():
        raise HTTPException(428, f'Type the squad name "{group.name}" to confirm deleting it for everyone')
    members = _group_members(orders)
    for o in orders:
        if o.status in ("open", "locked"):
            svc.cancel_squad(db, o, user, f"{user.name} deleted the squad.")
            log_activity(db, o, user, "squad_cancelled", f"{user.name} deleted the squad, so this order was cancelled")
    log_activity(db, orders[-1], user, "squad_deleted", f"{user.name} deleted the squad")
    group.deleted_at = utcnow()  # hidden everywhere; rows kept so nothing dangles and history survives
    notify(db, members, "squad_deleted", f"{user.name} deleted {group.name}",
           "The squad was removed for every member. Past orders stay in your Orders history.",
           link="/orders", exclude_user_id=user.id)
    db.commit()
    _publish_group(orders)
    return {"ok": True}


@router.get("/squads/{squad_id}")
def get_squad(squad_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    squad, m = svc.require_member(db, squad_id, user)
    out = svc.squad_summary(db, squad, user.id)
    if m.role == "organizer":
        inv = svc.current_invitation(db, squad)
        out["invite"] = svc.invite_urls(inv) if inv else None
    order = db.scalar(select(Order).where(Order.squad_id == squad.id).order_by(Order.id.desc()))
    out["order"] = order_dict(order) if order else None
    return out


class SquadUpdateIn(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    location_note: str | None = Field(default=None, max_length=300)
    pickup_location_id: int | None = None
    join_deadline: datetime | None = None
    order_deadline: datetime | None = None
    member_limit: int | None = Field(default=None, ge=2, le=50)
    is_private: bool | None = None


@router.patch("/squads/{squad_id}")
def update_squad(squad_id: int, body: SquadUpdateIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    squad, _ = svc.require_organizer(db, squad_id, user)
    if squad.status not in ("open", "locked"):
        raise HTTPException(409, "This squad can no longer be edited")
    data = body.model_dump(exclude_unset=True)
    for k in ("join_deadline", "order_deadline"):
        if k in data and data[k] is not None:
            data[k] = to_naive_utc(data[k])
            if data[k] <= utcnow():
                raise HTTPException(422, "Deadlines must be in the future")
    jd = data.get("join_deadline", squad.join_deadline)
    od = data.get("order_deadline", squad.order_deadline)
    if od < jd:
        raise HTTPException(422, "The ordering deadline must be after the joining deadline")
    if data.get("member_limit") and data["member_limit"] < len(svc.active_members(squad)):
        raise HTTPException(422, "Member limit is below the current member count")
    for k, v in data.items():
        setattr(squad, k, v)
    if data.get("name") and squad.group is not None:
        squad.group.name = squad.name
    if "join_deadline" in data:
        inv = svc.current_invitation(db, squad)
        if inv:
            inv.expires_at = squad.join_deadline
    log_activity(db, squad, user, "squad_updated", f"{user.name} updated squad details")
    db.commit()
    publish_squad(squad.id, "squad", "activity")
    return svc.squad_summary(db, squad, user.id)


@router.post("/squads/{squad_id}/cancel")
def cancel_squad(squad_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    squad, _ = svc.require_organizer(db, squad_id, user)
    if squad.status not in ("open", "locked"):
        raise HTTPException(409, "An order has already been placed for this squad")
    svc.cancel_squad(db, squad, user, f"{user.name} cancelled the squad.")
    log_activity(db, squad, user, "squad_cancelled", f"{user.name} cancelled the squad")
    notify(db, [m.user for m in svc.active_members(squad)], "squad_cancelled", f"{squad.name} was cancelled",
           squad_id=squad.id, exclude_user_id=user.id)
    db.commit()
    publish_squad(squad.id, "squad", "activity", "payments")
    return {"ok": True}


# ------------------------------------------------------------- invitations


@router.get("/squads/{squad_id}/invite")
def get_invite(squad_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """The active invitation, or null after a revoke (reading never re-creates one)."""
    squad, _ = svc.require_organizer(db, squad_id, user)
    inv = svc.current_invitation(db, squad)
    if inv is None:
        return None
    return {**svc.invite_urls(inv), "problem": svc.invitation_problem(inv, squad), "useCount": inv.use_count}


@router.post("/squads/{squad_id}/invite/regenerate")
def regenerate_invite(squad_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    squad, _ = svc.require_organizer(db, squad_id, user)
    inv = svc.create_invitation(db, squad, user)
    log_activity(db, squad, user, "invite_regenerated", f"{user.name} generated a new invitation (old link revoked)")
    db.commit()
    return {**svc.invite_urls(inv), "problem": svc.invitation_problem(inv, squad), "useCount": 0}


@router.post("/squads/{squad_id}/invite/revoke")
def revoke_invite(squad_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    squad, _ = svc.require_organizer(db, squad_id, user)
    inv = svc.current_invitation(db, squad)
    if inv:
        inv.revoked_at = utcnow()
    log_activity(db, squad, user, "invite_revoked", f"{user.name} revoked the invitation link")
    db.commit()
    return {"ok": True}


def _preview(db: Session, inv, viewer: User | None) -> dict:
    squad = svc.get_squad(db, inv.squad_id)
    is_member = bool(viewer and svc.active_member(squad, viewer.id))
    return {
        "squadId": squad.id if is_member else None,
        "name": squad.name,
        "restaurant": {"name": squad.restaurant_name, "imageUrl": squad.restaurant_image, "source": squad.restaurant_source},
        "organizer": {"name": squad.organizer.name, "avatarUrl": squad.organizer.avatar_url},
        "campus": squad.campus.name if squad.campus else None,
        "pickupLocation": squad.pickup_location.name if squad.pickup_location else None,
        "memberCount": len(svc.active_members(squad)),
        "memberLimit": squad.member_limit,
        "joinDeadline": iso(squad.join_deadline),
        "orderDeadline": iso(squad.order_deadline),
        "status": squad.status,
        "problem": svc.invitation_problem(inv, squad),
        "alreadyMember": is_member,
    }


@router.get("/invites/{token}")
def preview_invite(token: str, viewer: User | None = Depends(get_optional_user), db: Session = Depends(get_db)):
    return _preview(db, svc.find_invitation(db, token=token), viewer)


@router.get("/invites/code/{code}")
def preview_code(code: str, viewer: User | None = Depends(get_optional_user), db: Session = Depends(get_db)):
    return _preview(db, svc.find_invitation(db, code=code), viewer)


@router.post("/invites/{token}/join")
def join_by_token(token: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    inv = svc.find_invitation(db, token=token)
    squad = svc.get_squad(db, inv.squad_id)
    svc.join_squad(db, squad, inv, user)
    return {"squadId": squad.id}


@router.post("/invites/code/{code}/join")
def join_by_code(code: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    inv = svc.find_invitation(db, code=code)
    squad = svc.get_squad(db, inv.squad_id)
    svc.join_squad(db, squad, inv, user)
    return {"squadId": squad.id}


# ----------------------------------------------------------------- members


@router.get("/squads/{squad_id}/leave-check")
def leave_check(squad_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    squad, m = svc.require_member(db, squad_id, user)
    return svc.leave_consequences(db, squad, m)


class LeaveIn(BaseModel):
    confirm: bool = False


@router.post("/squads/{squad_id}/leave")
def leave(squad_id: int, body: LeaveIn | None = None, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    squad, m = svc.require_member(db, squad_id, user)
    info = svc.leave_squad(db, squad, m, user, confirmed=bool(body and body.confirm))
    return {"ok": True, "newOrganizer": info["newOrganizer"], "cancelled": info["cancelsSquad"]}


@router.delete("/squads/{squad_id}/members/{user_id}")
def remove(squad_id: int, user_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    squad, _ = svc.require_organizer(db, squad_id, user)
    svc.remove_member(db, squad, user, user_id)
    return {"ok": True}


class DoneIn(BaseModel):
    done: bool


@router.post("/squads/{squad_id}/selections-done")
def selections_done(squad_id: int, body: DoneIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    squad, m = svc.require_member(db, squad_id, user)
    svc.ensure_cart_editable(squad)
    m.selections_done = body.done
    if body.done:
        log_activity(db, squad, user, "selections_done", f"{user.name} confirmed their choices")
    db.commit()
    publish_squad(squad.id, "members", "activity")
    return {"ok": True}


# -------------------------------------------------------------------- cart


def _shared_info(i: SquadCartItem, room: SharedItemRoom) -> dict:
    """One shared dish: its single total and each participant's exact share."""
    joined = [p for p in room.participants if p.status == "joined"]
    total = i.unit_price_paise * i.quantity
    try:
        split = split_by_weights(total, shared_weights(room.split_method, {p.user_id: p.share_weight for p in joined}))
    except AllocationError:
        split = {}
    return {"roomId": room.id, "participants": [p.user.name for p in joined], "splitMethod": room.split_method,
            "shares": [{"userId": p.user_id, "name": p.user.name, "avatarUrl": p.user.avatar_url,
                        "amount": split.get(p.user_id)} for p in joined]}


def _cart_item_dict(i: SquadCartItem, viewer: int, rooms: dict[int, SharedItemRoom]) -> dict:
    room = rooms.get(i.shared_room_id) if i.shared_room_id else None
    return {
        "id": i.id,
        "user": {"id": i.user.id, "name": i.user.name, "avatarUrl": i.user.avatar_url},
        "itemRef": i.item_ref,
        "name": i.name,
        "isVeg": i.is_veg,
        "unitPrice": i.unit_price_paise,
        "quantity": i.quantity,
        "subtotal": i.unit_price_paise * i.quantity,
        "customizations": i.customizations,
        "note": i.note,
        "isMine": i.user_id == viewer,
        "shared": _shared_info(i, room) if room else None,
        "createdAt": iso(i.created_at),
    }


@router.get("/squads/{squad_id}/cart")
def get_cart(squad_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    squad, _ = svc.require_member(db, squad_id, user)
    items = svc.cart_items(db, squad)
    rooms = {r.id: r for r in db.scalars(select(SharedItemRoom).where(SharedItemRoom.squad_id == squad.id))}
    est = svc.compute_estimate(db, squad, persist=False)
    return {
        "status": squad.status,
        "editable": squad.status == "open" and utcnow() <= squad.order_deadline,
        "items": [_cart_item_dict(i, user.id, rooms) for i in items],
        "itemTotal": sum(i.unit_price_paise * i.quantity for i in items),
        "memberShares": est["members"],
        "snapshot": squad.cart_snapshot,
    }


class CartAddIn(BaseModel):
    item_id: str
    item_name: str | None = None
    quantity: int = Field(default=1, ge=1, le=20)
    selection: dict | None = None
    note: str | None = Field(default=None, max_length=200)


@router.post("/squads/{squad_id}/cart")
async def add_cart_item(squad_id: int, body: CartAddIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    # Database work runs in the threadpool; only the Swiggy lookup awaits on the event loop.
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
        unit, canonical = price_or_422(item, body.selection)
        db.refresh(squad)
        svc.ensure_cart_editable(squad)  # re-check after the await
        ci = SquadCartItem(squad_id=squad.id, user_id=user.id, item_ref=item["id"], name=item["name"],
                           is_veg=item.get("isVeg"), unit_price_paise=unit, quantity=body.quantity,
                           customizations=canonical, note=body.note)
        db.add(ci)
        me = svc.active_member(squad, user.id)
        me.selections_done = False
        log_activity(db, squad, user, "item_added", f"{user.name} added {body.quantity}× {item['name']}")
        db.commit()
        return ci.id

    cid = await run_in_threadpool(save)
    publish_squad(squad.id, "cart", "members", "activity", "bill")
    return {"id": cid}


class CartUpdateIn(BaseModel):
    quantity: int | None = Field(default=None, ge=1, le=20)
    note: str | None = Field(default=None, max_length=200)


def _own_item(db: Session, squad: Squad, item_id: int, user: User) -> SquadCartItem:
    it = db.get(SquadCartItem, item_id)
    if it is None or it.squad_id != squad.id:
        raise HTTPException(404, "Item not found")
    if it.user_id != user.id:
        raise HTTPException(403, "You can only change your own items")
    return it


@router.patch("/squads/{squad_id}/cart/{item_id}")
def update_cart_item(squad_id: int, item_id: int, body: CartUpdateIn, user: User = Depends(get_current_user),
                     db: Session = Depends(get_db)):
    squad, _ = svc.require_member(db, squad_id, user)
    svc.ensure_cart_editable(squad)
    it = _own_item(db, squad, item_id, user)
    if it.shared_room_id and body.quantity is not None and body.quantity != it.quantity:
        raise HTTPException(409, "Change a shared item's quantity in its Shared Item Room")
    if body.quantity is not None:
        it.quantity = body.quantity
    if body.note is not None:
        it.note = body.note
    log_activity(db, squad, user, "item_updated", f"{user.name} updated {it.name}")
    db.commit()
    publish_squad(squad.id, "cart", "members", "activity", "bill")
    return {"ok": True}


@router.delete("/squads/{squad_id}/cart/{item_id}")
def delete_cart_item(squad_id: int, item_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    squad, _ = svc.require_member(db, squad_id, user)
    svc.ensure_cart_editable(squad)
    it = _own_item(db, squad, item_id, user)
    if it.shared_room_id:
        room = db.get(SharedItemRoom, it.shared_room_id)
        if room:
            room.status = "cancelled"
    db.delete(it)
    log_activity(db, squad, user, "item_removed", f"{user.name} removed {it.name}")
    db.commit()
    publish_squad(squad.id, "cart", "members", "activity", "bill", "shared")
    return {"ok": True}


@router.post("/squads/{squad_id}/lock")
def lock(squad_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    squad, _ = svc.require_organizer(db, squad_id, user)
    svc.lock_cart(db, squad, user)
    return {"ok": True}


@router.post("/squads/{squad_id}/unlock")
def unlock(squad_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    squad, _ = svc.require_organizer(db, squad_id, user)
    svc.unlock_cart(db, squad, user)
    return {"ok": True}


# ---------------------------------------------------------- activity & chat


@router.get("/squads/{squad_id}/activity")
def activity(squad_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    squad, _ = svc.require_member(db, squad_id, user)
    rows = db.scalars(select(ActivityEvent).where(ActivityEvent.squad_id == squad.id).order_by(ActivityEvent.id.desc()).limit(100))
    return [{"id": e.id, "type": e.type, "message": e.message, "data": e.data, "createdAt": iso(e.created_at),
             "actor": {"id": e.actor.id, "name": e.actor.name, "avatarUrl": e.actor.avatar_url} if e.actor else None} for e in rows]


@router.get("/squads/{squad_id}/messages")
def messages(squad_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    squad, _ = svc.require_member(db, squad_id, user)
    rows = db.scalars(select(SquadMessage).where(SquadMessage.squad_id == squad.id).order_by(SquadMessage.id.desc()).limit(200))
    return [{"id": m.id, "body": m.body, "createdAt": iso(m.created_at), "isMine": m.user_id == user.id,
             "user": {"id": m.user.id, "name": m.user.name, "avatarUrl": m.user.avatar_url}} for m in reversed(list(rows))]


class MessageIn(BaseModel):
    body: str = Field(min_length=1, max_length=1000)


@router.post("/squads/{squad_id}/messages")
def post_message(squad_id: int, body: MessageIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    squad, _ = svc.require_member(db, squad_id, user)
    db.add(SquadMessage(squad_id=squad.id, user_id=user.id, body=body.body.strip()))
    db.commit()
    publish_squad(squad.id, "messages")
    return {"ok": True}


# -------------------------------------------------------------------- bill


@router.get("/squads/{squad_id}/bill")
def bill(squad_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    squad, m = svc.require_member(db, squad_id, user)
    actual = svc.latest_snapshot(db, squad, "actual")
    final = svc.latest_snapshot(db, squad, "final")
    approved_est = svc.latest_snapshot(db, squad, "estimate")
    return {
        "squadStatus": squad.status,
        "source": squad.restaurant_source,
        "estimate": svc.compute_estimate(db, squad, persist=False),
        "approvedEstimate": svc.snapshot_dict(db, squad, approved_est) if approved_est and approved_est.approved_at else None,
        "actual": svc.snapshot_dict(db, squad, actual) if actual else None,
        "final": svc.snapshot_dict(db, squad, final) if final else None,
        "isOrganizer": m.role == "organizer",
    }


@router.post("/squads/{squad_id}/bill/approve-estimate")
def approve_estimate(squad_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Demo mode: the organizer reviews and approves the estimated allocation."""
    squad, _ = svc.require_organizer(db, squad_id, user)
    if squad.restaurant_source != "demo":
        raise HTTPException(409, "Swiggy squads are approved against the real Swiggy cart")
    if squad.status != "locked":
        raise HTTPException(409, "Lock the cart first")
    snap = svc.approve_estimate(db, squad, user)
    log_activity(db, squad, user, "bill_reviewed", f"{user.name} reviewed the bill (₹{snap.total_paise / 100:.2f})")
    db.commit()
    publish_squad(squad.id, "bill", "activity", "payments", "squad")
    return svc.snapshot_dict(db, squad, snap)


@router.post("/squads/{squad_id}/bill/{snapshot_id}/approve")
def approve_actual(squad_id: int, snapshot_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    squad, _ = svc.require_organizer(db, squad_id, user)
    snap = db.get(BillSnapshot, snapshot_id)
    if snap is None or snap.squad_id != squad.id or snap.kind != "actual" or snap.superseded:
        raise HTTPException(404, "Bill not found or out of date; re-sync the Swiggy cart")
    if squad.status != "locked":
        raise HTTPException(409, "Lock the cart first")
    snap.approved_by, snap.approved_at = user.id, utcnow()
    db.flush()
    pay.open_collection(db, squad, snap, user)  # members pay their share of THIS bill before checkout
    log_activity(db, squad, user, "bill_reviewed", f"{user.name} approved the Swiggy bill (₹{snap.total_paise / 100:.2f})")
    db.commit()
    publish_squad(squad.id, "bill", "activity", "payments", "squad")
    return svc.snapshot_dict(db, squad, snap)


# --------------------------------------------------------------- checkout


def _require_locked(squad: Squad) -> None:
    if squad.status != "locked":
        raise HTTPException(409, "Lock the squad cart before checkout")


class DemoPlaceIn(BaseModel):
    confirm: bool
    # Accepted for older clients, but member payment choices are now made
    # individually in the squad payment screen rather than at final checkout.
    choice_key: str | None = None


@router.get("/squads/{squad_id}/checkout/demo/options")
def demo_options(squad_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    svc.require_organizer(db, squad_id, user)
    return DEMO_PAYMENT_OPTIONS


@router.post("/squads/{squad_id}/checkout/demo/place")
def demo_place(squad_id: int, body: DemoPlaceIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    # Keep the explicit legacy checkout organizer-only. The new demo payment
    # endpoint places the practice order automatically when the last share clears.
    squad, _ = svc.require_organizer(db, squad_id, user)
    if squad.restaurant_source != "demo":
        raise HTTPException(409, "Use the Swiggy checkout for this squad")
    _require_locked(squad)
    if not body.confirm:
        raise HTTPException(428, "Explicit confirmation is required")
    snap = svc.latest_snapshot(db, squad, "estimate")
    if snap is None or not snap.approved_at:
        raise HTTPException(409, "Review and approve the bill first")
    pay.require_all_paid(db, squad, snap)
    return order_dict(_place_demo_order(db, squad, user, snap))


def _place_demo_order(db: Session, squad: Squad, user: User, snap: BillSnapshot) -> Order:
    pay.claim_checkout(db, squad)
    order = start_order(db, user, source="demo", restaurant_ref=squad.restaurant_ref, restaurant_name=squad.restaurant_name,
                        squad_id=squad.id, simulated=True, commit=False)
    order.status = "placed"
    order.status_text = "Practice order placed (sample restaurant, not sent to Swiggy)"
    order.payment_method = "demo_split"
    order.payment_method_label = "Individual demo payments"
    order.payment_status = "simulated"
    order.total_paise = snap.total_paise
    order.items_snapshot = (squad.cart_snapshot or {}).get("items", [])
    order.pricing_snapshot = svc.snapshot_dict(db, squad, snap)
    order.address_label = squad.pickup_location.name if squad.pickup_location else squad.location_note
    svc.finalize_bill(db, squad, snap, order)
    squad.status = "ordered"
    log_activity(db, squad, user, "order_placed", f"{user.name} placed the combined demo order")
    notify(db, [m.user for m in svc.active_members(squad)], "order_confirmed", f"{squad.name}: order placed",
           f"Your squad order from {squad.restaurant_name} has been placed.", link=f"/orders/{order.id}", squad_id=squad.id)
    db.flush()
    outbox.emit(db, outbox.ORDER_CONFIRMED, "order", order.id, {"status": "placed", "squadId": squad.id, "source": "demo"},
                dedupe_key=f"order:{order.id}:placed")
    db.commit()
    publish_squad(squad.id, "squad", "bill", "order", "activity", "payments")
    return order


class SyncIn(BaseModel):
    allow_replace_other_restaurant: bool = False


@router.post("/squads/{squad_id}/swiggy/sync")
async def swiggy_sync(squad_id: int, body: SyncIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Copy the locked squad cart into the organizer's real Swiggy cart, read it
    back, compare, and re-allocate from the real totals."""
    squad, _ = svc.require_organizer(db, squad_id, user)
    if squad.restaurant_source != "swiggy":
        raise HTTPException(409, "This is a demo squad")
    _require_locked(squad)
    tools = swiggy_tools(db, user)
    items = svc.cart_items(db, squad)
    lines = [{"item_ref": i.item_ref, "name": i.name, "quantity": i.quantity, "customizations": i.customizations,
              "unit_price_paise": i.unit_price_paise} for i in items]
    res = await cart_service.push_cart(
        tools, restaurant_id=squad.restaurant_ref, restaurant_name=squad.restaurant_name,
        address_id=squad.swiggy_address_id, lines=lines, allow_replace_other_restaurant=body.allow_replace_other_restaurant,
    )
    if res["needsConfirmation"]:
        return {"needsConfirmation": True, "currentCart": res["currentCart"],
                "message": "Your Swiggy cart has items from another restaurant. Syncing will replace them."}
    cart = res["cart"]
    diffs = cart_service.compare_cart(lines, cart)
    blocking = [d for d in diffs if d["type"] in ("missing", "unexpected", "out_of_stock")]
    snapshot = None
    if not blocking:
        snap = svc.compute_actual(db, squad, cart, diffs)
        snapshot = svc.snapshot_dict(db, squad, snap)
        log_activity(db, squad, user, "swiggy_synced", f"Swiggy cart synced: ₹{snap.total_paise / 100:.2f}")
        db.commit()
        publish_squad(squad.id, "bill", "activity")
    return {"needsConfirmation": False, "cart": cart, "differences": diffs, "blocking": blocking, "bill": snapshot,
            "capRupees": payment_service.get_settings().swiggy_order_cap_rupees}


@router.get("/squads/{squad_id}/swiggy/coupons")
async def squad_coupons(squad_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    squad, _ = svc.require_organizer(db, squad_id, user)
    return await cart_service.list_coupons(swiggy_tools(db, user), squad.restaurant_ref, squad.swiggy_address_id)


class CouponIn(BaseModel):
    code: str = Field(min_length=1, max_length=40)
    cart_id: str | None = None


@router.post("/squads/{squad_id}/swiggy/coupons/apply")
async def squad_apply_coupon(squad_id: int, body: CouponIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    squad, _ = svc.require_organizer(db, squad_id, user)
    _require_locked(squad)
    res = await cart_service.apply_coupon(swiggy_tools(db, user), body.code, squad.swiggy_address_id, body.cart_id)
    # The bill must be re-synced from the real cart after a coupon attempt.
    actual = svc.latest_snapshot(db, squad, "actual")
    if actual:
        actual.superseded = True
        db.commit()
    return res


@router.get("/squads/{squad_id}/swiggy/payment-options")
async def squad_payment_options(squad_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    squad, _ = svc.require_organizer(db, squad_id, user)
    return await payment_service.get_payment_options(swiggy_tools(db, user), squad.swiggy_address_id)


class PlaceIn(BaseModel):
    choice_key: str
    expected_total: int
    confirm: bool
    note_to_restaurant: str | None = Field(default=None, max_length=200)


@router.post("/squads/{squad_id}/swiggy/place")
async def squad_place(squad_id: int, body: PlaceIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    squad, _ = svc.require_organizer(db, squad_id, user)
    if squad.restaurant_source != "swiggy":
        raise HTTPException(409, "This is a demo squad")
    _require_locked(squad)
    if not body.confirm:
        raise HTTPException(428, "Explicit confirmation is required to place a Swiggy order")
    snap = svc.latest_snapshot(db, squad, "actual")
    if snap is None or not snap.approved_at:
        raise HTTPException(409, "Sync the Swiggy cart and approve the bill first")
    if snap.total_paise != body.expected_total:
        raise HTTPException(409, "The bill changed. Review it again.")
    pay.require_all_paid(db, squad, snap)  # every member has cleared their share first
    tools = swiggy_tools(db, user)
    pay.claim_checkout(db, squad)
    order = start_order(db, user, source="swiggy", restaurant_ref=squad.restaurant_ref,
                        restaurant_name=squad.restaurant_name, squad_id=squad.id, simulated=False, commit=False)
    order.address_label = squad.swiggy_address_label
    db.commit()
    try:
        await payment_service.place_order(db, tools, order=order, address_id=squad.swiggy_address_id,
                                          choice_key=body.choice_key, expected_total_paise=snap.total_paise,
                                          note=body.note_to_restaurant)
    except SwiggyError:
        if order.status in ("failed", "placing"):
            order.status = "failed" if order.status == "placing" else order.status
            squad.status = "locked"  # nothing was placed; organizer may retry deliberately
        db.commit()
        publish_squad(squad.id, "squad", "order")
        raise
    _after_order_update(db, squad, order, user)
    return order_dict(order)


def _after_order_update(db: Session, squad: Squad, order: Order, actor: User) -> None:
    """Apply squad-level consequences of a (real) order status. Never claims
    success before Swiggy confirms."""
    if order.status == "placed" and squad.status in ("ordering", "locked"):
        snap = svc.latest_snapshot(db, squad, "actual")
        if snap and snap.total_paise != order.total_paise:
            log_activity(db, squad, actor, "bill_mismatch",
                         f"Swiggy charged ₹{order.total_paise / 100:.2f}; the approved bill was ₹{snap.total_paise / 100:.2f}.")
        if snap:
            svc.finalize_bill(db, squad, snap, order)
        squad.status = "ordered"
        log_activity(db, squad, actor, "order_confirmed", f"Swiggy confirmed the order #{order.swiggy_order_id}")
        order_status_notify(db, order, "placed", f"{squad.name}: your squad order has been placed",
                            f"Swiggy confirmed your order from {squad.restaurant_name}.")
    elif order.status == "pending_payment":
        log_activity(db, squad, actor, "payment_pending", "Waiting for UPI payment. The order is not placed yet.")
        order_status_notify(db, order, "payment_pending", f"{squad.name}: complete the UPI payment",
                            "The order is placed once Swiggy confirms the payment.", users=[squad.organizer],
                            link=f"/squads/{squad.id}/checkout")
    elif order.status in ("failed", "cancelled", "refund_initiated"):
        squad.status = "locked" if order.status == "failed" else squad.status
        log_activity(db, squad, actor, "payment_failed", order.status_text or "Payment did not complete")
        if order.status == "failed":
            order_status_notify(db, order, "payment_failed", f"{squad.name}: Swiggy payment failed",
                                order.status_text, users=[squad.organizer], link=f"/squads/{squad.id}/checkout")
        else:
            order_status_notify(db, order, order.status, f"{squad.name}: order {order.status.replace('_', ' ')}",
                                order.status_text)
    elif order.status == "unknown":
        log_activity(db, squad, actor, "order_unknown", order.status_text or "Order outcome unknown")
    elif order.status == "delivered" and squad.status == "ordered":
        squad.status = "completed"
        order_status_notify(db, order, "delivered", f"{squad.name}: your squad order has been delivered",
                            f"From {squad.restaurant_name}. Enjoy!")
    if order.payment_status == "paid" and order.status in ("placed", "delivered"):
        order_status_notify(db, order, "payment_successful", f"{squad.name}: Swiggy payment successful",
                            None, users=[squad.organizer])
    db.commit()
    publish_squad(squad.id, "squad", "bill", "order", "activity", "payments")


@router.get("/squads/{squad_id}/order")
def squad_order(squad_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    squad, _ = svc.require_member(db, squad_id, user)
    order = db.scalar(select(Order).where(Order.squad_id == squad.id).order_by(Order.id.desc()))
    return order_dict(order) if order else None


# ---------------------------------------------------------------- payments


@router.get("/squads/{squad_id}/payments")
def payments(squad_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    squad, _ = svc.require_member(db, squad_id, user)
    return pay.detail(db, squad, user.id)


class CoverIn(BaseModel):
    user_id: int
    amount: int = Field(gt=0, description="Amount in paise")


class AcknowledgeIn(BaseModel):
    bill_id: int
    covers: list[CoverIn] = Field(min_length=1, max_length=50)


class DemoSharePaymentIn(BaseModel):
    bill_id: int
    method: str = Field(pattern="^demo_(upi|card|cod)$")
    covers: list[CoverIn] = Field(min_length=1, max_length=50)


@router.post("/squads/{squad_id}/payments/demo/pay")
def simulate_demo_share_payment(squad_id: int, body: DemoSharePaymentIn,
                                user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Record demo share payment simulations; place the practice order when settled."""
    squad, _ = svc.require_member(db, squad_id, user)
    pay.simulate_demo_share_payment(db, squad, user, body.bill_id, body.method,
                                    [(c.user_id, c.amount) for c in body.covers])
    snap = pay.collection_bill(db, squad)
    order = None
    if snap and pay.summary(db, squad, snap)["ready"]:
        order = _place_demo_order(db, squad, user, snap)
    return {"payments": pay.detail(db, squad, user.id), "order": order_dict(order) if order else None}


@router.post("/squads/{squad_id}/payments/acknowledge")
def acknowledge_payment(squad_id: int, body: AcknowledgeIn, user: User = Depends(get_current_user),
                        db: Session = Depends(get_db)):
    """Record a member-reported contribution for a live Swiggy squad.

    This is not a payment-provider callback and does not prove that funds moved.
    Demo clients use the separate per-member payment simulation endpoint; this
    acknowledgement route remains available for older clients and tests.
    """
    squad, _ = svc.require_member(db, squad_id, user)
    pay.acknowledge(db, squad, user, body.bill_id, [(c.user_id, c.amount) for c in body.covers])
    return pay.detail(db, squad, user.id)


# ------------------------------------------------- settlements (orders placed before pay-first)


@router.get("/squads/{squad_id}/settlements")
def settlements(squad_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    squad, m = svc.require_member(db, squad_id, user)
    rows = list(db.scalars(select(Settlement).where(Settlement.squad_id == squad.id).order_by(Settlement.user_id)))
    total = sum(r.amount_paise for r in rows)
    collected = sum(r.amount_paise for r in rows if r.status in ("confirmed", "organizer_self"))
    return {
        "notice": "CamPal does not move money. Members repay the organizer outside the app (e.g. UPI); "
                  "these statuses are what members and the organizer report.",
        "simulatedOrder": squad.restaurant_source == "demo",
        "total": total,
        "collected": collected,
        "pending": total - collected,
        "isOrganizer": m.role == "organizer",
        "organizer": {"id": squad.organizer.id, "name": squad.organizer.name, "phone": squad.organizer.phone},
        "items": [{"userId": r.user_id, "name": r.user.name, "amount": r.amount_paise, "status": r.status,
                   "note": r.method_note, "markedAt": iso(r.marked_at), "confirmedAt": iso(r.confirmed_at)} for r in rows],
    }


def _settlement(db: Session, squad: Squad, user_id: int) -> Settlement:
    s = db.scalar(select(Settlement).where(Settlement.squad_id == squad.id, Settlement.user_id == user_id))
    if s is None:
        raise HTTPException(404, "No settlement for this member yet")
    return s


class MarkPaidIn(BaseModel):
    note: str | None = Field(default=None, max_length=120)


@router.post("/squads/{squad_id}/settlements/me/mark-paid")
def mark_paid(squad_id: int, body: MarkPaidIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    squad, _ = svc.require_member(db, squad_id, user)
    s = _settlement(db, squad, user.id)
    if s.status not in ("pending",):
        raise HTTPException(409, "Nothing to mark")
    s.status, s.marked_at, s.method_note = "marked_paid", utcnow(), body.note
    log_activity(db, squad, user, "settlement_marked", f"{user.name} says they paid ₹{s.amount_paise / 100:.2f}")
    notify(db, [squad.organizer], "settlement_requested", f"{user.name} marked ₹{s.amount_paise / 100:.2f} as paid",
           "Confirm once you receive it.", link=f"/squads/{squad.id}/settlement", squad_id=squad.id)
    db.commit()
    publish_squad(squad.id, "settlement", "activity")
    return {"ok": True}


@router.post("/squads/{squad_id}/settlements/{user_id}/confirm")
def confirm_received(squad_id: int, user_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    squad, _ = svc.require_organizer(db, squad_id, user)
    s = _settlement(db, squad, user_id)
    if s.status not in ("pending", "marked_paid"):
        raise HTTPException(409, "Already settled")
    s.status, s.confirmed_at = "confirmed", utcnow()
    log_activity(db, squad, user, "settlement_confirmed", f"{user.name} confirmed receiving ₹{s.amount_paise / 100:.2f} from {s.user.name}")
    notify(db, [s.user], "settlement_confirmed", f"{user.name} confirmed your payment of ₹{s.amount_paise / 100:.2f}",
           link=f"/squads/{squad.id}/settlement", squad_id=squad.id)
    db.commit()
    publish_squad(squad.id, "settlement", "activity")
    return {"ok": True}


@router.post("/squads/{squad_id}/settlements/{user_id}/reopen")
def reopen(squad_id: int, user_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    squad, _ = svc.require_organizer(db, squad_id, user)
    s = _settlement(db, squad, user_id)
    if s.status == "organizer_self":
        raise HTTPException(409, "The organizer's own share has no settlement")
    s.status, s.confirmed_at, s.marked_at = "pending", None, None
    db.commit()
    publish_squad(squad.id, "settlement")
    return {"ok": True}


# ------------------------------------------------------------ shared rooms list


@router.get("/squads/{squad_id}/shared")
def shared_rooms(squad_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    squad, _ = svc.require_member(db, squad_id, user)
    rooms = db.scalars(select(SharedItemRoom).where(SharedItemRoom.squad_id == squad.id).order_by(SharedItemRoom.id.desc()))
    return [room_dict(r, user.id) for r in rooms]


__all__ = ["router", "_after_order_update", "timedelta"]
