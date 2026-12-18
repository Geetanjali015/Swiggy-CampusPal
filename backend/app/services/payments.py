"""Member contributions: every member clears their share BEFORE the organizer
places the order.

CamPal has no payment gateway. A member pays the organizer directly (UPI or
cash, outside CamPal) and records it here; the payment only counts once the
organizer verifies receiving it. Nothing is ever marked paid just because a
member pressed a button, and checkout is refused by the backend until every
member's share for the approved bill is verified.

Statuses (per member):
  organizer  the organizer's own share (they pay the restaurant at checkout)
  pending    nothing paid yet, or a top-up is needed after the bill changed
  initiated  the member says they paid; waiting for the organizer to verify
  paid       verified by the organizer (amount paid covers the amount due)
  failed     the organizer did not receive the payment the member reported
  expired    a reported payment is no longer valid (the bill changed, or it
             was not verified in time); the member reports it again
"""

from __future__ import annotations

from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.time import utcnow
from app.models import BillSnapshot, MemberContribution, PaymentTransaction, Squad, User
from app.services import outbox
from app.services.events import log_activity, notify, publish_squad

CLAIM_TTL = timedelta(hours=24)
CLEARED = ("organizer", "paid")


def _rs(paise: int) -> str:
    return f"₹{paise / 100:.2f}".replace(".00", "")


def contributions(db: Session, squad: Squad) -> list[MemberContribution]:
    return list(db.scalars(select(MemberContribution).where(MemberContribution.squad_id == squad.id)
                           .order_by(MemberContribution.user_id)))


def _open_txn(db: Session, c: MemberContribution) -> PaymentTransaction | None:
    return db.scalar(select(PaymentTransaction).where(PaymentTransaction.contribution_id == c.id,
                                                      PaymentTransaction.status == "initiated"))


def _settle_status(db: Session, c: MemberContribution, squad: Squad) -> None:
    if c.user_id == squad.organizer_id:
        c.status = "organizer"
    elif c.amount_paid_paise >= c.amount_due_paise:
        c.status = "paid"
    elif _open_txn(db, c) is not None:
        c.status = "initiated"
    elif c.status not in ("failed", "expired"):
        c.status = "pending"


def open_collection(db: Session, squad: Squad, snap: BillSnapshot, actor: User) -> None:
    """Start (or re-price) collection for an approved bill. Verified payments
    are kept as credit; a reported payment for an amount that no longer
    matches expires and the member reports the new amount."""
    by_user = {c.user_id: c for c in contributions(db, squad)}
    changed: list[User] = []
    for a in snap.allocations:
        c = by_user.pop(a.user_id, None)
        if c is None:
            c = MemberContribution(squad_id=squad.id, user_id=a.user_id, amount_paid_paise=0, status="pending")
            db.add(c)
            db.flush()
        elif c.amount_due_paise != a.total_paise and c.user_id != squad.organizer_id:
            changed.append(c.user)
        before_status, reopened = c.status, c.bill_id is not None
        c.bill_id = snap.id
        c.amount_due_paise = a.total_paise
        txn = _open_txn(db, c)
        if txn is not None and txn.amount_paise != max(c.amount_due_paise - c.amount_paid_paise, 0):
            txn.status, txn.resolved_at = "expired", utcnow()
            c.status = "expired"
        _settle_status(db, c, squad)
        outbox.audit_payment(db, squad_id=squad.id, contribution=c, actor_id=actor.id,
                             action="repriced" if reopened else "opened",
                             from_status=before_status, to_status=c.status, amount_paise=c.amount_due_paise)
    for c in by_user.values():  # no longer part of this bill
        c.bill_id, c.amount_due_paise = snap.id, 0
        _settle_status(db, c, squad)
    db.flush()
    payers = [c for c in contributions(db, squad) if c.status not in CLEARED]
    if payers:
        log_activity(db, squad, actor, "payments_opened",
                     f"Payments opened: {len(payers)} member{'s' if len(payers) != 1 else ''} to pay before the order is placed")
    if changed:
        notify(db, changed, "payment_pending", f"{squad.name}: your share changed",
               "The bill was updated. Check what you owe before the order is placed.",
               link=f"/squads/{squad.id}/payments", squad_id=squad.id)
    notify(db, [c.user for c in payers if c.user not in changed], "payment_pending", f"{squad.name}: pay your share",
           "Pay the organizer so they can place the order.", link=f"/squads/{squad.id}/payments", squad_id=squad.id)


def suspend_collection(db: Session, squad: Squad) -> None:
    """The cart was unlocked: amounts are unknown until it is locked again.
    Verified payments stay as credit; unverified reports expire."""
    for c in contributions(db, squad):
        before = c.status
        txn = _open_txn(db, c)
        if txn is not None:
            txn.status, txn.resolved_at = "expired", utcnow()
        c.bill_id = None
        if c.user_id != squad.organizer_id:
            c.status = "expired" if txn is not None else "pending"
        outbox.audit_payment(db, squad_id=squad.id, contribution=c, action="suspended", from_status=before,
                             to_status=c.status, transaction=txn)


