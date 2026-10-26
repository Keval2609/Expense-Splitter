"""add scoped idempotency and settlement request hashes

Revision ID: 8c9d0e1f2a3b
Revises: 143f76acbbe8
Create Date: 2026-10-25
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = "8c9d0e1f2a3b"
down_revision: str | Sequence[str] | None = "143f76acbbe8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "expenses",
        sa.Column(
            "idempotency_scope",
            sa.String(),
            nullable=False,
            server_default="create_expense",
        ),
    )
    op.drop_constraint("uq_expense_group_idempotency", "expenses", type_="unique")
    op.create_unique_constraint(
        "uq_expense_group_scope_idempotency",
        "expenses",
        ["group_id", "idempotency_scope", "idempotency_key"],
    )

    op.add_column("settlements", sa.Column("request_hash", sa.String(), nullable=True))
    op.drop_constraint("uq_settlement_group_idempotency", "settlements", type_="unique")
    op.create_unique_constraint(
        "uq_settlement_group_sender_idempotency",
        "settlements",
        ["group_id", "from_user", "idempotency_key"],
    )


def downgrade() -> None:
    op.drop_constraint(
        "uq_settlement_group_sender_idempotency", "settlements", type_="unique"
    )
    op.create_unique_constraint(
        "uq_settlement_group_idempotency",
        "settlements",
        ["group_id", "idempotency_key"],
    )
    op.drop_column("settlements", "request_hash")

    op.drop_constraint(
        "uq_expense_group_scope_idempotency", "expenses", type_="unique"
    )
    op.create_unique_constraint(
        "uq_expense_group_idempotency", "expenses", ["group_id", "idempotency_key"]
    )
    op.drop_column("expenses", "idempotency_scope")
