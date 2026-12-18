"""Shared Item Rooms.

Rules:
* Each participant has their OWN preference; it is never overwritten by others.
* The room has one *proposal* (a configuration + split) with a version number.
  Any change bumps the version and clears every confirmation.
* Agreement = every invitee responded, at least two joined, and every joined
  participant confirmed the current version.
* Only customizations returned by the restaurant menu are accepted
  (validated by ``price_selection``).
"""

from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.integrations.swiggy_mcp.food_service import SelectionError, describe_selection, price_selection
from app.models import SharedItemParticipant, SharedItemRoom, Squad, SquadCartItem, User
from app.services.allocation import AllocationError, shared_weights, split_by_weights
from app.services.events import log_activity, notify, publish_squad
from app.services.squads import active_member, active_members, ensure_cart_editable

SPLIT_METHODS = {"equal", "percentage", "quantity"}


def get_room(db: Session, squad: Squad, room_id: int) -> SharedItemRoom:
    room = db.get(SharedItemRoom, room_id)
    if room is None or room.squad_id != squad.id:
        raise HTTPException(404, "Shared item not found")
    return room


def participant(room: SharedItemRoom, user_id: int) -> SharedItemParticipant | None:
    return next((p for p in room.participants if p.user_id == user_id), None)


def _require_open(room: SharedItemRoom) -> None:
    if room.status not in ("open", "agreed"):
        raise HTTPException(409, f"This shared item is {room.status}")


def _require_joined(room: SharedItemRoom, user: User) -> SharedItemParticipant:
    p = participant(room, user.id)
    if p is None or p.status != "joined":
        raise HTTPException(403, "Join this shared item first")
    return p


def _validate_selection(room: SharedItemRoom, selection: dict | None) -> tuple[int, dict]:
    try:
        return price_selection(room.item_snapshot, selection)
    except SelectionError as exc:
        raise HTTPException(422, str(exc)) from exc


def _validate_split(method: str, weights: dict[int, int | None], total_units: int | None) -> None:
    if method not in SPLIT_METHODS:
        raise HTTPException(422, "Unknown split method")
    try:
        shared_weights(method, weights)
    except AllocationError as exc:
        raise HTTPException(422, str(exc)) from exc
    if method == "quantity" and total_units and sum(int(w or 0) for w in weights.values()) != total_units:
        raise HTTPException(422, f"Units must add up to {total_units}")


def _bump(room: SharedItemRoom, by: User) -> None:
    room.proposal_version += 1
    room.proposal_by = by.id
    for p in room.participants:
        p.confirmed_version = None
    room.status = "open"


def _recompute_agreement(room: SharedItemRoom) -> None:
    if room.status not in ("open", "agreed"):
        return
    joined = [p for p in room.participants if p.status == "joined"]
    pending = [p for p in room.participants if p.status == "invited"]
    weights_ok = True
    try:
        if room.split_method != "equal":
            _validate_split(room.split_method, {p.user_id: p.share_weight for p in joined}, room.total_units)
    except HTTPException:
        weights_ok = False
    agreed = (
        not pending
        and len(joined) >= 2
        and weights_ok
        and room.proposal.get("_valid", False)
        and all(p.confirmed_version == room.proposal_version for p in joined)
    )
    room.status = "agreed" if agreed else "open"


def _source_line(db: Session, squad: Squad, creator: User, item_ref: str, source_cart_item_id: int | None,
                 before=None) -> SquadCartItem | None:
    """The creator's own (individual) cart line for this dish, if any. Sharing a
    dish you already added converts that line instead of adding a second copy."""
    if source_cart_item_id is not None:
        line = db.get(SquadCartItem, source_cart_item_id)
        if line is None or line.squad_id != squad.id or line.user_id != creator.id:
            raise HTTPException(422, "That cart line is not yours")
        if line.shared_room_id or str(line.item_ref) != str(item_ref):
            raise HTTPException(422, "That cart line can't be shared as this item")
        return line
    q = (select(SquadCartItem)
         .where(SquadCartItem.squad_id == squad.id, SquadCartItem.user_id == creator.id,
                SquadCartItem.item_ref == str(item_ref), SquadCartItem.shared_room_id.is_(None))
         .order_by(SquadCartItem.id.desc()))
    if before is not None:
        q = q.where(SquadCartItem.created_at <= before)
    return db.scalars(q).first()


