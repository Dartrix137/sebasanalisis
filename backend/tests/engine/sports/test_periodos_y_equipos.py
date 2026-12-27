"""Bloque O1: segundo tiempo, mitades y cuartos, datos de un equipo y total de sets.

Lo que se cuida: un tramo que falta no es un cero, el tramo de un equipo sale de la
misma distribucion que el del partido, y la segunda mitad del baloncesto va sin la
prorroga aunque el partido completo la cuente.
"""

from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pytest

from app.engine.sports.evaluate import VOID
from app.engine.sports.facts import PastGame, team_facts
from app.engine.sports.fitting import fit_market
from app.engine.sports.live import LiveState, Phase, tradable
from app.engine.sports.markets import (
    CATALOG,
    OWN_BET_ONLY,
    TEAM_OVER_UNDER,
    MarketKind,
    Period,
    Sport,
    market,
)
from app.engine.sports.models.basketball_points import FittedPoints
from app.engine.sports.models.counts import (
    CountModel,
    FittedCount,
    FittedLeagueAverage,
    StatRow,
    side_pmf,
)
from app.engine.sports.models.dixon_coles import FittedDixonColes
from app.engine.sports.models.tennis import FittedTennisMarkov, SurfacePoints, match_distribution
from app.engine.sports.periods import with_periods
from app.engine.sports.probabilities import MISSING_TEAM, EventContext, probabilities
from app.engine.sports.settlement import EventResult, Settlement, settle

GOLES = market("football.goals")
GOLES_EQUIPO = market("football.team_goals")
CORNERS_EQUIPO = market("football.team_corners")
PUNTOS = market("basketball.points")
PUNTOS_EQUIPO = market("basketball.team_points")
SETS = market("tennis.sets")

CUARTOS = (Period.q1, Period.q2, Period.q3, Period.q4)
AJUSTE = FittedDixonColes(
    teams=("A", "B"), attack=(0.3, -0.1), defence=(0.1, 0.0), home_advantage=0.25, rho=-0.05,
    known=frozenset({"A", "B"}), max_goals=10,
)  # fmt: skip
CONTEO = FittedCount(
    teams=("A", "B"), attack=(0.1, -0.1), against=(0.0, 0.05), intercept=1.6, home_advantage=0.1,
    referees={}, alpha=0.05, known=frozenset({"A", "B"}),
)  # fmt: skip


# ---------- Catalogo ----------


def test_catalogo() -> None:
    assert GOLES.periods == (Period.full, Period.first_half, Period.second_half)
    assert GOLES_EQUIPO.periods == (Period.full, Period.first_half, Period.second_half)
    assert CORNERS_EQUIPO.periods == (Period.full, Period.first_half, Period.second_half)
    for spec in (GOLES_EQUIPO, CORNERS_EQUIPO):
        assert (spec.kind, spec.selections, spec.needs_line) == (MarketKind.team_total, TEAM_OVER_UNDER, True)
    for spec in (PUNTOS, PUNTOS_EQUIPO):
        assert spec.periods == (Period.full, Period.first_half, Period.second_half, *CUARTOS)
    assert (SETS.kind, SETS.stat, SETS.periods, SETS.selections) == (
        MarketKind.total, "sets", (Period.full,), ("over", "under"),
    )  # fmt: skip


CONTEOS = ("corners", "yellow_cards", "shots", "shots_on_target")


def test_los_conteos_del_futbol_van_por_partido_y_por_equipo() -> None:
    tramos = (Period.full, Period.first_half, Period.second_half)
    for dato in CONTEOS:
        total, equipo = market(f"football.{dato}"), market(f"football.team_{dato}")
        assert (total.stat, total.kind, total.periods) == (dato, MarketKind.total, tramos)
        assert (equipo.stat, equipo.kind, equipo.periods) == (dato, MarketKind.team_total, tramos)
    # Las faltas no llegan por tiempo: las de un equipo son solo del partido.
    assert market("football.team_fouls").periods == (Period.full,)


