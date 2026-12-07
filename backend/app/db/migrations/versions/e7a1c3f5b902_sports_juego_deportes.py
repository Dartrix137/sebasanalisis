"""sports: el juego `deportes`, en "Proximamente"

Fase 6, tarea 1. Solo datos.

Crea el juego `deportes` (`module='sports'`) con `status='coming_soon'`.
Decision del usuario del 2026-12-07: lo de deportes se mezcla y se despliega
por etapas, pero no se publica hasta que todo este listo. Mientras tanto el
cliente lo ve en el menu como "Proximamente" y no entra; el administrador entra
para probar. Pasarlo a `active` desde `/admin/juegos` es el lanzamiento, y lo
hace el usuario.

No pisa nada: si ya hay un juego con el tipo `sports` o el slug `deportes`, no
inserta. El texto de la tarjeta lo puede cambiar un administrador.

El downgrade borra el juego solo si sigue siendo el que puso el upgrade (tipo y
modulo `sports`), no tiene variantes y ningun plan lo incluye (`plan_games` es
RESTRICT a proposito). Si alguno lo incluye, lo deja: borrar el juego cambiaria
lo que vende ese plan.

Revision ID: e7a1c3f5b902
Revises: d63cef62d266
Create Date: 2026-12-07
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e7a1c3f5b902"
down_revision: str | None = "d63cef62d266"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DESCRIPTION = (
    "Recomendaciones estadísticas para partidos de fútbol, baloncesto y tenis."
)


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO games (id, name, type, slug, module, description, icon, sort_order,"
            " status, created_at)"
            " SELECT gen_random_uuid(), 'Deportes', 'sports', 'deportes', 'sports', :d,"
            " 'deportes', 1, 'coming_soon', now()"
            " WHERE NOT EXISTS (SELECT 1 FROM games WHERE type = 'sports' OR slug = 'deportes')"
        ),
        {"d": DESCRIPTION},
    )


def downgrade() -> None:
    op.execute(
        "DELETE FROM games g WHERE g.type = 'sports' AND g.module = 'sports'"
        " AND NOT EXISTS (SELECT 1 FROM game_variants v WHERE v.game_id = g.id)"
        " AND NOT EXISTS (SELECT 1 FROM plan_games p WHERE p.game_id = g.id)"
    )
