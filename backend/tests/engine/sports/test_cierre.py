"""Los ultimos mercados: handicap asiatico con cuartos, rebotes y asistencias de un equipo,
y juegos por jugador y por set.

Lo que se cuida: una linea de cuarto son dos medias apuestas, en la estimacion y en la
liquidacion, y el valor que calcula la tarjeta es el que deja el dinero.
"""

from __future__ import annotations

from decimal import Decimal

import numpy as np
import pytest

from app.engine.sports.evaluate import VOID, BandThresholds, evaluate_selection
from app.engine.sports.facts import PastGame, team_facts
from app.engine.sports.handicap_backtest import HandicapGame, measure
from app.engine.sports.markets import CATALOG, OWN_BET_ONLY, Period, market, split_line
from app.engine.sports.models.counts import CountModel, FittedCount, FittedLeagueAverage, side_pmf
from app.engine.sports.models.dixon_coles import FittedDixonColes
from app.engine.sports.models.tennis import match_distribution
from app.engine.sports.odds import MarginMethod
from app.engine.sports.performance import Graded, calibration, summarize
from app.engine.sports.periods import team_box
from app.engine.sports.probabilities import EventContext, goal_handicap, probabilities
from app.engine.sports.recommendation import Policy
from app.engine.sports.settlement import EventResult, Settlement, profit_cents, settle

HANDICAP = market("football.handicap")
JUEGOS = market("tennis.games")
JUEGOS_JUGADOR = market("tennis.player_games")
AJUSTE = FittedDixonColes(
    teams=("A", "B"), attack=(0.3, -0.1), defence=(0.1, 0.0), home_advantage=0.25, rho=-0.05,
    known=frozenset({"A", "B"}), max_goals=10,
)  # fmt: skip
_MITAD = {Settlement.half_won: 0.5, Settlement.half_lost: 0.5}


def _marcador(local: int, visita: int) -> EventResult:
    return EventResult("finished", local, visita, {}, (), None)


def _tenis(*sets: tuple[int, int], status: str = "finished", retiro: int | None = None) -> EventResult:
    ganados = (sum(a > b for a, b in sets), sum(b > a for a, b in sets))
    return EventResult(status, *ganados, {}, sets, retiro)


# ---------- Handicap asiatico ----------


def test_solo_el_handicap_y_las_amarillas_del_futbol_van_con_cuartos() -> None:
    assert {k for k, spec in CATALOG.items() if spec.quarter_lines} == {"football.handicap", "football.yellow_cards"}
    assert split_line(-0.75) == (-1.0, -0.5)
    assert split_line(-0.5) == (-0.5,)
    with pytest.raises(ValueError):
        split_line(0.3)


@pytest.mark.parametrize(
    ("linea", "marcador", "local", "visita"),
    [
        # -0,75: medio monto a -0,5 y medio a -1.
        (-0.75, (1, 0), "half_won", "half_lost"),
        (-0.75, (2, 0), "won", "lost"),
        (-0.75, (1, 1), "lost", "won"),
        # -0,25: medio a 0 y medio a -0,5.
        (-0.25, (1, 1), "half_lost", "half_won"),
        (0.25, (0, 0), "half_won", "half_lost"),
        (1.25, (0, 1), "half_won", "half_lost"),
        (-1.0, (1, 0), "void", "void"),
        (-1.5, (2, 0), "won", "lost"),
    ],
)
def test_como_cierra_cada_linea(linea: float, marcador: tuple[int, int], local: str, visita: str) -> None:
    resultado = _marcador(*marcador)
    assert settle(HANDICAP, Period.full, "home", linea, resultado) == Settlement(local)
    # El visitante lleva la linea contraria.
    assert settle(HANDICAP, Period.full, "away", -linea, resultado) == Settlement(visita)


def test_un_total_no_acepta_una_linea_de_cuarto() -> None:
    with pytest.raises(ValueError):
        settle(market("football.goals"), Period.full, "over", 2.25, _marcador(2, 1))


def test_lo_que_deja_una_media_apuesta() -> None:
    assert profit_cents(10_000, Decimal("1.90"), Settlement.half_won) == 4_500
    assert profit_cents(10_000, Decimal("1.90"), Settlement.half_lost) == -5_000
    # Se redondea una vez, al centavo.
    assert profit_cents(101, Decimal("2.00"), Settlement.half_won) == 51
    assert profit_cents(101, Decimal("2.00"), Settlement.half_lost) == -51