def test_los_tiempos_sin_medir_solo_van_con_la_cuota_del_usuario() -> None:
    claves = [f"football.{pre}{dato}" for pre in ("", "team_") for dato in CONTEOS]
    por_tiempo = {(k, p) for k in claves for p in (Period.first_half, Period.second_half)}
    futbol = {(k, p) for k, p in OWN_BET_ONLY if k.startswith("football.")}
    assert futbol == por_tiempo | {("football.fouls", Period.first_half)}
    assert OWN_BET_ONLY - futbol == {("tennis.games", Period.set), ("tennis.player_games", Period.set)}
    assert not any(period is Period.full or CATALOG[key].stat == "goals" for key, period in OWN_BET_ONLY)


# ---------- Los tramos que se calculan ----------


@pytest.mark.parametrize("dato", CONTEOS)
def test_el_segundo_tiempo_de_un_conteo_es_la_resta(dato: str) -> None:
    completo, primero = (Period.full, dato), (Period.first_half, dato)
    assert with_periods({completo: (12.0, 9.0), primero: (5.0, 4.0)}, None)[(Period.second_half, dato)] == (7.0, 5.0)
    # Sin el primer tiempo de un equipo, o con uno mayor que el partido, no hay dato.
    for malo in ((5.0, None), (13.0, 4.0)):
        assert (Period.second_half, dato) not in with_periods({completo: (12.0, 9.0), primero: malo}, None)


def test_las_rojas_no_se_calculan_por_tiempo() -> None:
    datos = {(Period.full, "red_cards"): (1.0, 0.0), (Period.first_half, "red_cards"): (0.0, 0.0)}
    assert with_periods(datos, None) == datos


def test_el_segundo_tiempo_es_el_partido_menos_el_primero() -> None:
    stats = {(Period.full, "goals"): (3.0, 1.0), (Period.first_half, "goals"): (1.0, 1.0)}
    assert with_periods(stats, None)[(Period.second_half, "goals")] == (2.0, 0.0)


def test_sin_el_primer_tiempo_no_hay_segundo() -> None:
    solo_partido = {(Period.full, "goals"): (3.0, 1.0)}
    a_medias = {**solo_partido, (Period.first_half, "goals"): (1.0, None)}
    al_reves = {**solo_partido, (Period.first_half, "goals"): (4.0, 0.0)}
    for stats in (solo_partido, a_medias, al_reves):
        assert (Period.second_half, "goals") not in with_periods(stats, None)


def test_mitades_y_cuartos_del_baloncesto_sin_la_prorroga() -> None:
    periodos = {
        "quarters": [[25, 20], [30, 28], [22, 27], [23, 25]], "halves": [[55, 48], [45, 52]], "over_time": [9, 4],
    }  # fmt: skip
    out = with_periods({(Period.full, "points"): (109.0, 104.0)}, periodos)
    assert out[(Period.full, "points")] == (109.0, 104.0)
    assert out[(Period.first_half, "points")] == (55.0, 48.0)
    assert out[(Period.second_half, "points")] == (45.0, 52.0)
    assert [out[(q, "points")] for q in CUARTOS] == [(25.0, 20.0), (30.0, 28.0), (22.0, 27.0), (23.0, 25.0)]


def test_una_liga_por_mitades_no_tiene_cuartos() -> None:
    out = with_periods({}, {"halves": [[40, 35], [38, 41]]})
    assert out[(Period.second_half, "points")] == (38.0, 41.0)
    assert not any((q, "points") in out for q in CUARTOS)


@pytest.mark.parametrize(
    "periodos",
    [None, {}, {"halves": "x"}, {"halves": [[1, 2]]}, {"halves": [[1, 2], [3]]}, {"quarters": [[1, 2], [3, 4]]},
     {"halves": [[1, 2], [3, None]]}, {"halves": [[1, 2], [True, 3]]}],
)  # fmt: skip
def test_un_marcador_por_tramos_incompleto_no_inventa_nada(periodos) -> None:
    out = with_periods({}, periodos)
    assert (Period.second_half, "points") not in out
    assert not any((q, "points") in out for q in CUARTOS)


