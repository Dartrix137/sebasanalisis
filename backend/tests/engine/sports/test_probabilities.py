"""Une cada mercado del catalogo con su modelo y responde con lo que falta."""

from __future__ import annotations

import math
from datetime import timedelta

import pytest

from app.engine.sports.evaluate import VOID, BandThresholds, Decision, evaluate_selection
from app.engine.sports.markets import Period, market
from app.engine.sports.models.basketball_points import PointsModel
from app.engine.sports.models.counts import CountModel
from app.engine.sports.models.dixon_coles import DixonColes
from app.engine.sports.models.elo import Elo
from app.engine.sports.odds import MarginMethod
from app.engine.sports.probabilities import (
    MISSING_LINE,
    MISSING_STAT,
    MISSING_TEAM,
    EventContext,
    probabilities,
)
from app.engine.sports.recommendation import Policy
from app.engine.sports.synthetic import football_league, two_way_league
from tests.engine.sports.test_basketball_points import HASTA as HASTA_NBA
from tests.engine.sports.test_basketball_points import _liga as liga_nba
from tests.engine.sports.test_counts import INICIO
from tests.engine.sports.test_counts import _liga as liga_corners

CORNERS = market("football.corners")
HASTA = INICIO + timedelta(days=800)


def _ctx_corners(**kw: object) -> EventContext:
    ajuste = CountModel().fit(liga_corners(jornadas=60), "corners", Period.full, HASTA)
    return EventContext(home="A", away="B", fitted={("football.corners", Period.full): ajuste}, **kw)  # type: ignore[arg-type]


def test_falta_estadistica_devuelve_none_con_motivo() -> None:
    # Una liga sin estadisticas (o sin historial) no tiene modelo de corners.
    ctx = EventContext(home="A", away="B")
    assert probabilities(CORNERS, Period.full, 9.5, ctx) is None
    assert ctx.missing == [MISSING_STAT]


def test_equipo_desconocido_devuelve_none_con_motivo() -> None:
    ctx = _ctx_corners()
    ctx = EventContext(home="A", away="Z", fitted=ctx.fitted)
    assert probabilities(CORNERS, Period.full, 9.5, ctx) is None
    assert ctx.missing == [MISSING_TEAM]


def test_sin_linea_devuelve_none_con_motivo() -> None:
    ctx = _ctx_corners()
    assert probabilities(CORNERS, Period.full, None, ctx) is None
    assert ctx.missing == [MISSING_LINE]


def test_periodo_que_el_mercado_no_tiene_es_error() -> None:
    with pytest.raises(ValueError):
        probabilities(market("basketball.handicap"), Period.first_half, -3.5, EventContext(home="A", away="B"))


def test_corners_con_linea_entera_lleva_devolucion_y_sirve_para_evaluar() -> None:
    ctx = _ctx_corners()
    probs = probabilities(CORNERS, Period.full, 10.0, ctx)
    assert probs is not None and ctx.missing == []
    assert set(probs) == {"over", "under", VOID}
    assert math.isclose(sum(probs.values()), 1.0, abs_tol=1e-9)
    politica = Policy(min_edge=0.05, margin_method=MarginMethod.proportional)
    ev = evaluate_selection(
        probs, {"over": 3.0}, "over", politica, BandThresholds(),
        market_key=CORNERS.key, period=Period.full, line=10.0,
    )  # fmt: skip
    assert ev.decision in (Decision.recommend, Decision.no_bet)
    assert ev.void_probability == pytest.approx(probs[VOID])


def test_goles_salen_de_dixon_coles() -> None:
    eventos = football_league(n_teams=8, n_seasons=3, seed=3)
    corte = eventos[-1].date
    ajuste = DixonColes().fit(eventos, corte)
    home, away = eventos[-1].home, eventos[-1].away
    ctx = EventContext(home=home, away=away, fitted={("football.goals", Period.full): ajuste})
    probs = probabilities(market("football.goals"), Period.full, 2.5, ctx)
    assert probs is not None
    assert set(probs) == {"over", "under"}
    assert math.isclose(sum(probs.values()), 1.0, abs_tol=1e-9)