def _expire_stale(db: Session, squad: Squad) -> None:
    now = utcnow()
    for c in contributions(db, squad):
        txn = _open_txn(db, c)
        if txn is not None and now - txn.created_at > CLAIM_TTL:
            txn.status, txn.resolved_at = "expired", now
            outbox.audit_payment(db, squad_id=squad.id, contribution=c, action="expired", from_status=c.status,
                                 to_status="expired", amount_paise=txn.amount_paise, transaction=txn)
            c.status = "expired"


def summary(db: Session, squad: Squad, snap: BillSnapshot | None, *, commit: bool = True) -> dict:
    """Payment progress for the approved bill. ``ready`` = every member cleared.
    Pass ``commit=False`` inside a larger transaction (it then only flushes)."""
    if squad.status in ("locked",):
        _expire_stale(db, squad)
        db.commit() if commit else db.flush()
    rows = [c for c in contributions(db, squad) if snap is None or c.bill_id == snap.id]
    if snap is None:
        rows = []
    payers = [c for c in rows if c.amount_due_paise > 0 or c.user_id == squad.organizer_id]
    cleared = [c for c in payers if c.status in CLEARED]
    due = sum(c.amount_due_paise for c in payers if c.user_id != squad.organizer_id)
    collected = sum(min(c.amount_paid_paise, c.amount_due_paise) for c in payers if c.user_id != squad.organizer_id)
    return {
        "open": snap is not None,
        "billId": snap.id if snap else None,
        "paidCount": len(cleared),
        "memberCount": len(payers),
        "ready": snap is not None and bool(payers) and len(cleared) == len(payers),
        "collected": collected,
        "remaining": due - collected,
        "pendingNames": [c.user.name for c in payers if c.status not in CLEARED],
    }


def collection_bill(db: Session, squad: Squad) -> BillSnapshot | None:
    """The approved bill members are paying against (demo estimate or Swiggy actual)."""
    kind = "estimate" if squad.restaurant_source == "demo" else "actual"
    snap = db.scalar(select(BillSnapshot).where(
        BillSnapshot.squad_id == squad.id, BillSnapshot.kind == kind, BillSnapshot.superseded.is_(False),
        BillSnapshot.approved_at.is_not(None)).order_by(BillSnapshot.id.desc()))
    return snap


def require_all_paid(db: Session, squad: Squad, snap: BillSnapshot) -> None:
    """Backend gate for checkout: every member's share of THIS bill is verified."""
    s = summary(db, squad, snap)
    if not s["ready"]:
        names = ", ".join(s["pendingNames"]) or "some members"
        raise HTTPException(409, f"{s['paidCount']} / {s['memberCount']} members paid. "
                                 f"Waiting for {names} before the order can be placed.")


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


def _mine(db: Session, squad: Squad, user_id: int, *, lock: bool = False) -> MemberContribution:
    """The member's contribution. ``lock`` takes a row lock (SELECT ... FOR
    UPDATE on PostgreSQL) so two concurrent requests can't both apply."""
    q = select(MemberContribution).where(MemberContribution.squad_id == squad.id,
                                         MemberContribution.user_id == user_id)
    if lock:
        q = q.with_for_update(of=MemberContribution)  # lock the row, not the eagerly-joined user
        db.expire_all()  # re-read state committed by a request we waited for
    c = db.scalar(q)
    if c is None or c.bill_id is None:
        raise HTTPException(409, "Payments open once the organizer locks the cart and approves the bill")
    return c


def _require_collecting(squad: Squad) -> None:
    if squad.status != "locked":
        raise HTTPException(409, "Payments can only change while the locked cart is waiting to be ordered")


def report_payment(db: Session, squad: Squad, user: User, reference: str | None) -> PaymentTransaction:
    _require_collecting(squad)
    c = _mine(db, squad, user.id, lock=True)
    if c.status in CLEARED:
        raise HTTPException(409, "Your share is already cleared")
    if _open_txn(db, c) is not None:
        raise HTTPException(409, "You already reported this payment. Wait for the organizer to verify it.")
    amount = c.amount_due_paise - c.amount_paid_paise
    txn = PaymentTransaction(contribution_id=c.id, squad_id=squad.id, user_id=user.id, amount_paise=amount,
                             method="manual", reference=(reference or "").strip() or None)
    db.add(txn)
    before = c.status
    c.status = "initiated"
    db.flush()
    outbox.audit_payment(db, squad_id=squad.id, contribution=c, actor_id=user.id, action="reported",
                         from_status=before, to_status="initiated", amount_paise=amount, transaction=txn)
    log_activity(db, squad, user, "payment_initiated", f"{user.name} paid {_rs(amount)} — waiting for verification")
    notify(db, [squad.organizer], "payment_initiated", f"{user.name} says they paid you {_rs(amount)}",
           "Verify it once you've received the money.", link=f"/squads/{squad.id}/payments", squad_id=squad.id)
    db.commit()
    publish_squad(squad.id, "payments", "activity", "squad")
    return txn