@pytest.mark.parametrize("linea", [-1.25, -1.0, -0.75, -0.5, -0.25, 0.0, 0.25, 0.75])
@pytest.mark.parametrize("opcion", ["home", "away"])
def test_el_valor_de_la_tarjeta_es_lo_que_deja_el_dinero(linea: float, opcion: str) -> None:
    """La esperanza exacta, marcador por marcador con la liquidacion, es el `edge`."""
    ctx = EventContext("A", "B", None, {("football.handicap", Period.full): AJUSTE})
    probs = probabilities(HANDICAP, Period.full, linea, ctx)
    assert probs is not None and sum(probs.values()) == pytest.approx(1.0)
    cuotas = {"home": 1.95, "away": 1.95}
    propia = linea if opcion == "home" else -linea
    e = evaluate_selection(
        probs, cuotas, opcion, Policy(0.05, MarginMethod.proportional, None), BandThresholds(), market_key="football.handicap",
        period=Period.full, line=propia,
    )  # fmt: skip
    matriz = AJUSTE.score_matrix("A", "B")
    assert matriz is not None
    esperado = 0.0
    for (local, visita), p in np.ndenumerate(matriz / matriz.sum()):
        cierre = settle(HANDICAP, Period.full, opcion, propia, _marcador(local, visita))
        assert cierre is not None
        esperado += p * profit_cents(1_000_000, Decimal("1.95"), cierre) / 1_000_000
    assert e.edge == pytest.approx(esperado, abs=1e-6)


def test_la_linea_cero_es_el_empate_no_valido() -> None:
    ctx = EventContext("A", "B", None, {(k, Period.full): AJUSTE for k in ("football.handicap", "football.draw_no_bet")})
    cero = probabilities(HANDICAP, Period.full, 0.0, ctx)
    assert cero == pytest.approx(probabilities(market("football.draw_no_bet"), Period.full, None, ctx))


def test_en_las_cuentas_la_media_ganada_es_ganada_y_su_dinero_la_mitad() -> None:
    filas = [
        Graded(n, s, 1.9, 0.5, 0.5, split=True) for n, s in enumerate((Settlement.half_won, Settlement.half_lost, Settlement.won))
    ]
    r = summarize(filas)
    assert (r.won, r.lost, r.void) == (2, 1, 0)
    assert r.profit_units == pytest.approx(0.45 - 0.5 + 0.9)
    # No hay un solo resultado que comparar con una probabilidad.
    assert calibration(filas) == [] and r.compared == 0


def test_el_backtest_pesa_la_parte_que_se_decidio() -> None:
    def juego(n: int, goles: tuple[int, int], linea: float) -> HandicapGame:
        justo = {"home": 0.5, "away": 0.5}
        return HandicapGame(str(n), *goles, linea, {"home": 1.9, "away": 1.9}, {"home": 0.8, "away": 0.2}, justo)

    r = measure([juego(1, (1, 0), -0.75), juego(2, (2, 0), -0.5), juego(3, (1, 0), -1.0)], samples=200)
    assert (r.games, r.decided) == (3, 2)
    # Medio monto en el primero y entero en el segundo, los dos del local.
    assert r.model_log_loss == pytest.approx(-(0.5 + 1) * np.log(0.8) / 2)
    assert r.market_log_loss == pytest.approx(-(0.5 + 1) * np.log(0.5) / 2)
    # Se recomienda el local en los tres: media ganada, ganada y devuelta.
    assert (r.recommendations, r.roi) == (3, pytest.approx((0.45 + 0.9 + 0.0) / 3))
    assert not r.passed


# ---------- Rebotes y asistencias de un equipo ----------


def test_la_suma_del_equipo_no_inventa_datos() -> None:
    jugadores = [
        ("home", 130.0, {"rebounds": 8.0, "assists": 2.0}),
        ("home", 110.0, {"rebounds": 3.0, "assists": 1.0}),
        ("home", 0.0, {"rebounds": None, "assists": None}),
        ("home", None, {"rebounds": 1.0, "assists": 0.0}),
        ("away", 240.0, {"rebounds": 10.0, "assists": None}),
    ]
    # El que no jugo no estorba, y el que solo jugo unos segundos suma su rebote. Al que jugo
    # le faltan las asistencias, y ese dato no va.
    assert team_box(jugadores) == {"rebounds": (12.0, 10.0)}
    assert team_box(jugadores[:2]) == {}


