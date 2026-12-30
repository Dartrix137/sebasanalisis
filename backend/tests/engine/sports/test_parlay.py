"""Tests del motor de la combinada (Fase 6, combinadas, tarea 1)."""

from __future__ import annotations

from decimal import Decimal

import pytest

from app.engine.recommendation import Decision
from app.engine.sports.evaluate import Band, BandThresholds, Evaluation, Shortfall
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
    level: Band | None = None,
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
        band=level or (Band.strong if decision is Decision.recommend else Band.none),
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


def _de(p: float, odds: float) -> Evaluation:
    """Una seleccion con su nivel de verdad: medio desde 0,05 y fuerte desde 0,12."""
    edge = p * odds - 1.0
    level = Band.strong if edge >= 0.12 else Band.medium if edge >= 0.05 else Band.none
    decision = Decision.no_bet if level is Band.none else Decision.recommend
    return _ev(p, odds, q=1 / odds, edge=edge, decision=decision, level=level)


def test_una_seleccion_baja_no_rechaza_la_combinada() -> None:
    # +20 % y +2 %: el conjunto paga un 22,4 % mas, y la mejor seleccion es fuerte.
    result = combine([_de(0.6, 2.0), _de(0.51, 2.0)])
    assert result.edge == pytest.approx(0.224)
    assert (result.decision, result.band) == (Decision.recommend, Band.strong)
    assert result.shortfall is None


def test_una_seleccion_muy_mala_si_la_hunde() -> None:
    # +20 % y -20 %: el conjunto paga un 4 % menos.
    result = combine([_de(0.6, 2.0), _de(0.4, 2.0)])
    assert result.edge == pytest.approx(-0.04)
    assert (result.decision, result.band) == (Decision.no_bet, Band.none)
    assert result.shortfall is Shortfall.near


def test_dos_medias_no_hacen_una_fuerte() -> None:
    # +8 % y +8 % dan +16,6 %: al multiplicar tambien se multiplican los errores.
    result = combine([_de(0.54, 2.0), _de(0.54, 2.0)])
    assert result.edge == pytest.approx(0.1664)
    assert (result.decision, result.band) == (Decision.recommend, Band.medium)


def test_solo_selecciones_bajas_nunca_se_recomienda() -> None:
    # Cuatro de +4 % suman +17 %, y ninguna llega por si sola.
    result = combine([_de(0.52, 2.0)] * 4)
    assert result.edge is not None and result.edge > 0.12
    assert (result.decision, result.band) == (Decision.no_bet, Band.none)
    # El motivo no puede ser que la cuota total sea baja: no lo es.
    assert result.shortfall is Shortfall.weak_legs


def test_la_combinada_del_documento() -> None:
    # Pagina 8: 52,8 % a 1,487, con las dos selecciones bajas.
    result = combine([_de(0.747, 1.26), _de(0.707, 1.18)])
    assert result.model_probability == pytest.approx(0.528, abs=5e-4)
    assert total_odds([Decimal("1.26"), Decimal("1.18")]) == Decimal("1.487")
    assert result.edge == pytest.approx(-0.215, abs=2e-3)
    assert (result.decision, result.band) == (Decision.no_bet, Band.none)
    assert result.shortfall is Shortfall.low


def test_manda_el_umbral_mas_exigente_de_sus_mercados() -> None:
    # Con un mercado que pide 25 %, un conjunto de +22,4 % no llega.
    legs = [_de(0.6, 2.0), _de(0.51, 2.0)]
    exigente = [BandThresholds(), BandThresholds(medium=0.25, strong=0.3)]
    assert combine(legs, exigente).band is Band.none
    assert combine(legs, [BandThresholds(), BandThresholds(medium=0.05, strong=0.3)]).band is Band.medium


def test_sin_estimacion_no_hay_numeros_de_conjunto() -> None:
    result = combine(
        [
            _ev(0.6, 2.0, q=0.5, edge=0.2),
            _ev(None, 2.0, q=0.5, edge=None, decision=Decision.no_bet, missing=("historial",)),
        ]
    )
    assert result.decision is Decision.no_bet
    assert result.band is Band.none
    assert result.model_probability is None
    assert result.market_probability is None
    assert result.edge is None


def test_sin_probabilidad_de_mercado_tampoco_hay_numeros() -> None:
    result = combine([_ev(0.6, 2.0, q=None, edge=0.2), _ev(0.55, 2.0, q=0.5, edge=0.1)])
    assert result.decision is Decision.no_bet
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


@pytest.mark.parametrize(
    ("cuota", "selecciones", "falta"),
    [
        # Cada una paga un 4 % menos de lo justo. Juntas, 7,8 % y 21,7 %: el margen de la
        # casa se multiplica con cada seleccion, y la combinada sigue cerca de lo justo.
        (1.92, 2, Shortfall.near),
        (1.92, 6, Shortfall.near),
        # Un 6 % menos cada una: baja, con dos o con seis.
        (1.88, 2, Shortfall.low),
        (1.88, 6, Shortfall.severe),
    ],
)
def test_lo_cercano_a_lo_justo_crece_con_cada_seleccion(cuota: float, selecciones: int, falta: Shortfall) -> None:
    result = combine([_de(0.5, cuota)] * selecciones)
    assert (result.decision, result.band) == (Decision.no_bet, Band.none)
    assert result.shortfall is falta