def test_no_cambia_lo_que_recibe_ni_pisa_un_dato_guardado() -> None:
    stats = {(Period.first_half, "points"): (50.0, 50.0)}
    out = with_periods(stats, {"halves": [[55, 48], [45, 52]]})
    assert stats == {(Period.first_half, "points"): (50.0, 50.0)}
    assert out[(Period.first_half, "points")] == (50.0, 50.0)


# ---------- Estimacion ----------


def _estima(spec, periodo, linea, ajuste, side=None, away="B"):
    ctx = EventContext("A", away, fitted={(spec.key, periodo): ajuste})
    return probabilities(spec, periodo, linea, ctx, side=side), ctx


def test_los_goles_de_un_equipo_son_el_margen_de_la_matriz() -> None:
    matriz = AJUSTE.score_matrix("A", "B")
    assert matriz is not None
    matriz = matriz / matriz.sum()
    local, _ = _estima(GOLES_EQUIPO, Period.full, 1.5, AJUSTE, "home")
    visitante, _ = _estima(GOLES_EQUIPO, Period.full, 1.0, AJUSTE, "away")
    assert local == {"home_over": pytest.approx(matriz[2:, :].sum()), "home_under": pytest.approx(matriz[:2, :].sum())}
    assert visitante is not None
    assert visitante["away_over"] == pytest.approx(matriz[:, 2:].sum())
    assert visitante[VOID] == pytest.approx(matriz[:, 1].sum())
    assert sum(visitante.values()) == pytest.approx(1.0)


def test_los_corners_de_un_equipo_llevan_su_media_y_la_misma_dispersion() -> None:
    medias = CONTEO.means("A", "B", None)
    assert medias is not None
    for i, side in enumerate(("home", "away")):
        pmf = side_pmf(medias[i], CONTEO.alpha)
        probs, _ = _estima(CORNERS_EQUIPO, Period.full, 4.5, CONTEO, side)
        assert probs is not None
        assert probs[f"{side}_over"] == pytest.approx(pmf[5:].sum() / pmf.sum())
        assert sum(probs.values()) == pytest.approx(1.0)


def test_los_dos_lados_suman_el_total_del_partido() -> None:
    # La convolucion de los lados es la distribucion del total: mismos conteos, mismo ajuste.
    base = FittedLeagueAverage(5.2, 4.4, 0.04)
    lados = [base.side_distribution("A", "B", None, side) for side in ("home", "away")]
    assert lados[0] is not None and lados[1] is not None
    total = base.total_distribution("A", "B", None)
    assert total is not None
    assert np.convolve(lados[0], lados[1])[:20] == pytest.approx(np.array(total[:20]), abs=1e-9)


def test_un_equipo_sin_partidos_no_se_estima() -> None:
    for spec, ajuste in ((GOLES_EQUIPO, AJUSTE), (CORNERS_EQUIPO, CONTEO)):
        probs, ctx = _estima(spec, Period.full, 1.5, ajuste, "home", away="Z")
        assert probs is None and ctx.missing == [MISSING_TEAM]


def test_el_total_por_equipo_pide_el_lado() -> None:
    with pytest.raises(ValueError, match="por lado"):
        _estima(GOLES_EQUIPO, Period.full, 1.5, AJUSTE)


