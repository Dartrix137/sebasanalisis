"""sports: tiros, faltas, amarillas y tiros por equipo, y los tiempos de los conteos del futbol

Ajustes finales del cliente, bloque O2. Solo datos.

- Mercados nuevos: su ajuste general, encendido y sin umbrales propios, y su version 1.
- `football.corners`, `football.team_corners` y `football.yellow_cards`: una version mas, que copia los parametros de la anterior y agrega los dos tiempos. El partido
  completo no cambia. Los tiempos no estan medidos: solo van en "Analizar mi apuesta"
  (`engine/sports/markets.OWN_BET_ONLY`). Las faltas van solo del partido completo: el
  proveedor casi nunca las manda por tiempo.
- Los informes son los del tramo A tal cual salieron (PLATAFORMA_COMPLETA.md 8.5), una sola
  corrida, el 2026-12-26. Pasarlo no valida un mercado: sigue "sin medir" contra cuotas.

No pisa nada: si un mercado ya tiene ajuste general o esa version, no los toca. El
downgrade borra solo lo que dejo esta migracion sin cambios.

Revision ID: d4e9b6c2a715
Revises: c8f2a5d1e739
Create Date: 2026-12-26
"""

import json
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d4e9b6c2a715"
down_revision: str | None = "c8f2a5d1e739"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_COUNT = {
    "model": "count_negbin", "xi": 0.002, "window_days": 730, "min_matches": 6, "ridge": 0.001, "k_ref": 10.0,
    "referee_rounds": 3,
}  # fmt: skip
_HALVES = {"first_half": _COUNT, "second_half": _COUNT}
_NOT_MEASURED = {p: "football-data solo trae el partido completo" for p in _HALVES}

NEW_MARKETS = (
    "football.shots",
    "football.shots_on_target",
    "football.team_shots",
    "football.team_shots_on_target",
    "football.team_fouls",
    "football.team_yellow_cards",
)
PARAMS: dict[str, object] = {
    "data": "football-data.co.uk: D1, E0, F1, I1, SP1, 2015/16 a 2025/26 (arbitro solo en E0)",
    "criterion": "tramo_a",
    "min_history": 100,
    "refit_days": 7,
    "test_seasons": "las dos ultimas de cada liga",
    "baseline": {"model": "league_average_count", "xi": 0.002, "window_days": 730, "min_rows": 30},
    "by_period": {"full": _COUNT, **_HALVES},
    "not_measured": _NOT_MEASURED,
}
#: Mercado -> version nueva, que agrega los dos tiempos.
NEW_PERIODS = {
    "football.corners": 2,
    "football.team_corners": 2,
    "football.yellow_cards": 2,
}

