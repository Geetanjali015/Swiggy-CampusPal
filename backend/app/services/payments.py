"""Member contributions: every member's share is covered before checkout.

CamPal has no payment gateway and moves no money. For demo restaurants, each
member can simulate paying CamPal their own share; for live Swiggy squads,
members report contributions paid outside the app. Neither is proof of a
CamPal-processed financial transaction. Each record tracks:

  * whose share it covers (the beneficiary, ``PaymentTransaction.user_id``)
  * who confirmed covering it (the payer, ``PaymentTransaction.payer_id``)
  * the amount, the time, the bill it was made against
  * the type: their own share (``self``) or paid on behalf of someone (``on_behalf``)

Any member can cover any other member's outstanding share, fully or in part,
and several members can each cover part of the same share. A share is only
"paid" once the whole amount is covered.

The backend is the only source of truth. Amounts come from the immutable
approved bill snapshot (never the editable cart), an acknowledgement can never
push a share past what is owed (a guarded atomic UPDATE, safe under concurrent
requests), and checkout is refused until every share is fully covered and the
covered amounts add up to the bill total exactly.

If the bill changes (the cart is unlocked, a member leaves, the Swiggy bill is
re-approved with different amounts), the affected acknowledgements are voided,
not deleted, and members confirm again against the new amounts.

Contribution status (derived from the amounts):
  pending    nothing covered yet
  partial    part of the share is covered
  paid       fully covered, all of it by the member themself
  on_behalf  fully covered, at least partly by another member
"""

from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.core.time import utcnow
from app.models import BillSnapshot, MemberContribution, PaymentTransaction, Squad, User
from app.services import outbox
from app.services.events import log_activity, notify, publish_squad

METHOD = "demo_ack"
ACTIVE = ("confirmed", "verified")  # verified = older organizer-verified payments
OPEN_OLD = ("initiated",)  # older reported-but-unverified payments


def _rs(paise: int) -> str:
    return f"₹{paise / 100:,.2f}".replace(".00", "")


def contributions(db: Session, squad: Squad) -> list[MemberContribution]:
    return list(db.scalars(select(MemberContribution).where(MemberContribution.squad_id == squad.id)
                           .order_by(MemberContribution.user_id)))


def _txns(db: Session, squad: Squad) -> list[PaymentTransaction]:
    return list(db.scalars(select(PaymentTransaction).where(PaymentTransaction.squad_id == squad.id)
                           .order_by(PaymentTransaction.id)))


def _payer_id(t: PaymentTransaction) -> int:
    return t.payer_id or t.user_id


def derive_status(c: MemberContribution, active: list[PaymentTransaction]) -> str:
    if c.amount_due_paise <= 0 or c.amount_paid_paise >= c.amount_due_paise:
        return "on_behalf" if any(_payer_id(t) != c.user_id for t in active) else "paid"
    return "partial" if c.amount_paid_paise > 0 else "pending"


def _active_for(db: Session, c: MemberContribution) -> list[PaymentTransaction]:
    return list(db.scalars(select(PaymentTransaction).where(PaymentTransaction.contribution_id == c.id,
                                                            PaymentTransaction.status.in_(ACTIVE))))


def _void(db: Session, squad: Squad, c: MemberContribution, actor: User | None, reason: str) -> list[PaymentTransaction]:
    """Void every acknowledgement on this share (kept for the audit trail) and
    reset what is covered. Returns the voided records."""
    voided = list(db.scalars(select(PaymentTransaction).where(
        PaymentTransaction.contribution_id == c.id, PaymentTransaction.status.in_(ACTIVE + OPEN_OLD))))
    now = utcnow()
    for t in voided:
        t.status, t.resolved_at = "voided", now
        t.reference = ((t.reference + " · ") if t.reference else "") + f"Voided: {reason}"
        outbox.audit_payment(db, squad_id=squad.id, contribution=c, actor_id=actor.id if actor else None,
                             action="voided", from_status=c.status, to_status="pending", amount_paise=t.amount_paise,
                             transaction=t)
    c.amount_paid_paise = 0
    c.status = "pending"
    return voided


