"""Squad Orders domain logic. All authorization and deadline/lock rules are
enforced here (backend), never only in the UI."""

from __future__ import annotations

from datetime import datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import random_join_code, random_token
from app.core.time import utcnow
from app.models import (
    BillSnapshot,
    Invitation,
    MemberAllocation,
    Order,
    SharedItemRoom,
    Squad,
    SquadCartItem,
    SquadMember,
    User,
)
from app.services.allocation import (
    AllocationError,
    BillLine,
    Charges,
    allocate,
    estimate_demo_charges,
    shared_weights,
    split_by_weights,
)
from app.services import outbox, payments

# Order statuses after which nothing is being placed or delivered any more.
ORDER_DONE = ("delivered", "cancelled", "failed", "payment_failed")
from app.services.events import log_activity, notify, publish_squad


# ------------------------------------------------------------------ access


def get_squad(db: Session, squad_id: int) -> Squad:
    squad = db.get(Squad, squad_id)
    if squad is None or (squad.group is not None and squad.group.deleted_at is not None):
        raise HTTPException(404, "Squad not found")
    return squad


def active_member(squad: Squad, user_id: int) -> SquadMember | None:
    return next((m for m in squad.members if m.user_id == user_id and m.status == "active"), None)


def require_member(db: Session, squad_id: int, user: User) -> tuple[Squad, SquadMember]:
    squad = get_squad(db, squad_id)
    m = active_member(squad, user.id)
    if m is None:
        # Private squads do not reveal existence to non-members
        raise HTTPException(404 if squad.is_private else 403, "Squad not found" if squad.is_private else "Join this squad first")
    return squad, m


def require_organizer(db: Session, squad_id: int, user: User) -> tuple[Squad, SquadMember]:
    squad, m = require_member(db, squad_id, user)
    if m.role != "organizer":
        raise HTTPException(403, "Only the organizer can do this")
    return squad, m


def active_members(squad: Squad) -> list[SquadMember]:
    return sorted([m for m in squad.members if m.status == "active"], key=lambda m: (m.role != "organizer", m.joined_at))


def ensure_cart_editable(squad: Squad) -> None:
    if squad.status != "open":
        raise HTTPException(409, "The squad cart is locked")
    if utcnow() > squad.order_deadline:
        raise HTTPException(409, "The ordering deadline has passed")


# ------------------------------------------------------------- invitations


def create_invitation(db: Session, squad: Squad, user: User, valid_hours: int | None = None) -> Invitation:
    now = utcnow()
    for inv in db.scalars(select(Invitation).where(Invitation.squad_id == squad.id, Invitation.revoked_at.is_(None))):
        inv.revoked_at = now
    expires = squad.join_deadline if valid_hours is None else min(squad.join_deadline, now + timedelta(hours=valid_hours))
    for _ in range(10):
        inv = Invitation(
            squad_id=squad.id, token=random_token(24), join_code=random_join_code(6), created_by=user.id, expires_at=expires
        )
        db.add(inv)
        try:
            db.flush()
            return inv
        except IntegrityError:  # astronomically unlikely code collision
            db.rollback()
    raise HTTPException(500, "Could not generate an invitation")


def current_invitation(db: Session, squad: Squad) -> Invitation | None:
    return db.scalar(
        select(Invitation)
        .where(Invitation.squad_id == squad.id, Invitation.revoked_at.is_(None))
        .order_by(Invitation.id.desc())
    )


def find_invitation(db: Session, *, token: str | None = None, code: str | None = None) -> Invitation:
    if token:
        inv = db.scalar(select(Invitation).where(Invitation.token == token))
    elif code:
        inv = db.scalar(select(Invitation).where(Invitation.join_code == code.strip().upper()))
    else:
        inv = None
    if inv is None:
        raise HTTPException(404, "This invitation is invalid")
    return inv