def test_los_cuartos_del_baloncesto() -> None:
    ajuste = FittedPoints(
        covariance=((36.0, 4.0), (4.0, 36.0)), ties=True, teams=("A", "B"), offence=(1.0, 0.0), defence=(0.0, -1.0),
        intercept=28.0, home_advantage=0.5, known=frozenset({"A", "B"}),
    )  # fmt: skip
    total, _ = _estima(PUNTOS, Period.q3, 57.5, ajuste)
    equipo, _ = _estima(PUNTOS_EQUIPO, Period.q3, 28.5, ajuste, "home")
    assert total is not None and equipo is not None
    assert set(equipo) == {"home_over", "home_under"}
    # La media del total es 28,5 + 28 = 56,5: "mas de 57,5" queda por debajo de la mitad.
    assert total["over"] < 0.5
    assert equipo["home_over"] == pytest.approx(0.5, abs=0.05)


def test_el_total_de_sets_sale_de_la_cadena_del_partido() -> None:
    d3, d5 = match_distribution(0.66, 0.62, 3), match_distribution(0.66, 0.62, 5)
    # Al mejor de tres, "mas de 2,5" es que se juegue el tercero.
    assert d3.sets_total()[2:] == pytest.approx((1.0 - sum(d3.p_set[2]), sum(d3.p_set[2])))
    assert sum(d5.sets_total()) == pytest.approx(1.0)
    assert d5.sets_total()[5] == pytest.approx(sum(d5.p_set[4]))
    assert d5.sets_total()[:3] == (0.0, 0.0, 0.0)
    assert d3.total_sets(2.5)["over"] == pytest.approx(sum(d3.p_set[2]))
    assert d5.total_sets(4.0)[VOID] == pytest.approx(sum(d5.p_set[3]) - sum(d5.p_set[4]))


def test_el_total_de_sets_en_probabilities() -> None:
    puntos = SurfacePoints(0.63, {"A": (900.0, 600.0), "B": (900.0, 560.0)}, {"A": (900.0, 340.0), "B": (900.0, 330.0)},
                           {"A": 12, "B": 12})  # fmt: skip
    ajuste = FittedTennisMarkov({"Hard": puntos}, 300.0, 5)
    ctx = EventContext("A", "B", fitted={("tennis.sets", Period.full): ajuste}, surface="Hard", best_of=3)
    probs = probabilities(SETS, Period.full, 2.5, ctx)
    dist = ajuste.distribution("A", "B", "Hard", 3)
    assert dist is not None and probs == dist.total_sets(2.5)
    # No son los juegos: ningun partido llega a 2,5 sets con 2,5 juegos.
    assert probs != dist.total(2.5)


def test_el_ajuste_de_un_tramo_usa_su_marcador() -> None:
    filas = []
    for n in range(40):
        local, visitante = ("A", "B") if n % 2 else ("B", "A")
        stats = {(Period.full, "goals"): (3.0, 1.0), (Period.first_half, "goals"): (0.0, 1.0)}
        filas.append(
            StatRow(str(n), "X", "2026", date(2026, 1, 1) + timedelta(days=n), local, visitante, None,
                    with_periods(stats, None))
        )  # fmt: skip
    params = {"by_period": {"second_half": {"model": "dixon_coles", "xi": 0.002}}, "min_history": 20}
    ajuste = fit_market(GOLES, Period.second_half, params, filas, date(2026, 3, 1))
    assert isinstance(ajuste.fitted, FittedDixonColes)
    esperados = ajuste.fitted.expected_goals("A", "B")
    assert esperados is not None
    # En el segundo tiempo el local hizo 3 y el visitante ninguno.
    assert esperados[0] > 2.0 and esperados[1] < 0.5
    assert isinstance(CountModel().fit(filas, "goals", Period.second_half, date(2026, 3, 1)), FittedCount)


# ---------- Liquidacion ----------


def _resultado(sport: Sport, local: int, visitante: int, stats=None, periodos=None) -> EventResult:
    nombre = "goals" if sport is Sport.football else "points"
    base = {(Period.full, nombre): (float(local), float(visitante)), **(stats or {})}
    pares = with_periods(base, periodos)
    planos = {
        (side, p.value, stat): v
        for (p, stat), par in pares.items()
        for side, v in zip(("home", "away"), par, strict=True)
        if v is not None
    }
    return EventResult("finished", local, visitante, planos, (), None)


