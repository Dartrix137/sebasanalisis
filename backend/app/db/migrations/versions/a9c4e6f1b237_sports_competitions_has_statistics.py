"""sports_competitions: si la liga trae estadisticas

Fase 6 (decision del usuario del 2026-12-09). Solo DDL.

`has_statistics` sale de `coverage.fixtures.statistics_fixtures` de `/leagues`
de api-sports: las ligas menores no traen estadisticas de sus partidos, y sin
ellas los mercados de corners, faltas y tarjetas no se pueden liquidar. Null =
el proveedor no lo dice. Lo llena `sync_competitions` en su corrida diaria.

Revision ID: a9c4e6f1b237
Revises: f3b8d2a4c615
Create Date: 2026-12-09
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a9c4e6f1b237"
down_revision: str | None = "f3b8d2a4c615"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("sports_competitions", sa.Column("has_statistics", sa.Boolean(), nullable=True))


def downgrade() -> None:
    op.drop_column("sports_competitions", "has_statistics")