def invitation_problem(inv: Invitation, squad: Squad) -> str | None:
    now = utcnow()
    if inv.revoked_at:
        return "This invitation has been revoked by the organizer."
    if inv.expires_at < now:
        return "This invitation has expired."
    if squad.status != "open":
        return "This squad is no longer accepting members (cart locked or order placed)."
    if squad.join_deadline < now:
        return "The joining deadline for this squad has passed."
    if squad.member_limit and len(active_members(squad)) >= squad.member_limit:
        return "This squad is full."
    return None


def invite_urls(inv: Invitation) -> dict:
    s = get_settings()
    return {
        "token": inv.token,
        "joinCode": inv.join_code,
        "url": f"{s.frontend_url.rstrip('/')}/join/{inv.token}",
        "expiresAt": inv.expires_at,
    }


def join_squad(db: Session, squad: Squad, inv: Invitation, user: User) -> SquadMember:
    if inv.squad_id != squad.id:
        raise HTTPException(400, "Invitation does not belong to this squad")
    existing = next((m for m in squad.members if m.user_id == user.id), None)
    if existing and existing.status == "active":
        raise HTTPException(409, "You are already a member of this squad")
    if existing and existing.status == "removed":
        raise HTTPException(403, "The organizer removed you from this squad")
    problem = invitation_problem(inv, squad)
    if problem:
        raise HTTPException(410, problem)
    if existing:  # rejoining after leaving
        existing.status = "active"
        existing.joined_at = utcnow()
        member = existing
    else:
        member = SquadMember(squad_id=squad.id, user_id=user.id, role="member")
        db.add(member)
    inv.use_count += 1
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "You are already a member of this squad") from None
    log_activity(db, squad, user, "member_joined", f"{user.name} joined the squad")
    notify(db, [squad.organizer], "member_joined", f"{user.name} joined {squad.name}", link=f"/squads/{squad.id}",
           squad_id=squad.id, exclude_user_id=user.id)
    db.commit()
    publish_squad(squad.id, "members", "activity")
    return member


def _unfinished_real_order(db: Session, squad: Squad) -> bool:
    """A real Swiggy order for this squad that is still being placed or delivered."""
    return db.scalar(select(Order.id).where(Order.squad_id == squad.id, Order.is_simulated.is_(False),
                                            Order.status.not_in(ORDER_DONE)).limit(1)) is not None


def leave_consequences(db: Session, squad: Squad, member: SquadMember) -> dict:
    """What leaving would do, so the member is warned before confirming (and the
    backend can insist on that confirmation)."""
    others = [m for m in active_members(squad) if m.user_id != member.user_id]
    st = squad.status
    out: dict = {"canLeave": True, "reason": None, "warnings": [], "newOrganizer": None,
                 "cancelsSquad": False, "unlocksCart": False, "outstanding": 0}
    if st == "ordering":
        out.update(canLeave=False, reason="The order is being placed right now. Try again in a minute.")
        return out
    if member.role == "organizer" and _unfinished_real_order(db, squad):
        out.update(canLeave=False, reason="You placed this order on your Swiggy account. You can leave once it's delivered.")
        return out
    if st in ("open", "locked"):
        mine = sum(1 for it in cart_items(db, squad) if it.user_id == member.user_id)
        if mine:
            out["warnings"].append(f"Your {mine} item{'s' if mine != 1 else ''} will be removed from the squad cart.")
    if st == "locked":
        owed, helpers = payments.outstanding(db, squad, member.user_id)
        out["outstanding"] = owed
        if owed > 0:
            out["warnings"].append(f"You haven't covered your share yet: {payments._rs(owed)} is still outstanding. "
                                   "Leaving removes it from the bill.")
        if helpers:
            out["warnings"].append(f"{', '.join(helpers)} covered part of your share; that confirmation will be voided.")
        out["unlocksCart"] = bool(others)
        if others:
            out["warnings"].append("The cart will be unlocked and the bill recalculated without you, so everyone's "
                                   "payment confirmations are reset.")
    if member.role == "organizer":
        if others:
            new = sorted(others, key=lambda m: (m.joined_at, m.id))[0]
            out["newOrganizer"] = new.user.name
            out["warnings"].append(f"{new.user.name} becomes the organizer.")
        elif st in ("open", "locked"):
            out["cancelsSquad"] = True
            out["warnings"].append("You're the last member, so this squad order will be cancelled.")
    if st in ("ordered", "completed", "cancelled"):
        out["warnings"].append("Your past order and payment records are kept.")
    return out


