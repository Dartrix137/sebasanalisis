"""sports_market_settings: un ajuste general por mercado del catalogo

Fase 6, tarea 10. Solo datos.

El admin edita los ajustes de un mercado por su fila (`PATCH
/admin/sports/markets/{setting_id}`), y hasta ahora un mercado sin fila usaba
los valores del motor sin que hubiera nada que editar. Esta migracion deja la
fila general (`competition_id` null) de cada mercado del catalogo con todo en
null y encendida: es exactamente lo que el analisis ya hacia sin fila, asi que
no cambia ninguna recomendacion. Un mercado nuevo del catalogo trae su fila en
su propia migracion (lo vigila `test_cada_mercado_tiene_su_ajuste_general`).

No pisa nada: si un mercado ya tiene su fila general, no la toca. El downgrade
borra solo las filas generales que siguen sin editar.

Revision ID: f4b8a2c6d931
Revises: b2f6d8e4a913
Create Date: 2026-12-11
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f4b8a2c6d931"
down_revision: str | None = "b2f6d8e4a913"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# El catalogo del 2026-12-11 (engine/sports/markets.py), copiado: una migracion
# no importa codigo de la aplicacion que puede cambiar despues.
MARKETS = (
    "football.goals",
    "football.fouls",
    "football.yellow_cards",
    "football.corners",
    "basketball.winner",
    "basketball.points",
    "basketball.team_points",
    "basketball.handicap",
    "tennis.winner",
    "tennis.set_winner",
    "tennis.games",
    "tennis.games_handicap",
)


def upgrade() -> None:
    bind = op.get_bind()
    for key in MARKETS:
        bind.execute(
            sa.text(
                "INSERT INTO sports_market_settings (id, market_key, competition_id, enabled, created_at, updated_at)"
                " SELECT gen_random_uuid(), CAST(:k AS varchar), NULL, true, now(), now()"
                " WHERE NOT EXISTS (SELECT 1 FROM sports_market_settings"
                " WHERE market_key = CAST(:k AS varchar) AND competition_id IS NULL)"
            ),
            {"k": key},
        )


def downgrade() -> None:
    bind = op.get_bind()
    for key in MARKETS:
        bind.execute(
            sa.text(
                "DELETE FROM sports_market_settings"
                " WHERE market_key = :k AND competition_id IS NULL AND enabled"
                " AND min_edge IS NULL AND band_medium IS NULL AND band_strong IS NULL"
                " AND active_model_version IS NULL"
            ),
            {"k": key},
        )