def create_room(
    db: Session, squad: Squad, creator: User, item: dict, *, quantity: int, invitee_ids: list[int],
    split_method: str, total_units: int | None, note: str | None, source_cart_item_id: int | None = None,
) -> SharedItemRoom:
    ensure_cart_editable(squad)
    source = _source_line(db, squad, creator, item["id"], source_cart_item_id)
    if source is not None:
        busy = db.scalar(select(SharedItemRoom.id).where(
            SharedItemRoom.squad_id == squad.id, SharedItemRoom.source_cart_item_id == source.id,
            SharedItemRoom.status.in_(["open", "agreed"])))
        if busy:
            raise HTTPException(409, "You're already sharing this dish. Open it in Shared items.")
    if split_method not in SPLIT_METHODS:
        raise HTTPException(422, "Unknown split method")
    if not item.get("inStock", True):
        raise HTTPException(422, "This item is out of stock")
    invitees = {uid for uid in invitee_ids if uid != creator.id}
    if not invitees:
        raise HTTPException(422, "Invite at least one squad member to share with")
    for uid in invitees:
        if active_member(squad, uid) is None:
            raise HTTPException(422, "You can only invite members of this squad")
    room = SharedItemRoom(
        squad_id=squad.id, creator_id=creator.id, item_ref=item["id"], item_name=item["name"], item_snapshot=item,
        quantity=max(1, quantity), split_method=split_method, total_units=total_units, note=note,
        proposal={"selection": None, "_valid": False}, proposal_version=1, proposal_by=creator.id,
        source_cart_item_id=source.id if source else None,
    )
    # A plain item (no customizations) has a valid default configuration.
    try:
        unit, canonical = price_selection(item, {})
        room.proposal = {"selection": canonical, "unitPrice": unit, "_valid": True}
    except SelectionError:
        pass
    db.add(room)
    db.flush()
    db.add(SharedItemParticipant(room_id=room.id, user_id=creator.id, status="joined",
                                 share_weight=_default_weight(split_method, 1 + len(invitees), total_units)))
    for uid in sorted(invitees):
        db.add(SharedItemParticipant(room_id=room.id, user_id=uid, status="invited",
                                     share_weight=_default_weight(split_method, 1 + len(invitees), total_units)))
    log_activity(db, squad, creator, "shared_created", f"{creator.name} wants to share {item['name']}", {"roomId": room.id})
    members = {m.user_id: m.user for m in active_members(squad)}
    notify(db, [members[u] for u in invitees if u in members], "shared_invite",
           f"{creator.name} invited you to share {item['name']}", link=f"/squads/{squad.id}/shared/{room.id}", squad_id=squad.id)
    db.commit()
    db.refresh(room)
    publish_squad(squad.id, "shared", "activity")
    return room


def _default_weight(method: str, n: int, total_units: int | None) -> int | None:
    if method == "equal":
        return 1
    if method == "percentage":
        return None  # must be set explicitly so they sum to 100
    if method == "quantity":
        return None if not total_units else None
    return None


def respond(db: Session, squad: Squad, room: SharedItemRoom, user: User, accept: bool) -> None:
    _require_open(room)
    p = participant(room, user.id)
    if p is None:
        raise HTTPException(403, "You were not invited to this shared item")
    if p.status == "joined" and room.creator_id == user.id and not accept:
        raise HTTPException(409, "The creator cannot leave; cancel the shared item instead")
    p.status = "joined" if accept else "declined"
    p.confirmed_version = None
    if room.split_method == "equal":
        p.share_weight = 1
    log_activity(db, squad, user, "shared_joined" if accept else "shared_declined",
                 f"{user.name} {'joined' if accept else 'declined'} sharing {room.item_name}", {"roomId": room.id})
    _recompute_agreement(room)
    db.commit()
    publish_squad(squad.id, "shared", "activity")


