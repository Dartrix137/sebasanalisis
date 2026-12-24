"""sports: reabrir la carga del historial de futbol y baloncesto

Solo datos. Una liga con su historial completo no se vuelve a mirar: aqui se marca
como pendiente, para que la carga complete los tiros, las rojas y los cuartos de los
partidos guardados antes (`sports_events.stats_version` en 0). Respeta los topes de
siempre (`core/sports_history.py`).

El downgrade no hace nada: que ligas estaban completas ya no se sabe, y la carga las
vuelve a marcar sola en su corrida siguiente, sin pedir nada por partido.

Revision ID: b7d3f5a9c164
Revises: a4c9e1f7b352
Create Date: 2026-12-24
"""

from collections.abc import Sequence

from alembic import op

revision: str = "b7d3f5a9c164"
down_revision: str | None = "a4c9e1f7b352"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        "UPDATE sports_history_loads SET completed_at = NULL, retry_after = NULL "
        "WHERE sport IN ('football', 'basketball') AND completed_at IS NOT NULL"
    )


def downgrade() -> None:
    pass