def withdraw_bill(db: Session, squad: Squad, actor: User | None, why: str) -> None:
    """The locked cart is no longer the bill (unlocked, cancelled, deleted, or a
    member left): supersede the snapshots and void payment confirmations."""
    for b in db.scalars(select(BillSnapshot).where(BillSnapshot.squad_id == squad.id, BillSnapshot.kind != "final")):
        b.superseded = True
    payments.suspend_collection(db, squad, actor, why)


def _transfer_organizer(db: Session, squad: Squad, leaving: SquadMember, new: SquadMember) -> None:
    leaving.role, new.role = "member", "organizer"
    squad.organizer_id = new.user_id
    # The delivery address belonged to the old organizer's Swiggy account.
    squad.swiggy_address_id = None
    squad.swiggy_address_label = None
    if squad.group is not None and squad.group.organizer_id == leaving.user_id:
        squad.group.organizer_id = new.user_id


def leave_squad(db: Session, squad: Squad, member: SquadMember, user: User, *, confirmed: bool) -> dict:
    info = leave_consequences(db, squad, member)
    if not info["canLeave"]:
        raise HTTPException(409, info["reason"])
    if info["warnings"] and not confirmed:
        raise HTTPException(428, "Please review what leaving does and confirm: " + " ".join(info["warnings"]))
    others = [m for m in active_members(squad) if m.user_id != user.id]
    if squad.status == "locked":
        squad.status, squad.locked_at, squad.cart_snapshot = "open", None, None
        withdraw_bill(db, squad, user, f"{user.name} left the squad.")
    if squad.status == "open":
        _remove_member_items(db, squad, user.id)
    member.status = "left"
    log_activity(db, squad, user, "member_left", f"{user.name} left the squad")
    if member.role == "organizer":
        if others:
            new = sorted(others, key=lambda m: (m.joined_at, m.id))[0]
            _transfer_organizer(db, squad, member, new)
            log_activity(db, squad, None, "organizer_changed", f"{new.user.name} is now the organizer")
            notify(db, [new.user], "member_left", f"You're now the organizer of {squad.name}",
                   f"{user.name} left the squad. You can now lock the cart and place the order.",
                   link=f"/squads/{squad.id}", squad_id=squad.id)
        elif squad.status == "open":
            squad.status = "cancelled"
            log_activity(db, squad, None, "squad_cancelled", "The squad was cancelled because every member left")
    if info["unlocksCart"]:
        log_activity(db, squad, None, "cart_unlocked", f"The cart was unlocked because {user.name} left")
    notify(db, [m.user for m in others], "member_left", f"{user.name} left {squad.name}",
           "The cart was unlocked and the bill will be recalculated." if info["unlocksCart"] else None,
           link=f"/squads/{squad.id}", squad_id=squad.id)
    db.commit()
    publish_squad(squad.id, "squad", "members", "cart", "activity", "shared", "bill", "payments")
    return info


def cancel_squad(db: Session, squad: Squad, actor: User | None, why: str) -> None:
    """Cancel an open or locked squad order, voiding any payment confirmations."""
    if squad.status == "locked":
        withdraw_bill(db, squad, actor, why)
    squad.status = "cancelled"


