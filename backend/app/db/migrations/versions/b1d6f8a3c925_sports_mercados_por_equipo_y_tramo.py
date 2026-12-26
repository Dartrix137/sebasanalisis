"""sports: goles y corners por equipo, segundo tiempo, mitades y cuartos, y total de sets

Ajustes finales del cliente, bloque O1. Solo datos.

- Mercados nuevos (`football.team_goals`, `football.team_corners`, `tennis.sets`): su
  ajuste general, encendido y sin umbrales propios, y su version 1.
- Mercados con tramos nuevos: una version mas, que copia los parametros de la anterior
  y agrega los tramos. `football.goals` pasa a la 2; `basketball.points` y
  `basketball.team_points`, a la 3. Los tramos que ya tenian no cambian.
- Los informes son los del tramo A tal cual salieron (PLATAFORMA_COMPLETA.md 8.5), una
  sola corrida, el 2026-12-26. Pasarlo no valida un mercado: sigue "sin medir" contra
  cuotas. El total de sets sale sin backtest, como los demas del tenis.

No pisa nada: si un mercado ya tiene ajuste general o esa version, no los toca. El
downgrade borra solo lo que dejo esta migracion sin cambios.

Revision ID: b1d6f8a3c925
Revises: a9c4e7b2d813
Create Date: 2026-12-26
"""

import json
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b1d6f8a3c925"
down_revision: str | None = "a9c4e7b2d813"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_GOALS = {"model": "dixon_coles", "xi": 0.002, "window_days": 1095, "min_matches": 6, "max_goals": 10, "ridge": 0.001}
_CORNERS = {
    "model": "count_negbin", "xi": 0.002, "window_days": 730, "min_matches": 6, "ridge": 0.001, "k_ref": 10.0,
    "referee_rounds": 3,
}  # fmt: skip
_POINTS = {"model": "points_normal", "xi": 0.01, "window_days": 730, "min_games": 10, "ridge": 5.0}
_RANKED = {"model": "tennis_ranked", "ridge": 200.0, "window_days": 730, "rank_cap": 2000.0}
_QUARTERS = ("q1", "q2", "q3", "q4")

_FOOTBALL = {
    "data": "football-data.co.uk: D1, E0, F1, I1, SP1, 2015/16 a 2025/26",
    "criterion": "tramo_a",
    "baseline": {"model": "league_average_count", "xi": 0.002, "min_rows": 30, "window_days": 730},
    "by_side": True,
    "min_history": 100,
    "refit_days": 7,
    "test_seasons": "las dos ultimas de cada liga",
}
#: Mercado nuevo -> parametros de su version 1.
NEW_MARKETS: dict[str, dict[str, object]] = {
    "football.team_goals": {**_FOOTBALL, "by_period": {p: _GOALS for p in ("full", "first_half", "second_half")}},
    "football.team_corners": {**_FOOTBALL, "by_period": {"full": _CORNERS}},
    "tennis.sets": {
        "data": "Cito (tennisapi.dev), plan Pro mensual, con el ranking de cada partido",
        "criterion": "ninguno",
        "min_history": 100,
        "by_period": {"full": _RANKED},
    },
}
#: Mercado -> (version nueva, tramos que agrega).
NEW_PERIODS: dict[str, tuple[int, dict[str, dict[str, object]]]] = {
    "football.goals": (2, {"second_half": _GOALS}),
    "basketball.points": (3, {p: _POINTS for p in ("second_half", *_QUARTERS)}),
    "basketball.team_points": (3, {p: _POINTS for p in ("first_half", "second_half", *_QUARTERS)}),
}

_TENNIS_REASON = (
    "Sin backtest, como los otros mercados del tenis (decidido por el usuario el 2026-12-10). Sale de la misma "
    "estimacion del partido que el ganador y los juegos."
)
_POINTS_REASON = (
    "Agrega los tramos nuevos, medidos solo con la NBA (prueba: 2024-25 y 2025-26). El xi de 0,01 se eligio con el "
    "partido completo de 2024-25, asi que esa temporada no esta limpia del todo. Lo que ya tenia la version 2 no "
    "cambia y sigue sin medir."
)