def _notify_reset(db: Session, squad: Squad, voided: list[PaymentTransaction], why: str) -> None:
    affected = {t.user_id for t in voided} | {_payer_id(t) for t in voided}
    users = [m.user for m in squad.members if m.user_id in affected and m.status == "active"]
    notify(db, users, "payment_pending", f"{squad.name}: payment confirmations reset",
           f"{why} Check the new split and confirm again once it's ready.",
           link=f"/squads/{squad.id}/payments", squad_id=squad.id)
    log_activity(db, squad, None, "payments_reset",
                 f"Payment confirmations were reset: {why.rstrip('.').lower()}. Everyone confirms again against the new bill.")
    outbox.emit(db, outbox.PAYMENTS_RESET, "squad", squad.id, {"voided": len(voided)})


def open_collection(db: Session, squad: Squad, snap: BillSnapshot, actor: User) -> None:
    """Start (or re-price) collection for an approved bill snapshot. A member
    whose amount changed (or whose earlier bill was withdrawn) has their
    acknowledgements voided and confirms again; unchanged shares keep theirs."""
    by_user = {c.user_id: c for c in contributions(db, squad)}
    voided: list[PaymentTransaction] = []
    for a in snap.allocations:
        c = by_user.pop(a.user_id, None)
        if c is None:
            c = MemberContribution(squad_id=squad.id, user_id=a.user_id, amount_paid_paise=0, status="pending")
            db.add(c)
            db.flush()
        reopened = c.bill_id is not None
        if c.bill_id is None or c.amount_due_paise != a.total_paise:
            voided += _void(db, squad, c, actor, "the bill changed")
        before = c.status
        c.bill_id = snap.id
        c.amount_due_paise = a.total_paise
        c.status = derive_status(c, _active_for(db, c))
        outbox.audit_payment(db, squad_id=squad.id, contribution=c, actor_id=actor.id,
                             action="repriced" if reopened else "opened",
                             from_status=before, to_status=c.status, amount_paise=c.amount_due_paise)
    for c in by_user.values():  # no longer part of this bill (e.g. left the squad)
        voided += _void(db, squad, c, actor, "no longer part of the bill")
        c.bill_id, c.amount_due_paise = snap.id, 0
        c.status = "paid"
    db.flush()
    if voided:
        _notify_reset(db, squad, voided, "The bill changed.")
    payers = [c for c in contributions(db, squad) if c.bill_id == snap.id and c.amount_due_paise > 0]
    log_activity(db, squad, actor, "payments_opened",
                 f"Payment split ready: {_rs(snap.total_paise)} across {len(payers)} member{'s' if len(payers) != 1 else ''}. "
                 "Every share must be covered before the order is placed.")
    for c in payers:
        if c.amount_paid_paise >= c.amount_due_paise:
            continue
        notify(db, [c.user], "payment_pending", f"{squad.name}: your share is {_rs(c.amount_due_paise)}",
               "Check the payment split and confirm once you've paid your share.",
               link=f"/squads/{squad.id}/payments", squad_id=squad.id)


def suspend_collection(db: Session, squad: Squad, actor: User | None = None, why: str = "The cart was unlocked.") -> None:
    """The approved bill was withdrawn (cart unlocked, squad cancelled or
    deleted): amounts are unknown, so every acknowledgement is voided."""
    voided: list[PaymentTransaction] = []
    for c in contributions(db, squad):
        before = c.status
        voided += _void(db, squad, c, actor, why.rstrip(".").lower())
        c.bill_id = None
        outbox.audit_payment(db, squad_id=squad.id, contribution=c, actor_id=actor.id if actor else None,
                             action="suspended", from_status=before, to_status=c.status)
    db.flush()
    if voided:
        _notify_reset(db, squad, voided, why)