def set_preference(db: Session, squad: Squad, room: SharedItemRoom, user: User, selection: dict, note: str | None) -> None:
    _require_open(room)
    p = _require_joined(room, user)
    _, canonical = _validate_selection(room, selection)
    p.preference = canonical
    p.preference_note = note
    log_activity(db, squad, user, "shared_preference", f"{user.name} suggested: {describe_selection(canonical) or 'no extras'}",
                 {"roomId": room.id})
    db.commit()
    publish_squad(squad.id, "shared")


def propose(db: Session, squad: Squad, room: SharedItemRoom, user: User, selection: dict | None,
            split_method: str | None, weights: dict[int, int] | None, total_units: int | None) -> None:
    _require_open(room)
    ensure_cart_editable(squad)
    p = _require_joined(room, user)
    if selection is not None:
        unit, canonical = _validate_selection(room, selection)
        room.proposal = {"selection": canonical, "unitPrice": unit, "_valid": True}
    if split_method is not None:
        if split_method not in SPLIT_METHODS:
            raise HTTPException(422, "Unknown split method")
        room.split_method = split_method
        room.total_units = total_units
    if weights is not None or split_method is not None:
        joined = {q.user_id: q for q in room.participants if q.status == "joined"}
        if room.split_method == "equal":
            for q in joined.values():
                q.share_weight = 1
        else:
            if weights is None or set(weights) != set(joined):
                raise HTTPException(422, "Give a share for every participant who joined")
            _validate_split(room.split_method, weights, room.total_units)
            for uid, w in weights.items():
                joined[uid].share_weight = int(w)
    _bump(room, user)
    p.confirmed_version = room.proposal_version  # the proposer agrees with their own proposal
    log_activity(db, squad, user, "shared_proposal",
                 f"{user.name} proposed {room.item_name}: {describe_selection(room.proposal.get('selection')) or 'standard'}"
                 f" · {room.split_method} split (v{room.proposal_version})", {"roomId": room.id})
    _recompute_agreement(room)
    db.commit()
    publish_squad(squad.id, "shared", "activity")


def confirm(db: Session, squad: Squad, room: SharedItemRoom, user: User, version: int) -> None:
    _require_open(room)
    p = _require_joined(room, user)
    if version != room.proposal_version:
        raise HTTPException(409, "The proposal changed. Review the latest version before confirming.")
    if not room.proposal.get("_valid"):
        raise HTTPException(409, "Choose a valid configuration first")
    p.confirmed_version = version
    _recompute_agreement(room)
    msg = f"{user.name} confirmed {room.item_name} (v{version})"
    if room.status == "agreed":
        msg += " — everyone agreed"
    log_activity(db, squad, user, "shared_confirmed", msg, {"roomId": room.id})
    if room.status == "agreed":
        members = [q.user for q in room.participants if q.status == "joined"]
        notify(db, members, "shared_agreed", f"Everyone agreed on {room.item_name}",
               link=f"/squads/{squad.id}/shared/{room.id}", squad_id=squad.id)
    db.commit()
    publish_squad(squad.id, "shared", "activity")


def add_to_cart(db: Session, squad: Squad, room: SharedItemRoom, user: User) -> SquadCartItem:
    ensure_cart_editable(squad)
    if room.status != "agreed":
        raise HTTPException(409, "Everyone must confirm the same configuration first")
    _require_joined(room, user)
    unit, canonical = _validate_selection(room, (room.proposal.get("selection") or {}) | {})
    if room.cart_item_id and db.get(SquadCartItem, room.cart_item_id):
        raise HTTPException(409, "This shared item is already in the cart")
    item = SquadCartItem(
        squad_id=squad.id, user_id=room.creator_id, item_ref=room.item_ref, name=room.item_name,
        is_veg=room.item_snapshot.get("isVeg"), unit_price_paise=unit, quantity=room.quantity,
        customizations=canonical, shared_room_id=room.id, note="Shared item",
    )
    db.add(item)
    db.flush()
    room.cart_item_id = item.id
    room.status = "added"
    # One dish, counted once: the creator's own line for it becomes the shared line.
    source = (db.get(SquadCartItem, room.source_cart_item_id) if room.source_cart_item_id
              else _source_line(db, squad, room.creator, room.item_ref, None, before=room.created_at))
    if source is not None and source.user_id == room.creator_id and not source.shared_room_id and source.squad_id == squad.id:
        room.source_cart_item_id = source.id
        if source.quantity > room.quantity:
            source.quantity -= room.quantity
        else:
            db.delete(source)
    log_activity(db, squad, user, "shared_added", f"Shared {room.item_name} was added to the squad cart", {"roomId": room.id})
    db.commit()
    publish_squad(squad.id, "shared", "cart", "activity", "bill")
    return item


