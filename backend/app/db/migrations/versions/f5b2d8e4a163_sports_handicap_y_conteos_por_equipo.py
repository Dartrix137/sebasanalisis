"""sports: handicap asiatico, rebotes y asistencias por equipo, y juegos por jugador y por set

Ajustes finales del cliente. Solo datos.

- Mercados nuevos: su ajuste general, encendido y sin umbrales propios, y su version 1.
- `tennis.games`: una version mas, que copia los parametros de la anterior y agrega los
  juegos de un set. El partido completo no cambia.
- Los informes van tal cual salieron, de una sola corrida el 2026-12-26
  (PLATAFORMA_COMPLETA.md 8.5). El handicap asiatico se midio contra las cuotas de cierre y
  no supera al mercado. Los de la NBA pasan el tramo A, que no valida un mercado: siguen
  "sin medir" contra cuotas, como todo el tenis.

No pisa nada: si un mercado ya tiene ajuste general o esa version, no los toca. El
downgrade borra solo lo que dejo esta migracion sin cambios.

Revision ID: f5b2d8e4a163
Revises: e1a7c3f9b526
Create Date: 2026-12-26
"""

import json
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f5b2d8e4a163"
down_revision: str | None = "e1a7c3f9b526"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_GOALS = {
    "model": "dixon_coles", "xi": 0.002, "window_days": 1095, "min_matches": 6, "max_goals": 10, "ridge": 0.001,
}  # fmt: skip
_BOX = {
    "model": "count_negbin", "xi": 0.01, "window_days": 730, "min_matches": 10, "ridge": 0.001, "k_ref": 10.0,
    "referee_rounds": 3, "max_count": 100,
}  # fmt: skip
_BOX_PARAMS: dict[str, object] = {
    "data": "API-NBA 2022-23 a 2025-26, temporada regular y playoffs: la suma de los jugadores de cada equipo",
    "criterion": "tramo_a",
    "min_history": 100,
    "refit_days": 7,
    "test_seasons": "las dos ultimas",
    "baseline": {"model": "league_average_count", "xi": 0.01, "window_days": 730, "min_rows": 30},
    "by_side": True,
    "by_period": {"full": _BOX},
}
_RANKED = {"model": "tennis_ranked", "ridge": 200.0, "window_days": 730, "rank_cap": 2000.0}
_NOT_MEASURED = "Sin backtest: el tenis sale sin medir (decidido por el usuario el 2026-12-10)"

PARAMS: dict[str, dict[str, object]] = {
    "football.handicap": {
        "data": "football-data.co.uk: D1, E0, F1, I1, SP1, 2015/16 a 2025/26",
        "criterion": "cuota de cierre",
        "min_history": 100,
        "refit_days": 7,
        "by_period": {"full": _GOALS},
    },
    "basketball.team_rebounds": _BOX_PARAMS,
    "basketball.team_assists": _BOX_PARAMS,
    "tennis.player_games": {
        "data": "Cito (tennisapi.dev), plan Pro mensual, con el ranking de cada partido",
        "criterion": "ninguno",
        "min_history": 100,
        "by_period": {"full": _RANKED, "set": _RANKED},
    },
}

