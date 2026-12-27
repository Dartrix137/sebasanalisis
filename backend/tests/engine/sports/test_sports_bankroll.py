"""Tests de la gestion de capital de deportes (Fase 6, tarea 9; §8.4 n.º 7).

El motor no sugiere montos (2026-12-26). El limite de perdida, la exposicion y el
capital agotado frenan los montos nuevos, y una apuesta sin monto cuenta para la
efectividad y no para el dinero.
"""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from app.engine.sports.bankroll import (
    BetRecord,
    Movement,
    MovementKind,
    StopReason,
    max_stake_cents,
    near_loss_limit,
    stop_reason,
    summarize,
)

T0 = datetime(2031, 3, 1, tzinfo=UTC)


# ---------- Monto maximo y estado de parar ----------


def test_maximo_sin_limites_es_lo_disponible() -> None:
    assert max_stake_cents(100_000, 0, None, 30_000, None) == 70_000


def test_maximo_respeta_el_limite_de_perdida_en_el_peor_caso() -> None:
    # Perdio 20.000 de un limite de 50.000 y tiene 10.000 en juego: si todo se
    # pierde le quedan 20.000 de margen.
    assert max_stake_cents(80_000, -20_000, 50_000, 10_000, None) == 20_000


def test_maximo_respeta_la_exposicion() -> None:
    assert max_stake_cents(100_000, 0, None, 15_000, 20_000) == 5_000


def test_maximo_nunca_es_negativo() -> None:
    assert max_stake_cents(10_000, -90_000, 50_000, 30_000, None) == 0


def test_limite_de_perdida_bloquea_nuevas_apuestas() -> None:
    assert stop_reason(50_000, -50_000, 50_000, 0, None, 1_000) is StopReason.loss_limit
    assert stop_reason(50_001, -49_999, 50_000, 0, None, 1) is None


def test_una_apuesta_que_pasaria_el_limite_se_frena() -> None:
    assert stop_reason(60_000, -40_000, 50_000, 0, None, 10_001) is StopReason.loss_limit
    assert stop_reason(60_000, -40_000, 50_000, 0, None, 10_000) is None


def test_capital_agotado() -> None:
    assert stop_reason(5_000, -95_000, None, 4_000, None, 1_001) is StopReason.bankroll_exhausted
    assert stop_reason(5_000, -95_000, None, 0, None, 0) is StopReason.bankroll_exhausted


def test_exposicion_maxima() -> None:
    assert stop_reason(100_000, 0, None, 15_000, 20_000, 5_001) is StopReason.max_exposure
    assert stop_reason(100_000, 0, None, 15_000, 20_000, 5_000) is None


def test_el_limite_de_perdida_se_cuenta_desde_el_capital_inicial() -> None:
    # Como en la ruleta: con 50.000 de ganancia, el limite de 50.000 llega
    # cuando el saldo baja a 50.000, asi que hay 100.000 de margen.
    assert max_stake_cents(150_000, 50_000, 50_000, 0, None) == 100_000


def test_aviso_al_80_por_ciento_del_limite() -> None:
    assert near_loss_limit(-39_999, 50_000) is False
    assert near_loss_limit(-40_000, 50_000) is True
    assert near_loss_limit(-49_999, 50_000) is True
    # Alcanzado ya no es "cerca": es el estado de parar.
    assert near_loss_limit(-50_000, 50_000) is False
    assert near_loss_limit(-90_000, None) is False


# ---------- Estadisticas ----------


def _bet(
    status: str,
    stake: int | None,
    odds: str,
    profit: int | None,
    *,
    sport: str = "football",
    market: str = "football.corners",
    horas: int = 0,
) -> BetRecord:
    return BetRecord(
        sport=sport,
        market_key=market,
        status=status,
        stake_cents=stake,
        odds=Decimal(odds),
        profit_cents=profit,
        settled_at=None if status == "pending" else T0 + timedelta(hours=horas),
    )


def test_una_media_cuenta_como_media_apuesta_y_su_dinero_es_la_mitad() -> None:
    bets = [
        _bet("half_won", 1000, "2.000", 500, market="football.handicap", horas=1),
        _bet("half_lost", 1000, "2.000", -500, market="football.handicap", horas=2),
        _bet("half_won", None, "2.000", None, market="football.handicap", horas=3),
    ]
    total = summarize(bets, initial_cents=10_000).total
    assert (total.won, total.lost, total.void, total.pending) == (1.0, 0.5, 0, 0)
    assert total.hit_rate == pytest.approx(2 / 3)
    assert total.won_expected_by_odds == pytest.approx(0.75)
    assert (total.staked_cents, total.profit_cents, total.roi) == (2000, 0, 0.0)


