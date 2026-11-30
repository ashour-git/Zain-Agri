"""Idempotency keys on customer payments and sales returns.

Additive only: nullable columns, a both-or-neither check, and a partial unique
index per shop, so a retried request with the same key is saved once.

Revision ID: 0011_idempotent_payments_returns
Revises: 0010_sales
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0011_idempotent_payments_returns"
down_revision: str | None = "0010_sales"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = {"customer_ledger": "customer_ledger", "sales_returns": "sales_returns"}


def upgrade() -> None:
    for table in TABLES:
        op.add_column(table, sa.Column("idempotency_key", sa.String(length=80), nullable=True))
        op.add_column(table, sa.Column("request_hash", sa.String(length=64), nullable=True))
        op.create_check_constraint(
            f"ck_{table}_idempotency",
            table,
            "(idempotency_key IS NULL) = (request_hash IS NULL)",
        )
        op.create_index(
            f"uq_{table}_idempotency",
            table,
            ["tenant_id", "idempotency_key"],
            unique=True,
            postgresql_where=sa.text("idempotency_key IS NOT NULL"),
        )


def downgrade() -> None:
    for table in TABLES:
        op.drop_index(f"uq_{table}_idempotency", table_name=table)
        op.drop_constraint(f"ck_{table}_idempotency", table, type_="check")
        op.drop_column(table, "request_hash")
        op.drop_column(table, "idempotency_key")