def summary(db: Session, squad: Squad, snap: BillSnapshot | None) -> dict:
    """Payment progress for the approved bill. ``ready`` = every allocated share
    is fully covered AND the covered amounts add up to the bill total."""
    rows = [c for c in contributions(db, squad) if snap is not None and c.bill_id == snap.id]
    payers = [c for c in rows if c.amount_due_paise > 0]
    paid = [c for c in payers if c.amount_paid_paise >= c.amount_due_paise]
    due = sum(c.amount_due_paise for c in payers)
    covered = sum(min(c.amount_paid_paise, c.amount_due_paise) for c in payers)
    total = snap.total_paise if snap else 0
    ready = bool(snap) and bool(payers) and len(paid) == len(payers) and due == total and covered == total
    return {
        "open": snap is not None,
        "billId": snap.id if snap else None,
        "total": total,
        "paidCount": len(paid),
        "pendingCount": len(payers) - len(paid),
        "memberCount": len(payers),
        "covered": covered,
        "collected": covered,  # older name, kept for API compatibility
        "remaining": due - covered,
        "ready": ready,
        "pendingNames": [c.user.name for c in payers if c.amount_paid_paise < c.amount_due_paise],
    }


def collection_bill(db: Session, squad: Squad) -> BillSnapshot | None:
    """The approved bill members are paying against (demo estimate or Swiggy actual)."""
    kind = "estimate" if squad.restaurant_source == "demo" else "actual"
    return db.scalar(select(BillSnapshot).where(
        BillSnapshot.squad_id == squad.id, BillSnapshot.kind == kind, BillSnapshot.superseded.is_(False),
        BillSnapshot.approved_at.is_not(None)).order_by(BillSnapshot.id.desc()))


def waiting_message(s: dict) -> str:
    return (f"Waiting for squad payments: {s['paidCount']} of {s['memberCount']} members have confirmed their "
            f"contributions. The order will be placed once the remaining {_rs(s['remaining'])} is covered.")


def require_all_paid(db: Session, squad: Squad, snap: BillSnapshot) -> None:
    """Backend gate for checkout: every member's share of THIS bill is fully covered."""
    s = summary(db, squad, snap)
    if not s["ready"]:
        raise HTTPException(409, waiting_message(s))


def claim_checkout(db: Session, squad: Squad) -> None:
    """Single-flight: only one checkout can move a locked squad forward, even
    if the organizer double-clicks or two requests race."""
    res = db.execute(update(Squad).where(Squad.id == squad.id, Squad.status == "locked").values(status="ordering"))
    if res.rowcount != 1:
        db.rollback()
        raise HTTPException(409, "This order is already being placed")
    db.flush()
    db.refresh(squad)


# --------------------------------------------------------------- actions


