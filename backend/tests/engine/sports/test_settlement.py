"""Tests de la liquidacion de deportes (Fase 6, tarea 2).

Una regla por test. Las que importan para el cliente: un partido aplazado o un
retiro en el tenis anulan (devolucion), una linea entera exacta es devolucion,
y un dato que falta deja la apuesta sin liquidar en vez de inventarla.
"""

from decimal import Decimal

import pytest

from app.engine.sports.markets import Period, market
from app.engine.sports.settlement import EventResult, Settlement, profit_cents, settle


def _futbol(**stats: float) -> EventResult:
    """Un partido de futbol terminado; `stats` como `home_full_corners=6`."""
    claves = {}
    for nombre, valor in stats.items():
        lado, resto = nombre.split("_", 1)
        if resto.startswith("first_half_"):
            periodo, dato = "first_half", resto.removeprefix("first_half_")
        else:
            periodo, dato = resto.split("_", 1)
        claves[(lado, periodo, dato)] = valor
    return EventResult(
        status="finished", home_score=1, away_score=1, stats=claves, sets=(), retired_in_set=None
    )


def _baloncesto(local: int, visitante: int, status: str = "finished") -> EventResult:
    return EventResult(
        status=status,
        home_score=local,
        away_score=visitante,
        stats={},
        sets=(),
        retired_in_set=None,
    )


def _tenis(
    sets: tuple[tuple[int, int], ...],
    sets_ganados: tuple[int, int] | None = None,
    status: str = "finished",
    retired_in_set: int | None = None,
) -> EventResult:
    local, visitante = sets_ganados if sets_ganados else (None, None)
    return EventResult(
        status=status,
        home_score=local,
        away_score=visitante,
        stats={},
        sets=sets,
        retired_in_set=retired_in_set,
    )


# ---------- Totales y lineas ----------


def test_mas_de_9_5_corners_con_10_gana() -> None:
    r = _futbol(home_full_corners=6, away_full_corners=4)
    assert settle(market("football.corners"), Period.full, "over", 9.5, r) is Settlement.won
    assert settle(market("football.corners"), Period.full, "under", 9.5, r) is Settlement.lost


def test_total_entero_exacto_es_devolucion() -> None:
    r = _futbol(home_full_corners=6, away_full_corners=4)
    assert settle(market("football.corners"), Period.full, "over", 10, r) is Settlement.void
    assert settle(market("football.corners"), Period.full, "under", 10, r) is Settlement.void


def test_faltas_del_primer_tiempo() -> None:
    r = _futbol(home_first_half_fouls=7, away_first_half_fouls=6)
    assert settle(market("football.fouls"), Period.first_half, "under", 13.5, r) is Settlement.won


def test_faltas_del_primer_tiempo_sin_dato_no_se_liquida() -> None:
    r = _futbol(home_full_fouls=12, away_full_fouls=10)
    assert settle(market("football.fouls"), Period.first_half, "over", 10.5, r) is None


def test_un_solo_lado_sin_dato_tampoco_se_liquida() -> None:
    r = _futbol(home_full_corners=6)
    assert settle(market("football.corners"), Period.full, "over", 3.5, r) is None


def test_goles_del_partido_salen_del_marcador() -> None:
    r = EventResult(
        status="finished", home_score=2, away_score=1, stats={}, sets=(), retired_in_set=None
    )
    assert settle(market("football.goals"), Period.full, "over", 2.5, r) is Settlement.won


def test_puntos_de_un_equipo() -> None:
    r = _baloncesto(110, 98)
    spec = market("basketball.team_points")
    assert settle(spec, Period.full, "home_over", 105.5, r) is Settlement.won
    assert settle(spec, Period.full, "away_over", 105.5, r) is Settlement.lost
    assert settle(spec, Period.full, "away_under", 98, r) is Settlement.void


# ---------- Ganador y handicap ----------


def test_ganador_del_baloncesto_incluye_la_prorroga() -> None:
    # El marcador final ya trae la prorroga: el `full` del baloncesto la incluye.
    r = _baloncesto(121, 118)
    assert settle(market("basketball.winner"), Period.full, "home", None, r) is Settlement.won
    assert settle(market("basketball.winner"), Period.full, "away", None, r) is Settlement.lost


def test_handicap_menos_3_con_diferencia_exacta_de_3_es_devolucion() -> None:
    r = _baloncesto(100, 97)
    spec = market("basketball.handicap")
    assert settle(spec, Period.full, "home", -3, r) is Settlement.void
    assert settle(spec, Period.full, "away", 3, r) is Settlement.void


def test_handicap_con_medio_punto() -> None:
    r = _baloncesto(100, 97)
    spec = market("basketball.handicap")
    assert settle(spec, Period.full, "home", -2.5, r) is Settlement.won
    assert settle(spec, Period.full, "away", 2.5, r) is Settlement.lost
    assert settle(spec, Period.full, "away", 3.5, r) is Settlement.won


