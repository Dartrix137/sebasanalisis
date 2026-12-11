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
    "refit_days": 1,
    "k": 12,
    "bootstrap": "10.000 remuestreos por partido (tramo_a_by_event)",
    "test_seasons": "las dos ultimas (2024-25 y 2025-26)",
}

# Los informes del tramo A, por mercado, tal cual los escribio scripts/tramo_a_players.py.
REPORTS: dict[str, dict[str, object]] = json.loads(
    r"""
{
    "basketball.player_assists": {
        "criterion": "tramo_a",
        "events": 2352,
        "min_events": 1000,
        "k": 12,
        "confidence": 0.9958333333333333,
        "model_log_loss": 0.6598413335589508,
        "baseline_log_loss": 0.6700924639133732,
        "log_loss_diff": -0.010251130354422244,
        "ci": {
            "low": -0.01576752505323866,
            "high": -0.004993814581737668
        },
        "tramo_a_passed": true,
        "market_verdict": "sin medir",
        "reasons": [],
        "player_rows": 27281,
        "player_rows_skipped": 29235,
        "test_seasons": [
            "2024",
            "2025"
        ],
        "data": "API-NBA 2022-23 a 2025-26, temporada regular y playoffs",
        "run_at": "2026-12-11"
    },
    "basketball.player_points": {
        "criterion": "tramo_a",
        "events": 2352,
        "min_events": 1000,
        "k": 12,
        "confidence": 0.9958333333333333,
        "model_log_loss": 0.6884914336199065,
        "baseline_log_loss": 0.6875961149679289,
        "log_loss_diff": 0.0008953186519775451,
        "ci": {
            "low": -0.005336884665586677,
            "high": 0.007619227206915108
        },
        "tramo_a_passed": false,
        "market_verdict": "sin medir",
        "reasons": [
            "el intervalo de la diferencia de log-loss [-0.00534, 0.00762] al 99.58% no queda bajo 0"
        ],
        "player_rows": 27281,
        "player_rows_skipped": 29235,
        "test_seasons": [
            "2024",
            "2025"
        ],
        "data": "API-NBA 2022-23 a 2025-26, temporada regular y playoffs",
        "run_at": "2026-12-11"
    },
    "basketball.player_points_assists": {
        "criterion": "tramo_a",
        "events": 2352,
        "min_events": 1000,
        "k": 12,
        "confidence": 0.9958333333333333,
        "model_log_loss": 0.6881436233181674,
        "baseline_log_loss": 0.6878666020786335,
        "log_loss_diff": 0.00027702123953388585,
        "ci": {
            "low": -0.006736857606379958,
            "high": 0.007384151306424826
        },
        "tramo_a_passed": false,
        "market_verdict": "sin medir",
        "reasons": [
            "el intervalo de la diferencia de log-loss [-0.00674, 0.00738] al 99.58% no queda bajo 0"
        ],
        "player_rows": 27281,
        "player_rows_skipped": 29235,
        "test_seasons": [
            "2024",
            "2025"
        ],
        "data": "API-NBA 2022-23 a 2025-26, temporada regular y playoffs",
        "run_at": "2026-12-11"
    },
    "basketball.player_points_rebounds": {
        "criterion": "tramo_a",
        "events": 2352,
        "min_events": 1000,
        "k": 12,
        "confidence": 0.9958333333333333,
        "model_log_loss": 0.6876479309599872,
        "baseline_log_loss": 0.6877395652392146,
        "log_loss_diff": -9.163427922743761e-05,
        "ci": {
            "low": -0.006827549989420531,
            "high": 0.006966455486003723
        },
        "tramo_a_passed": false,
        "market_verdict": "sin medir",
        "reasons": [
            "el intervalo de la diferencia de log-loss [-0.00683, 0.00697] al 99.58% no queda bajo 0"
        ],
        "player_rows": 27281,
        "player_rows_skipped": 29235,
        "test_seasons": [
            "2024",
            "2025"
        ],
        "data": "API-NBA 2022-23 a 2025-26, temporada regular y playoffs",
        "run_at": "2026-12-11"
    },
    "basketball.player_pra": {
        "criterion": "tramo_a",
        "events": 2352,
        "min_events": 1000,
        "k": 12,
        "confidence": 0.9958333333333333,
        "model_log_loss": 0.6865259913683822,
        "baseline_log_loss": 0.6878083884711528,
        "log_loss_diff": -0.0012823971027706171,
        "ci": {
            "low": -0.008997933798283082,
            "high": 0.006510647438522528
        },
        "tramo_a_passed": false,
        "market_verdict": "sin medir",
        "reasons": [
            "el intervalo de la diferencia de log-loss [-0.00900, 0.00651] al 99.58% no queda bajo 0"
        ],
        "player_rows": 27281,
        "player_rows_skipped": 29235,
        "test_seasons": [
            "2024",
            "2025"
        ],
        "data": "API-NBA 2022-23 a 2025-26, temporada regular y playoffs",
        "run_at": "2026-12-11"
    },
    "basketball.player_rebounds": {
        "criterion": "tramo_a",
        "events": 2352,
        "min_events": 1000,
        "k": 12,
        "confidence": 0.9958333333333333,
        "model_log_loss": 0.6767082256066436,
        "baseline_log_loss": 0.6778144420052348,
        "log_loss_diff": -0.0011062163985912036,
        "ci": {
            "low": -0.0066795815921337955,
            "high": 0.004213133547899522
        },
        "tramo_a_passed": false,
        "market_verdict": "sin medir",
        "reasons": [
            "el intervalo de la diferencia de log-loss [-0.00668, 0.00421] al 99.58% no queda bajo 0"
        ],
        "player_rows": 27281,
        "player_rows_skipped": 29235,
        "test_seasons": [
            "2024",
            "2025"
        ],
        "data": "API-NBA 2022-23 a 2025-26, temporada regular y playoffs",
        "run_at": "2026-12-11"
    },
    "basketball.player_rebounds_assists": {
        "criterion": "tramo_a",
        "events": 2352,
        "min_events": 1000,
        "k": 12,
        "confidence": 0.9958333333333333,
        "model_log_loss": 0.6803764640660275,
        "baseline_log_loss": 0.6866580833452028,
        "log_loss_diff": -0.006281619279175337,
        "ci": {
            "low": -0.01223630478385192,
            "high": -9.800966704123811e-05
        },
        "tramo_a_passed": true,
        "market_verdict": "sin medir",
        "reasons": [],
        "player_rows": 27281,
        "player_rows_skipped": 29235,
        "test_seasons": [
            "2024",
            "2025"
        ],
        "data": "API-NBA 2022-23 a 2025-26, temporada regular y playoffs",
        "run_at": "2026-12-11"
    }
}
"""
)


def _report(key: str) -> dict[str, object]:
    """Como los informes de b5d7e2c8a419: las partes van en `reports`."""
    return {"reports": [{**REPORTS[key], "market_key": key, "period": "full", "side": None, "seed": 0}]}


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
