"""squad groups, pay-before-order contributions, shared-item source lines

* squad_groups: the persistent squad; each squads row becomes one squad order.
  Every existing squad gets its own group (same name, organizer and date).
* member_contributions + payment_transactions: members clear their share
  before the organizer places the order.
* shared_item_rooms.source_cart_item_id: the creator's own cart line a shared
  item replaces, so a shared dish is billed once.
* Data fix: in squads whose cart is still open, a shared item that was added
  while its creator still had the same dish as an individual line was billed
  twice. That individual line is reduced (or removed) so the dish counts once.
  Locked or ordered squads are left untouched (their bills are frozen).

Revision ID: c4a7e2b91d30
Revises: 8eb525d799ea
Create Date: 2026-12-19 12:00:00
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "c4a7e2b91d30"
down_revision: Union[str, Sequence[str], None] = "8eb525d799ea"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Read by `python -m app.cli check-migrations` (deploy guard): this revision's
# UPDATE/DELETE statements are a reviewed, scoped data fix (double-billed lines
# in still-open carts only), not a schema-destructive change.
REVIEWED_DESTRUCTIVE = "scoped data fix for double-billed shared items in open carts"


def upgrade() -> None:
    op.create_table(
        "squad_groups",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("organizer_id", sa.Integer(), nullable=False),
        sa.Column("archived_at", sa.DateTime(), nullable=True),
        sa.Column("deleted_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["organizer_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_squad_groups_organizer_id", "squad_groups", ["organizer_id"])

    with op.batch_alter_table("squads") as b:
        b.add_column(sa.Column("group_id", sa.Integer(), nullable=True))
        b.create_foreign_key("fk_squads_group_id", "squad_groups", ["group_id"], ["id"], ondelete="CASCADE")
        b.create_index("ix_squads_group_id", ["group_id"])

    with op.batch_alter_table("shared_item_rooms") as b:
        b.add_column(sa.Column("source_cart_item_id", sa.Integer(), nullable=True))

    op.create_table(
        "member_contributions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("squad_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("bill_id", sa.Integer(), nullable=True),
        sa.Column("amount_due_paise", sa.Integer(), nullable=False),
        sa.Column("amount_paid_paise", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=12), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["squad_id"], ["squads.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["bill_id"], ["bill_snapshots.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("squad_id", "user_id", name="uq_contribution_member"),
    )
    op.create_index("ix_member_contributions_squad_id", "member_contributions", ["squad_id"])

    op.create_table(
        "payment_transactions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("contribution_id", sa.Integer(), nullable=False),
        sa.Column("squad_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("amount_paise", sa.Integer(), nullable=False),
        sa.Column("method", sa.String(length=12), nullable=False),
        sa.Column("reference", sa.String(length=120), nullable=True),
        sa.Column("status", sa.String(length=12), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("resolved_at", sa.DateTime(), nullable=True),
        sa.Column("resolved_by", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(["contribution_id"], ["member_contributions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["squad_id"], ["squads.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["resolved_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_payment_transactions_contribution_id", "payment_transactions", ["contribution_id"])
    op.create_index("ix_payment_transactions_squad_id", "payment_transactions", ["squad_id"])

    conn = op.get_bind()
    # One group per existing squad.
    for sid, name, organizer_id, created_at in conn.execute(
        sa.text("SELECT id, name, organizer_id, created_at FROM squads WHERE group_id IS NULL ORDER BY id")
    ).fetchall():
        res = conn.execute(
            sa.text("INSERT INTO squad_groups (name, organizer_id, created_at) VALUES (:n, :o, :c)"),
            {"n": name, "o": organizer_id, "c": created_at},
        )
        conn.execute(sa.text("UPDATE squads SET group_id = :g WHERE id = :s"), {"g": res.lastrowid, "s": sid})

    # Shared dishes billed twice in carts that are still open.
    rows = conn.execute(sa.text("""
        SELECT r.id, r.squad_id, r.creator_id, r.item_ref, r.quantity, r.created_at, r.cart_item_id
        FROM shared_item_rooms r JOIN squads s ON s.id = r.squad_id
        WHERE r.status = 'added' AND s.status = 'open'
    """)).fetchall()
    for rid, squad_id, creator_id, item_ref, qty, created_at, cart_item_id in rows:
        src = conn.execute(sa.text("""
            SELECT id, quantity FROM squad_cart_items
            WHERE squad_id = :s AND user_id = :u AND item_ref = :ref AND shared_room_id IS NULL
              AND created_at <= :c AND id != COALESCE(:ci, -1)
            ORDER BY id DESC LIMIT 1
        """), {"s": squad_id, "u": creator_id, "ref": item_ref, "c": created_at, "ci": cart_item_id}).fetchone()
        if src is None:
            continue
        src_id, src_qty = src
        if src_qty > qty:
            conn.execute(sa.text("UPDATE squad_cart_items SET quantity = :q WHERE id = :i"), {"q": src_qty - qty, "i": src_id})
        else:
            conn.execute(sa.text("DELETE FROM squad_cart_items WHERE id = :i"), {"i": src_id})
        conn.execute(sa.text("UPDATE shared_item_rooms SET source_cart_item_id = :i WHERE id = :r"), {"i": src_id, "r": rid})


def downgrade() -> None:
    op.drop_index("ix_payment_transactions_squad_id", table_name="payment_transactions")
    op.drop_index("ix_payment_transactions_contribution_id", table_name="payment_transactions")
    op.drop_table("payment_transactions")
    op.drop_index("ix_member_contributions_squad_id", table_name="member_contributions")
    op.drop_table("member_contributions")
    with op.batch_alter_table("shared_item_rooms") as b:
        b.drop_column("source_cart_item_id")
    with op.batch_alter_table("squads") as b:
        b.drop_index("ix_squads_group_id")
        b.drop_constraint("fk_squads_group_id", type_="foreignkey")
        b.drop_column("group_id")
    op.drop_index("ix_squad_groups_organizer_id", table_name="squad_groups")
    op.drop_table("squad_groups")