def test_total_de_juegos_y_handicap_del_tenis() -> None:
    r = _tenis(((6, 4), (3, 6), (7, 6)), sets_ganados=(2, 1))
    # Juegos: 16 del local y 16 del visitante.
    assert settle(market("tennis.games"), Period.full, "over", 31.5, r) is Settlement.won
    assert settle(market("tennis.games"), Period.full, "under", 32, r) is Settlement.void
    assert settle(market("tennis.games_handicap"), Period.full, "home", -1.5, r) is Settlement.lost


def test_ganador_del_tenis_por_sets() -> None:
    r = _tenis(((6, 4), (3, 6), (7, 6)), sets_ganados=(2, 1))
    assert settle(market("tennis.winner"), Period.full, "home", None, r) is Settlement.won


def test_ganador_de_un_set() -> None:
    r = _tenis(((6, 4), (3, 6)), sets_ganados=(2, 0))
    spec = market("tennis.set_winner")
    assert settle(spec, Period.set, "home", None, r, set_number=1) is Settlement.won
    assert settle(spec, Period.set, "home", None, r, set_number=2) is Settlement.lost


def test_set_que_no_se_jugo_es_devolucion() -> None:
    r = _tenis(((6, 4), (6, 3)), sets_ganados=(2, 0))
    spec = market("tennis.set_winner")
    assert settle(spec, Period.set, "away", None, r, set_number=3) is Settlement.void


# ---------- Partido que no se jugo o no termino ----------


@pytest.mark.parametrize("estado", ["postponed", "cancelled", "abandoned"])
def test_partido_aplazado_es_devolucion(estado: str) -> None:
    r = _baloncesto(0, 0, status=estado)
    assert settle(market("basketball.winner"), Period.full, "home", None, r) is Settlement.void
    assert settle(market("basketball.points"), Period.full, "over", 200.5, r) is Settlement.void


@pytest.mark.parametrize("estado", ["scheduled", "live"])
def test_partido_sin_terminar_no_se_liquida(estado: str) -> None:
    r = _baloncesto(50, 48, status=estado)
    assert settle(market("basketball.winner"), Period.full, "home", None, r) is None


def test_retiro_en_tenis_anula_el_ganador() -> None:
    r = _tenis(((6, 4), (2, 1)), sets_ganados=(1, 0), status="retired", retired_in_set=2)
    assert settle(market("tennis.winner"), Period.full, "home", None, r) is Settlement.void
    assert settle(market("tennis.games"), Period.full, "over", 10.5, r) is Settlement.void
    assert settle(market("tennis.games_handicap"), Period.full, "home", -1.5, r) is Settlement.void


def test_retiro_en_tenis_respeta_el_set_ya_terminado() -> None:
    r = _tenis(((6, 4), (2, 1)), sets_ganados=(1, 0), status="retired", retired_in_set=2)
    spec = market("tennis.set_winner")
    assert settle(spec, Period.set, "home", None, r, set_number=1) is Settlement.won
    assert settle(spec, Period.set, "away", None, r, set_number=1) is Settlement.lost
    # El set del retiro no termino: se anula.
    assert settle(spec, Period.set, "home", None, r, set_number=2) is Settlement.void


# ---------- Errores de uso ----------


def test_un_total_sin_linea_es_un_error() -> None:
    r = _futbol(home_full_corners=6, away_full_corners=4)
    with pytest.raises(ValueError, match="linea"):
        settle(market("football.corners"), Period.full, "over", None, r)


def test_una_seleccion_que_no_es_del_mercado_es_un_error() -> None:
    r = _baloncesto(100, 97)
    with pytest.raises(ValueError, match="draw"):
        settle(market("basketball.winner"), Period.full, "draw", None, r)


def test_un_periodo_que_no_es_del_mercado_es_un_error() -> None:
    r = _baloncesto(100, 97)
    with pytest.raises(ValueError, match="first_half"):
        settle(market("basketball.winner"), Period.first_half, "home", None, r)


def test_el_ganador_de_set_pide_el_numero_de_set() -> None:
    r = _tenis(((6, 4),), sets_ganados=(1, 0))
    with pytest.raises(ValueError, match="set"):
        settle(market("tennis.set_winner"), Period.set, "home", None, r)


# ---------- Ganancia ----------


def test_ganancia_redondea_al_centavo() -> None:
    assert profit_cents(1000, Decimal("1.855"), Settlement.won) == 855


def test_ganancia_redondea_la_mitad_hacia_arriba() -> None:
    # 333 * 0.855 = 284.715 -> 285
    assert profit_cents(333, Decimal("1.855"), Settlement.won) == 285


def test_perdida_y_devolucion() -> None:
    assert profit_cents(1000, Decimal("2.10"), Settlement.lost) == -1000
    assert profit_cents(1000, Decimal("2.10"), Settlement.void) == 0


# ---------- Revision final: datos parciales del tenis, Decimal y suspendido ----------


def test_ganador_de_set_sin_datos_por_set_no_se_liquida() -> None:
    # El proveedor dio el marcador final pero todavia no los juegos de cada set.
    r = _tenis((), sets_ganados=(2, 1))
    spec = market("tennis.set_winner")
    assert settle(spec, Period.set, "home", None, r, set_number=1) is None