def remove_member(db: Session, squad: Squad, organizer: User, user_id: int) -> None:
    target = active_member(squad, user_id)
    if target is None:
        raise HTTPException(404, "Member not found")
    if target.role == "organizer":
        raise HTTPException(409, "The organizer cannot be removed")
    if squad.status != "open":
        raise HTTPException(409, "Members cannot be removed after the cart is locked")
    _remove_member_items(db, squad, user_id)
    target.status = "removed"
    log_activity(db, squad, organizer, "member_removed", f"{organizer.name} removed {target.user.name}")
    notify(db, [target.user], "member_removed", f"You were removed from {squad.name}", squad_id=squad.id)
    db.commit()
    publish_squad(squad.id, "members", "cart", "activity", "shared")


def _remove_member_items(db: Session, squad: Squad, user_id: int) -> None:
    for item in db.scalars(select(SquadCartItem).where(SquadCartItem.squad_id == squad.id, SquadCartItem.user_id == user_id)):
        if item.shared_room_id:
            room = db.get(SharedItemRoom, item.shared_room_id)
            if room:
                room.status = "cancelled"
        db.delete(item)
    for room in db.scalars(select(SharedItemRoom).where(SharedItemRoom.squad_id == squad.id, SharedItemRoom.status.in_(["open", "agreed"]))):
        if room.creator_id == user_id:
            room.status = "cancelled"
        else:
            for p in room.participants:
                if p.user_id == user_id:
                    p.status = "declined"
                    p.confirmed_version = None


# -------------------------------------------------------------------- lock


def cart_items(db: Session, squad: Squad) -> list[SquadCartItem]:
    return list(db.scalars(select(SquadCartItem).where(SquadCartItem.squad_id == squad.id).order_by(SquadCartItem.id)))


def lock_cart(db: Session, squad: Squad, user: User) -> None:
    if squad.status != "open":
        raise HTTPException(409, "The cart is already locked")
    items = cart_items(db, squad)
    if not items:
        raise HTTPException(409, "Add at least one item before locking the cart")
    open_rooms = db.scalars(
        select(SharedItemRoom).where(SharedItemRoom.squad_id == squad.id, SharedItemRoom.status.in_(["open", "agreed"]))
    ).all()
    # Atomic transition: two concurrent "lock" requests can't both succeed.
    locked_at = utcnow()
    res = db.execute(update(Squad).where(Squad.id == squad.id, Squad.status == "open")
                     .values(status="locked", locked_at=locked_at))
    if res.rowcount != 1:
        db.rollback()
        raise HTTPException(409, "The cart is already locked")
    db.refresh(squad)
    squad.cart_snapshot = {
        "lockedAt": squad.locked_at.isoformat() + "Z",
        "items": [_item_snapshot(i) for i in items],
        "unfinishedSharedRooms": [{"id": r.id, "name": r.item_name} for r in open_rooms],
    }
    for r in open_rooms:  # unfinished shared rooms cannot change the locked cart
        r.status = "cancelled"
    log_activity(db, squad, user, "cart_locked", f"{user.name} locked the cart ({len(items)} items)")
    if squad.restaurant_source != "demo":  # demo: the split is ready now, members get their share instead
        notify(db, [m.user for m in active_members(squad)], "cart_locked", f"{squad.name}: cart locked",
               "The organizer is fetching Swiggy's final bill. You'll see your exact share before you pay.",
               link=f"/squads/{squad.id}/payments", squad_id=squad.id, exclude_user_id=user.id)
    db.flush()
    if squad.restaurant_source == "demo":
        # The estimate is the bill for sample restaurants: approve it and open payments.
        approve_estimate(db, squad, user)
    outbox.emit(db, outbox.SQUAD_LOCKED, "squad", squad.id, {"lockedAt": squad.cart_snapshot["lockedAt"]},
                dedupe_key=f"squad.locked:{squad.id}:{squad.cart_snapshot['lockedAt']}")
    db.commit()
    publish_squad(squad.id, "squad", "cart", "activity", "shared", "bill", "payments")