#: Los informes del tramo A, tal cual los escribio scripts/backtest_sports.py market (a seis decimales).
REPORTS: dict[str, list[dict[str, object]]] = json.loads(
    r"""
{
 "football.shots": [
  {"market_key": "football.shots", "period": "full", "side": null, "criterion": "tramo_a", "events": 3401, "min_events": 1000, "k": 30, "confidence": 0.998333, "model_log_loss": 0.673309, "baseline_log_loss": 0.682877, "log_loss_diff": -0.009568, "ci": {"low": -0.024149, "high": 0.005473}, "tramo_a_passed": false, "market_verdict": "sin medir", "reasons": ["el intervalo de la diferencia de log-loss [-0.02415, 0.00547] al 99.83% no queda bajo 0"], "seed": 0, "data_fingerprint": "c4d18f5b0922c0182b0ce664bdcad6996161b77ac645a1c4f26536a95ca65c74", "tested_at": "2026-12-26T17:27:43"}
 ],
 "football.shots_on_target": [
  {"market_key": "football.shots_on_target", "period": "full", "side": null, "criterion": "tramo_a", "events": 3401, "min_events": 1000, "k": 30, "confidence": 0.998333, "model_log_loss": 0.677497, "baseline_log_loss": 0.680607, "log_loss_diff": -0.00311, "ci": {"low": -0.017649, "high": 0.01223}, "tramo_a_passed": false, "market_verdict": "sin medir", "reasons": ["el intervalo de la diferencia de log-loss [-0.01765, 0.01223] al 99.83% no queda bajo 0"], "seed": 0, "data_fingerprint": "a81421941f4f72690fd096e56dfba3f8dd582ff6a0a00d03f2b59a9da0d3fbd4", "tested_at": "2026-12-26T17:27:53"}
 ],
 "football.team_fouls": [
  {"market_key": "football.team_fouls", "period": "full", "side": "home", "criterion": "tramo_a", "events": 3401, "min_events": 1000, "k": 30, "confidence": 0.998333, "model_log_loss": 0.643104, "baseline_log_loss": 0.685205, "log_loss_diff": -0.042101, "ci": {"low": -0.060486, "high": -0.022268}, "tramo_a_passed": true, "market_verdict": "sin medir", "reasons": [], "seed": 0, "data_fingerprint": "92c0b90b73dffe68109bc0357bcbe8ac0ae8c3dceeee1f5bbc3965fc474ff70c", "tested_at": "2026-12-26T17:27:54"},
  {"market_key": "football.team_fouls", "period": "full", "side": "away", "criterion": "tramo_a", "events": 3401, "min_events": 1000, "k": 30, "confidence": 0.998333, "model_log_loss": 0.645768, "baseline_log_loss": 0.686226, "log_loss_diff": -0.040458, "ci": {"low": -0.059472, "high": -0.020962}, "tramo_a_passed": true, "market_verdict": "sin medir", "reasons": [], "seed": 0, "data_fingerprint": "db4a2eed81c4ec6c88f6f0f503cd7572fa3779c2f1f1da2251eca8b332cffad3", "tested_at": "2026-12-26T17:27:53"}
 ],
 "football.team_shots": [
  {"market_key": "football.team_shots", "period": "full", "side": "home", "criterion": "tramo_a", "events": 3401, "min_events": 1000, "k": 30, "confidence": 0.998333, "model_log_loss": 0.615268, "baseline_log_loss": 0.688309, "log_loss_diff": -0.07304, "ci": {"low": -0.09677, "high": -0.050015}, "tramo_a_passed": true, "market_verdict": "sin medir", "reasons": [], "seed": 0, "data_fingerprint": "0e4640974997f952485f15d8f1fd4e78191dc0992e57211c9f245b34524bdef4", "tested_at": "2026-12-26T17:27:53"},
  {"market_key": "football.team_shots", "period": "full", "side": "away", "criterion": "tramo_a", "events": 3401, "min_events": 1000, "k": 30, "confidence": 0.998333, "model_log_loss": 0.632361, "baseline_log_loss": 0.688475, "log_loss_diff": -0.056114, "ci": {"low": -0.0791, "high": -0.032774}, "tramo_a_passed": true, "market_verdict": "sin medir", "reasons": [], "seed": 0, "data_fingerprint": "f1fd550ca66a0115918cc29bb24232cb9e864a8b6fd4ceb01a0ed82cc218ccd0", "tested_at": "2026-12-26T17:27:53"}
 ],
 "football.team_shots_on_target": [
  {"market_key": "football.team_shots_on_target", "period": "full", "side": "home", "criterion": "tramo_a", "events": 3401, "min_events": 1000, "k": 30, "confidence": 0.998333, "model_log_loss": 0.622412, "baseline_log_loss": 0.671193, "log_loss_diff": -0.048781, "ci": {"low": -0.069833, "high": -0.027418}, "tramo_a_passed": true, "market_verdict": "sin medir", "reasons": [], "seed": 0, "data_fingerprint": "9936ccc21b1ac3de012fe8198a366103ac8f63ce9ec3548e227714b3f2fc52f9", "tested_at": "2026-12-26T17:27:56"},
  {"market_key": "football.team_shots_on_target", "period": "full", "side": "away", "criterion": "tramo_a", "events": 3401, "min_events": 1000, "k": 30, "confidence": 0.998333, "model_log_loss": 0.634364, "baseline_log_loss": 0.675603, "log_loss_diff": -0.041239, "ci": {"low": -0.059825, "high": -0.021932}, "tramo_a_passed": true, "market_verdict": "sin medir", "reasons": [], "seed": 0, "data_fingerprint": "88160657da1514f78119d19940e2b1b33e067910df4b14a5d9d3abccea49aa5f", "tested_at": "2026-12-26T17:27:56"}
 ],
 "football.team_yellow_cards": [
  {"market_key": "football.team_yellow_cards", "period": "full", "side": "home", "criterion": "tramo_a", "events": 3401, "min_events": 1000, "k": 30, "confidence": 0.998333, "model_log_loss": 0.585722, "baseline_log_loss": 0.587091, "log_loss_diff": -0.001369, "ci": {"low": -0.014648, "high": 0.011611}, "tramo_a_passed": false, "market_verdict": "sin medir", "reasons": ["el intervalo de la diferencia de log-loss [-0.01465, 0.01161] al 99.83% no queda bajo 0"], "seed": 0, "data_fingerprint": "1ae00a9f588b95f9abebeefe4acdeb7fad22a8a539d94f41135c149fb98bbb4d", "tested_at": "2026-12-26T17:27:56"},
  {"market_key": "football.team_yellow_cards", "period": "full", "side": "away", "criterion": "tramo_a", "events": 3401, "min_events": 1000, "k": 30, "confidence": 0.998333, "model_log_loss": 0.645723, "baseline_log_loss": 0.651954, "log_loss_diff": -0.006231, "ci": {"low": -0.018963, "high": 0.007081}, "tramo_a_passed": false, "market_verdict": "sin medir", "reasons": ["el intervalo de la diferencia de log-loss [-0.01896, 0.00708] al 99.83% no queda bajo 0"], "seed": 0, "data_fingerprint": "70a3cdb8677465e01547d0c1bf28598bf349ff41ac5362f4407e29f99049992d", "tested_at": "2026-12-26T17:27:56"}
 ]
}
"""
)