def test_liquida_los_goles_del_segundo_tiempo_y_de_un_equipo() -> None:
    r = _resultado(Sport.football, 3, 1, {(Period.first_half, "goals"): (1.0, 1.0)})
    assert settle(GOLES, Period.second_half, "over", 1.5, r) is Settlement.won
    assert settle(GOLES, Period.second_half, "over", 2.0, r) is Settlement.void
    assert settle(GOLES_EQUIPO, Period.full, "home_over", 2.5, r) is Settlement.won
    assert settle(GOLES_EQUIPO, Period.first_half, "home_over", 1.5, r) is Settlement.lost
    assert settle(GOLES_EQUIPO, Period.second_half, "away_under", 0.5, r) is Settlement.won


def test_sin_el_dato_del_tramo_no_se_liquida() -> None:
    r = _resultado(Sport.football, 3, 1)
    assert settle(GOLES, Period.second_half, "over", 1.5, r) is None
    assert settle(GOLES_EQUIPO, Period.first_half, "home_over", 0.5, r) is None
    assert settle(CORNERS_EQUIPO, Period.full, "home_over", 4.5, r) is None
    b = _resultado(Sport.basketball, 80, 70)
    assert settle(PUNTOS, Period.q4, "over", 40.5, b) is None


def test_la_segunda_mitad_y_el_ultimo_cuarto_van_sin_la_prorroga() -> None:
    r = _resultado(
        Sport.basketball, 109, 104,
        periodos={"quarters": [[25, 20], [30, 28], [22, 27], [23, 25]], "halves": [[55, 48], [45, 52]],
                  "over_time": [9, 4]},
    )  # fmt: skip
    assert settle(PUNTOS, Period.full, "over", 212.5, r) is Settlement.won
    assert settle(PUNTOS, Period.second_half, "over", 97.0, r) is Settlement.void
    assert settle(PUNTOS, Period.q4, "over", 48.0, r) is Settlement.void
    assert settle(PUNTOS_EQUIPO, Period.q4, "home_over", 23.5, r) is Settlement.lost


def test_liquida_el_total_de_sets_y_devuelve_con_retiro() -> None:
    tres = EventResult("finished", 2, 1, {}, ((6, 4), (3, 6), (6, 2)), None)
    assert settle(SETS, Period.full, "over", 2.5, tres) is Settlement.won
    assert settle(SETS, Period.full, "under", 3.0, tres) is Settlement.void
    retiro = EventResult("retired", 1, 0, {}, ((6, 4), (3, 2)), 2)
    assert settle(SETS, Period.full, "under", 2.5, retiro) is Settlement.void


# ---------- Datos de la tarjeta y partido en juego ----------


def test_los_ultimos_partidos_se_cuentan_desde_el_equipo_de_la_opcion() -> None:
    corners = {(Period.full, "corners"): (7.0, 2.0)}
    juegos = [PastGame(_resultado(Sport.football, 1, 0, corners), side) for side in ("home", "away") * 3]
    del_equipo = team_facts(CORNERS_EQUIPO, Period.full, "home_over", 4.5, None, "home", juegos)
    del_rival = team_facts(CORNERS_EQUIPO, Period.full, "home_over", 4.5, None, "away", juegos)
    assert del_equipo is not None and del_rival is not None
    # Hizo mas de 4,5 en los tres que jugo de local; sus rivales, en los tres de visitante.
    assert (del_equipo.hits, del_equipo.as_rival) == (3, False)
    assert (del_rival.hits, del_rival.as_rival) == (3, True)


def test_en_juego_no_se_analiza_el_segundo_tiempo() -> None:
    estado = LiveState(Phase.first_half, 20, 0, 0)
    assert tradable(estado, Period.full) and tradable(estado, Period.first_half)
    assert not tradable(estado, Period.second_half)
