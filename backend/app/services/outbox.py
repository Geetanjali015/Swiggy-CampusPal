"""Transactional outbox: record a business event in the SAME transaction as
the change it describes. Nothing here talks to Redis; the ARQ worker's
dispatcher (app/jobs/outbox.py) picks pending rows up later, so an event is
never lost when Redis or the worker is down.
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import OutboxEvent, PaymentAuditEvent

# Event types (keep in sync with the handlers in app/jobs/outbox.py)
SQUAD_LOCKED = "squad.locked"
PAYMENT_VERIFIED = "payment.verified"  # older organizer-verified payments
PAYMENT_ACKNOWLEDGED = "payment.acknowledged"  # demo acknowledgement (own share or on behalf)
PAYMENTS_RESET = "payments.reset"  # bill changed or cart unlocked: confirmations voided
CONTRIBUTIONS_CLEARED = "contributions.cleared"
ORDER_CONFIRMED = "order.confirmed"
ORDER_STATUS_CHANGED = "order.status_changed"
ORDER_DELIVERED = "order.delivered"


def emit(db: Session, event_type: str, aggregate_type: str, aggregate_id: int, payload: dict | None = None,
         dedupe_key: str | None = None) -> OutboxEvent | None:
    """Add an event to the current transaction (no commit). With ``dedupe_key``
    the same logical event is only recorded once."""
    if dedupe_key is not None:
        pending = [o for o in db.new if isinstance(o, OutboxEvent) and o.dedupe_key == dedupe_key]
        if pending or db.scalar(select(OutboxEvent.id).where(OutboxEvent.dedupe_key == dedupe_key)):
            return None
    ev = OutboxEvent(event_type=event_type, aggregate_type=aggregate_type, aggregate_id=aggregate_id,
                     payload=payload or {}, dedupe_key=dedupe_key, status="pending")
    db.add(ev)
    return ev


def audit_payment(db: Session, *, squad_id: int, action: str, contribution=None, actor_id: int | None = None,
                  from_status: str | None = None, to_status: str | None = None, amount_paise: int | None = None,
                  transaction=None) -> None:
    db.add(PaymentAuditEvent(
        squad_id=squad_id, contribution_id=getattr(contribution, "id", None),
        member_id=getattr(contribution, "user_id", None), actor_id=actor_id, action=action,
        from_status=from_status, to_status=to_status, amount_paise=amount_paise,
        transaction_id=getattr(transaction, "id", None),
    ))