#: Los informes del tramo A, tal cual los escribio scripts/backtest_sports.py market (a seis decimales).
REPORTS: dict[str, list[dict[str, object]]] = json.loads(
    r"""
{
 "basketball.points": [
  {"market_key": "basketball.points", "period": "second_half", "side": null, "criterion": "tramo_a", "events": 2629, "min_events": 1000, "k": 29, "confidence": 0.998276, "model_log_loss": 0.664394, "baseline_log_loss": 0.693392, "log_loss_diff": -0.028998, "ci": {"low": -0.044429, "high": -0.013459}, "tramo_a_passed": true, "market_verdict": "sin medir", "reasons": [], "seed": 0, "data_fingerprint": "e4796ebbca338d9866fc6026905cd37b22322c3cdfe28d10c303e8491101d9c7", "tested_at": "2026-12-26T14:49:46"},
  {"market_key": "basketball.points", "period": "q1", "side": null, "criterion": "tramo_a", "events": 2629, "min_events": 1000, "k": 29, "confidence": 0.998276, "model_log_loss": 0.685574, "baseline_log_loss": 0.689976, "log_loss_diff": -0.004401, "ci": {"low": -0.018279, "high": 0.008633}, "tramo_a_passed": false, "market_verdict": "sin medir", "reasons": ["el intervalo de la diferencia de log-loss [-0.01828, 0.00863] al 99.83% no queda bajo 0"], "seed": 0, "data_fingerprint": "0dc4a468d738f5cbe050378fdc347362b7ca8f1ccc3f65f567e69cf8865c86b4", "tested_at": "2026-12-26T14:49:46"},
  {"market_key": "basketball.points", "period": "q2", "side": null, "criterion": "tramo_a", "events": 2629, "min_events": 1000, "k": 29, "confidence": 0.998276, "model_log_loss": 0.685759, "baseline_log_loss": 0.693211, "log_loss_diff": -0.007453, "ci": {"low": -0.018726, "high": 0.004151}, "tramo_a_passed": false, "market_verdict": "sin medir", "reasons": ["el intervalo de la diferencia de log-loss [-0.01873, 0.00415] al 99.83% no queda bajo 0"], "seed": 0, "data_fingerprint": "3331e2fd05febc46abde89ef52ffdc0a61b6310c3be6122f7cb092838fb05624", "tested_at": "2026-12-26T14:49:46"},
  {"market_key": "basketball.points", "period": "q3", "side": null, "criterion": "tramo_a", "events": 2629, "min_events": 1000, "k": 29, "confidence": 0.998276, "model_log_loss": 0.675513, "baseline_log_loss": 0.693492, "log_loss_diff": -0.017979, "ci": {"low": -0.031742, "high": -0.004231}, "tramo_a_passed": true, "market_verdict": "sin medir", "reasons": [], "seed": 0, "data_fingerprint": "f9c6fa4bc20a55b1b0ea645becbed6da76eb5fcdfb43429076b45b6ce9142637", "tested_at": "2026-12-26T14:49:46"},
  {"market_key": "basketball.points", "period": "q4", "side": null, "criterion": "tramo_a", "events": 2629, "min_events": 1000, "k": 29, "confidence": 0.998276, "model_log_loss": 0.687171, "baseline_log_loss": 0.69325, "log_loss_diff": -0.006079, "ci": {"low": -0.018554, "high": 0.00622}, "tramo_a_passed": false, "market_verdict": "sin medir", "reasons": ["el intervalo de la diferencia de log-loss [-0.01855, 0.00622] al 99.83% no queda bajo 0"], "seed": 0, "data_fingerprint": "de0e032a9a4836beb4bd887dd754f45dea662156044a20e48d263eb25a106429", "tested_at": "2026-12-26T14:49:46"}
 ],
 "basketball.team_points": [
  {"market_key": "basketball.team_points", "period": "first_half", "side": "home", "criterion": "tramo_a", "events": 2629, "min_events": 1000, "k": 29, "confidence": 0.998276, "model_log_loss": 0.670526, "baseline_log_loss": 0.690973, "log_loss_diff": -0.020447, "ci": {"low": -0.035381, "high": -0.004567}, "tramo_a_passed": true, "market_verdict": "sin medir", "reasons": [], "seed": 0, "data_fingerprint": "6b0067c5aa44712befedb5d518e5b223eccee5a26713ac985e28fa53a39f00ff", "tested_at": "2026-12-26T14:49:49"},
  {"market_key": "basketball.team_points", "period": "first_half", "side": "away", "criterion": "tramo_a", "events": 2629, "min_events": 1000, "k": 29, "confidence": 0.998276, "model_log_loss": 0.662527, "baseline_log_loss": 0.692135, "log_loss_diff": -0.029608, "ci": {"low": -0.044473, "high": -0.014058}, "tramo_a_passed": true, "market_verdict": "sin medir", "reasons": [], "seed": 0, "data_fingerprint": "a2e601049e78079453b6c16e5b79adaaca4381c2119cade7171687719fd2ce15", "tested_at": "2026-12-26T14:49:46"},
  {"market_key": "basketball.team_points", "period": "second_half", "side": "home", "criterion": "tramo_a", "events": 2629, "min_events": 1000, "k": 29, "confidence": 0.998276, "model_log_loss": 0.66443, "baseline_log_loss": 0.690861, "log_loss_diff": -0.026432, "ci": {"low": -0.04132, "high": -0.011251}, "tramo_a_passed": true, "market_verdict": "sin medir", "reasons": [], "seed": 0, "data_fingerprint": "4ebe253e7c4b4de3eb8fdaba16faed74e79b2b8ff747ec073052573e3da65dc0", "tested_at": "2026-12-26T14:49:53"},
  {"market_key": "basketball.team_points", "period": "second_half", "side": "away", "criterion": "tramo_a", "events": 2629, "min_events": 1000, "k": 29, "confidence": 0.998276, "model_log_loss": 0.669868, "baseline_log_loss": 0.690771, "log_loss_diff": -0.020903, "ci": {"low": -0.036658, "high": -0.006285}, "tramo_a_passed": true, "market_verdict": "sin medir", "reasons": [], "seed": 0, "data_fingerprint": "46881632bd75430c13ad4429978ae8a1bdabbe20ae9ffddf34b1f1d63c4af68d", "tested_at": "2026-12-26T14:49:53"},
  {"market_key": "basketball.team_points", "period": "q1", "side": "home", "criterion": "tramo_a", "events": 2629, "min_events": 1000, "k": 29, "confidence": 0.998276, "model_log_loss": 0.684126, "baseline_log_loss": 0.690461, "log_loss_diff": -0.006334, "ci": {"low": -0.019527, "high": 0.007484}, "tramo_a_passed": false, "market_verdict": "sin medir", "reasons": ["el intervalo de la diferencia de log-loss [-0.01953, 0.00748] al 99.83% no queda bajo 0"], "seed": 0, "data_fingerprint": "30cfbfdca07814809680e68373ce835886d409451ffc143b9634981d8060f2f3", "tested_at": "2026-12-26T14:49:49"},
  {"market_key": "basketball.team_points", "period": "q1", "side": "away", "criterion": "tramo_a", "events": 2629, "min_events": 1000, "k": 29, "confidence": 0.998276, "model_log_loss": 0.672899, "baseline_log_loss": 0.691296, "log_loss_diff": -0.018397, "ci": {"low": -0.031498, "high": -0.005685}, "tramo_a_passed": true, "market_verdict": "sin medir", "reasons": [], "seed": 0, "data_fingerprint": "466bae6d4a85fe8e00ecc373011d499b9e81564765d6d02ae4527e2f9d806faf", "tested_at": "2026-12-26T14:49:49"},
  {"market_key": "basketball.team_points", "period": "q2", "side": "home", "criterion": "tramo_a", "events": 2629, "min_events": 1000, "k": 29, "confidence": 0.998276, "model_log_loss": 0.681298, "baseline_log_loss": 0.688995, "log_loss_diff": -0.007697, "ci": {"low": -0.019173, "high": 0.00405}, "tramo_a_passed": false, "market_verdict": "sin medir", "reasons": ["el intervalo de la diferencia de log-loss [-0.01917, 0.00405] al 99.83% no queda bajo 0"], "seed": 0, "data_fingerprint": "2be1a03dad4ff33e87a5b303a5f98dccfe090668337419e97bb61b048fc4f93d", "tested_at": "2026-12-26T14:49:50"},
  {"market_key": "basketball.team_points", "period": "q2", "side": "away", "criterion": "tramo_a", "events": 2629, "min_events": 1000, "k": 29, "confidence": 0.998276, "model_log_loss": 0.686037, "baseline_log_loss": 0.69199, "log_loss_diff": -0.005953, "ci": {"low": -0.0178, "high": 0.006526}, "tramo_a_passed": false, "market_verdict": "sin medir", "reasons": ["el intervalo de la diferencia de log-loss [-0.01780, 0.00653] al 99.83% no queda bajo 0"], "seed": 0, "data_fingerprint": "b257084ecb1c27157886da64102049cee7537f516b3f890189f8615b3cdbce6f", "tested_at": "2026-12-26T14:49:50"},
  {"market_key": "basketball.team_points", "period": "q3", "side": "home", "criterion": "tramo_a", "events": 2629, "min_events": 1000, "k": 29, "confidence": 0.998276, "model_log_loss": 0.681059, "baseline_log_loss": 0.692549, "log_loss_diff": -0.01149, "ci": {"low": -0.025046, "high": 0.002551}, "tramo_a_passed": false, "market_verdict": "sin medir", "reasons": ["el intervalo de la diferencia de log-loss [-0.02505, 0.00255] al 99.83% no queda bajo 0"], "seed": 0, "data_fingerprint": "c6d3ae6accae895a7719d0b3625726d403a283ad008d11913a9429b7b3de3ece", "tested_at": "2026-12-26T14:49:53"},
  {"market_key": "basketball.team_points", "period": "q3", "side": "away", "criterion": "tramo_a", "events": 2629, "min_events": 1000, "k": 29, "confidence": 0.998276, "model_log_loss": 0.679374, "baseline_log_loss": 0.691896, "log_loss_diff": -0.012522, "ci": {"low": -0.025636, "high": 0.001399}, "tramo_a_passed": false, "market_verdict": "sin medir", "reasons": ["el intervalo de la diferencia de log-loss [-0.02564, 0.00140] al 99.83% no queda bajo 0"], "seed": 0, "data_fingerprint": "b73176e213cb3c9705d7022d593351389c27a7025145b071e0e0fdb36d0d66ed", "tested_at": "2026-12-26T14:49:50"},
  {"market_key": "basketball.team_points", "period": "q4", "side": "home", "criterion": "tramo_a", "events": 2629, "min_events": 1000, "k": 29, "confidence": 0.998276, "model_log_loss": 0.684334, "baseline_log_loss": 0.686608, "log_loss_diff": -0.002274, "ci": {"low": -0.013764, "high": 0.009856}, "tramo_a_passed": false, "market_verdict": "sin medir", "reasons": ["el intervalo de la diferencia de log-loss [-0.01376, 0.00986] al 99.83% no queda bajo 0"], "seed": 0, "data_fingerprint": "9fc207b7b898e16a92d004e4f7ba3911dd14b28c5f9447e106d45d63c201b86b", "tested_at": "2026-12-26T14:49:53"},
  {"market_key": "basketball.team_points", "period": "q4", "side": "away", "criterion": "tramo_a", "events": 2629, "min_events": 1000, "k": 29, "confidence": 0.998276, "model_log_loss": 0.688059, "baseline_log_loss": 0.69404, "log_loss_diff": -0.005981, "ci": {"low": -0.017529, "high": 0.005629}, "tramo_a_passed": false, "market_verdict": "sin medir", "reasons": ["el intervalo de la diferencia de log-loss [-0.01753, 0.00563] al 99.83% no queda bajo 0"], "seed": 0, "data_fingerprint": "01940851f4218cb1b231cabf23c8f937013c346d73003bc072ef178a353b4df7", "tested_at": "2026-12-26T14:49:53"}
 ],
 "football.goals": [
  {"market_key": "football.goals", "period": "second_half", "side": null, "criterion": "tramo_a", "events": 3430, "min_events": 1000, "k": 20, "confidence": 0.9975, "model_log_loss": 0.628144, "baseline_log_loss": 0.623622, "log_loss_diff": 0.004522, "ci": {"low": -0.00509, "high": 0.014596}, "tramo_a_passed": false, "market_verdict": "sin medir", "reasons": ["el intervalo de la diferencia de log-loss [-0.00509, 0.01460] al 99.75% no queda bajo 0"], "seed": 0, "data_fingerprint": "eaa7d322c55f17dd8dce5be5dc96a59a8353235538ec1ca0ab5bdf86b136f33d", "tested_at": "2026-12-26T14:49:53"}
 ],
 "football.team_corners": [
  {"market_key": "football.team_corners", "period": "full", "side": "home", "criterion": "tramo_a", "events": 3401, "min_events": 1000, "k": 20, "confidence": 0.9975, "model_log_loss": 0.64762, "baseline_log_loss": 0.677462, "log_loss_diff": -0.029842, "ci": {"low": -0.048259, "high": -0.011528}, "tramo_a_passed": true, "market_verdict": "sin medir", "reasons": [], "seed": 0, "data_fingerprint": "59e1696e2939350b24a50bf9098d63e122a794020fdf66a1dbe9ba3d98831e93", "tested_at": "2026-12-26T14:49:56"},
  {"market_key": "football.team_corners", "period": "full", "side": "away", "criterion": "tramo_a", "events": 3401, "min_events": 1000, "k": 20, "confidence": 0.9975, "model_log_loss": 0.663956, "baseline_log_loss": 0.676623, "log_loss_diff": -0.012668, "ci": {"low": -0.030016, "high": 0.006415}, "tramo_a_passed": false, "market_verdict": "sin medir", "reasons": ["el intervalo de la diferencia de log-loss [-0.03002, 0.00641] al 99.75% no queda bajo 0"], "seed": 0, "data_fingerprint": "d59ed138ec8c17285c4bbf9975d251a6aeadf496dd6081251472925721aeb9ce", "tested_at": "2026-12-26T14:49:56"}
 ],
 "football.team_goals": [
  {"market_key": "football.team_goals", "period": "full", "side": "home", "criterion": "tramo_a", "events": 3431, "min_events": 1000, "k": 20, "confidence": 0.9975, "model_log_loss": 0.634202, "baseline_log_loss": 0.672908, "log_loss_diff": -0.038705, "ci": {"low": -0.054659, "high": -0.021718}, "tramo_a_passed": true, "market_verdict": "sin medir", "reasons": [], "seed": 0, "data_fingerprint": "39b4a837271d14a00610632a660bbddb8a47975932815772fefe68197fb64a25", "tested_at": "2026-12-26T14:49:57"},
  {"market_key": "football.team_goals", "period": "full", "side": "away", "criterion": "tramo_a", "events": 3431, "min_events": 1000, "k": 20, "confidence": 0.9975, "model_log_loss": 0.632888, "baseline_log_loss": 0.652843, "log_loss_diff": -0.019955, "ci": {"low": -0.035728, "high": -0.003759}, "tramo_a_passed": true, "market_verdict": "sin medir", "reasons": [], "seed": 0, "data_fingerprint": "581f8bb15f4d8aba73c99aa52ee53fd139096dc96dd400a5403137cfee21c1d7", "tested_at": "2026-12-26T14:49:57"},
  {"market_key": "football.team_goals", "period": "first_half", "side": "home", "criterion": "tramo_a", "events": 3430, "min_events": 1000, "k": 20, "confidence": 0.9975, "model_log_loss": 0.560486, "baseline_log_loss": 0.577325, "log_loss_diff": -0.016839, "ci": {"low": -0.032242, "high": 0.001824}, "tramo_a_passed": false, "market_verdict": "sin medir", "reasons": ["el intervalo de la diferencia de log-loss [-0.03224, 0.00182] al 99.75% no queda bajo 0"], "seed": 0, "data_fingerprint": "6dc310543f1438b96e04c752510a2e30da9c4481cb52e7303cee380b5018c725", "tested_at": "2026-12-26T14:49:56"},
  {"market_key": "football.team_goals", "period": "first_half", "side": "away", "criterion": "tramo_a", "events": 3430, "min_events": 1000, "k": 20, "confidence": 0.9975, "model_log_loss": 0.672319, "baseline_log_loss": 0.670671, "log_loss_diff": 0.001648, "ci": {"low": -0.011641, "high": 0.014878}, "tramo_a_passed": false, "market_verdict": "sin medir", "reasons": ["el intervalo de la diferencia de log-loss [-0.01164, 0.01488] al 99.75% no queda bajo 0"], "seed": 0, "data_fingerprint": "4124f05a5ccbd402f701b20b3f27e8dee039a14c46881547bd313dba65ab5efb", "tested_at": "2026-12-26T14:49:57"},
  {"market_key": "football.team_goals", "period": "second_half", "side": "home", "criterion": "tramo_a", "events": 3430, "min_events": 1000, "k": 20, "confidence": 0.9975, "model_log_loss": 0.500629, "baseline_log_loss": 0.509664, "log_loss_diff": -0.009035, "ci": {"low": -0.022909, "high": 0.004765}, "tramo_a_passed": false, "market_verdict": "sin medir", "reasons": ["el intervalo de la diferencia de log-loss [-0.02291, 0.00477] al 99.75% no queda bajo 0"], "seed": 0, "data_fingerprint": "9b62bcb4e191e4b270b9716e5888598c438be35c919b923ccd5bd17a83b3f3dd", "tested_at": "2026-12-26T14:49:59"},
  {"market_key": "football.team_goals", "period": "second_half", "side": "away", "criterion": "tramo_a", "events": 3430, "min_events": 1000, "k": 20, "confidence": 0.9975, "model_log_loss": 0.567816, "baseline_log_loss": 0.576388, "log_loss_diff": -0.008572, "ci": {"low": -0.021251, "high": 0.005349}, "tramo_a_passed": false, "market_verdict": "sin medir", "reasons": ["el intervalo de la diferencia de log-loss [-0.02125, 0.00535] al 99.75% no queda bajo 0"], "seed": 0, "data_fingerprint": "601b0b1efcebb17457eeb04b5361fd01dc0721afd956eee93acfb3eb0634647f", "tested_at": "2026-12-26T14:49:59"}
 ]
}
"""
)


