"""transactional outbox, payment audit trail, indexes for real query patterns

Additive only: two new tables, one nullable column, new indexes. No data is
changed or removed, so it is safe to run while the previous release is live.
On PostgreSQL the indexes on existing tables are built CONCURRENTLY (no write
lock); that needs a direct or session-mode connection, not a transaction pooler.

Revision ID: d7f3a1c5e820
Revises: c4a7e2b91d30
Create Date: 2026-12-19 18:00:00
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "d7f3a1c5e820"
down_revision: Union[str, Sequence[str], None] = "c4a7e2b91d30"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# (index name, table, columns, unique)
INDEXES = [
    ("ix_notifications_user_created", "notifications", ["user_id", "created_at"], False),
    ("ix_notifications_squad_id", "notifications", ["squad_id"], False),
    ("uq_notification_dedupe", "notifications", ["user_id", "dedupe_key"], True),
    ("ix_activity_squad_created", "activity_events", ["squad_id", "created_at"], False),
    ("ix_messages_squad_created", "squad_messages", ["squad_id", "created_at"], False),
    ("ix_squads_status_deadline", "squads", ["status", "order_deadline"], False),
    ("ix_squad_members_user_status", "squad_members", ["user_id", "status"], False),
    ("ix_squad_cart_items_shared_room_id", "squad_cart_items", ["shared_room_id"], False),
    ("ix_orders_source_status_created", "orders", ["source", "status", "created_at"], False),
    ("ix_bill_snapshots_squad_kind", "bill_snapshots", ["squad_id", "kind"], False),
    ("ix_member_allocations_user_id", "member_allocations", ["user_id"], False),
    ("ix_member_contributions_user_id", "member_contributions", ["user_id"], False),
    ("ix_payment_transactions_user_id", "payment_transactions", ["user_id"], False),
]


def _is_pg() -> bool:
    return op.get_bind().dialect.name == "postgresql"


def upgrade() -> None:
    op.create_table(
        "outbox_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("event_type", sa.String(60), nullable=False),
        sa.Column("aggregate_type", sa.String(30), nullable=False),
        sa.Column("aggregate_id", sa.Integer(), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("dedupe_key", sa.String(160), nullable=True),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("available_at", sa.DateTime(), nullable=False),
        sa.Column("dispatched_at", sa.DateTime(), nullable=True),
        sa.Column("processed_at", sa.DateTime(), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("uq_outbox_dedupe", "outbox_events", ["dedupe_key"], unique=True)
    op.create_index("ix_outbox_status_available", "outbox_events", ["status", "available_at"])
    op.create_index("ix_outbox_events_created_at", "outbox_events", ["created_at"])

    op.create_table(
        "payment_audit_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("squad_id", sa.Integer(), sa.ForeignKey("squads.id", ondelete="CASCADE"), nullable=False),
        sa.Column("contribution_id", sa.Integer(), sa.ForeignKey("member_contributions.id", ondelete="SET NULL"), nullable=True),
        sa.Column("member_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("actor_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("action", sa.String(30), nullable=False),
        sa.Column("from_status", sa.String(12), nullable=True),
        sa.Column("to_status", sa.String(12), nullable=True),
        sa.Column("amount_paise", sa.Integer(), nullable=True),
        sa.Column("transaction_id", sa.Integer(), sa.ForeignKey("payment_transactions.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_payment_audit_events_squad_id", "payment_audit_events", ["squad_id"])
    op.create_index("ix_payment_audit_events_member_id", "payment_audit_events", ["member_id"])

    op.add_column("notifications", sa.Column("dedupe_key", sa.String(120), nullable=True))

    if _is_pg():
        with op.get_context().autocommit_block():
            for name, table, cols, unique in INDEXES:
                op.create_index(name, table, cols, unique=unique, postgresql_concurrently=True, if_not_exists=True)
    else:
        for name, table, cols, unique in INDEXES:
            op.create_index(name, table, cols, unique=unique, if_not_exists=True)


def downgrade() -> None:
    for name, table, _cols, _unique in reversed(INDEXES):
        op.drop_index(name, table_name=table, if_exists=True)
    with op.batch_alter_table("notifications") as batch:
        batch.drop_column("dedupe_key")
    op.drop_table("payment_audit_events")
    op.drop_table("outbox_events")