def cancel(db: Session, squad: Squad, room: SharedItemRoom, user: User) -> None:
    if room.creator_id != user.id and squad.organizer_id != user.id:
        raise HTTPException(403, "Only the creator or organizer can cancel this shared item")
    if room.status == "cancelled":
        return
    if room.status == "added":
        ensure_cart_editable(squad)
        item = db.get(SquadCartItem, room.cart_item_id) if room.cart_item_id else None
        if item:
            if room.source_cart_item_id:  # give the creator back the dish they had before sharing it
                db.add(SquadCartItem(
                    squad_id=squad.id, user_id=room.creator_id, item_ref=item.item_ref, name=item.name, is_veg=item.is_veg,
                    unit_price_paise=item.unit_price_paise, quantity=item.quantity, customizations=item.customizations))
            db.delete(item)
    room.status = "cancelled"
    log_activity(db, squad, user, "shared_cancelled",
                 f"{user.name} cancelled sharing {room.item_name}. Members can order separately.", {"roomId": room.id})
    db.commit()
    publish_squad(squad.id, "shared", "cart", "activity", "bill")


def room_dict(room: SharedItemRoom, viewer_id: int) -> dict:
    sel = room.proposal.get("selection")
    unit = room.proposal.get("unitPrice")
    total = unit * room.quantity if unit is not None else None
    joined = [p for p in room.participants if p.status == "joined"]
    shares: dict[int, int] = {}
    if total is not None and joined:
        try:
            w = shared_weights(room.split_method, {p.user_id: p.share_weight for p in joined})
            shares = split_by_weights(total, w)
        except AllocationError:
            shares = {}
    required = [p for p in room.participants if p.status in ("joined", "invited")]
    confirmed = [p for p in joined if p.confirmed_version == room.proposal_version]
    if room.status == "cancelled":
        confirmation = "cancelled"
    elif room.status in ("agreed", "added"):
        confirmation = "everyone_confirmed"
    elif not confirmed:
        confirmation = "awaiting"
    else:
        confirmation = "partial"
    return {
        "id": room.id,
        "status": room.status,
        "confirmedCount": len(confirmed) if room.status not in ("agreed", "added") else len(required),
        "requiredCount": len(required),
        "confirmationStatus": confirmation,
        "sourceCartItemId": room.source_cart_item_id,
        "item": room.item_snapshot,
        "itemName": room.item_name,
        "quantity": room.quantity,
        "creator": {"id": room.creator.id, "name": room.creator.name},
        "proposal": {"selection": sel, "description": describe_selection(sel), "unitPrice": unit, "total": total,
                     "version": room.proposal_version, "valid": room.proposal.get("_valid", False),
                     "proposedBy": room.proposal_by},
        "splitMethod": room.split_method,
        "totalUnits": room.total_units,
        "note": room.note,
        "participants": [
            {"userId": p.user_id, "name": p.user.name, "avatarUrl": p.user.avatar_url, "status": p.status,
             "preference": p.preference, "preferenceDescription": describe_selection(p.preference),
             "preferenceNote": p.preference_note,
             "confirmed": p.confirmed_version == room.proposal_version, "shareWeight": p.share_weight,
             "shareAmount": shares.get(p.user_id)}
            for p in sorted(room.participants, key=lambda p: (p.user_id != room.creator_id, p.id))
        ],
        "isParticipant": any(p.user_id == viewer_id and p.status == "joined" for p in room.participants),
        "myStatus": next((p.status for p in room.participants if p.user_id == viewer_id), None),
        "cartItemId": room.cart_item_id,
        "createdAt": room.created_at.isoformat() + "Z",
    }
