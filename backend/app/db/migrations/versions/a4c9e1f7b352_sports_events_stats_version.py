"""sports_events.stats_version: con que lista de datos se guardo cada resultado

La ingesta y el historial guardan ahora los tiros, los tiros a puerta y las rojas del
futbol, y los cuartos del baloncesto (ajustes finales del cliente, bloque I). Los
partidos de antes quedan en 0, y la carga del historial los vuelve a pedir una vez.

Revision ID: a4c9e1f7b352
Revises: e6b2d8f4a157
Create Date: 2026-12-24
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a4c9e1f7b352"
down_revision: str | None = "e6b2d8f4a157"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("sports_events", sa.Column("stats_version", sa.Integer(), server_default="0", nullable=False))


def downgrade() -> None:
    op.drop_column("sports_events", "stats_version")