def acknowledge(db: Session, squad: Squad, payer: User, bill_id: int, covers: list[tuple[int, int]],
               method: str = METHOD) -> None:
    """Record contributions by ``payer``: ``covers`` is a list of
    (member user id, amount in paise), the payer's own share and/or other
    members' shares. All or nothing: if any amount is no longer outstanding,
    nothing is recorded."""
    if squad.status != "locked":
        raise HTTPException(409, "Payments can only be confirmed while the locked cart is waiting to be ordered")
    snap = collection_bill(db, squad)
    if snap is None:
        raise HTTPException(409, "Payments open once the bill for the locked cart is ready")
    if bill_id != snap.id:
        raise HTTPException(409, "The bill changed since you opened it. Review the new amounts before confirming.")
    if not covers:
        raise HTTPException(422, "Choose whose share you are covering")
    if len({uid for uid, _ in covers}) != len(covers):
        raise HTTPException(422, "Each member can appear only once")
    if any(amount <= 0 for _, amount in covers):
        raise HTTPException(422, "Amounts must be more than ₹0")

    db.expire_all()  # read what concurrent requests have committed
    rows = {c.user_id: c for c in db.scalars(
        select(MemberContribution)
        .where(MemberContribution.squad_id == squad.id, MemberContribution.user_id.in_([u for u, _ in covers]))
        .order_by(MemberContribution.id)
        .with_for_update(of=MemberContribution))}  # row locks on PostgreSQL, always in id order
    now = utcnow()
    done: list[tuple[MemberContribution, PaymentTransaction]] = []
    for uid, amount in covers:
        c = rows.get(uid)
        whose = "your" if uid == payer.id else (f"{c.user.name}'s" if c else "this member's")
        if c is None or c.bill_id != snap.id or c.amount_due_paise <= 0:
            raise HTTPException(404, f"{whose[0].upper()}{whose[1:]} share isn't part of this bill")
        remaining = c.amount_due_paise - c.amount_paid_paise
        if remaining <= 0:
            raise HTTPException(409, f"{whose[0].upper()}{whose[1:]} share is already fully covered")
        if amount > remaining:
            raise HTTPException(409, f"Only {_rs(remaining)} of {whose} share is still outstanding")
        # The guard is in the UPDATE itself, so two members covering the same
        # balance at the same moment can never push it past what is owed.
        try:
            res = db.execute(
                update(MemberContribution)
                .where(MemberContribution.id == c.id, MemberContribution.bill_id == snap.id,
                       MemberContribution.amount_paid_paise + amount <= MemberContribution.amount_due_paise)
                .values(amount_paid_paise=MemberContribution.amount_paid_paise + amount)
                .execution_options(synchronize_session=False))
        except OperationalError:  # SQLite: another write won the race
            db.rollback()
            raise HTTPException(409, "Another payment was being recorded at the same moment. Refresh and try again.") from None
        if res.rowcount != 1:
            db.rollback()
            raise HTTPException(409, "Someone just covered part of this share. Refresh to see what's still outstanding.")
        db.refresh(c)
        before = c.status
        simulated = method in {"demo_upi", "demo_card", "demo_cod"}
        txn = PaymentTransaction(contribution_id=c.id, squad_id=squad.id, user_id=c.user_id, payer_id=payer.id,
                                 kind="self" if uid == payer.id else "on_behalf", bill_id=snap.id,
                                 amount_paise=amount, method=method, status="confirmed",
                                 reference="Simulated demo payment; no money moved" if simulated else None,
                                 created_at=now, resolved_at=now, resolved_by=payer.id)
        db.add(txn)
        db.flush()
        c.status = derive_status(c, _active_for(db, c))
        outbox.audit_payment(db, squad_id=squad.id, contribution=c, actor_id=payer.id,
                             action="acknowledged" if uid == payer.id else "covered_on_behalf",
                             from_status=before, to_status=c.status, amount_paise=amount, transaction=txn)
        outbox.emit(db, outbox.PAYMENT_ACKNOWLEDGED, "squad", squad.id,
                    {"memberId": c.user_id, "payerId": payer.id, "kind": txn.kind, "transactionId": txn.id,
                     "simulated": simulated, "method": method},
                    dedupe_key=f"payment.ack:{txn.id}")
        done.append((c, txn))

    _announce(db, squad, payer, done, snap, simulated=method in {"demo_upi", "demo_card", "demo_cod"})
    db.commit()
    publish_squad(squad.id, "payments", "activity", "squad")