def test_un_detalle_al_que_le_faltan_jugadores_no_es_un_total() -> None:
    # El local suma 205 minutos: falta alguien, y sus rebotes no se cuentan como cero.
    jugadores = [("home", 205.0, {"rebounds": 36.0, "assists": 20.0}), ("away", 240.0, {"rebounds": 44.0, "assists": 25.0})]
    assert team_box(jugadores) == {}


def test_los_rebotes_del_equipo_llegan_mas_alla_de_60() -> None:
    ajuste = FittedCount(("A", "B"), (0.0, 0.0), (0.0, 0.0), np.log(44.0), 0.0, {}, 0.01, frozenset({"A", "B"}), 100)
    spec = market("basketball.team_rebounds")
    ctx = EventContext("A", "B", None, {(spec.key, Period.full): ajuste})
    probs = probabilities(spec, Period.full, 60.5, ctx, side="home")
    assert probs is not None and set(probs) == {"home_over", "home_under"}
    masa = side_pmf(44.0, 0.01, 100)
    assert probs["home_over"] == pytest.approx(masa[61:].sum() / masa.sum())
    assert probs["home_over"] > 0.01
    assert CountModel().max_count == 60


def test_los_rebotes_del_equipo_se_liquidan_con_su_dato() -> None:
    resultado = EventResult("finished", 110, 100, {("home", "full", "rebounds"): 45.0}, (), None)
    spec = market("basketball.team_rebounds")
    assert settle(spec, Period.full, "home_over", 44.5, resultado) is Settlement.won
    assert settle(spec, Period.full, "away_over", 44.5, resultado) is None


# ---------- Juegos del tenis ----------


def test_los_juegos_por_jugador_y_por_set_salen_de_la_misma_cadena() -> None:
    dist = match_distribution(0.66, 0.6, 3)
    for scores in dist.set_games[:2]:
        assert sum(scores.values()) == pytest.approx(1.0)
    esperados = lambda filas: sum((a + b) * p for (a, b), p in filas.items())  # noqa: E731
    partido = sum(n * p for n, p in enumerate(dist.games_total()))
    assert sum(esperados(s) for s in dist.set_games) == pytest.approx(partido)

    local = dist.games_over_under(12.5, "home", None)
    assert local is not None and set(local) == {"home_over", "home_under"}
    assert local["home_over"] == pytest.approx(sum(p for a, fila in enumerate(dist.games) for p in fila if a > 12))
    primero = dist.games_over_under(9.5, None, 1)
    assert primero is not None and sum(primero.values()) == pytest.approx(1.0) and VOID not in primero


def test_un_tercer_set_que_puede_no_jugarse_lleva_devolucion() -> None:
    dist = match_distribution(0.66, 0.6, 3)
    ganador = dist.set_winner(3)
    for lado in (None, "away"):
        tercero = dist.games_over_under(9.5, lado, 3)
        assert tercero is not None and ganador is not None
        assert sum(tercero.values()) == pytest.approx(1.0)
        assert tercero[VOID] == pytest.approx(ganador[VOID])
    assert dist.games_over_under(9.5, None, 4) is None


def test_los_juegos_se_liquidan_por_set_y_por_jugador() -> None:
    partido = _tenis((6, 4), (3, 6), (7, 6))
    assert settle(JUEGOS, Period.set, "over", 9.5, partido, 1) is Settlement.won
    assert settle(JUEGOS, Period.set, "under", 9, partido, 2) is Settlement.void
    assert settle(JUEGOS_JUGADOR, Period.set, "away_over", 5.5, partido, 2) is Settlement.won
    assert settle(JUEGOS_JUGADOR, Period.full, "home_over", 15.5, partido) is Settlement.won
    assert settle(JUEGOS_JUGADOR, Period.full, "away_over", 16, partido) is Settlement.void
    # Un set que no se jugo se devuelve; uno terminado antes del retiro se queda.
    assert settle(JUEGOS, Period.set, "over", 9.5, _tenis((6, 4), (6, 3)), 3) is Settlement.void
    retiro = _tenis((6, 4), status="retired", retiro=2)
    assert settle(JUEGOS, Period.set, "over", 9.5, retiro, 1) is Settlement.won
    assert settle(JUEGOS, Period.set, "over", 9.5, retiro, 2) is Settlement.void
    assert settle(JUEGOS_JUGADOR, Period.full, "home_over", 5.5, retiro) is Settlement.void
    with pytest.raises(ValueError):
        settle(JUEGOS, Period.set, "over", 9.5, partido)


