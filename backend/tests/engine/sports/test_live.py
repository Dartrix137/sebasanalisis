"""Tests del calculo en vivo de los goles (2026-12-14; diseno en docs/superpowers/specs)."""

import math

import pytest

from app.engine.sports.evaluate import VOID
from app.engine.sports.live import (
    FULL_CUTOFF,
    HALF_CUTOFF,
    LiveState,
    Phase,
    live_goals,
    market_mean,
    remaining_share,
    tradable,
)
from app.engine.sports.markets import Period


def _estado(phase: Phase = Phase.second_half, minute: float = 60, home: int = 1, away: int = 0) -> LiveState:
    return LiveState(phase, minute, home, away)


def test_la_media_sale_de_las_cuotas_sin_margen() -> None:
    # Con 2,7 goles de media, "mas de 2,5" tiene 50,6 %: esas cuotas justas devuelven la media.
    p_under = sum(math.exp(-2.7) * 2.7**k / math.factorial(k) for k in range(3))
    assert market_mean(1 - p_under, 2.5) == pytest.approx(2.7, abs=1e-6)


def test_la_media_rechaza_lo_que_no_es_una_linea_de_medio_gol_ni_una_probabilidad() -> None:
    for p, line in ((0.5, 2.0), (0.5, 2.25), (0.0, 2.5), (1.0, 2.5), (0.5, -0.5)):
        with pytest.raises(ValueError):
            market_mean(p, line)


def test_lo_que_falta_baja_con_el_minuto_y_empieza_en_uno() -> None:
    assert remaining_share(Phase.first_half, 0, Period.full) == 1.0
    minutos = [(Phase.first_half, m) for m in range(0, 49)]
    minutos += [(Phase.halftime, 45)] + [(Phase.second_half, m) for m in range(45, 100)]
    partes = [remaining_share(f, m, Period.full) for f, m in minutos]
    assert all(a >= b for a, b in zip(partes, partes[1:], strict=False))
    assert all(p > 0 for p in partes)


def test_en_el_descanso_queda_el_56_por_ciento_de_los_goles() -> None:
    # Medido en 2.885 partidos: los goles se cargan al segundo tiempo.
    assert remaining_share(Phase.halftime, 45, Period.full) == pytest.approx(0.561)
    assert remaining_share(Phase.halftime, 45, Period.first_half) == 0.0
    assert remaining_share(Phase.first_half, 0, Period.first_half) == pytest.approx(0.439)


def test_los_goles_marcados_cuentan_en_el_total() -> None:
    # 2-1 y linea 2,5: "mas" ya esta cumplida.
    probs = live_goals(2.7, _estado(home=2, away=1), Period.full, 2.5)
    assert probs["over"] == pytest.approx(1.0) and probs["under"] == pytest.approx(0.0)
    # 1-0 al minuto 60: falta uno para pasar de 1,5.
    probs = live_goals(2.7, _estado(), Period.full, 1.5)
    assert probs["over"] == pytest.approx(1 - math.exp(-2.7 * 0.399), abs=1e-6)
    assert sum(probs.values()) == pytest.approx(1.0)


def test_una_linea_entera_lleva_su_devolucion() -> None:
    probs = live_goals(2.7, _estado(), Period.full, 2.0)
    assert probs[VOID] == pytest.approx(2.7 * 0.399 * math.exp(-2.7 * 0.399), abs=1e-6)
    assert sum(probs.values()) == pytest.approx(1.0)


def test_el_primer_tiempo_solo_cuenta_lo_que_le_falta_al_primer_tiempo() -> None:
    estado = _estado(Phase.first_half, 20, 0, 0)
    mitad = live_goals(2.7, estado, Period.first_half, 0.5)
    partido = live_goals(2.7, estado, Period.full, 0.5)
    assert mitad["over"] < partido["over"]
    assert mitad["over"] == pytest.approx(1 - math.exp(-2.7 * (0.8321 - 0.561)), abs=1e-6)


def test_hasta_que_minuto_se_recomienda() -> None:
    assert (FULL_CUTOFF, HALF_CUTOFF) == (75, 35)
    assert tradable(_estado(minute=75), Period.full)
    assert not tradable(_estado(minute=76), Period.full)
    assert tradable(_estado(Phase.halftime, 45), Period.full)
    assert tradable(_estado(Phase.first_half, 35), Period.first_half)
    assert not tradable(_estado(Phase.first_half, 36), Period.first_half)
    assert not tradable(_estado(Phase.halftime, 45), Period.first_half)
    assert not tradable(_estado(minute=50), Period.first_half)
