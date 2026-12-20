from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Index, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.time import utcnow
from app.db.session import Base


class BillSnapshot(Base):
    """An allocation of a squad bill across members. Snapshots are append-only:
    a recalculation supersedes the previous one; a ``final`` snapshot taken at
    checkout is never modified afterwards."""

    __tablename__ = "bill_snapshots"
    __table_args__ = (Index("ix_bill_snapshots_squad_kind", "squad_id", "kind"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    squad_id: Mapped[int] = mapped_column(ForeignKey("squads.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(12))  # estimate | actual | final
    source: Mapped[str] = mapped_column(String(10))  # demo | swiggy
    item_total_paise: Mapped[int] = mapped_column(Integer)
    tax_paise: Mapped[int] = mapped_column(Integer, default=0)
    packaging_paise: Mapped[int] = mapped_column(Integer, default=0)
    delivery_paise: Mapped[int] = mapped_column(Integer, default=0)
    platform_fee_paise: Mapped[int] = mapped_column(Integer, default=0)
    other_charges_paise: Mapped[int] = mapped_column(Integer, default=0)
    discount_paise: Mapped[int] = mapped_column(Integer, default=0)
    total_paise: Mapped[int] = mapped_column(Integer)
    lines: Mapped[list] = mapped_column(JSON, default=list)
    differences: Mapped[list] = mapped_column(JSON, default=list)  # vs CampusBite estimate
    superseded: Mapped[bool] = mapped_column(Boolean, default=False)
    approved_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    allocations = relationship("MemberAllocation", cascade="all, delete-orphan", lazy="selectin")


class MemberAllocation(Base):
    __tablename__ = "member_allocations"
    __table_args__ = (UniqueConstraint("bill_id", "user_id", name="uq_bill_member"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    bill_id: Mapped[int] = mapped_column(ForeignKey("bill_snapshots.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    items_paise: Mapped[int] = mapped_column(Integer)
    charges_paise: Mapped[int] = mapped_column(Integer)
    discount_paise: Mapped[int] = mapped_column(Integer)
    total_paise: Mapped[int] = mapped_column(Integer)
    lines: Mapped[list] = mapped_column(JSON, default=list)

    user = relationship("User", lazy="joined")


class Settlement(Base):
    """Tracks a member's EXTERNAL repayment to the organizer. CampusBite never
    moves money; these rows only record what members/organizer report."""

    __tablename__ = "settlements"
    __table_args__ = (UniqueConstraint("squad_id", "user_id", name="uq_settlement_member"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    squad_id: Mapped[int] = mapped_column(ForeignKey("squads.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    bill_id: Mapped[int] = mapped_column(ForeignKey("bill_snapshots.id", ondelete="CASCADE"))
    amount_paise: Mapped[int] = mapped_column(Integer)
    # organizer_self | pending | marked_paid | confirmed
    status: Mapped[str] = mapped_column(String(14), default="pending")
    method_note: Mapped[str | None] = mapped_column(String(120))  # e.g. "UPI to Aditi" (free text)
    marked_at: Mapped[datetime | None] = mapped_column(DateTime)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime)

    user = relationship("User", lazy="joined")


class MemberContribution(Base):
    """One member's allocated share of the approved (locked) bill, which must be
    fully covered before checkout. CamPal has no payment gateway: demo shares
    are simulated, while live Swiggy contributions are reported as paid outside
    the app (``PaymentTransaction``)."""

    __tablename__ = "member_contributions"
    __table_args__ = (UniqueConstraint("squad_id", "user_id", name="uq_contribution_member"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    squad_id: Mapped[int] = mapped_column(ForeignKey("squads.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    bill_id: Mapped[int | None] = mapped_column(ForeignKey("bill_snapshots.id", ondelete="SET NULL"))
    amount_due_paise: Mapped[int] = mapped_column(Integer, default=0)
    # Sum of the active acknowledgements covering this share (never more than the amount due).
    amount_paid_paise: Mapped[int] = mapped_column(Integer, default=0)
    # pending | partial | paid | on_behalf  (older rows may hold organizer/initiated/failed/expired)
    status: Mapped[str] = mapped_column(String(12), default="pending")
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    user = relationship("User", lazy="joined")


class PaymentTransaction(Base):
    """One payment record against a contribution, kept for the audit trail.

    Demo rows (``demo_upi``, ``demo_card`` or ``demo_cod``) simulate the member
    paying CamPal; live rows (``demo_ack``) record contributions reported paid
    outside the app. Neither is a payment gateway confirmation. ``payer_id`` is
    the member who recorded the amount, ``user_id`` is the share owner, and
    ``kind`` says whether it covers their own share or another member's.

    Older rows (``method = manual``) were reported by the member and verified
    by the organizer."""

    __tablename__ = "payment_transactions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    contribution_id: Mapped[int] = mapped_column(ForeignKey("member_contributions.id", ondelete="CASCADE"), index=True)
    squad_id: Mapped[int] = mapped_column(ForeignKey("squads.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)  # beneficiary
    payer_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    kind: Mapped[str | None] = mapped_column(String(10))  # self | on_behalf
    bill_id: Mapped[int | None] = mapped_column(ForeignKey("bill_snapshots.id", ondelete="SET NULL"))
    amount_paise: Mapped[int] = mapped_column(Integer)
    method: Mapped[str] = mapped_column(String(12), default="manual")  # demo_upi/card/cod | demo_ack | manual (older rows)
    reference: Mapped[str | None] = mapped_column(String(120))
    # confirmed | voided  (older rows: initiated | verified | rejected | expired)
    status: Mapped[str] = mapped_column(String(12), default="initiated")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime)
    resolved_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))

    payer = relationship("User", foreign_keys=[payer_id], lazy="joined")