def test_resumen_cuenta_roi_y_lo_esperable_por_las_cuotas() -> None:
    bets = [
        _bet("won", 1000, "2.000", 1000, horas=1),
        _bet("lost", 1000, "2.000", -1000, horas=2),
        _bet("lost", 2000, "4.000", -2000, horas=3),
        _bet("void", 500, "1.900", 0, horas=4),
        _bet("pending", 700, "1.800", None),
    ]
    s = summarize(bets, initial_cents=100_000)
    t = s.total
    assert (t.bets, t.won, t.lost, t.void, t.pending) == (5, 1, 2, 1, 1)
    assert t.staked_cents == 4000  # solo ganadas y perdidas
    assert t.profit_cents == -2000
    assert t.roi == pytest.approx(-0.5)
    assert t.won_expected_by_odds == pytest.approx(0.5 + 0.5 + 0.25)
    assert s.balance_cents == 98_000
    assert s.open_exposure_cents == 700


def test_resumen_sin_liquidadas_no_inventa_roi() -> None:
    s = summarize([_bet("pending", 700, "1.800", None)], initial_cents=1000)
    assert s.total.roi is None
    assert s.balance_cents == 1000


def test_resumen_por_deporte_y_mercado() -> None:
    bets = [
        _bet("won", 1000, "2.000", 1000, horas=1),
        _bet("lost", 1000, "1.500", -1000, sport="basketball", market="basketball.points", horas=2),
    ]
    s = summarize(bets, initial_cents=10_000)
    grupos = {(g.sport, g.market_key): g for g in s.by_market}
    assert set(grupos) == {("football", "football.corners"), ("basketball", "basketball.points")}
    assert grupos[("basketball", "basketball.points")].profit_cents == -1000
    assert grupos[("football", "football.corners")].roi == pytest.approx(1.0)


def test_evolucion_del_saldo_en_orden_de_liquidacion() -> None:
    bets = [
        _bet("lost", 2000, "2.000", -2000, horas=5),
        _bet("won", 1000, "3.000", 2000, horas=1),
        _bet("pending", 700, "1.800", None),
    ]
    s = summarize(bets, initial_cents=10_000)
    assert [(p.at, p.balance_cents) for p in s.evolution] == [
        (T0 + timedelta(hours=1), 12_000),
        (T0 + timedelta(hours=5), 10_000),
    ]


# ---------- Movimientos (etapas del capital, 2026-12-22) ----------


def test_los_movimientos_cambian_el_saldo_y_no_el_resultado() -> None:
    s = summarize(
        [_bet("lost", 2000, "2.000", -2000, horas=2)],
        initial_cents=10_000,
        movements=[
            Movement(MovementKind.withdrawal, 3000, T0 + timedelta(hours=1)),
            Movement(MovementKind.deposit, 500, T0 + timedelta(hours=3)),
        ],
    )
    assert (s.balance_cents, s.movements_cents, s.total.profit_cents, s.total.roi) == (5500, -2500, -2000, -1.0)
    assert [(p.kind, p.balance_cents) for p in s.evolution] == [
        ("withdrawal", 7000),
        ("bet", 5000),
        ("deposit", 5500),
    ]


def test_un_retiro_no_gasta_el_limite_de_perdida() -> None:
    # Perdio 2.000 de 5.000: caben 3.000, con el saldo en 8.000 o, tras retirar, en 4.000.
    assert max_stake_cents(8000, -2000, 5000, 0, None) == 3000
    assert max_stake_cents(4000, -2000, 5000, 0, None) == 3000


def test_una_recarga_no_amplia_el_limite_de_perdida() -> None:
    assert stop_reason(50_000, -5000, 5000, 0, None, 1) is StopReason.loss_limit



# ---------- Apuestas sin monto (N7, 2026-12-26) ----------


def test_sin_monto_cuenta_para_la_efectividad_y_no_para_el_dinero() -> None:
    s = summarize(
        [
            _bet("won", 1000, "2.000", 1000, horas=1),
            _bet("lost", None, "4.000", None, horas=2),
            _bet("won", None, "2.000", None, horas=3),
            _bet("pending", None, "1.800", None),
        ],
        initial_cents=10_000,
    )
    t = s.total
    assert (t.bets, t.won, t.lost, t.pending) == (4, 2, 1, 1)
    assert t.hit_rate == pytest.approx(2 / 3)
    assert t.won_expected_by_odds == pytest.approx(0.5 + 0.25 + 0.5)
    # El ROI sale solo de la que tiene monto, y dice sobre cuantas es.
    assert (t.staked_bets, t.staked_cents, t.profit_cents, t.roi) == (1, 1000, 1000, 1.0)
    assert (s.balance_cents, s.open_exposure_cents) == (11_000, 0)
    assert [p.balance_cents for p in s.evolution] == [11_000]


def test_la_efectividad_excluye_pendientes_y_devueltas() -> None:
    t = summarize(
        [
            _bet("won", 1000, "2.000", 1000, horas=1),
            _bet("void", 1000, "2.000", 0, horas=2),
            _bet("pending", 1000, "2.000", None),
        ],
        initial_cents=10_000,
    ).total
    assert (t.hit_rate, t.staked_bets) == (1.0, 1)


def test_sin_decididas_no_hay_efectividad() -> None:
    t = summarize([_bet("void", None, "2.000", None, horas=1)], initial_cents=0).total
    assert (t.hit_rate, t.roi, t.staked_bets, t.profit_cents) == (None, None, 0, 0)