def simulate_demo_share_payment(db: Session, squad: Squad, payer: User, bill_id: int, method: str,
                                covers: list[tuple[int, int]] | None = None) -> None:
    """Record simulated demo payments for the payer's own and/or another share."""
    if squad.restaurant_source != "demo":
        raise HTTPException(409, "Simulated share payments are only available for demo restaurants")
    if method not in {"demo_upi", "demo_card", "demo_cod"}:
        raise HTTPException(422, "Choose a demo payment method")
    if squad.status != "locked":
        raise HTTPException(409, "Demo share payments are available while the locked cart is waiting to be ordered")
    snap = collection_bill(db, squad)
    if snap is None:
        raise HTTPException(409, "Payments open once the bill is approved")
    if bill_id != snap.id:
        raise HTTPException(409, "The bill changed. Review your new share before paying.")
    if covers is None:
        own = db.scalar(select(MemberContribution).where(
            MemberContribution.squad_id == squad.id,
            MemberContribution.user_id == payer.id,
            MemberContribution.bill_id == snap.id,
        ))
        if own is None or own.amount_due_paise <= own.amount_paid_paise:
            raise HTTPException(409, "Your share is already covered or isn't part of this bill")
        covers = [(payer.id, own.amount_due_paise - own.amount_paid_paise)]
    acknowledge(db, squad, payer, bill_id, covers, method=method)


def _announce(db: Session, squad: Squad, payer: User, done: list, snap: BillSnapshot, simulated: bool = False) -> None:
    """Activity feed and notifications for one acknowledgement request."""
    for c, txn in done:
        data = {"transactionId": txn.id, "payerId": payer.id, "memberId": c.user_id, "amount": txn.amount_paise}
        if txn.kind == "self":
            action = "demo_payment_simulated" if simulated else "payment_confirmed"
            verb = "simulated paying CamPal" if simulated else "confirmed paying"
            log_activity(db, squad, payer, action,
                         f"{payer.name} {verb} {_rs(txn.amount_paise)} for their share", data)
            continue
        log_activity(db, squad, payer, "payment_covered",
                     f"{payer.name} {('simulated paying CamPal ' if simulated else 'covered ')}{_rs(txn.amount_paise)} "
                     f"{('for' if simulated else 'on behalf of')} {c.user.name}", data)
        left = c.amount_due_paise - c.amount_paid_paise
        if left <= 0:
            log_activity(db, squad, None, "share_covered", f"{c.user.name}'s share is now fully covered", data)
        notify(db, [c.user], "payment_completed", f"{payer.name} covered {_rs(txn.amount_paise)} of your share",
               f"In {squad.name}. " + ("Your share is fully covered." if left <= 0 else f"{_rs(left)} of your share is still outstanding."),
               link=f"/squads/{squad.id}/payments", squad_id=squad.id)
    db.flush()
    s = summary(db, squad, snap)
    if s["ready"]:
        ready_text = ("All demo shares are complete. CamPal is placing the combined practice order."
                      if simulated else "All squad contributions have been covered. Your squad is ready to place the order.")
        log_activity(db, squad, None, "payments_settled", ready_text)
        members = [m.user for m in squad.members if m.status == "active"]
        notify(db, [u for u in members if u.id != squad.organizer_id], "payment_completed",
               f"{squad.name}: fully settled", ready_text,
               link=f"/squads/{squad.id}/payments", squad_id=squad.id)
        notify(db, [squad.organizer], "payment_completed", f"{squad.name}: ready to place the order",
               ready_text if simulated else "Every share is covered. Review and confirm the order in checkout.",
               link=f"/squads/{squad.id}/checkout", squad_id=squad.id)
        outbox.emit(db, outbox.CONTRIBUTIONS_CLEARED, "squad", squad.id, {"billId": snap.id},
                    dedupe_key=f"contributions.cleared:{squad.id}:{snap.id}:{s['covered']}")
    else:
        log_activity(db, squad, None, "payment_progress",
                     f"{s['paidCount']} of {s['memberCount']} members have "
                     f"{'simulated paying CamPal' if simulated else 'paid'} · {_rs(s['remaining'])} still to cover")


# --------------------------------------------------------------- reading


def _payer_name(t: PaymentTransaction, fallback: str) -> str:
    return t.payer.name if t.payer is not None else fallback


