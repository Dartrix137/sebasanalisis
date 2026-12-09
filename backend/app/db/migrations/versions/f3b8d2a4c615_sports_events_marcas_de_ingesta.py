"""sports_events: cuando se pidio el resultado y cuando las cuotas

Fase 6, tarea 7 (revision de la rama). Solo DDL.

- `result_checked_at`: la ultima vez que la ingesta pidio el resultado del
  partido. Un partido terminado que todavia no tiene esta marca se vuelve a
  pedir en la corrida siguiente (si el resultado fallo al terminar, no se
  queda sin estadisticas para siempre); uno terminado sin estadisticas del
  partido se reintenta cada 3 horas dentro de la ventana de 48.
- `odds_checked_at`: la ultima vez que pidio sus cuotas. Las cuotas del
  proveedor cambian cada 3 horas: no se piden mas seguido.

Revision ID: f3b8d2a4c615
Revises: e7a1c3f5b902
Create Date: 2026-12-09
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f3b8d2a4c615"
down_revision: str | None = "e7a1c3f5b902"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("sports_events", sa.Column("result_checked_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("sports_events", sa.Column("odds_checked_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("sports_events", "odds_checked_at")
    op.drop_column("sports_events", "result_checked_at")
