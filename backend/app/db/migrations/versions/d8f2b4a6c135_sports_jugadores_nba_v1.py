"""sports: version 1 y ajuste general de los mercados de jugador de la NBA

Pedido del usuario el 2026-12-11. Solo datos.

- Un ajuste general (`competition_id` null, encendido, sin umbrales propios)
  por mercado, como los de la migracion f4b8a2c6d931: es lo que edita el admin.
- La version 1 de cada mercado: el modelo de jugador (`player_props`) con los
  parametros por defecto del motor, y el informe del tramo A del criterio
  alterno (PLATAFORMA_COMPLETA.md 8.5) tal cual salio, corrido una sola vez.
  Pasar el tramo A no valida el mercado: cada informe dice `tramo_a_passed` y
  `market_verdict` "sin medir" hasta el tramo B.

No pisa nada: si ya hay un ajuste general o una version 1 de un mercado, no los
toca. El downgrade borra solo lo que dejo esta migracion sin cambios.

Revision ID: d8f2b4a6c135
Revises: c3e9a5d7f124
Create Date: 2026-12-11
"""

import json
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d8f2b4a6c135"
down_revision: str | None = "c3e9a5d7f124"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# El catalogo del 2026-12-11, copiado: una migracion no importa codigo de la
# aplicacion que puede cambiar despues.
MARKETS = (
    "basketball.player_points",
    "basketball.player_rebounds",
    "basketball.player_assists",
    "basketball.player_points_rebounds",
    "basketball.player_points_assists",
    "basketball.player_rebounds_assists",
    "basketball.player_pra",
)

_MODEL = {"model": "player_props"}

PARAMS = {
    "by_period": {"full": _MODEL},
    "baseline": {"model": "player_season_average", "min_games": 10},
    "min_history": 100,
    "criterion": "tramo_a",
    "data": "API-NBA (api-sports, plan Pro): NBA 2022-23 a 2025-26, temporada regular y playoffs, sin pretemporada",
    "line_rule": "floor(mediana del jugador en la temporada hasta la fecha) + 0,5",
    "refit_days": 7,
    "test_seasons": "las dos ultimas (2024-25 y 2025-26)",
}

# Los informes del tramo A, por mercado (scripts/tramo_a_players.py).
REPORTS: dict[str, dict[str, object]] = {}


def _report(key: str) -> dict[str, object]:
    return REPORTS.get(key) or {"criterion": "tramo_a", "market_verdict": "sin medir", "reports": []}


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
        bind.execute(
            sa.text(
                "INSERT INTO sports_model_versions (id, market_key, version, params_json, report_json, created_at)"
                " SELECT gen_random_uuid(), CAST(:k AS varchar), 1, CAST(:p AS jsonb), CAST(:r AS jsonb), now()"
                " WHERE NOT EXISTS (SELECT 1 FROM sports_model_versions WHERE market_key = CAST(:k AS varchar) AND version = 1)"
            ),
            {"k": key, "p": json.dumps(PARAMS), "r": json.dumps(_report(key))},
        )


def downgrade() -> None:
    bind = op.get_bind()
    for key in MARKETS:
        bind.execute(
            sa.text(
                "DELETE FROM sports_model_versions"
                " WHERE market_key = :k AND version = 1 AND params_json = CAST(:p AS jsonb)"
            ),
            {"k": key, "p": json.dumps(PARAMS)},
        )
        bind.execute(
            sa.text(
                "DELETE FROM sports_market_settings"
                " WHERE market_key = :k AND competition_id IS NULL AND enabled"
                " AND min_edge IS NULL AND band_medium IS NULL AND band_strong IS NULL"
                " AND active_model_version IS NULL"
            ),
            {"k": key},
        )
