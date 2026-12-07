"""game_sessions.started_at: el valor por defecto vuelve a ser now()

El esquema inicial (d362196dee55) puso `server_default='now()'` como texto.
SQLAlchemy lo escribe en el DDL como un literal entre comillas, y Postgres lo
convierte en una fecha al crear la tabla: desde entonces todas las mesas nuevas
nacen con esa misma fecha (en produccion, 2026-09-10 15:30:06 UTC). El orden de
las mesas por `started_at` quedaba arbitrario y la duracion del resumen al
cerrar se contaba desde esa fecha. Solo DDL; las fechas ya guardadas las
corrige la migracion siguiente (0333f697b9f9).

Revision ID: 8c3647094ccb
Revises: b8d4f2a61c39
Create Date: 2026-12-07
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "8c3647094ccb"
down_revision: str | None = "b8d4f2a61c39"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column(
        "game_sessions",
        "started_at",
        existing_type=sa.DateTime(timezone=True),
        existing_nullable=False,
        server_default=sa.text("now()"),
    )


def downgrade() -> None:
    # Vuelve al texto del esquema inicial, que Postgres congela otra vez en la
    # fecha del downgrade: es el comportamiento que habia antes de subir.
    op.alter_column(
        "game_sessions",
        "started_at",
        existing_type=sa.DateTime(timezone=True),
        existing_nullable=False,
        server_default="now()",
    )
