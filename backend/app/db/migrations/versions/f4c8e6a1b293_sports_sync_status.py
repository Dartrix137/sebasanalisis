"""sports_sync_status: que trajo cada proveedor y cuando

Revision ID: f4c8e6a1b293
Revises: e3b7d5f9a182
Create Date: 2026-12-23
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f4c8e6a1b293"
down_revision: str | None = "e3b7d5f9a182"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "sports_sync_status",
        sa.Column("provider", sa.String(length=40), nullable=False),
        sa.Column("sport", sa.String(length=20), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("last_success_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.String(length=200), nullable=True),
        sa.Column("failing_since", sa.DateTime(timezone=True), nullable=True),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("requests", sa.Integer(), nullable=True),
        sa.PrimaryKeyConstraint("provider", "sport", "kind"),
    )


def downgrade() -> None:
    op.drop_table("sports_sync_status")
