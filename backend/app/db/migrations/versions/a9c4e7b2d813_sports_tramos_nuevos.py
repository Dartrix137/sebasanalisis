"""sports: segundo tiempo, segunda mitad y cuartos

Ajustes finales del cliente, bloque O1. Solo el esquema: las seis columnas `period`
aceptan `second_half` y `q1` a `q4`, ademas de `full`, `first_half` y `set`.

El downgrade **borra** lo guardado de los tramos nuevos (cuotas, fotos, estadisticas,
recomendaciones y apuestas, y las combinadas que tengan una seleccion de ellos): el
esquema anterior no lo puede guardar.

Revision ID: a9c4e7b2d813
Revises: f3b7d9e2a864
Create Date: 2026-12-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a9c4e7b2d813"
down_revision: str | None = "f3b7d9e2a864"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD = ("full", "first_half", "set")
NEW = ("full", "first_half", "second_half", "q1", "q2", "q3", "q4", "set")
#: En el orden en que el downgrade puede borrar: una apuesta apunta a su recomendacion.
TABLES = (
    "sports_bets",
    "sports_parlay_legs",
    "sports_recommendations",
    "sports_market_snapshots",
    "sports_odds",
    "sports_event_stats",
)


def _periods(values: tuple[str, ...]) -> None:
    for table in TABLES:
        op.drop_constraint("sports_period", table, type_="check")
        op.create_check_constraint("sports_period", table, sa.column("period").in_(values))


def upgrade() -> None:
    _periods(NEW)


def downgrade() -> None:
    added = ", ".join(f"'{p}'" for p in NEW if p not in OLD)
    op.execute(
        f"DELETE FROM sports_parlays WHERE id IN (SELECT parlay_id FROM sports_parlay_legs WHERE period IN ({added}))"
    )
    for table in TABLES:
        op.execute(f"DELETE FROM {table} WHERE period IN ({added})")
    _periods(OLD)
