"""Tests del motor de la combinada (Fase 6, combinadas, tarea 1)."""

from __future__ import annotations

from decimal import Decimal

import pytest

from app.engine.recommendation import Decision
from app.engine.sports.evaluate import Band, Evaluation
from app.engine.sports.markets import Period
from app.engine.sports.parlay import (
    MAX_LEGS,
    MIN_LEGS,
    PARLAY,
    ParlayOutcome,
    combine,
    current_odds,
    settle_parlay,
    total_odds,
)
from app.engine.sports.settlement import Settlement, profit_cents

WON = Settlement.won
LOST = Settlement.lost
VOID = Settlement.void


def _ev(
    p: float | None,
    odds: float,
    *,
    q: float | None = None,
    edge: float | None = None,
    decision: Decision = Decision.recommend,
    p_void: float = 0.0,
    missing: tuple[str, ...] = (),
) -> Evaluation:
    return Evaluation(
        market_key="football.corners",
        period=Period.full,
        line=9.5,
        selection="over",
        model_probability=p,
        odds=odds,
        market_probability=q,
        margin_removed=False,
        edge=edge,
        min_odds=None,
        band=Band.weak if decision is Decision.recommend else Band.none,
        decision=decision,
        missing=missing,
        void_probability=p_void,
    )


def test_constantes() -> None:
    assert (PARLAY, MIN_LEGS, MAX_LEGS) == ("parlay", 2, 6)


def test_cuota_total_es_el_producto_redondeado() -> None:
    assert total_odds([Decimal("1.5"), Decimal("2.25")]) == Decimal("3.375")
    assert total_odds([Decimal("1.333"), Decimal("1.777")]) == Decimal("2.369")


def test_cuota_total_de_seis_cuotas_de_mil_es_exacta() -> None:
    assert total_odds([Decimal("1000")] * 6) == Decimal("1000000000000000000.000")


def test_todas_pasan_apostar_y_el_edge_se_multiplica() -> None:
    result = combine([_ev(0.6, 2.0, q=0.5, edge=0.2), _ev(0.55, 2.0, q=0.5, edge=0.1)])
    assert result.decision is Decision.recommend
    assert result.edge == pytest.approx(0.32)
    assert result.model_probability == pytest.approx(0.33)
    assert result.market_probability == pytest.approx(0.25)
    assert result.failing == ()


def test_una_que_no_pasa_no_apostar_y_se_nombra() -> None:
    result = combine(
        [
            _ev(0.6, 2.0, q=0.5, edge=0.2),
            _ev(0.55, 2.0, q=0.5, edge=0.1, decision=Decision.no_bet),
        ]
    )
    assert result.decision is Decision.no_bet
    assert result.failing == (1,)
    assert result.edge == pytest.approx(0.32)
    assert result.model_probability == pytest.approx(0.33)
    assert result.market_probability == pytest.approx(0.25)


def test_sin_estimacion_no_hay_numeros_de_conjunto() -> None:
    result = combine(
        [
            _ev(0.6, 2.0, q=0.5, edge=0.2),
            _ev(None, 2.0, q=0.5, edge=None, decision=Decision.no_bet, missing=("historial",)),
        ]
    )
    assert result.decision is Decision.no_bet
    assert result.failing == (1,)
    assert result.model_probability is None
    assert result.market_probability is None
    assert result.edge is None


def test_sin_probabilidad_de_mercado_tampoco_hay_numeros() -> None:
    result = combine([_ev(0.6, 2.0, q=None, edge=0.2), _ev(0.55, 2.0, q=0.5, edge=0.1)])
    assert result.decision is Decision.recommend
    assert result.model_probability is None
    assert result.market_probability is None
    assert result.edge is None


def test_sin_edge_en_una_seleccion_las_tres_cifras_salen_en_none() -> None:
    result = combine([_ev(0.6, 2.0, q=0.5, edge=None), _ev(0.55, 2.0, q=0.5, edge=0.1)])
    assert result.model_probability is None
    assert result.market_probability is None
    assert result.edge is None


