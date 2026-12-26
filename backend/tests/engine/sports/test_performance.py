"""Desempeno de lo que ya cerro (`engine/sports/performance.py`)."""

from __future__ import annotations

import math
import random

import pytest

from app.engine.frequency import wilson_interval
from app.engine.sports.performance import (
    MIN_GROUPS,
    Graded,
    calibration,
    cluster_ratio_ci,
    compare,
    summarize,
    void_from_edge,
)
from app.engine.sports.settlement import Settlement

WON, LOST, VOID = Settlement.won, Settlement.lost, Settlement.void


def _g(settlement: Settlement | None, odds: float = 2.0, p: float | None = 0.5, m: float | None = 0.5, **kw) -> Graded:
    return Graded(kw.pop("group", object()), settlement, odds, p, m, **kw)


def test_el_resumen_a_una_unidad() -> None:
    s = summarize([_g(WON, 3.0, 0.4), _g(LOST, 2.0, 0.6), _g(VOID, 2.5), _g(None, 1.5)])
    assert (s.total, s.won, s.lost, s.void, s.pending) == (4, 1, 1, 1, 1)
    assert s.profit_units == pytest.approx(1.0)
    # La devuelta cuenta en el ROI; la pendiente, no.
    assert s.roi == pytest.approx(1 / 3)
    assert s.mean_odds == pytest.approx(9.0 / 4)
    assert (s.expected_won, s.compared) == (pytest.approx(1.0), 2)
    assert s.roi_ci is None


def test_sin_cerradas_no_hay_roi_ni_ceros_inventados() -> None:
    s = summarize([_g(None)])
    assert (s.roi, s.expected_won, s.profit_units, s.max_drawdown) == (None, None, 0.0, 0.0)
    vacio = summarize([])
    assert (vacio.total, vacio.mean_odds, vacio.roi) == (0, None, None)
    assert calibration([_g(None), _g(VOID)]) == []
    assert compare([_g(None), _g(VOID)]) is None


def test_la_caida_maxima_depende_del_orden_y_cuenta_desde_el_pico() -> None:
    assert summarize([_g(WON), _g(LOST), _g(LOST), _g(WON), _g(LOST)]).max_drawdown == pytest.approx(2.0)
    assert summarize([_g(LOST), _g(LOST), _g(LOST), _g(WON), _g(WON)]).max_drawdown == pytest.approx(3.0)


def test_la_calibracion_compara_lo_estimado_con_lo_que_paso() -> None:
    filas = [_g(WON if i < 6 else LOST, p=0.72, m=0.65) for i in range(10)] + [_g(LOST, p=0.1, m=0.2)]
    baja, alta = calibration(filas)
    assert (baja.low, baja.high, baja.count, baja.observed) == (0.1, 0.2, 1, 0.0)
    assert (alta.low, alta.high, alta.count) == (0.7, 0.8, 10)
    assert (alta.model, alta.market, alta.observed) == (pytest.approx(0.72), pytest.approx(0.65), 0.6)
    assert (alta.interval.low, alta.interval.high) == wilson_interval(6, 10)


@pytest.mark.parametrize(("p", "grupo"), [(0.7, 0.7), (0.1 + 0.2, 0.3), (1.0, 0.9), (0.0, 0.0), (0.6999, 0.6)])
def test_los_bordes_de_los_grupos(p: float, grupo: float) -> None:
    assert calibration([_g(WON, p=p)])[0].low == pytest.approx(grupo)


def test_con_devolucion_se_compara_en_la_misma_base() -> None:
    # 45 % de ganar, 10 % de devolucion: entre las que no se devuelven, 50 %.
    fila = calibration([_g(WON, p=0.45, m=0.36, void_probability=0.1)])[0]
    assert (fila.model, fila.market) == (pytest.approx(0.5), pytest.approx(0.4))


def test_la_devolucion_sale_del_edge_guardado() -> None:
    p, cuota, void = 0.45, 1.95, 0.1
    assert void_from_edge(p, cuota, p * cuota + void - 1) == pytest.approx(void)
    assert void_from_edge(p, cuota, p * cuota - 1) == 0.0
    # El redondeo de la cuota a tres decimales no es una devolucion.
    assert void_from_edge(0.6, 1.843, 0.6 * 1.8434 - 1) == 0.0


def test_la_comparacion_con_la_cuota() -> None:
    c = compare([_g(WON, p=0.8, m=0.5, group=1), _g(LOST, p=0.2, m=0.5, group=1), _g(None, group=2)])
    assert c is not None
    assert (c.groups, c.options) == (1, 2)
    assert c.model_log_loss == pytest.approx(-math.log(0.8))
    assert c.market_log_loss == pytest.approx(math.log(2))
    assert c.diff == pytest.approx(c.model_log_loss - c.market_log_loss)
    assert c.diff_ci is None


def test_el_intervalo_remuestrea_partidos_y_no_opciones() -> None:
    azar = random.Random(4)
    partidos = [azar.choice((WON, LOST)) for _ in range(MIN_GROUPS)]
    una = summarize([_g(s, group=i) for i, s in enumerate(partidos)], interval=True).roi_ci
    # La misma apuesta repetida diez veces por partido no dice nada nuevo.
    diez = summarize([_g(s, group=i) for i, s in enumerate(partidos) for _ in range(10)], interval=True).roi_ci
    assert una is not None and diez is not None
    assert (diez.low, diez.high) == (pytest.approx(una.low), pytest.approx(una.high))
    assert una.low < una.high


def test_con_pocos_partidos_no_hay_intervalo() -> None:
    assert cluster_ratio_ci([1.0] * (MIN_GROUPS - 1), [1] * (MIN_GROUPS - 1)) is None
    muchas_de_pocos = [_g(WON, group=i % 5) for i in range(500)]
    assert summarize(muchas_de_pocos, interval=True).roi_ci is None