#: Los informes, a seis decimales.
REPORTS: dict[str, list[dict[str, object]]] = json.loads(
    r"""
{
 "basketball.team_assists": [
  {"market_key": "basketball.team_assists", "period": "full", "side": "home", "criterion": "tramo_a", "events": 2643, "min_events": 1000, "k": 33, "confidence": 0.998485, "model_log_loss": 0.631389, "baseline_log_loss": 0.689263, "log_loss_diff": -0.057874, "ci": {"low": -0.08099, "high": -0.035766}, "tramo_a_passed": true, "market_verdict": "sin medir", "reasons": [], "seed": 0, "data_fingerprint": "e464664f5d919dc600ed7317cf584ffa783babc35169d8d0a9c827ce61b023ec", "tested_at": "2026-12-26T18:16:21"},
  {"market_key": "basketball.team_assists", "period": "full", "side": "away", "criterion": "tramo_a", "events": 2643, "min_events": 1000, "k": 33, "confidence": 0.998485, "model_log_loss": 0.614337, "baseline_log_loss": 0.688337, "log_loss_diff": -0.074, "ci": {"low": -0.095457, "high": -0.053055}, "tramo_a_passed": true, "market_verdict": "sin medir", "reasons": [], "seed": 0, "data_fingerprint": "bf09c894cf00799423762eb8533135334323315594b838a4ace21f02e1e42f42", "tested_at": "2026-12-26T18:16:21"}
 ],
 "basketball.team_rebounds": [
  {"market_key": "basketball.team_rebounds", "period": "full", "side": "home", "criterion": "tramo_a", "events": 2643, "min_events": 1000, "k": 33, "confidence": 0.998485, "model_log_loss": 0.660097, "baseline_log_loss": 0.689465, "log_loss_diff": -0.029368, "ci": {"low": -0.049434, "high": -0.009519}, "tramo_a_passed": true, "market_verdict": "sin medir", "reasons": [], "seed": 0, "data_fingerprint": "6b2413921e74e8845732fa86d7a3a7526b41bb1aecfe388a339c69e6dff32de7", "tested_at": "2026-12-26T18:16:21"},
  {"market_key": "basketball.team_rebounds", "period": "full", "side": "away", "criterion": "tramo_a", "events": 2643, "min_events": 1000, "k": 33, "confidence": 0.998485, "model_log_loss": 0.658595, "baseline_log_loss": 0.693027, "log_loss_diff": -0.034431, "ci": {"low": -0.051591, "high": -0.016364}, "tramo_a_passed": true, "market_verdict": "sin medir", "reasons": [], "seed": 0, "data_fingerprint": "7437c48695675458d1eafbe0c712de0a866c4f4d616a1cc4b97765a4af8bd70c", "tested_at": "2026-12-26T18:16:21"}
 ],
 "football.handicap": [
  {"market_key": "football.handicap", "period": "full", "side": null, "criterion": "cuota de cierre (8.5, Que significa supera al mercado)", "phase": "prueba, temporadas 2024/25 y 2025/26, una sola corrida", "market": "promedio de las casas al cierre, sin margen (proporcional)", "events": 3205, "games": 3431, "lines": {"entera": 797, "cuarto": 1752, "media": 882}, "model_log_loss": 0.658712, "market_log_loss": 0.639734, "log_loss_diff": 0.018977, "ci": {"low": 0.01289, "high": 0.025232}, "confidence": 0.95, "baseline_log_loss": 0.717324, "baseline_diff": -0.058612, "baseline_ci": {"low": -0.073389, "high": -0.043617}, "min_edge": 0.05, "recommendations": 1735, "roi": -0.072994, "roi_ci": {"low": -0.113749, "high": -0.031585}, "max_drawdown_units": 154.69, "by_season": {"2024-2025": {"decided": 1614, "diff": 0.022486, "baseline_diff": -0.061549, "recommendations": 992, "roi": -0.080907}, "2025-2026": {"decided": 1591, "diff": 0.015418, "baseline_diff": -0.055632, "recommendations": 743, "roi": -0.062429}}, "market_verdict": "no supera al mercado", "reasons": ["la log-loss del modelo es peor que la del mercado, con el intervalo entero por encima de 0", "el ROI de las recomendaciones es negativo, con el intervalo entero por debajo de 0"], "tested_at": "2026-12-26"}
 ]
}
"""
)


def _report(key: str) -> dict[str, object]:
    if key in REPORTS:
        return {"reports": REPORTS[key]}
    return {"market_verdict": "sin medir", "reason": _NOT_MEASURED}


def _insert_version(bind: sa.Connection, key: str, version: int, params: object, report: object) -> None:
    bind.execute(
        sa.text(
            "INSERT INTO sports_model_versions (id, market_key, version, params_json, report_json, created_at)"
            " SELECT gen_random_uuid(), CAST(:k AS varchar), :v, CAST(:p AS jsonb), CAST(:r AS jsonb), now()"
            " WHERE NOT EXISTS (SELECT 1 FROM sports_model_versions"
            " WHERE market_key = CAST(:k AS varchar) AND version = :v)"
        ),
        {"k": key, "v": version, "p": json.dumps(params), "r": json.dumps(report)},
    )


#: `tennis.games`: la version que agrega los juegos de un set.
_GAMES_VERSION = 3


def _games_with_sets(bind: sa.Connection) -> tuple[dict[str, object], dict[str, object]] | None:
    row = bind.execute(
        sa.text(
            "SELECT params_json, report_json FROM sports_model_versions WHERE market_key = 'tennis.games' AND version = :v"
        ),
        {"v": _GAMES_VERSION - 1},
    ).first()
    if row is None:
        return None
    params = dict(row[0])
    by_period = dict(params["by_period"])
    return {**params, "by_period": {**by_period, "set": by_period["full"]}}, dict(row[1] or {})


def upgrade() -> None:
    bind = op.get_bind()
    for key, params in PARAMS.items():
        bind.execute(
            sa.text(
                "INSERT INTO sports_market_settings (id, market_key, competition_id, enabled, created_at, updated_at)"
                " SELECT gen_random_uuid(), CAST(:k AS varchar), NULL, true, now(), now()"
                " WHERE NOT EXISTS (SELECT 1 FROM sports_market_settings"
                " WHERE market_key = CAST(:k AS varchar) AND competition_id IS NULL)"
            ),
            {"k": key},
        )
        _insert_version(bind, key, 1, params, _report(key))
    games = _games_with_sets(bind)
    if games is not None:
        _insert_version(bind, "tennis.games", _GAMES_VERSION, *games)


def downgrade() -> None:
    bind = op.get_bind()
    remove = sa.text(
        "DELETE FROM sports_model_versions WHERE market_key = :k AND version = :v AND params_json = CAST(:p AS jsonb)"
    )
    games = _games_with_sets(bind)
    if games is not None:
        bind.execute(remove, {"k": "tennis.games", "v": _GAMES_VERSION, "p": json.dumps(games[0])})
    for key, params in PARAMS.items():
        bind.execute(remove, {"k": key, "v": 1, "p": json.dumps(params)})
        bind.execute(
            sa.text(
                "DELETE FROM sports_market_settings WHERE market_key = :k AND competition_id IS NULL AND enabled"
                " AND min_edge IS NULL AND band_strong IS NULL AND max_odds IS NULL AND active_model_version IS NULL"
            ),
            {"k": key},
        )