def test_ganador_de_set_del_retiro_sin_datos_por_set_no_se_liquida() -> None:
    r = _tenis((), sets_ganados=(1, 0), status="retired", retired_in_set=2)
    spec = market("tennis.set_winner")
    assert settle(spec, Period.set, "home", None, r, set_number=1) is None


def test_un_set_que_falta_en_los_datos_pero_se_jugo_no_se_liquida() -> None:
    # 2-1 en sets: se jugaron tres, pero el proveedor solo mando dos.
    r = _tenis(((6, 4), (3, 6)), sets_ganados=(2, 1))
    spec = market("tennis.set_winner")
    assert settle(spec, Period.set, "home", None, r, set_number=3) is None


def test_juegos_del_tenis_con_sets_incompletos_no_se_liquidan() -> None:
    r = _tenis(((6, 4), (3, 6)), sets_ganados=(2, 1))
    assert settle(market("tennis.games"), Period.full, "under", 20.5, r) is None
    assert settle(market("tennis.games_handicap"), Period.full, "home", -1.5, r) is None


def test_juegos_del_tenis_sin_marcador_de_sets_no_se_liquidan() -> None:
    r = _tenis(((6, 4), (6, 3)))
    assert settle(market("tennis.games"), Period.full, "over", 18.5, r) is None


def test_la_linea_puede_llegar_como_decimal() -> None:
    # Asi la entrega la base (`Numeric(6, 1)`).
    r = _baloncesto(100, 97)
    spec = market("basketball.handicap")
    assert settle(spec, Period.full, "home", Decimal("-3.0"), r) is Settlement.void
    assert settle(spec, Period.full, "away", Decimal("3.5"), r) is Settlement.won
    total = market("basketball.points")
    assert settle(total, Period.full, "over", Decimal("196.5"), r) is Settlement.won


def test_partido_suspendido_es_devolucion() -> None:
    r = _baloncesto(40, 38, status="suspended")
    assert settle(market("basketball.winner"), Period.full, "home", None, r) is Settlement.void


# ---------- Mercados de jugador (NBA) ----------


def _con_jugadores(
    jugadores: dict[str, dict[str, float]] | None, status: str = "finished"
) -> EventResult:
    return EventResult(
        status=status,
        home_score=110,
        away_score=100,
        stats={},
        sets=(),
        retired_in_set=None,
        players=jugadores,
    )


def test_puntos_del_jugador_mas_y_menos() -> None:
    r = _con_jugadores({"p1": {"minutes": 34, "points": 25, "rebounds": 7, "assists": 5}})
    spec = market("basketball.player_points")
    assert settle(spec, Period.full, "over", 24.5, r, player="p1") is Settlement.won
    assert settle(spec, Period.full, "under", 24.5, r, player="p1") is Settlement.lost


def test_la_combinacion_suma_los_tres_datos() -> None:
    r = _con_jugadores({"p1": {"minutes": 34, "points": 25, "rebounds": 7, "assists": 5}})
    spec = market("basketball.player_pra")
    assert settle(spec, Period.full, "over", 37.5, r, player="p1") is Settlement.lost
    assert settle(spec, Period.full, "under", 37.5, r, player="p1") is Settlement.won
    assert settle(market("basketball.player_rebounds_assists"), Period.full, "over", 12, r, player="p1") is (
        Settlement.void
    )


def test_jugador_que_no_jugo_es_devolucion() -> None:
    r = _con_jugadores({"p1": {"minutes": 0, "points": 0, "rebounds": 0, "assists": 0}})
    spec = market("basketball.player_points")
    assert settle(spec, Period.full, "over", 10.5, r, player="p1") is Settlement.void
    assert settle(spec, Period.full, "over", 10.5, r, player="p2") is Settlement.void


def test_sin_el_detalle_de_jugadores_queda_pendiente() -> None:
    spec = market("basketball.player_points")
    assert settle(spec, Period.full, "over", 10.5, _con_jugadores(None), player="p1") is None
    falta = _con_jugadores({"p1": {"minutes": 30, "points": 12}})
    assert settle(market("basketball.player_pra"), Period.full, "over", 10.5, falta, player="p1") is None


def test_partido_aplazado_devuelve_tambien_lo_del_jugador() -> None:
    spec = market("basketball.player_points")
    assert settle(spec, Period.full, "over", 10.5, _con_jugadores(None, "postponed"), player="p1") is (
        Settlement.void
    )


def test_mercado_de_jugador_sin_jugador_es_un_error_de_uso() -> None:
    r = _con_jugadores({})
    with pytest.raises(ValueError, match="jugador"):
        settle(market("basketball.player_points"), Period.full, "over", 10.5, r)
    with pytest.raises(ValueError, match="jugador"):
        settle(market("basketball.points"), Period.full, "over", 210.5, _baloncesto(110, 100), player="p1")


def test_sin_minutos_del_proveedor_se_liquida_con_los_datos() -> None:
    r = _con_jugadores({"p1": {"points": 12, "rebounds": 3, "assists": 1}})
    assert settle(market("basketball.player_points"), Period.full, "over", 10.5, r, player="p1") is Settlement.won
