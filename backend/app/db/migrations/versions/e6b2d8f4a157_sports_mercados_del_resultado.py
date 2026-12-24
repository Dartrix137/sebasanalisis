"""sports: ganador (1X2), doble oportunidad, ambos marcan y empate no valido

Correcciones del cliente del 22 de diciembre, bloque C. Solo datos.

- Un ajuste general (`competition_id` null, encendido, sin umbrales propios) por
  mercado: es lo que edita el admin.
- La version 1 de cada uno: el Dixon-Coles de los goles con los mismos
  parametros, y su informe tal cual salio (PLATAFORMA_COMPLETA.md 8.5).
  El ganador (1X2) lleva el de noviembre, con cuotas historicas: no supero al
  mercado, y sale igual por decision del usuario (2026-12-23, D1). Los otros
  tres, el tramo A: pasarlo no valida un mercado, que sigue "sin medir".

No pisa nada: si un mercado ya tiene ajuste general o version 1, no los toca. El
downgrade borra solo lo que dejo esta migracion sin cambios.

Revision ID: e6b2d8f4a157
Revises: d1a5c7e3f926
Create Date: 2026-12-24
"""

import json
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e6b2d8f4a157"
down_revision: str | None = "d1a5c7e3f926"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_MODEL = {
    "model": "dixon_coles",
    "xi": 0.002,
    "window_days": 1095,
    "min_matches": 6,
    "max_goals": 10,
    "ridge": 0.001,
}
_DATA = "football-data.co.uk: D1, E0, F1, I1, SP1, 2015/16 a 2025/26"

#: El backtest del 1X2 (2026-11-24), con las cifras de su validacion.
_RESULT_REPORT = {
    "criterion": "cuota de cierre (8.5, Que significa supera al mercado)",
    "market_key": "football.result",
    "period": "full",
    "side": None,
    "phase": "validacion, temporadas 2022/23 y 2023/24; la prueba no se corrio",
    "market": "promedio de las casas al cierre, sin margen (Shin)",
    "events": 3498,
    "model_log_loss": 0.98920,
    "market_log_loss": 0.96609,
    "log_loss_diff": 0.02311,
    "ci": {"low": 0.01707, "high": 0.02914},
    "confidence": 0.95,
    "min_edge": 0.02,
    "recommendations": 2798,
    "roi": -0.1356,
    "roi_ci": {"low": -0.1908, "high": -0.0788},
    "max_drawdown_units": 416.34,
    "market_verdict": "no supera al mercado",
    "reasons": [
        "la log-loss del modelo es peor que la del mercado, con el intervalo entero por encima de 0",
        "el ROI de las recomendaciones es negativo, con el intervalo entero por debajo de 0",
    ],
    "tested_at": "2026-11-24",
    "informative_max_odds": {
        "note": "La misma validacion con el umbral y la cuota maxima de produccion. El tope se decidio despues "
        "de ver esta validacion, asi que no la mejora ni decide nada.",
        "max_odds": 2.5,
        "min_edge": 0.05,
        "recommendations": 688,
        "roi": -0.0479,
        "roi_ci": {"low": -0.1199, "high": 0.0250},
        "measured_at": "2026-12-24",
    },
}

#: Los informes del tramo A, tal cual los escribio scripts/backtest_sports.py market.
_TRAMO_A = json.loads(
    r"""
{
 "football.double_chance": {
  "market_key": "football.double_chance",
  "period": "full",
  "side": null,
  "criterion": "tramo_a",
  "events": 3431,
  "min_events": 1000,
  "k": 11,
  "confidence": 0.9954545454545455,
  "model_log_loss": 0.5782582102314567,
  "baseline_log_loss": 0.6247951924965103,
  "log_loss_diff": -0.046536982265053636,
  "ci": {
   "low": -0.05664682421588502,
   "high": -0.036282326526663744
  },
  "tramo_a_passed": true,
  "market_verdict": "sin medir",
  "reasons": [],
  "seed": 0,
  "data_fingerprint": "b3cc541efd592fe0380137ac57798239688cc7627c752d87469fd942d7f1edd6",
  "tested_at": "2026-12-24T17:25:59"
 },
 "football.both_score": {
  "market_key": "football.both_score",
  "period": "full",
  "side": null,
  "criterion": "tramo_a",
  "events": 3431,
  "min_events": 1000,
  "k": 11,
  "confidence": 0.9954545454545455,
  "model_log_loss": 0.6918655891984387,
  "baseline_log_loss": 0.6879983794271878,
  "log_loss_diff": 0.0038672097712509072,
  "ci": {
   "low": -0.0049339805267275,
   "high": 0.012536745573538564
  },
  "tramo_a_passed": false,
  "market_verdict": "sin medir",
  "reasons": [
   "el intervalo de la diferencia de log-loss [-0.00493, 0.01254] al 99.55% no queda bajo 0"
  ],
  "seed": 0,
  "data_fingerprint": "05cc5db922809688c81005ab448be8cc60db405e2b528ef8a4a0733dc6b1e286",
  "tested_at": "2026-12-24T17:26:01"
 },
 "football.draw_no_bet": {
  "market_key": "football.draw_no_bet",
  "period": "full",
  "side": null,
  "criterion": "tramo_a",
  "events": 3431,
  "min_events": 1000,
  "k": 11,
  "confidence": 0.9954545454545455,
  "model_log_loss": 0.9893820795050351,
  "baseline_log_loss": 1.0754225507984627,
  "log_loss_diff": -0.08604047129342764,
  "ci": {
   "low": -0.10447306932417509,
   "high": -0.06738014826056217
  },
  "tramo_a_passed": true,
  "market_verdict": "sin medir",
  "reasons": [],
  "seed": 0,
  "data_fingerprint": "19a73c977d533b9f5e2cd914a9cbd95327e5949c687bb2630f6dbd0190fef194",
  "tested_at": "2026-12-24T17:26:03"
 }
}
"""
)


def _params(key: str) -> dict[str, object]:
    params: dict[str, object] = {"by_period": {"full": dict(_MODEL)}, "min_history": 100, "refit_days": 7, "data": _DATA}
    if key == "football.result":
        return {**params, "criterion": "cuota de cierre"}
    return {
        **params,
        "criterion": "tramo_a",
        "baseline": {"model": "frecuencia de cada resultado en la liga, con Laplace", "window_days": 730},
        "test_seasons": "las dos ultimas de cada liga",
    }


REPORTS = {"football.result": _RESULT_REPORT, **_TRAMO_A}


def upgrade() -> None:
    bind = op.get_bind()
    for key, report in REPORTS.items():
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
            {"k": key, "p": json.dumps(_params(key)), "r": json.dumps({"reports": [report]})},
        )


def downgrade() -> None:
    bind = op.get_bind()
    for key in REPORTS:
        bind.execute(
            sa.text(
                "DELETE FROM sports_model_versions"
                " WHERE market_key = :k AND version = 1 AND params_json = CAST(:p AS jsonb)"
            ),
            {"k": key, "p": json.dumps(_params(key))},
        )
        bind.execute(
            sa.text(
                "DELETE FROM sports_market_settings"
                " WHERE market_key = :k AND competition_id IS NULL AND enabled"
                " AND min_edge IS NULL AND band_medium IS NULL AND band_strong IS NULL"
                " AND max_odds IS NULL AND active_model_version IS NULL"
            ),
            {"k": key},
        )