def unlock_cart(db: Session, squad: Squad, user: User) -> None:
    if squad.status != "locked":
        raise HTTPException(409, "Only a locked cart (before checkout) can be unlocked")
    if utcnow() > squad.order_deadline:
        raise HTTPException(409, "The ordering deadline has passed; extend it before unlocking")
    squad.status = "open"
    squad.locked_at = None
    squad.cart_snapshot = None
    withdraw_bill(db, squad, user, f"{user.name} unlocked the cart.")
    log_activity(db, squad, user, "cart_unlocked", f"{user.name} unlocked the cart")
    db.commit()
    publish_squad(squad.id, "squad", "cart", "activity", "bill", "payments")


def _item_snapshot(i: SquadCartItem) -> dict:
    return {
        "id": i.id, "userId": i.user_id, "userName": i.user.name, "itemRef": i.item_ref, "name": i.name,
        "isVeg": i.is_veg, "unitPricePaise": i.unit_price_paise, "quantity": i.quantity,
        "customizations": i.customizations, "sharedRoomId": i.shared_room_id, "note": i.note,
    }


# --------------------------------------------------------------------- bill


def _line_weights(db: Session, item: SquadCartItem) -> tuple[dict[int, int], str]:
    if item.shared_room_id:
        room = db.get(SharedItemRoom, item.shared_room_id)
        if room and room.status == "added":
            parts = {p.user_id: p.share_weight for p in room.participants if p.status == "joined"}
            if parts:
                return shared_weights(room.split_method, parts), room.split_method
    return {item.user_id: 1}, "single"


def bill_lines_from_items(db: Session, items: list[SquadCartItem]) -> list[tuple[SquadCartItem, BillLine]]:
    out = []
    for it in items:
        weights, method = _line_weights(db, it)
        out.append((it, BillLine(
            key=f"item:{it.id}", name=it.name, amount_paise=it.unit_price_paise * it.quantity, weights=weights,
            quantity=it.quantity, shared=method != "single", split_method=method,
        )))
    return out


def _save_snapshot(db: Session, squad: Squad, kind: str, source: str, result, charges: Charges, lines: list[BillLine],
                   differences: list | None = None) -> BillSnapshot:
    for b in db.scalars(select(BillSnapshot).where(BillSnapshot.squad_id == squad.id, BillSnapshot.kind == kind,
                                                   BillSnapshot.superseded.is_(False))):
        b.superseded = True
    snap = BillSnapshot(
        squad_id=squad.id, kind=kind, source=source, item_total_paise=result.item_total,
        tax_paise=charges.tax, packaging_paise=charges.packaging, delivery_paise=charges.delivery,
        platform_fee_paise=charges.platform_fee, other_charges_paise=charges.other, discount_paise=charges.discount,
        total_paise=result.grand_total,
        lines=[{"key": ln.key, "name": ln.name, "amount_paise": ln.amount_paise, "quantity": ln.quantity,
                "shared": ln.shared, "split_method": ln.split_method, "weights": {str(k): v for k, v in ln.weights.items()}}
               for ln in lines],
        differences=differences or [],
    )
    db.add(snap)
    db.flush()
    for uid, share in result.members.items():
        db.add(MemberAllocation(bill_id=snap.id, user_id=uid, items_paise=share.items, charges_paise=share.charges,
                                discount_paise=share.discount, total_paise=share.total, lines=share.lines))
    db.flush()
    return snap


def approve_estimate(db: Session, squad: Squad, user: User) -> BillSnapshot:
    """Persist and approve the estimate (sample restaurants), then open payments."""
    est = compute_estimate(db, squad, persist=True, commit=False)
    snap = db.get(BillSnapshot, est["snapshotId"])
    snap.approved_by, snap.approved_at = user.id, utcnow()
    db.flush()
    payments.open_collection(db, squad, snap, user)
    return snap


