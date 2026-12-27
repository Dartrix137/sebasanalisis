"""sports: lineas de cuarto y medias apuestas del handicap asiatico

Ajustes finales del cliente. Solo DDL.

- Las lineas pasan de uno a dos decimales: -0,75 reparte el monto entre -0,5 y -1.
- Dos cierres mas, `half_won` y `half_lost`: media apuesta se decidio y la otra media se
  devolvio.

El downgrade borra antes lo que no cabe en el esquema anterior: las cuotas, las
recomendaciones, las fotos y las apuestas con linea de cuarto.

Revision ID: e1a7c3f9b526
Revises: d4e9b6c2a715
Create Date: 2026-12-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e1a7c3f9b526"
down_revision: str | None = "d4e9b6c2a715"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: Tabla -> columna con el cierre.
_SETTLED = {
    "sports_recommendations": "settlement",
    "sports_bets": "status",
    "sports_parlays": "status",
    "sports_parlay_legs": "status",
}
#: Las tablas con linea, primero las que apuntan a otras.
_LINES = (
    "sports_parlay_legs",
    "sports_bets",
    "sports_market_snapshots",
    "sports_odds",
    "sports_recommendations",
)
_BEFORE = ("pending", "won", "lost", "void")
_NAME = "sports_settlement"


def _check(values: Sequence[str]) -> None:
    allowed = ", ".join(f"'{v}'" for v in values)
    for table, column in _SETTLED.items():
        op.drop_constraint(_NAME, table, type_="check")
        op.create_check_constraint(_NAME, table, f"{column} IN ({allowed})")


def _scale(before: int, after: int) -> None:
    for table in _LINES:
        op.alter_column(
            table, "line", existing_type=sa.Numeric(6, before), type_=sa.Numeric(6, after), existing_nullable=True
        )


def upgrade() -> None:
    _scale(1, 2)
    _check((*_BEFORE, "half_won", "half_lost"))


def downgrade() -> None:
    # Una combinada no lleva lineas de cuarto; si alguna fila la tuviera, sale entera.
    op.execute(
        "DELETE FROM sports_parlays WHERE id IN (SELECT parlay_id FROM sports_parlay_legs WHERE line * 2 <> trunc(line * 2))"
    )
    for table in _LINES:
        op.execute(f"DELETE FROM {table} WHERE line * 2 <> trunc(line * 2)")
    for table, column in _SETTLED.items():
        op.execute(f"DELETE FROM {table} WHERE {column} IN ('half_won', 'half_lost')")
    _check(_BEFORE)
    _scale(2, 1)
