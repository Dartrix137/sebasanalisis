"""game_sessions.started_at: las mesas existentes toman la hora de su primer numero

Backfill, separado del DDL (8c3647094ccb). Hasta esa migracion todas las mesas
nacian con la fecha congelada de creacion de la tabla, asi que ninguna fecha de
inicio guardada dice nada. La mejor aproximacion es la hora del primer numero
de la mesa (`spins.created_at`, que si se llenaba bien): la carga inicial se
manda justo despues de abrirla. Una mesa sin numeros conserva la fecha que
tenia, porque no hay otra.

Limitacion del downgrade: no toca filas. Las fechas anteriores eran una sola
fecha congelada, sin informacion que valga la pena devolver, y el esquema
anterior acepta las corregidas.

Revision ID: 0333f697b9f9
Revises: 8c3647094ccb
Create Date: 2026-12-07
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0333f697b9f9"
down_revision: str | None = "8c3647094ccb"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        UPDATE game_sessions AS s
        SET started_at = p.primero
        FROM (
            SELECT session_id, min(created_at) AS primero
            FROM spins
            GROUP BY session_id
        ) AS p
        WHERE p.session_id = s.id
          AND s.started_at <> p.primero
        """
    )


def downgrade() -> None:
    pass