def test_ganador_del_baloncesto_sale_de_elo() -> None:
    eventos = two_way_league(n_teams=8, n_seasons=2, seed=4)
    ajuste = Elo().fit(eventos, eventos[-1].date + timedelta(days=1))
    e = eventos[-1]
    ctx = EventContext(home=e.home, away=e.away, fitted={("basketball.winner", Period.full): ajuste})
    probs = probabilities(market("basketball.winner"), Period.full, None, ctx)
    assert probs is not None and set(probs) == {"home", "away"}


def test_puntos_por_equipo_piden_el_lado() -> None:
    ajuste = PointsModel().fit(liga_nba(), Period.full, HASTA_NBA)
    ctx = EventContext(home="A", away="B", fitted={("basketball.team_points", Period.full): ajuste})
    spec = market("basketball.team_points")
    with pytest.raises(ValueError):
        probabilities(spec, Period.full, 112.5, ctx)
    probs = probabilities(spec, Period.full, 112.5, ctx, side="away")
    assert probs is not None and set(probs) == {"away_over", "away_under"}


def test_total_y_handicap_del_baloncesto() -> None:
    ajuste = PointsModel().fit(liga_nba(), Period.full, HASTA_NBA)
    fitted = {("basketball.points", Period.full): ajuste, ("basketball.handicap", Period.full): ajuste}
    ctx = EventContext(home="A", away="B", fitted=fitted)
    total = probabilities(market("basketball.points"), Period.full, 222.5, ctx)
    handicap = probabilities(market("basketball.handicap"), Period.full, -2.0, ctx)
    assert total is not None and set(total) == {"over", "under"}
    assert handicap is not None and set(handicap) == {"home", "away", VOID}


def test_modelo_de_otro_tipo_para_el_mercado_es_error() -> None:
    ajuste = PointsModel().fit(liga_nba(), Period.full, HASTA_NBA)
    ctx = EventContext(home="A", away="B", fitted={("football.corners", Period.full): ajuste})
    with pytest.raises(TypeError):
        probabilities(CORNERS, Period.full, 9.5, ctx)


# ---------- Mercados de jugador ----------


def _fitted_jugador():
    from datetime import date, timedelta

    from app.engine.sports.models.basketball_players import PlayerGame, PlayerPropModel

    inicio = date(2026, 10, 20)
    juegos = [
        PlayerGame(
            f"e{i}", "12", "2026", inicio + timedelta(days=2 * i), "p1", "A", "B", 30.0,
            {"points": 25.0, "rebounds": 8.0, "assists": 5.0},
        )  # fmt: skip
        for i in range(30)
    ]
    return PlayerPropModel().fit(juegos, ("points",), date(2026, 12, 20))


def test_el_mercado_de_jugador_da_mas_y_menos() -> None:
    spec = market("basketball.player_points")
    ctx = EventContext("A", "B", fitted={(spec.key, Period.full): _fitted_jugador()}, player="p1")
    probs = probabilities(spec, Period.full, 24.5, ctx)
    assert probs is not None and set(probs) == {"over", "under"}


def test_el_mercado_de_jugador_sin_estimacion_dice_por_que() -> None:
    spec = market("basketball.player_points")
    ctx = EventContext("C", "B", fitted={(spec.key, Period.full): _fitted_jugador()}, player="p1")
    assert probabilities(spec, Period.full, 24.5, ctx) is None
    assert ctx.missing == ["jugador"]


def test_el_mercado_de_jugador_pide_el_jugador() -> None:
    spec = market("basketball.player_points")
    ctx = EventContext("A", "B", fitted={(spec.key, Period.full): _fitted_jugador()})
    with pytest.raises(ValueError, match="jugador"):
        probabilities(spec, Period.full, 24.5, ctx)