def compute_estimate(db: Session, squad: Squad, *, persist: bool, commit: bool = True) -> dict:
    items = cart_items(db, squad)
    pairs = bill_lines_from_items(db, items)
    lines = [bl for _, bl in pairs]
    item_total = sum(ln.amount_paise for ln in lines)
    if squad.restaurant_source == "demo":
        charges = estimate_demo_charges(item_total, len(lines))
        note = "Taxes and fees are calculated with CamPal's standard schedule for this restaurant."
    else:
        charges = Charges()
        note = "Food only. Swiggy's taxes, delivery and discounts appear once the organizer syncs the real Swiggy cart."
    members = [m.user_id for m in active_members(squad)]
    try:
        result = allocate(lines, charges, members)
    except AllocationError as exc:
        raise HTTPException(422, str(exc)) from exc
    snap_id = None
    if persist:
        snap = _save_snapshot(db, squad, "estimate", squad.restaurant_source, result, charges, lines)
        if commit:
            db.commit()
        snap_id = snap.id
    return {"snapshotId": snap_id, "note": note, **_result_dict(db, squad, result, charges, lines)}


def compute_actual(db: Session, squad: Squad, swiggy_cart: dict, differences: list[dict]) -> BillSnapshot:
    """Re-allocate using the REAL Swiggy cart totals (paise)."""
    items = cart_items(db, squad)
    pairs = bill_lines_from_items(db, items)
    by_ref: dict[str, list[tuple[SquadCartItem, BillLine]]] = {}
    for it, bl in pairs:
        by_ref.setdefault(str(it.item_ref), []).append((it, bl))
    actual_by_ref: dict[str, int] = {}
    for sit in swiggy_cart["items"]:
        actual_by_ref[sit["menuItemId"]] = actual_by_ref.get(sit["menuItemId"], 0) + int(sit["total"] or 0)
    unexpected = [ref for ref in actual_by_ref if ref not in by_ref]
    if unexpected:
        raise HTTPException(409, "The Swiggy cart contains items that are not in this squad order. Re-sync the cart.")
    lines: list[BillLine] = []
    for ref, group in by_ref.items():
        if ref not in actual_by_ref:
            raise HTTPException(409, f"'{group[0][0].name}' is missing from the Swiggy cart. Resolve it before checkout.")
        weights = {idx: max(bl.amount_paise, 1) for idx, (_, bl) in enumerate(group)}
        split = split_by_weights(actual_by_ref[ref], weights)
        for idx, (_, bl) in enumerate(group):
            lines.append(BillLine(key=bl.key, name=bl.name, amount_paise=split[idx], weights=bl.weights,
                                  quantity=bl.quantity, shared=bl.shared, split_method=bl.split_method))
    pr = swiggy_cart["pricing"]
    a = sum(ln.amount_paise for ln in lines)
    discount = swiggy_cart["coupon"]["discount"] if swiggy_cart["coupon"]["applied"] else 0
    residual = pr["toPay"] - a + discount  # everything charged on top of items
    if residual < 0:
        discount += -residual
        residual = 0
    tax, delivery = pr["taxesAndCharges"], pr["deliveryCharge"]
    if tax + delivery <= residual:
        charges = Charges(tax=tax, delivery=delivery, other=residual - tax - delivery, discount=discount)
    else:
        charges = Charges(other=residual, discount=discount)
    result = allocate(lines, charges, [m.user_id for m in active_members(squad)])
    if result.grand_total != pr["toPay"]:
        raise HTTPException(500, "Bill reconciliation failed")
    snap = _save_snapshot(db, squad, "actual", "swiggy", result, charges, lines, differences)
    db.commit()
    return snap


