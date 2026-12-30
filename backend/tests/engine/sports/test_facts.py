"""Los datos que acompanian a una opcion: promedios y en cuantos partidos se cumplio."""

from app.engine.sports.facts import (
    LAST_GAMES,
    Averages,
    PastGame,
    RefereeFacts,
    player_facts,
    referee_facts,
    team_facts,
)
from app.engine.sports.markets import Period, market
from app.engine.sports.settlement import EventResult


def _corners(own: float | None, rival: float | None, side: str) -> PastGame:
    otro = "away" if side == "home" else "home"
    stats = {(s, "full", "corners"): v for s, v in ((side, own), (otro, rival)) if v is not None}
    return PastGame(EventResult("finished", 1, 1, stats, (), None), side)


def _puntos(own: int, rival: int, side: str) -> PastGame:
    home, away = (own, rival) if side == "home" else (rival, own)
    return PastGame(EventResult("finished", home, away, {}, (), None), side)


def _facts(clave: str, opcion: str, linea: float | None, side: str, games: list[PastGame], set_number=None):
    spec = market(clave)
    return team_facts(spec, spec.periods[0], opcion, linea, set_number, side, games)


def test_un_total_cuenta_promedios_local_y_devoluciones() -> None:
    games = [
        _corners(6, 5, "home"), _corners(4, 3, "away"), _corners(5, 5, "home"), _corners(2, 1, "away"),
        _corners(7, 5, "home"),
    ]  # fmt: skip
    f = _facts("football.corners", "over", 10, "home", games)
    assert f is not None
    # 11 y 12 pasan de 10; el 5-5 cae justo en la linea.
    assert (f.games, f.hits, f.voids, f.as_rival) == (5, 2, 1, False)
    assert f.averages == Averages(5, 4.8, 3.8)
    assert f.venue == Averages(3, 6.0, 5.0)
    # De visitante solo jugo dos: no hay promedio aparte.
    visita = _facts("football.corners", "over", 10, "away", games)
    assert visita is not None and visita.venue is None


def test_solo_los_ultimos_y_un_dato_que_falta_no_es_un_cero() -> None:
    games = [_corners(None, 4, "home")] + [_corners(6, 6, "home")] * LAST_GAMES + [_corners(0, 0, "home")] * 5
    f = _facts("football.corners", "over", 9.5, "home", games)
    assert f is not None and (f.games, f.hits) == (LAST_GAMES, LAST_GAMES)
    assert f.averages == Averages(LAST_GAMES, 6.0, 6.0)


def test_con_pocos_partidos_no_dice_nada() -> None:
    assert _facts("football.corners", "over", 9.5, "home", [_corners(6, 6, "home")] * 4) is None


def test_los_mercados_de_lado_se_cuentan_desde_el_rival_para_el_otro_equipo() -> None:
    # Gano por 10, por 2, perdio por 5, gano por 8 y perdio por 1; alternando de lado.
    games = [
        _puntos(110, 100, "home"), _puntos(102, 100, "away"), _puntos(95, 100, "home"), _puntos(108, 100, "away"),
        _puntos(99, 100, "home"),
    ]  # fmt: skip

    def cuenta(clave: str, opcion: str, linea: float | None, side: str) -> tuple[int, bool]:
        f = _facts(clave, opcion, linea, side, games)
        assert f is not None
        return f.hits, f.as_rival

    # El equipo es hoy el visitante: la opcion a su favor es `away`, haya jugado donde haya jugado.
    assert cuenta("basketball.winner", "away", None, "away") == (3, False)
    assert cuenta("basketball.winner", "home", None, "away") == (2, True)
    # -5,5 para el: cubre con +10 y +8. Para su rival, -0,5 es ganarle: dos veces.
    assert cuenta("basketball.handicap", "away", -5.5, "away") == (2, False)
    assert cuenta("basketball.handicap", "home", -0.5, "away") == (2, True)
    # Sus puntos por encima de 100,5: 110, 102 y 108. Los del rival, nunca.
    assert cuenta("basketball.team_points", "away_over", 100.5, "away") == (3, False)
    assert cuenta("basketball.team_points", "home_over", 100.5, "away") == (0, True)
    assert cuenta("basketball.team_points", "home_under", 100.5, "away") == (5, True)


