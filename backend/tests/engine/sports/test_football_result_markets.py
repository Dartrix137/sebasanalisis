"""Mercados del resultado del futbol: ganador (1X2), doble oportunidad, ambos marcan y empate no valido.

Los cuatro salen de la misma matriz de marcadores que los goles. La doble
oportunidad es la rara: sus opciones se solapan y siempre ganan dos de tres.
"""

from __future__ import annotations

import math
from datetime import date

import numpy as np
import pytest

from app.engine.recommendation import Decision
from app.engine.sports.evaluate import VOID, BandThresholds, evaluate_selection, min_odds
from app.engine.sports.facts import PastGame, team_facts
from app.engine.sports.fitting import fit_market
from app.engine.sports.markets import MarketKind, Period, market
from app.engine.sports.models.counts import StatRow
from app.engine.sports.models.dixon_coles import FittedDixonColes
from app.engine.sports.models.elo import FittedElo
from app.engine.sports.odds import MarginMethod
from app.engine.sports.probabilities import MISSING_TEAM, EventContext, probabilities
from app.engine.sports.recommendation import Policy
from app.engine.sports.settlement import EventResult, Settlement, settle

GANADOR = market("football.result")
DOBLE = market("football.double_chance")
AMBOS = market("football.both_score")
SIN_EMPATE = market("football.draw_no_bet")
NUEVOS = (GANADOR, DOBLE, AMBOS, SIN_EMPATE)

POLITICA = Policy(min_edge=0.05, margin_method=MarginMethod.proportional, max_odds=2.5)
AJUSTE = FittedDixonColes(
    teams=("A", "B"), attack=(0.3, -0.1), defence=(0.1, 0.0), home_advantage=0.25, rho=-0.05,
    known=frozenset({"A", "B"}), max_goals=10,
)  # fmt: skip


def _estima(spec, home: str = "A", away: str = "B"):
    ctx = EventContext(home, away, fitted={(spec.key, Period.full): AJUSTE})
    return probabilities(spec, Period.full, None, ctx), ctx


def _final(home: int, away: int, status: str = "finished") -> EventResult:
    return EventResult(status, home, away, {}, (), None)


# ---------- Catalogo ----------


def test_catalogo() -> None:
    assert GANADOR.selections == ("home", "draw", "away")
    assert DOBLE.selections == ("home_draw", "home_away", "draw_away")
    assert AMBOS.selections == ("yes", "no")
    assert SIN_EMPATE.selections == ("home", "away")
    assert SIN_EMPATE.kind is MarketKind.winner
    for spec in NUEVOS:
        assert (spec.stat, spec.periods, spec.needs_line) == ("goals", (Period.full,), False)
    assert DOBLE.winners == 2
    assert {s.winners for s in (GANADOR, AMBOS, SIN_EMPATE)} == {1}


# ---------- Estimacion ----------


def test_un_modelo_sin_empate_no_sirve_para_estos_mercados() -> None:
    # Con un Elo el empate no valido perderia la devolucion sin avisar.
    elo = FittedElo({"A": 1500.0, "B": 1500.0}, {"A": 50, "B": 50}, home_advantage=60.0, min_games=5)
    for spec in NUEVOS:
        ctx = EventContext("A", "B", fitted={(spec.key, Period.full): elo})
        with pytest.raises(TypeError):
            probabilities(spec, Period.full, None, ctx)


def test_las_cuatro_estimaciones_salen_de_la_misma_matriz() -> None:
    matriz = AJUSTE.score_matrix("A", "B")
    assert matriz is not None
    matriz = matriz / matriz.sum()
    local = float(np.tril(matriz, -1).sum())
    empate = float(np.trace(matriz))
    visita = 1.0 - local - empate

    ganador, _ = _estima(GANADOR)
    assert ganador == pytest.approx({"home": local, "draw": empate, "away": visita})
    doble, _ = _estima(DOBLE)
    assert doble == pytest.approx({"home_draw": 1 - visita, "home_away": 1 - empate, "draw_away": 1 - local})
    assert sum(doble.values()) == pytest.approx(2.0)
    sin_empate, _ = _estima(SIN_EMPATE)
    assert sin_empate == pytest.approx({"home": local, "away": visita, VOID: empate})
    ambos, _ = _estima(AMBOS)
    si = sum(float(matriz[i, j]) for i in range(1, 11) for j in range(1, 11))
    assert ambos == pytest.approx({"yes": si, "no": 1 - si})