def snapshot_dict(db: Session, squad: Squad, snap: BillSnapshot) -> dict:
    names = {m.user_id: m.user.name for m in squad.members}
    return {
        "snapshotId": snap.id,
        "kind": snap.kind,
        "source": snap.source,
        "itemTotal": snap.item_total_paise,
        "charges": {"tax": snap.tax_paise, "packaging": snap.packaging_paise, "delivery": snap.delivery_paise,
                    "platformFee": snap.platform_fee_paise, "other": snap.other_charges_paise},
        "discount": snap.discount_paise,
        "total": snap.total_paise,
        "members": [
            {"userId": a.user_id, "name": names.get(a.user_id, a.user.name), "items": a.items_paise,
             "charges": a.charges_paise, "discount": a.discount_paise, "total": a.total_paise, "lines": a.lines}
            for a in sorted(snap.allocations, key=lambda a: a.user_id)
        ],
        "lines": snap.lines,
        "differences": snap.differences,
        "approvedAt": _iso(snap.approved_at),
        "createdAt": _iso(snap.created_at),
    }


def _result_dict(db: Session, squad: Squad, result, charges: Charges, lines: list[BillLine]) -> dict:
    names = {m.user_id: m.user.name for m in squad.members}
    return {
        "kind": "estimate",
        "source": squad.restaurant_source,
        "itemTotal": result.item_total,
        "charges": {"tax": charges.tax, "packaging": charges.packaging, "delivery": charges.delivery,
                    "platformFee": charges.platform_fee, "other": charges.other},
        "discount": charges.discount,
        "total": result.grand_total,
        "members": [
            {"userId": uid, "name": names.get(uid, "Member"), "items": s.items, "charges": s.charges,
             "discount": s.discount, "total": s.total, "lines": s.lines}
            for uid, s in sorted(result.members.items())
        ],
        "lines": [{"key": ln.key, "name": ln.name, "amount_paise": ln.amount_paise, "shared": ln.shared,
                   "split_method": ln.split_method} for ln in lines],
        "differences": [],
    }


def latest_snapshot(db: Session, squad: Squad, kind: str) -> BillSnapshot | None:
    return db.scalar(
        select(BillSnapshot)
        .where(BillSnapshot.squad_id == squad.id, BillSnapshot.kind == kind, BillSnapshot.superseded.is_(False))
        .order_by(BillSnapshot.id.desc())
    )


def finalize_bill(db: Session, squad: Squad, snap: BillSnapshot, order: Order) -> BillSnapshot:
    """Freeze the approved snapshot as FINAL. Never changed afterwards. Members
    already paid their shares before checkout, so no settlement is opened."""
    if latest_snapshot(db, squad, "final"):
        return latest_snapshot(db, squad, "final")
    final = BillSnapshot(
        squad_id=squad.id, kind="final", source=snap.source, item_total_paise=snap.item_total_paise,
        tax_paise=snap.tax_paise, packaging_paise=snap.packaging_paise, delivery_paise=snap.delivery_paise,
        platform_fee_paise=snap.platform_fee_paise, other_charges_paise=snap.other_charges_paise,
        discount_paise=snap.discount_paise, total_paise=snap.total_paise, lines=snap.lines,
        differences=snap.differences, approved_by=snap.approved_by, approved_at=snap.approved_at,
    )
    db.add(final)
    db.flush()
    for a in snap.allocations:
        db.add(MemberAllocation(bill_id=final.id, user_id=a.user_id, items_paise=a.items_paise,
                                charges_paise=a.charges_paise, discount_paise=a.discount_paise,
                                total_paise=a.total_paise, lines=a.lines))
    db.flush()
    return final


# ------------------------------------------------------------ serialization


def user_brief(u: User) -> dict:
    return {"id": u.id, "name": u.name, "avatarUrl": u.avatar_url}


def deadline_info(dt: datetime) -> dict:
    return {"at": dt, "passed": utcnow() > dt}