def detail(db: Session, squad: Squad, viewer_id: int) -> dict:
    from app.services.squads import snapshot_dict  # avoid an import cycle

    snap = collection_bill(db, squad)
    allocs = {a.user_id: a for a in snap.allocations} if snap else {}
    txns = _txns(db, squad)
    current = [c for c in contributions(db, squad) if snap is not None and c.bill_id == snap.id and c.amount_due_paise > 0]
    out = {
        "squadStatus": squad.status,
        "method": METHOD,
        "demo": True,
        "source": squad.restaurant_source,
        "organizer": {"id": squad.organizer.id, "name": squad.organizer.name, "phone": squad.organizer.phone},
        "summary": summary(db, squad, snap),
        "total": snap.total_paise if snap else None,
        "billId": snap.id if snap else None,
        "bill": snapshot_dict(db, squad, snap) if snap else None,
        "canConfirm": squad.status == "locked" and snap is not None,
        "members": [],
        "isOrganizer": squad.organizer_id == viewer_id,
        "viewerId": viewer_id,
    }
    for c in current:
        a = allocs.get(c.user_id)
        mine = [t for t in txns if t.contribution_id == c.id]
        active = [t for t in mine if t.status in ACTIVE]
        lines = a.lines if a else []
        covered = min(c.amount_paid_paise, c.amount_due_paise)
        out["members"].append({
            "userId": c.user_id, "name": c.user.name, "avatarUrl": c.user.avatar_url,
            "isOrganizer": c.user_id == squad.organizer_id,
            "items": a.items_paise if a else 0, "charges": a.charges_paise if a else 0,
            "discount": a.discount_paise if a else 0, "lines": lines,
            "ownItems": sum(ln.get("amount_paise", 0) for ln in lines if not ln.get("shared")),
            "sharedItems": sum(ln.get("amount_paise", 0) for ln in lines if ln.get("shared")),
            "amountDue": c.amount_due_paise, "amountPaid": covered, "covered": covered,
            "balance": c.amount_due_paise - covered, "remaining": c.amount_due_paise - covered,
            "refundDue": 0,
            "status": derive_status(c, active),
            "coveredBy": [
                {"transactionId": t.id, "payerId": _payer_id(t), "payerName": _payer_name(t, c.user.name),
                 "amount": t.amount_paise, "kind": t.kind or "self",
                 "method": ({"demo_upi": "Demo UPI", "demo_card": "Demo card", "demo_cod": "Demo cash on delivery"}.get(t.method)
                            or ("Demo acknowledgement" if t.method == METHOD else "Verified by organizer")),
                 "at": (t.resolved_at or t.created_at).isoformat() + "Z"}
                for t in active
            ],
            "transactions": [
                {"id": t.id, "amount": t.amount_paise, "status": t.status, "reference": t.reference, "method": t.method,
                 "kind": t.kind or "self", "payerId": _payer_id(t), "payerName": _payer_name(t, c.user.name),
                 "createdAt": t.created_at.isoformat() + "Z",
                 "resolvedAt": t.resolved_at.isoformat() + "Z" if t.resolved_at else None}
                for t in reversed(mine)
            ],
        })
    out["members"].sort(key=lambda m: (m["userId"] != viewer_id, m["name"].lower()))
    return out


def outstanding(db: Session, squad: Squad, user_id: int) -> tuple[int, list[str]]:
    """(what ``user_id`` still owes on the current bill, names of members who covered part of it)."""
    snap = collection_bill(db, squad) if squad.status == "locked" else None
    if snap is None:
        return 0, []
    c = db.scalar(select(MemberContribution).where(MemberContribution.squad_id == squad.id,
                                                   MemberContribution.user_id == user_id,
                                                   MemberContribution.bill_id == snap.id))
    if c is None:
        return 0, []
    helpers = sorted({_payer_name(t, "") for t in _active_for(db, c) if _payer_id(t) != user_id} - {""})
    return max(c.amount_due_paise - c.amount_paid_paise, 0), helpers
