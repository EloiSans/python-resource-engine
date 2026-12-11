"""api key controls: scopes, networks, rate limit, rotation

Revision ID: 3f6b2d9e1a07
Revises: 5c1e8a0d4b72
Create Date: 2026-12-11 12:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "3f6b2d9e1a07"
down_revision: str | Sequence[str] | None = "5c1e8a0d4b72"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

COLUMNS = (
    "scopes",
    "allowed_networks",
    "rate_limit",
    "previous_secret_hash",
    "previous_valid_until",
    "status_changed_at",
)


def upgrade() -> None:
    with op.batch_alter_table("resource_engine_api_keys", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column("scopes", sa.JSON(), nullable=False, server_default=sa.text("'[]'"))
        )
        batch_op.add_column(
            sa.Column("allowed_networks", sa.JSON(), nullable=False, server_default=sa.text("'[]'"))
        )
        batch_op.add_column(sa.Column("rate_limit", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("previous_secret_hash", sa.String(length=64), nullable=True))
        batch_op.add_column(
            sa.Column("previous_valid_until", sa.DateTime(timezone=True), nullable=True)
        )
        batch_op.add_column(
            sa.Column("status_changed_at", sa.DateTime(timezone=True), nullable=True)
        )


def downgrade() -> None:
    with op.batch_alter_table("resource_engine_api_keys", schema=None) as batch_op:
        for column in reversed(COLUMNS):
            batch_op.drop_column(column)