def checkout_phase(db: Session, squad: Squad, pay: dict | None) -> str:
    """The checkout state machine, derived from the stored status so there is one
    source of truth (``squads.status``, changed only by guarded UPDATEs):

      open                       CART_OPEN
      locked, no approved bill   CART_LOCKED
      locked, shares unpaid      CONTRIBUTIONS_PENDING
      locked, everyone cleared   CHECKOUT_READY  (contributions complete)
      locked after a failed try  ORDER_FAILED    (organizer may retry)
      ordering                   CHECKOUT_IN_PROGRESS
      ordered / completed        ORDER_CONFIRMED
      cancelled                  ORDER_CANCELLED
    """
    st = squad.status
    if st == "open":
        return "CART_OPEN"
    if st == "ordering":
        return "CHECKOUT_IN_PROGRESS"
    if st in ("ordered", "completed"):
        return "ORDER_CONFIRMED"
    if st == "cancelled":
        return "ORDER_CANCELLED"
    last = db.scalar(select(Order.status).where(Order.squad_id == squad.id).order_by(Order.id.desc()).limit(1))
    if last == "failed":
        return "ORDER_FAILED"
    if not pay or not pay.get("open"):
        return "CART_LOCKED"
    return "CHECKOUT_READY" if pay.get("ready") else "CONTRIBUTIONS_PENDING"


def squad_summary(db: Session, squad: Squad, viewer_id: int | None) -> dict:
    items = cart_items(db, squad)
    members = active_members(squad)
    by_user: dict[int, int] = {}
    for it in items:
        by_user[it.user_id] = by_user.get(it.user_id, 0) + it.unit_price_paise * it.quantity
    me = active_member(squad, viewer_id) if viewer_id else None
    group = squad.group
    order_number = order_count = 1
    if group is not None:
        ids = list(db.scalars(select(Squad.id).where(Squad.group_id == group.id).order_by(Squad.id)))
        order_count, order_number = len(ids), (ids.index(squad.id) + 1 if squad.id in ids else len(ids))
    pay = payments.summary(db, squad, payments.collection_bill(db, squad)) if squad.status != "open" else None
    return {
        "id": squad.id,
        "phase": checkout_phase(db, squad, pay),
        "group": {"id": group.id if group else None, "name": group.name if group else squad.name,
                  "archived": bool(group and group.archived_at), "orderNumber": order_number, "orderCount": order_count},
        "payments": pay,
        "name": squad.name,
        "status": squad.status,
        "isPrivate": squad.is_private,
        "campus": {"id": squad.campus.id, "name": squad.campus.name} if squad.campus else None,
        "restaurant": {"source": squad.restaurant_source, "id": squad.restaurant_ref, "name": squad.restaurant_name,
                       "imageUrl": squad.restaurant_image},
        "organizer": user_brief(squad.organizer),
        "pickupLocation": {"id": squad.pickup_location.id, "name": squad.pickup_location.name} if squad.pickup_location else None,
        "locationNote": squad.location_note,
        "orderWindow": {"id": squad.order_window.id, "name": squad.order_window.name,
                        "start": squad.order_window.start_time, "end": squad.order_window.end_time} if squad.order_window else None,
        "joinDeadline": squad.join_deadline,
        "orderDeadline": squad.order_deadline,
        "joinDeadlinePassed": utcnow() > squad.join_deadline,
        "orderDeadlinePassed": utcnow() > squad.order_deadline,
        "memberLimit": squad.member_limit,
        "memberCount": len(members),
        "members": [
            {**user_brief(m.user), "role": m.role, "joinedAt": m.joined_at, "subtotal": by_user.get(m.user_id, 0),
             "itemCount": sum(1 for it in items if it.user_id == m.user_id), "selectionsDone": m.selections_done}
            for m in members
        ],
        "itemCount": sum(it.quantity for it in items),
        "cartTotal": sum(by_user.values()),
        "myRole": me.role if me else None,
        "isMember": me is not None,
        "lockedAt": squad.locked_at,
        "swiggyAddressLabel": squad.swiggy_address_label if me and me.role == "organizer" else None,
        "hasSwiggyAddress": bool(squad.swiggy_address_id),
        "createdAt": squad.created_at,
    }


def _iso(dt: datetime | None) -> str | None:
    return dt.isoformat() + "Z" if dt else None
