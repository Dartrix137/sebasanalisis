"""sports_events: cuando aparecio la primera cuota

Los partidos que ya tienen cuotas quedan en null: no se sabe.

Revision ID: e3b7d5f9a182
Revises: d1f6b3c8e495
Create Date: 2026-12-23
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e3b7d5f9a182"
down_revision: str | None = "d1f6b3c8e495"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("sports_events", sa.Column("first_odds_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("sports_events", "first_odds_at")