def _params(key: str) -> dict[str, object]:
    params = {**PARAMS, "by_side": True} if key.startswith("football.team_") else PARAMS
    return {**params, "by_period": {"full": _COUNT}} if key == "football.team_fouls" else params


def _with_halves(params: dict[str, object]) -> dict[str, object]:
    by_period = params["by_period"]
    assert isinstance(by_period, dict)
    return {**params, "by_period": {**by_period, **_HALVES}, "not_measured": _NOT_MEASURED}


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


def _previous(bind: sa.Connection, key: str, version: int) -> tuple[dict[str, object], dict[str, object]] | None:
    row = bind.execute(
        sa.text("SELECT params_json, report_json FROM sports_model_versions WHERE market_key = :k AND version = :v"),
        {"k": key, "v": version - 1},
    ).first()
    return None if row is None else (dict(row[0]), dict(row[1] or {}))


def upgrade() -> None:
    bind = op.get_bind()
    for key in NEW_MARKETS:
        bind.execute(
            sa.text(
                "INSERT INTO sports_market_settings (id, market_key, competition_id, enabled, created_at, updated_at)"
                " SELECT gen_random_uuid(), CAST(:k AS varchar), NULL, true, now(), now()"
                " WHERE NOT EXISTS (SELECT 1 FROM sports_market_settings"
                " WHERE market_key = CAST(:k AS varchar) AND competition_id IS NULL)"
            ),
            {"k": key},
        )
        _insert_version(bind, key, 1, _params(key), {"reports": REPORTS[key]})
    for key, version in NEW_PERIODS.items():
        previous = _previous(bind, key, version)
        if previous is not None:
            _insert_version(bind, key, version, _with_halves(previous[0]), previous[1])


def downgrade() -> None:
    bind = op.get_bind()
    remove = sa.text(
        "DELETE FROM sports_model_versions WHERE market_key = :k AND version = :v AND params_json = CAST(:p AS jsonb)"
    )
    for key, version in NEW_PERIODS.items():
        previous = _previous(bind, key, version)
        if previous is not None:
            bind.execute(remove, {"k": key, "v": version, "p": json.dumps(_with_halves(previous[0]))})
    for key in NEW_MARKETS:
        bind.execute(remove, {"k": key, "v": 1, "p": json.dumps(_params(key))})
        bind.execute(
            sa.text(
                "DELETE FROM sports_market_settings"
                " WHERE market_key = :k AND competition_id IS NULL AND enabled"
                " AND min_edge IS NULL AND band_strong IS NULL AND max_odds IS NULL AND active_model_version IS NULL"
            ),
            {"k": key},
        )
