"""Ajuste del modelo de un mercado con su version de parametros (`engine/sports/fitting.py`)."""

from __future__ import annotations

from dataclasses import asdict
from datetime import date, timedelta

import numpy as np
import pytest

from app.engine.sports.fitting import MISSING_HISTORY, MISSING_MODEL, fit_market, model_from_params
from app.engine.sports.markets import Period, market
from app.engine.sports.models.basketball_points import FittedPoints, PointsModel
from app.engine.sports.models.counts import CountModel, CountShare, FittedCount, StatRow
from app.engine.sports.models.dixon_coles import DixonColes, FittedDixonColes
from app.engine.sports.models.elo import Elo, FittedElo
from app.engine.sports.probabilities import MISSING_STAT

INICIO = date(2025, 8, 1)
EQUIPOS = ("A", "B", "C", "D", "E", "F")


def _filas(n_jornadas: int, stats: dict[tuple[Period, str], float]) -> list[StatRow]:
    rng = np.random.default_rng(3)
    filas: list[StatRow] = []
    for j in range(n_jornadas):
        orden = [str(e) for e in rng.permutation(EQUIPOS)]
        for k in range(0, len(orden), 2):
            datos = {clave: (float(rng.poisson(media)), float(rng.poisson(media))) for clave, media in stats.items()}
            filas.append(
                StatRow(f"p{j}-{k}", "L", "2025", INICIO + timedelta(days=7 * j), orden[k], orden[k + 1], None, datos)
            )
    return filas


def _params(by_period: dict[str, object], min_history: int = 0) -> dict[str, object]:
    return {"by_period": by_period, "min_history": min_history}


def test_el_modelo_sale_de_sus_parametros_guardados() -> None:
    assert model_from_params({"model": "count_negbin", **asdict(CountModel(xi=0.01))}) == CountModel(xi=0.01)
    assert model_from_params({"model": "elo", **asdict(Elo())}) == Elo()
    with pytest.raises(ValueError, match="modelo desconocido"):
        model_from_params({"model": "otro"})
    with pytest.raises(ValueError, match="parametros desconocidos"):
        model_from_params({"model": "elo", "k": 20.0, "sobra": 1})


def test_cada_mercado_ajusta_su_modelo() -> None:
    filas = _filas(30, {(Period.full, "corners"): 5.0, (Period.full, "goals"): 1.4, (Period.full, "points"): 110.0})
    hoy = INICIO + timedelta(days=7 * 30)
    corners = fit_market(
        market("football.corners"), Period.full,
        _params({"full": {"model": "count_negbin", **asdict(CountModel())}}), filas, hoy,
    )  # fmt: skip
    assert isinstance(corners.fitted, FittedCount) and corners.missing is None
    goles = fit_market(
        market("football.goals"), Period.full, _params({"full": {"model": "dixon_coles", **asdict(DixonColes())}}),
        filas, hoy,
    )  # fmt: skip
    assert isinstance(goles.fitted, FittedDixonColes)
    assert goles.fitted.expected_goals("A", "B") is not None
    ganador = fit_market(
        market("basketball.winner"), Period.full, _params({"full": {"model": "elo", **asdict(Elo())}}), filas, hoy
    )
    assert isinstance(ganador.fitted, FittedElo)
    puntos = fit_market(
        market("basketball.points"), Period.full,
        _params({"full": {"model": "points_normal", **asdict(PointsModel())}}), filas, hoy,
    )  # fmt: skip
    assert isinstance(puntos.fitted, FittedPoints)


def test_sin_version_sin_tramo_o_sin_historial_dice_que_falta() -> None:
    filas = _filas(10, {(Period.full, "corners"): 5.0})
    hoy = INICIO + timedelta(days=70)
    spec = market("football.corners")
    contado = {"full": {"model": "count_negbin", **asdict(CountModel())}}
    assert fit_market(spec, Period.full, None, filas, hoy).missing == MISSING_MODEL
    assert fit_market(spec, Period.first_half, _params(contado), filas, hoy).missing == MISSING_STAT
    # 30 partidos con el dato antes de hoy: con un minimo de 31 no alcanza.
    assert fit_market(spec, Period.full, _params(contado, 31), filas, hoy).missing == MISSING_HISTORY
    assert fit_market(spec, Period.full, _params(contado, 30), filas, hoy).fitted is not None


def test_el_historial_cuenta_solo_lo_anterior() -> None:
    filas = _filas(10, {(Period.full, "corners"): 5.0})
    spec = market("football.corners")
    contado = _params({"full": {"model": "count_negbin", **asdict(CountModel())}}, 30)
    # Antes de la ultima jornada hay 27 partidos: los 3 de ese dia no cuentan.
    assert fit_market(spec, Period.full, contado, filas, INICIO + timedelta(days=63)).missing == MISSING_HISTORY


# ---------- Mercados de jugador ----------


def _jugador(n: int = 30) -> list:
    from app.engine.sports.models.basketball_players import PlayerGame

    inicio = date(2026, 10, 20)
    return [
        PlayerGame(
            f"e{i}", "12", "2026", inicio + timedelta(days=2 * i), "p1", "A", "B", 30.0,
            {"points": 25.0, "rebounds": 8.0, "assists": 5.0},
        )  # fmt: skip
        for i in range(n)
    ]


PARAMS_JUGADOR = {"by_period": {"full": {"model": "player_props"}}, "min_history": 20}


def test_el_mercado_de_jugador_ajusta_su_modelo() -> None:
    from app.engine.sports.fitting import fit_player_market
    from app.engine.sports.models.basketball_players import FittedPlayerProps

    fit = fit_player_market(market("basketball.player_pra"), PARAMS_JUGADOR, _jugador(), date(2026, 12, 20))
    assert isinstance(fit.fitted, FittedPlayerProps)
    assert fit.fitted.components == ("points", "rebounds", "assists")


def test_el_mercado_de_jugador_sin_historial_o_sin_version_dice_que_falta() -> None:
    from app.engine.sports.fitting import fit_player_market

    spec = market("basketball.player_points")
    assert fit_player_market(spec, None, _jugador(), date(2026, 12, 20)).missing == MISSING_MODEL
    assert fit_player_market(spec, PARAMS_JUGADOR, _jugador(10), date(2026, 12, 20)).missing == MISSING_HISTORY


def test_el_modelo_de_jugador_no_se_ajusta_con_filas_de_equipos() -> None:
    with pytest.raises(TypeError, match="jugador"):
        fit_market(market("basketball.player_points"), Period.full, PARAMS_JUGADOR, [], date(2026, 12, 20))


def test_las_faltas_del_primer_tiempo_salen_del_historial_del_partido_completo() -> None:
    # Ningun partido trae las del primer tiempo: el proveedor no siempre las manda.
    filas = _filas(30, {(Period.full, "fouls"): 11.0})
    hoy = INICIO + timedelta(days=7 * 30)
    params = _params({"first_half": {"model": "count_share", **asdict(CountShare(share=0.45))}}, min_history=80)
    r = fit_market(market("football.fouls"), Period.first_half, params, filas, hoy)
    assert isinstance(r.fitted, FittedCount) and (r.missing, r.matches) == (None, 90)
    # El minimo de historial sigue contando.
    params["min_history"] = 91
    assert fit_market(market("football.fouls"), Period.first_half, params, filas, hoy).missing == MISSING_HISTORY