@pytest.mark.parametrize("spec", NUEVOS, ids=lambda s: s.key)
def test_un_equipo_sin_partidos_no_se_estima(spec) -> None:
    probs, ctx = _estima(spec, away="Z")
    assert probs is None and ctx.missing == [MISSING_TEAM]


def test_el_ajuste_es_el_de_los_goles() -> None:
    filas = [
        StatRow(f"{n}", "L", "2026", date(2026, 1, 1 + n % 28), *(("A", "B") if n % 2 else ("B", "A")), None,
                {(Period.full, "goals"): (float(n % 3), float(n % 2))})
        for n in range(40)
    ]  # fmt: skip
    params = {"by_period": {"full": {"model": "dixon_coles"}}, "min_history": 20}
    ajustes = [fit_market(s, Period.full, params, filas, date(2026, 3, 1)).fitted for s in (market("football.goals"), *NUEVOS)]
    assert ajustes[0] is not None and all(a == ajustes[0] for a in ajustes)


# ---------- Evaluacion ----------


def _evalua(spec, probs, odds, selection):
    return evaluate_selection(
        probs, odds, selection, POLITICA, BandThresholds(),
        market_key=spec.key, period=Period.full, line=None, winners=spec.winners,
    )  # fmt: skip


def test_doble_oportunidad_quita_el_margen_sobre_dos_ganadoras() -> None:
    # Cuotas justas de 50/30/20 con el mismo 5 % de margen en cada una.
    justas = {"home_draw": 0.8, "home_away": 0.7, "draw_away": 0.5}
    cuotas = {k: 1 / (p * 1.05) for k, p in justas.items()}
    for k, p in justas.items():
        ev = _evalua(DOBLE, justas, cuotas, k)
        assert ev.margin_removed and ev.market_probability == pytest.approx(p)
        assert ev.edge == pytest.approx(1 / 1.05 - 1)
        assert ev.decision is Decision.no_bet


def test_doble_oportunidad_suma_dos_y_nunca_pasa_de_uno() -> None:
    with pytest.raises(ValueError, match="sumar"):
        _evalua(DOBLE, {"home_draw": 0.4, "home_away": 0.3, "draw_away": 0.3}, {"home_draw": 1.5}, "home_draw")
    with pytest.raises(ValueError, match="sumar"):
        _evalua(GANADOR, {"home": 0.8, "draw": 0.7, "away": 0.5}, {"home": 1.5}, "home")
    # Un promedio de casas distintas puede sumar menos de dos ganadoras.
    probs = {"home_draw": 0.99, "home_away": 0.95, "draw_away": 0.06}
    ev = _evalua(DOBLE, probs, {"home_draw": 1.01, "home_away": 1.04, "draw_away": 60.0}, "home_draw")
    assert ev.market_probability is not None and ev.market_probability <= 1.0


def test_shin_no_sirve_con_opciones_que_se_solapan() -> None:
    politica = Policy(min_edge=0.05, margin_method=MarginMethod.shin)
    with pytest.raises(ValueError, match="solapan"):
        evaluate_selection(
            {"home_draw": 0.8, "home_away": 0.7, "draw_away": 0.5},
            {"home_draw": 1.2, "home_away": 1.35, "draw_away": 1.9}, "home_draw", politica, BandThresholds(),
            market_key=DOBLE.key, period=Period.full, line=None, winners=2,
        )  # fmt: skip


def test_empate_no_valido_descuenta_la_devolucion() -> None:
    probs = {"home": 0.45, "away": 0.27, VOID: 0.28}
    ev = _evalua(SIN_EMPATE, probs, {"home": 1.8, "away": 2.2}, "home")
    assert ev.edge == pytest.approx(0.45 * 1.8 + 0.28 - 1)
    assert ev.void_probability == pytest.approx(0.28)
    assert ev.min_odds == pytest.approx(min_odds(0.45, 0.05, 0.28), abs=1e-3)
    # La de la cuota, en la misma base: sin margen y descontando el empate.
    sin_margen = (1 / 1.8) / (1 / 1.8 + 1 / 2.2)
    assert ev.market_probability == pytest.approx(sin_margen * 0.72)


# ---------- Liquidacion ----------