def _report(key: str, previous: dict[str, object] | None = None) -> dict[str, object]:
    if key == "tennis.sets":
        return {"criterion": "ninguno", "market_verdict": "sin medir", "reason": _TENNIS_REASON, "reports": []}
    if key.startswith("basketball."):
        return {"market_verdict": "sin medir", "reason": _POINTS_REASON, "reports": REPORTS[key]}
    before = (previous or {}).get("reports") or []
    assert isinstance(before, list)
    return {"reports": [*before, *REPORTS[key]]}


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


def _with_periods(params: dict[str, object], added: dict[str, dict[str, object]]) -> dict[str, object]:
    by_period = params["by_period"]
    assert isinstance(by_period, dict)
    return {**params, "by_period": {**by_period, **added}}


def upgrade() -> None:
    bind = op.get_bind()
    for key, params in NEW_MARKETS.items():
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
    for key, (version, added) in NEW_PERIODS.items():
        previous = _previous(bind, key, version)
        if previous is not None:
            _insert_version(bind, key, version, _with_periods(previous[0], added), _report(key, previous[1]))


def downgrade() -> None:
    bind = op.get_bind()
    remove = sa.text(
        "DELETE FROM sports_model_versions WHERE market_key = :k AND version = :v AND params_json = CAST(:p AS jsonb)"
    )
    for key, (version, added) in NEW_PERIODS.items():
        previous = _previous(bind, key, version)
        if previous is not None:
            bind.execute(remove, {"k": key, "v": version, "p": json.dumps(_with_periods(previous[0], added))})
    for key, params in NEW_MARKETS.items():
        bind.execute(remove, {"k": key, "v": 1, "p": json.dumps(params)})
        bind.execute(
            sa.text(
                "DELETE FROM sports_market_settings"
                " WHERE market_key = :k AND competition_id IS NULL AND enabled"
                " AND min_edge IS NULL AND band_strong IS NULL AND max_odds IS NULL AND active_model_version IS NULL"
            ),
            {"k": key},
        )
