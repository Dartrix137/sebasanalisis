"""sports: el torneo de cada partido de tenis

Revision final del cliente, p. 8: el tenis se busca por torneo. El proveedor ya manda el
nombre. Los partidos anteriores quedan en null.

Revision ID: a9d3e7b1c524
Revises: f5b2d8e4a163
Create Date: 2026-12-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a9d3e7b1c524"
down_revision: str | None = "f5b2d8e4a163"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("sports_events", sa.Column("tournament", sa.String(length=120), nullable=True))


def downgrade() -> None:
    op.drop_column("sports_events", "tournament")
