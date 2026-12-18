"""payment acknowledgements: payer, kind and bill on payment records

Additive only: three nullable columns on ``payment_transactions`` so a payment
record keeps the member who confirmed it (``payer_id``) separate from the member
whose share it covers (``user_id``), whether it was their own share or paid on
behalf of someone else (``kind``), and the bill it was made against (``bill_id``).
Existing rows are untouched (their payer is the member themself).

Revision ID: 1309db6d5c5d
Revises: d7f3a1c5e820
Create Date: 2026-12-19 01:32:27
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "1309db6d5c5d"
down_revision: Union[str, Sequence[str], None] = "d7f3a1c5e820"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("payment_transactions", schema=None) as batch_op:
        batch_op.add_column(sa.Column("payer_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("kind", sa.String(length=10), nullable=True))
        batch_op.add_column(sa.Column("bill_id", sa.Integer(), nullable=True))
        batch_op.create_index("ix_payment_transactions_payer_id", ["payer_id"], unique=False)
        batch_op.create_foreign_key("fk_payment_transactions_bill_id", "bill_snapshots", ["bill_id"], ["id"],
                                    ondelete="SET NULL")
        batch_op.create_foreign_key("fk_payment_transactions_payer_id", "users", ["payer_id"], ["id"],
                                    ondelete="SET NULL")


def downgrade() -> None:
    with op.batch_alter_table("payment_transactions", schema=None) as batch_op:
        batch_op.drop_constraint("fk_payment_transactions_payer_id", type_="foreignkey")
        batch_op.drop_constraint("fk_payment_transactions_bill_id", type_="foreignkey")
        batch_op.drop_index("ix_payment_transactions_payer_id")
        batch_op.drop_column("bill_id")
        batch_op.drop_column("kind")
        batch_op.drop_column("payer_id")