@pytest.mark.parametrize(
    ("spec", "gana"),
    [
        (GANADOR, {(2, 1): {"home"}, (1, 1): {"draw"}, (0, 1): {"away"}}),
        (DOBLE, {(2, 1): {"home_draw", "home_away"}, (1, 1): {"home_draw", "draw_away"}, (0, 1): {"home_away", "draw_away"}}),
        (AMBOS, {(2, 1): {"yes"}, (0, 0): {"no"}, (3, 0): {"no"}, (0, 1): {"no"}, (1, 1): {"yes"}}),
        (SIN_EMPATE, {(2, 1): {"home"}, (0, 1): {"away"}}),
    ],
    ids=["ganador", "doble", "ambos", "sin_empate"],
)
def test_liquida_cada_opcion(spec, gana) -> None:
    for (h, a), ganadoras in gana.items():
        for opcion in spec.selections:
            esperado = Settlement.won if opcion in ganadoras else Settlement.lost
            assert settle(spec, Period.full, opcion, None, _final(h, a)) is esperado, (h, a, opcion)


def test_empate_no_valido_devuelve_el_empate() -> None:
    for opcion in SIN_EMPATE.selections:
        assert settle(SIN_EMPATE, Period.full, opcion, None, _final(1, 1)) is Settlement.void


@pytest.mark.parametrize("spec", NUEVOS, ids=lambda s: s.key)
def test_aplazado_se_devuelve_y_sin_marcador_queda_pendiente(spec) -> None:
    opcion = spec.selections[0]
    assert settle(spec, Period.full, opcion, None, _final(2, 0, "postponed")) is Settlement.void
    assert settle(spec, Period.full, opcion, None, EventResult("finished", None, None, {}, (), None)) is None
    assert settle(spec, Period.full, opcion, None, _final(1, 0, "live")) is None


def test_la_estimacion_y_la_liquidacion_hablan_de_lo_mismo() -> None:
    """La probabilidad de cada opcion es la suma de los marcadores con los que se gana."""
    matriz = AJUSTE.score_matrix("A", "B")
    assert matriz is not None
    matriz = matriz / matriz.sum()
    for spec in NUEVOS:
        probs, _ = _estima(spec)
        assert probs is not None
        for opcion in spec.selections:
            gana = devuelve = 0.0
            for (h, a), p in np.ndenumerate(matriz):
                cierre = settle(spec, Period.full, opcion, None, _final(int(h), int(a)))
                gana += float(p) if cierre is Settlement.won else 0.0
                devuelve += float(p) if cierre is Settlement.void else 0.0
            assert math.isclose(gana, probs[opcion], abs_tol=1e-9), (spec.key, opcion)
            assert math.isclose(devuelve, probs.get(VOID, 0.0), abs_tol=1e-9), (spec.key, opcion)


# ---------- Los ultimos partidos ----------


def _jugado(own: int, rival: int, side: str) -> PastGame:
    return PastGame(_final(own, rival) if side == "home" else _final(rival, own), side)


def test_los_ultimos_partidos_se_cuentan_desde_el_equipo() -> None:
    # Gano 2-0, empato 1-1, perdio 0-1, gano 3-1 y empato 0-0, alternando de lado.
    partidos = [_jugado(2, 0, "home"), _jugado(1, 1, "away"), _jugado(0, 1, "home"), _jugado(3, 1, "away"), _jugado(0, 0, "home")]

    def cuenta(spec, opcion: str, side: str) -> tuple[int, int, bool]:
        f = team_facts(spec, Period.full, opcion, None, None, side, partidos)
        assert f is not None
        return f.hits, f.voids, f.as_rival

    for side, otro in (("home", "away"), ("away", "home")):
        assert cuenta(GANADOR, side, side) == (2, 0, False)
        assert cuenta(GANADOR, otro, side) == (1, 0, True)
        assert cuenta(GANADOR, "draw", side) == (2, 0, False)
        assert cuenta(DOBLE, "home_away", side) == (3, 0, False)
        assert cuenta(AMBOS, "yes", side) == (2, 0, False)
        assert cuenta(SIN_EMPATE, side, side) == (2, 2, False)
        assert cuenta(SIN_EMPATE, otro, side) == (1, 2, True)
    # Para el local, "local o empate" es no perder; para el visitante, que su rival no pierda.
    assert cuenta(DOBLE, "home_draw", "home") == (4, 0, False)
    assert cuenta(DOBLE, "home_draw", "away") == (3, 0, True)
    assert cuenta(DOBLE, "draw_away", "away") == (4, 0, False)
    assert cuenta(DOBLE, "draw_away", "home") == (3, 0, True)