def test_con_devolucion_el_edge_de_conjunto_sale_del_producto_de_uno_mas_edge() -> None:
    # edge_i ya incluye lo que devuelve la seleccion (void_probability).
    result = combine(
        [_ev(0.5, 2.0, q=0.45, edge=0.05, p_void=0.1), _ev(0.55, 2.0, q=0.5, edge=0.1)]
    )
    assert result.edge == pytest.approx(1.05 * 1.1 - 1.0)
    assert result.model_probability == pytest.approx(0.275)


def test_total_odds_sin_cuotas_es_error() -> None:
    with pytest.raises(ValueError):
        total_odds([])


def test_settle_parlay_sin_selecciones_es_error() -> None:
    with pytest.raises(ValueError):
        settle_parlay(Decimal("2.000"), [])


def test_pendiente_y_devuelta_sin_perdidas_no_decide() -> None:
    assert settle_parlay(Decimal("3.000"), [(Decimal("2"), VOID), (Decimal("1.5"), None)]) is None


@pytest.mark.parametrize("n", [1, 7])
def test_menos_de_dos_o_mas_de_seis_es_error(n: int) -> None:
    with pytest.raises(ValueError):
        combine([_ev(0.6, 2.0, q=0.5, edge=0.2)] * n)


def test_liquidar_todas_ganadas() -> None:
    assert settle_parlay(
        Decimal("3.000"), [(Decimal("2"), WON), (Decimal("1.5"), WON)]
    ) == ParlayOutcome(WON, Decimal("3.000"))


def test_una_perdida_pierde_aunque_falten() -> None:
    assert settle_parlay(
        Decimal("3.000"), [(Decimal("2"), LOST), (Decimal("1.5"), None)]
    ) == ParlayOutcome(LOST, Decimal("3.000"))


def test_pendiente_sin_perdidas_no_decide() -> None:
    assert settle_parlay(Decimal("3.000"), [(Decimal("2"), WON), (Decimal("1.5"), None)]) is None


def test_devuelta_sale_y_se_recalcula() -> None:
    assert settle_parlay(
        Decimal("3.000"), [(Decimal("2"), VOID), (Decimal("1.5"), WON)]
    ) == ParlayOutcome(WON, Decimal("1.500"))


def test_todas_devueltas() -> None:
    outcome = settle_parlay(Decimal("3.000"), [(Decimal("2"), VOID), (Decimal("1.5"), VOID)])
    assert outcome == ParlayOutcome(VOID, Decimal("1.000"))
    assert outcome is not None
    assert profit_cents(10_000, outcome.effective_odds, WON) == 0


def test_cuota_corregida_y_devuelta() -> None:
    outcome = settle_parlay(Decimal("4.123"), [(Decimal("1.7"), VOID), (Decimal("2.5"), WON)])
    assert outcome is not None
    assert outcome.effective_odds == Decimal("2.425")


def test_perdida_con_devuelta_usa_la_cuota_vigente() -> None:
    outcome = settle_parlay(Decimal("3.000"), [(Decimal("2"), VOID), (Decimal("1.5"), LOST)])
    assert outcome == ParlayOutcome(LOST, Decimal("1.500"))


def test_cuota_vigente_divide_entre_las_devueltas() -> None:
    assert current_odds(Decimal("4.123"), [Decimal("1.7")]) == Decimal("2.425")
    assert current_odds(Decimal("3.000"), []) == Decimal("3.000")
    assert current_odds(Decimal("3.000"), [Decimal("2"), Decimal("1.5")]) == Decimal("1.000")


def test_cuota_vigente_no_baja_de_uno() -> None:
    assert current_odds(Decimal("1.800"), [Decimal("2.0")]) == Decimal("1.000")
    assert profit_cents(1000, current_odds(Decimal("1.800"), [Decimal("2.0")]), WON) == 0