def test_los_juegos_de_un_set_solo_van_con_la_cuota_del_usuario() -> None:
    assert {("tennis.games", Period.set), ("tennis.player_games", Period.set)} <= OWN_BET_ONLY
    assert ("tennis.set_winner", Period.set) not in OWN_BET_ONLY


def test_los_ultimos_partidos_de_un_set_no_cuentan_los_que_no_lo_tuvieron() -> None:
    dos, tres = _tenis((6, 4), (6, 3)), _tenis((6, 4), (3, 6), (7, 5))
    f = team_facts(JUEGOS, Period.set, "over", 10.5, 3, "home", [PastGame(tres, "home")] * 5 + [PastGame(dos, "home")] * 3)
    assert f is not None and (f.games, f.hits, f.voids) == (5, 5, 0)
    media = team_facts(HANDICAP, Period.full, "home", -0.75, None, "home", [PastGame(_marcador(1, 0), "home")] * 5)
    assert media is not None and (media.hits, media.voids) == (5, 0)


def test_la_matriz_de_un_handicap_no_depende_de_su_tamano() -> None:
    matriz = np.outer([0.5, 0.3, 0.2], [0.6, 0.4, 0.0])
    p = goal_handicap(matriz, 0.0)
    assert p["home"] == pytest.approx(0.3 * 0.6 + 0.2 * 1.0)
    assert sum(p.values()) == pytest.approx(1.0)


# ---------- Amarillas con linea de cuarto ----------


@pytest.mark.parametrize(
    ("linea", "tarjetas", "mas", "menos"),
    [
        # 2,25: medio monto a 2 y medio a 2,5.
        (2.25, 1, "lost", "won"),
        (2.25, 2, "half_lost", "half_won"),
        (2.25, 3, "won", "lost"),
        # 2,75: medio monto a 2,5 y medio a 3.
        (2.75, 2, "lost", "won"),
        (2.75, 3, "half_won", "half_lost"),
        (2.75, 4, "won", "lost"),
    ],
)
def test_amarillas_con_linea_de_cuarto(linea: float, tarjetas: int, mas: str, menos: str) -> None:
    stats = {("home", "full", "yellow_cards"): 1.0, ("away", "full", "yellow_cards"): float(tarjetas - 1)}
    r = EventResult("finished", 1, 0, stats, (), None)
    spec = market("football.yellow_cards")
    assert [settle(spec, Period.full, o, linea, r).value for o in ("over", "under")] == [mas, menos]


@pytest.mark.parametrize("linea", [0.25, 2.25, 2.75, 3.25])
def test_la_estimacion_de_un_cuarto_es_lo_que_se_espera_cobrar(linea: float) -> None:
    """Lo que dice la estimacion tiene que ser lo mismo que paga la liquidacion, tarjeta a tarjeta."""
    dist = (0.05, 0.15, 0.25, 0.25, 0.15, 0.10, 0.05)

    class Fijo(FittedLeagueAverage):
        def __init__(self) -> None:
            pass

        def total_distribution(self, home, away, referee):
            return dist

    spec = market("football.yellow_cards")
    ctx = EventContext("A", "B", None, {(spec.key, Period.full): Fijo()})
    probs = probabilities(spec, Period.full, linea, ctx)
    assert probs is not None and sum(probs.values()) == pytest.approx(1)
    cuota = Decimal("1.90")
    for opcion in ("over", "under"):
        cobrado = 0.0
        for n, p in enumerate(dist):
            stats = {("home", "full", "yellow_cards"): 0.0, ("away", "full", "yellow_cards"): float(n)}
            cierre = settle(spec, Period.full, opcion, linea, EventResult("finished", 0, 0, stats, (), None))
            assert cierre is not None
            cobrado += p * profit_cents(10_000, cuota, cierre) / 10_000
        assert probs[opcion] * float(cuota) + probs["void"] - 1 == pytest.approx(cobrado)
