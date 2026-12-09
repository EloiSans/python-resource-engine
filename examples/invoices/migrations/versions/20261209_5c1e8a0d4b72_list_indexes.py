"""list indexes

Revision ID: 5c1e8a0d4b72
Revises: 9d17c19343db
Create Date: 2026-12-09 12:00:00.000000
"""

from collections.abc import Sequence

from alembic import op

revision: str = "5c1e8a0d4b72"
down_revision: str | Sequence[str] | None = "9d17c19343db"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: What lists filter and sort by (Listing), after the tenant column (RE-C012).
INDEXES = {
    "customers": ["country", "name"],
    "invoices": ["status", "delivery_status", "customer", "amount", "issue_date"],
    "invoice_payments": ["status"],
}


def upgrade() -> None:
    for table, fields in INDEXES.items():
        with op.batch_alter_table(table, schema=None) as batch_op:
            for field in fields:
                batch_op.create_index(
                    f"ix_{table}_organization_{field}", ["organization", field], unique=False
                )


def downgrade() -> None:
    for table, fields in INDEXES.items():
        with op.batch_alter_table(table, schema=None) as batch_op:
            for field in fields:
                batch_op.drop_index(f"ix_{table}_organization_{field}")