def test_un_set_que_no_se_jugo_no_cuenta() -> None:
    dos = PastGame(EventResult("finished", 2, 0, {}, ((6, 4), (6, 3)), None), "home")
    tres = PastGame(EventResult("finished", 1, 2, {}, ((6, 4), (3, 6), (2, 6)), None), "home")
    f = _facts("tennis.set_winner", "home", None, "home", [dos] * 3 + [tres] * 5, set_number=3)
    assert f is not None and (f.games, f.hits, f.voids, f.averages) == (5, 0, 0, None)


def test_el_jugador_cuenta_solo_lo_que_jugo() -> None:
    def partido(minutos: float, puntos: float | None) -> EventResult:
        box = {"minutes": minutos} | ({} if puntos is None else {"points": puntos})
        return EventResult("finished", 100, 90, {}, (), None, players={"p": box})

    results = [partido(30, 20), partido(0, 0), partido(34, None), partido(32, 25)] + [partido(34, 30)] * 3
    f = player_facts(market("basketball.player_points"), "over", 25, "p", results)
    assert f is not None
    assert (f.games, f.hits, f.voids, f.average, f.minutes) == (5, 3, 1, 27.0, 32.8)
    assert player_facts(market("basketball.player_points"), "over", 25, "otro", results) is None


def test_period_del_primer_tiempo_usa_su_dato() -> None:
    game = PastGame(
        EventResult("finished", 3, 3, {("home", "first_half", "goals"): 1, ("away", "first_half", "goals"): 0}, (), None),
        "home",
    )
    f = team_facts(market("football.goals"), Period.first_half, "under", 1.5, None, "home", [game] * 5)
    assert f is not None and f.hits == 5 and f.averages == Averages(5, 1.0, 0.0)


def _faltas(*totales: int | None) -> list[EventResult]:
    """Partidos de un arbitro, con las faltas de los dos equipos; None, sin el dato."""
    return [
        EventResult("finished", 1, 1, {} if t is None else {("home", "full", "fouls"): t - 5, ("away", "full", "fouls"): 5}, (), None)
        for t in totales
    ]


def test_el_promedio_del_arbitro_pide_cinco_partidos() -> None:
    faltas, equipo = market("football.fouls"), market("football.team_fouls")
    assert referee_facts(faltas, Period.full, "A. Rojas", _faltas(20, 22, 24, 26)) == RefereeFacts("A. Rojas", 4, None)
    # Uno sin el dato no cuenta, ni como un cero. Los totales son del partido, tambien en el mercado de un equipo.
    for spec in (faltas, equipo):
        assert referee_facts(spec, Period.full, "A. Rojas", _faltas(20, None, 22, 24, 26, 28)) == RefereeFacts("A. Rojas", 5, 24.0)
    muchos = referee_facts(faltas, Period.full, "A. Rojas", _faltas(*[30] * LAST_GAMES, *[10] * 5))
    assert muchos == RefereeFacts("A. Rojas", LAST_GAMES, 30.0)


def test_sin_arbitro_confirmado_no_hay_promedio_y_en_otros_mercados_no_va() -> None:
    assert referee_facts(market("football.fouls"), Period.full, None, _faltas(*[20] * 6)) == RefereeFacts(None, 0, None)
    assert referee_facts(market("football.yellow_cards"), Period.full, None, []) is not None
    for clave in ("football.goals", "football.corners", "football.result", "basketball.points"):
        assert referee_facts(market(clave), Period.full, "A. Rojas", _faltas(*[20] * 6)) is None