def verify_payment(db: Session, squad: Squad, organizer: User, user_id: int, received: bool) -> None:
    """Organizer confirms (or rejects) the payment a member reported. If the
    member hasn't reported it, ``received=True`` records money the organizer
    received directly (e.g. cash)."""
    _require_collecting(squad)
    c = _mine(db, squad, user_id, lock=True)
    before = c.status
    if c.user_id == squad.organizer_id:
        raise HTTPException(409, "The organizer's own share is paid at checkout")
    txn = _open_txn(db, c)
    now = utcnow()
    if received:
        if c.status in CLEARED:
            raise HTTPException(409, "Already paid")
        if txn is None:
            txn = PaymentTransaction(contribution_id=c.id, squad_id=squad.id, user_id=c.user_id,
                                     amount_paise=c.amount_due_paise - c.amount_paid_paise, method="manual",
                                     reference="Recorded by the organizer")
            db.add(txn)
        txn.status, txn.resolved_at, txn.resolved_by = "verified", now, organizer.id
        c.amount_paid_paise += txn.amount_paise
        _settle_status(db, c, squad)
        db.flush()
        outbox.audit_payment(db, squad_id=squad.id, contribution=c, actor_id=organizer.id, action="verified",
                             from_status=before, to_status=c.status, amount_paise=txn.amount_paise, transaction=txn)
        outbox.emit(db, outbox.PAYMENT_VERIFIED, "squad", squad.id,
                    {"memberId": c.user_id, "transactionId": txn.id}, dedupe_key=f"payment.verified:{txn.id}")
        log_activity(db, squad, organizer, "payment_verified", f"{organizer.name} verified {c.user.name}'s payment of {_rs(txn.amount_paise)}")
        notify(db, [c.user], "payment_completed", f"{squad.name}: payment received",
               f"{organizer.name} verified your payment of {_rs(txn.amount_paise)}.", link=f"/squads/{squad.id}/payments",
               squad_id=squad.id)
    else:
        if txn is None:
            raise HTTPException(409, "There's no reported payment to reject")
        txn.status, txn.resolved_at, txn.resolved_by = "rejected", now, organizer.id
        c.status = "failed"
        outbox.audit_payment(db, squad_id=squad.id, contribution=c, actor_id=organizer.id, action="rejected",
                             from_status=before, to_status="failed", amount_paise=txn.amount_paise, transaction=txn)
        log_activity(db, squad, organizer, "payment_failed", f"{organizer.name} didn't receive {c.user.name}'s payment")
        notify(db, [c.user], "payment_failed", f"{squad.name}: payment not received",
               f"{organizer.name} hasn't received your payment of {_rs(txn.amount_paise)}. Check it and report it again.",
               link=f"/squads/{squad.id}/payments", squad_id=squad.id)
    db.flush()
    snap = collection_bill(db, squad)
    if received and snap is not None and summary(db, squad, snap, commit=False)["ready"]:
        outbox.emit(db, outbox.CONTRIBUTIONS_CLEARED, "squad", squad.id, {"billId": snap.id},
                    dedupe_key=f"contributions.cleared:{squad.id}:{snap.id}")
        notify(db, [squad.organizer], "payment_completed", f"{squad.name}: everyone has paid",
               "You can place the order now.", link=f"/squads/{squad.id}/checkout", squad_id=squad.id)
    db.commit()
    publish_squad(squad.id, "payments", "activity", "squad")


def detail(db: Session, squad: Squad, viewer_id: int) -> dict:
    snap = collection_bill(db, squad)
    allocs = {a.user_id: a for a in snap.allocations} if snap else {}
    txns = list(db.scalars(select(PaymentTransaction).where(PaymentTransaction.squad_id == squad.id)
                           .order_by(PaymentTransaction.id.desc())))
    current = [c for c in contributions(db, squad) if snap is not None and c.bill_id == snap.id]
    out = {
        "squadStatus": squad.status,
        "method": "manual",
        "organizer": {"id": squad.organizer.id, "name": squad.organizer.name, "phone": squad.organizer.phone},
        "summary": summary(db, squad, snap),
        "total": snap.total_paise if snap else None,
        "members": [],
        "isOrganizer": squad.organizer_id == viewer_id,
    }
    for c in current:
        a = allocs.get(c.user_id)
        out["members"].append({
            "userId": c.user_id, "name": c.user.name, "avatarUrl": c.user.avatar_url,
            "items": a.items_paise if a else 0, "charges": a.charges_paise if a else 0,
            "discount": a.discount_paise if a else 0, "lines": a.lines if a else [],
            "amountDue": c.amount_due_paise, "amountPaid": c.amount_paid_paise,
            "balance": max(c.amount_due_paise - c.amount_paid_paise, 0),
            "refundDue": max(c.amount_paid_paise - c.amount_due_paise, 0) if c.user_id != squad.organizer_id else 0,
            "status": c.status,
            "transactions": [{"id": t.id, "amount": t.amount_paise, "status": t.status, "reference": t.reference,
                              "method": t.method, "createdAt": t.created_at.isoformat() + "Z",
                              "resolvedAt": t.resolved_at.isoformat() + "Z" if t.resolved_at else None}
                             for t in txns if t.contribution_id == c.id],
        })
    return out
