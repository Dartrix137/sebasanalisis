"""Tests del adaptador de API-Basketball (api-sports.io, v1), sobre un transporte HTTP simulado.

Las respuestas tienen la forma de las que dio la API con la llave el
2026-12-10 (`/games`, `/leagues`, `/odds`), recortadas. Ningun test sale a la red.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

import httpx
import pytest

from app.core.config import get_settings
from app.engine.sports.markets import Period, Sport
from app.sports_data import get_provider
from app.sports_data.apisports_basketball import ApiSportsBasketball
from app.sports_data.base import SportsProviderError

LLAVE = "llave-solo-para-tests"
AHORA = datetime(2026, 12, 10, 18, 30, tzinfo=UTC)


@pytest.fixture(autouse=True)
def _ajustes_limpios() -> Any:
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _envelope(get: str, response: Any, *, errors: Any = None) -> dict[str, Any]:
    # El baloncesto responde `paging` en null (comprobado con la llave).
    return {
        "get": get,
        "parameters": {},
        "errors": [] if errors is None else errors,
        "results": len(response) if isinstance(response, list) else 1,
        "paging": None,
        "response": response,
    }


def _cuartos(q: tuple[int | None, int | None, int | None, int | None], ot: int | None, total: int | None) -> dict[str, Any]:
    return {
        "quarter_1": q[0], "quarter_2": q[1], "quarter_3": q[2], "quarter_4": q[3],
        "over_time": ot, "total": total,
    }  # fmt: skip


def _game(
    game_id: int = 535639,
    short: str = "FT",
    season: str | int = "2026-2027",
    league_id: int = 12,
    home: dict[str, Any] | None = None,
    away: dict[str, Any] | None = None,
) -> dict[str, Any]:
    vacio = _cuartos((None, None, None, None), None, None)
    return {
        "id": game_id,
        "date": "2026-12-11T00:00:00+00:00",
        "time": "00:00",
        "timestamp": 1796947200,
        "timezone": "UTC",
        "stage": None,
        "week": None,
        "venue": "Spectrum Center",
        "status": {"long": "x", "short": short, "timer": None},
        "league": {"id": league_id, "name": "NBA", "type": "League", "season": season},
        "country": {"id": 5, "name": "USA", "code": "US"},
        "teams": {
            "home": {"id": 135, "name": "Charlotte Hornets"},
            "away": {"id": 151, "name": "New York Knicks"},
        },
        "scores": {"home": home or vacio, "away": away or vacio},
    }


TERMINADO_LOCAL = _cuartos((32, 25, 23, 23), 6, 109)
TERMINADO_VISITANTE = _cuartos((29, 27, 22, 25), 8, 111)


class Api:
    """API-Basketball simulada: rutas -> funcion que arma la respuesta."""

    def __init__(self) -> None:
        self.routes: dict[str, Callable[[httpx.Request], httpx.Response]] = {}
        self.calls: list[httpx.Request] = []

    def json(self, path: str, body: Any, status: int = 200, headers: dict[str, str] | None = None) -> None:
        self.routes[path] = lambda _r: httpx.Response(status, json=body, headers=headers)

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request)
        if request.headers.get("x-apisports-key") != LLAVE:
            return httpx.Response(200, json=_envelope(request.url.path, [], errors={"token": "x"}))
        route = self.routes.get(request.url.path)
        if route is None:
            return httpx.Response(404)
        return route(request)


def _provider(api: Api, sleeps: list[float] | None = None) -> ApiSportsBasketball:
    registro = sleeps if sleeps is not None else []
    return ApiSportsBasketball(
        api_key=LLAVE, transport=httpx.MockTransport(api.handler), sleep=registro.append, clock=lambda: AHORA
    )


# --------------------------------------------------------------------------
# Estados
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("short", "status"),
    [
        ("NS", "scheduled"),
        ("Q1", "live"),
        ("Q2", "live"),
        ("Q3", "live"),
        ("Q4", "live"),
        ("OT", "live"),
        ("BT", "live"),
        ("HT", "live"),
        ("FT", "finished"),
        ("AOT", "finished"),
        ("POST", "postponed"),
        ("CANC", "cancelled"),
        ("SUSP", "suspended"),
        ("AWD", "cancelled"),
        ("ABD", "abandoned"),
    ],
)
def test_traduce_estado(short: str, status: str) -> None:
    api = Api()
    api.json("/games", _envelope("games", [_game(short=short)]))
    assert _provider(api).result("535639").status == status


def test_estado_desconocido_es_un_error_y_no_se_adivina() -> None:
    api = Api()
    api.json("/games", _envelope("games", [_game(short="XYZ")]))
    with pytest.raises(SportsProviderError):
        _provider(api).result("535639")


# --------------------------------------------------------------------------
# Resultado
# --------------------------------------------------------------------------


def test_resultado_con_prorroga_trae_el_total_y_la_primera_mitad_en_una_consulta() -> None:
    api = Api()
    api.json("/games", _envelope("games", [_game(short="AOT", home=TERMINADO_LOCAL, away=TERMINADO_VISITANTE)]))
    evento = _provider(api).result("535639")
    assert (evento.provider_ref, evento.competition_ref, evento.season) == ("535639", "12", "2026-2027")
    assert (evento.home_ref, evento.home_name, evento.away_ref, evento.away_name) == (
        "135", "Charlotte Hornets", "151", "New York Knicks",
    )  # fmt: skip
    assert evento.starts_at == datetime(2026, 12, 11, 0, 0, tzinfo=UTC)
    # El total del partido incluye la prorroga, como lo liquida `settlement`.
    assert (evento.home_score, evento.away_score) == (109, 111)
    stats = {(s.side, s.period, s.stat): s.value for s in evento.stats}
    assert stats == {
        ("home", Period.full, "points"): Decimal(109),
        ("away", Period.full, "points"): Decimal(111),
        ("home", Period.first_half, "points"): Decimal(57),
        ("away", Period.first_half, "points"): Decimal(56),
    }
    assert [(c.url.path, dict(c.url.params)) for c in api.calls] == [("/games", {"id": "535639", "timezone": "UTC"})]


def _periodos(home: dict[str, Any], away: dict[str, Any], short: str = "FT") -> dict[str, object] | None:
    api = Api()
    api.json("/games", _envelope("games", [_game(short=short, home=home, away=away)]))
    return _provider(api).result("535639").periods_json


def test_guarda_los_puntos_de_cada_cuarto_y_de_la_prorroga() -> None:
    assert _periodos(TERMINADO_LOCAL, TERMINADO_VISITANTE, "AOT") == {
        "quarters": [[32, 29], [25, 27], [23, 22], [23, 25]],
        "halves": [[57, 56], [46, 47]],
        "over_time": [6, 8],
    }


def test_un_partido_por_mitades_no_inventa_cuartos_en_cero() -> None:
    """La NCAA juega dos mitades: llegan en los cuartos 2 y 4, con los otros en cero."""
    assert _periodos(_cuartos((0, 35, 0, 37), None, 72), _cuartos((0, 31, 0, 43), None, 74)) == {
        "halves": [[35, 31], [37, 43]]
    }


def test_sin_un_cuarto_o_si_no_suman_el_total_no_se_guarda_ninguno() -> None:
    assert _periodos(_cuartos((32, None, 23, 23), None, 103), TERMINADO_VISITANTE) is None
    assert _periodos(_cuartos((32, 25, 23, 23), None, 109), _cuartos((20, 20, 20, 20), None, 80)) is None
    vacio = _cuartos((None, None, None, None), None, None)
    assert _periodos(vacio, vacio, "NS") is None


def test_temporada_de_un_solo_anio_llega_como_texto() -> None:
    api = Api()
    api.json("/games", _envelope("games", [_game(season=2026, league_id=20)]))
    evento = _provider(api).result("535639")
    assert (evento.competition_ref, evento.season) == ("20", "2026")


def test_sin_terminar_no_hay_marcador_ni_estadisticas() -> None:
    api = Api()
    parcial = _cuartos((30, None, None, None), None, 30)
    api.json("/games", _envelope("games", [_game(short="Q2", home=parcial, away=parcial)]))
    evento = _provider(api).result("535639")
    assert (evento.home_score, evento.away_score) == (None, None)
    assert evento.stats == ()


def test_sin_un_cuarto_de_la_primera_mitad_no_inventa_ceros() -> None:
    api = Api()
    sin_q2 = _cuartos((32, None, 23, 23), None, 103)
    api.json("/games", _envelope("games", [_game(home=sin_q2, away=TERMINADO_VISITANTE)]))
    evento = _provider(api).result("535639")
    stats = {(s.side, s.period, s.stat) for s in evento.stats}
    assert ("home", Period.first_half, "points") not in stats
    assert ("away", Period.first_half, "points") in stats
    assert evento.home_score == 103


def test_partido_que_no_existe_es_un_error() -> None:
    api = Api()
    api.json("/games", _envelope("games", []))
    with pytest.raises(SportsProviderError):
        _provider(api).result("1")


def test_partido_con_el_mismo_equipo_a_los_dos_lados_es_un_error() -> None:
    api = Api()
    juego = _game()
    juego["teams"]["away"] = dict(juego["teams"]["home"])
    api.json("/games", _envelope("games", [juego]))
    with pytest.raises(SportsProviderError):
        _provider(api).result("535639")


# --------------------------------------------------------------------------
# Calendario y ligas
# --------------------------------------------------------------------------


def test_calendario_pide_un_dia_de_todas_las_ligas_en_utc_y_salta_lo_mal_formado() -> None:
    api = Api()
    roto = _game(game_id=2, short="XYZ")
    api.json("/games", _envelope("games", [_game(), roto]))
    eventos = _provider(api).fixtures(date(2026, 12, 11))
    assert [e.provider_ref for e in eventos] == ["535639"]
    assert dict(api.calls[0].url.params) == {"date": "2026-12-11", "timezone": "UTC"}


def _liga(league_id: int, name: str, seasons: list[tuple[str | int, str, str]]) -> dict[str, Any]:
    return {
        "id": league_id,
        "name": name,
        "type": "League",
        "country": {"id": 5, "name": "USA", "code": "US"},
        "seasons": [{"season": s, "start": a, "end": b, "coverage": {}} for s, a, b in seasons],
    }


def test_ligas_con_la_temporada_en_curso() -> None:
    api = Api()
    api.json(
        "/leagues",
        _envelope(
            "leagues",
            [
                _liga(12, "NBA", [("2025-2026", "2025-10-02", "2026-06-14"), ("2026-2027", "2026-10-03", "2027-04-12")]),
                # Entre temporadas: queda la ultima que empezo.
                _liga(40, "Liga de verano", [(2025, "2025-06-01", "2025-08-30"), (2026, "2026-06-01", "2026-08-30")]),
                # Ninguna empezo todavia: no hay temporada que ingestar.
                _liga(41, "Liga nueva", [(2027, "2027-01-10", "2027-03-30")]),
                _liga(42, "Sin temporadas", []),
            ],
        ),
    )
    ligas = _provider(api).competitions(Sport.basketball)
    assert [(c.provider_ref, c.name, c.country, c.season, c.sport) for c in ligas] == [
        ("12", "NBA", "USA", "2026-2027", Sport.basketball),
        ("40", "Liga de verano", "USA", "2026", Sport.basketball),
    ]


def test_ligas_de_otro_deporte_no_se_piden() -> None:
    api = Api()
    with pytest.raises(ValueError):
        _provider(api).competitions(Sport.football)
    assert api.calls == []


# --------------------------------------------------------------------------
# Cuotas
# --------------------------------------------------------------------------


def _bet(bet_id: int, name: str, values: list[tuple[str, str]]) -> dict[str, Any]:
    return {"id": bet_id, "name": name, "values": [{"value": v, "odd": o} for v, o in values]}


def _cuotas(bets: list[dict[str, Any]], book: str = "Pinnacle") -> dict[str, Any]:
    # Sin `update`: el baloncesto no dice cuando cambio la cuota (comprobado con la llave).
    return _envelope(
        "odds",
        [{"league": {"id": 12}, "country": {}, "game": {"id": 535639}, "bookmakers": [{"id": 12, "name": book, "bets": bets}]}],
    )


def _todas(api: Api) -> dict[tuple[str, Period, str, Decimal | None], Decimal]:
    out = _provider(api).odds("535639")
    assert {o.captured_at for o in out} == {AHORA}
    assert {o.bookmaker for o in out} == {"Pinnacle"}
    assert {o.event_ref for o in out} == {"535639"}
    return {(o.market_key, o.period, o.selection, o.line): o.odds for o in out}


def test_cuotas_de_los_mercados_del_lanzamiento() -> None:
    api = Api()
    api.json(
        "/odds",
        _cuotas(
            [
                _bet(2, "Home/Away", [("Home", "2.65"), ("Away", "1.54")]),
                _bet(4, "Over/Under", [("Over 210.5", "2.11"), ("Under 210.5", "1.78"), ("Over 211", "2.17")]),
                _bet(5, "Over/Under 1st Half", [("Over 107.5", "2.00"), ("Under 107.5", "1.85")]),
                _bet(28, "Home Team Total Goals (Including OT)", [("Over 101.5", "1.84"), ("Under 101.5", "2.02")]),
                _bet(29, "Away Team Total Goals (Including OT)", [("Over 107.5", "2.06"), ("Under 107.5", "1.79")]),
                # Fuera del lanzamiento: no se guardan.
                _bet(1, "3Way Result", [("Home", "2.9"), ("Draw", "15"), ("Away", "1.6")]),
                _bet(17, "Asian Handicap First Quarter", [("Home -1.5", "1.9")]),
            ]
        ),
    )
    assert _todas(api) == {
        ("basketball.winner", Period.full, "home", None): Decimal("2.65"),
        ("basketball.winner", Period.full, "away", None): Decimal("1.54"),
        ("basketball.points", Period.full, "over", Decimal("210.5")): Decimal("2.11"),
        ("basketball.points", Period.full, "under", Decimal("210.5")): Decimal("1.78"),
        ("basketball.points", Period.full, "over", Decimal("211")): Decimal("2.17"),
        ("basketball.points", Period.first_half, "over", Decimal("107.5")): Decimal("2.00"),
        ("basketball.points", Period.first_half, "under", Decimal("107.5")): Decimal("1.85"),
        ("basketball.team_points", Period.full, "home_over", Decimal("101.5")): Decimal("1.84"),
        ("basketball.team_points", Period.full, "home_under", Decimal("101.5")): Decimal("2.02"),
        ("basketball.team_points", Period.full, "away_over", Decimal("107.5")): Decimal("2.06"),
        ("basketball.team_points", Period.full, "away_under", Decimal("107.5")): Decimal("1.79"),
    }


@pytest.mark.parametrize(
    ("bet_id", "nombre", "mercado", "tramo", "lado"),
    [
        (31, "Over/Under 2nd Half", "points", Period.second_half, ""),
        (16, "Over/Under 1st Qtr", "points", Period.q1, ""),
        (45, "Over/Under 2nd Qtr", "points", Period.q2, ""),
        (46, "Over/Under 3rd Qtr", "points", Period.q3, ""),
        (47, "Over/Under 4th Qtr", "points", Period.q4, ""),
        (20, "Home Team Total Goals(1st Half)", "team_points", Period.first_half, "home_"),
        (21, "Away Team Total Goals(1st Half)", "team_points", Period.first_half, "away_"),
        (50, "Home Team Total Goals(2nd Half)", "team_points", Period.second_half, "home_"),
        (51, "Away Team Total Goals(2nd Half)", "team_points", Period.second_half, "away_"),
        (23, "Home Team Total Points (1st Quarter)", "team_points", Period.q1, "home_"),
        (24, "Away Team Total Points (1st Quarter)", "team_points", Period.q1, "away_"),
        (52, "Home Team Total Points (2nd Quarter)", "team_points", Period.q2, "home_"),
        (53, "Away Team Total Points (2nd Quarter)", "team_points", Period.q2, "away_"),
        (54, "Home Team Total Points (3rd Quarter)", "team_points", Period.q3, "home_"),
        (55, "Away Team Total Points (3rd Quarter)", "team_points", Period.q3, "away_"),
        (56, "Home Team Total Points (4th Quarter)", "team_points", Period.q4, "home_"),
        (57, "Away Team Total Points (4th Quarter)", "team_points", Period.q4, "away_"),
    ],
)
def test_cuotas_por_mitad_y_por_cuarto(bet_id: int, nombre: str, mercado: str, tramo: Period, lado: str) -> None:
    # Ids y nombres leidos de `/odds` con la llave el 2026-12-26.
    api = Api()
    api.json("/odds", _cuotas([_bet(bet_id, nombre, [("Over 28.5", "1.90"), ("Under 28.5", "1.95")])]))
    assert _todas(api) == {
        (f"basketball.{mercado}", tramo, f"{lado}over", Decimal("28.5")): Decimal("1.90"),
        (f"basketball.{mercado}", tramo, f"{lado}under", Decimal("28.5")): Decimal("1.95"),
    }


def _casas(casas: dict[str, list[tuple[int, list[str]]]]) -> dict[str, Any]:
    cuerpo = _cuotas([])
    cuerpo["response"][0]["bookmakers"] = [
        {"id": n, "name": n, "bets": [_bet(i, "x", [(f"Over {x}", "1.90") for x in ls]) for i, ls in bets]}
        for n, bets in casas.items()
    ]
    return cuerpo


def test_se_descarta_un_tramo_que_no_cuadra_con_la_linea_del_partido() -> None:
    # Leido con la llave el 2026-12-26: en los 29 partidos de la NBA, BetVictor manda
    # como primer cuarto de cada equipo las lineas de la primera mitad (56,5).
    api = Api()
    api.json("/odds", _casas({
        "BetVictor": [(4, ["228.5"]), (23, ["56.5"]), (24, ["58.5"]), (28, ["115.5"])],
        # Un partido desparejo: el visitante solo no se notaria (la mitad de 53 frente a 28).
        "Desparejo": [(4, ["228.5"]), (23, ["62.5"]), (24, ["37.5"])],
        # El total de los dos tambien se revisa: la primera mitad como primer cuarto.
        "Mitad": [(4, ["227.5"]), (16, ["113.5"])],
        "Pinnacle": [(4, ["228.5"]), (16, ["57.5"]), (23, ["29.5"])],
        # Una escalera de lineas desiguales, como las de Bet365, si cuadra.
        "Bet365": [(24, ["20.5", "30.5", "34.5", "38.5"])],
    }))  # fmt: skip
    tramos = {(o.bookmaker, o.period, o.line) for o in _provider(api).odds("1") if o.period is not Period.full}
    assert tramos == {
        ("Pinnacle", Period.q1, Decimal("57.5")),
        ("Pinnacle", Period.q1, Decimal("29.5")),
        *(("Bet365", Period.q1, Decimal(n)) for n in ("20.5", "30.5", "34.5", "38.5")),
    }


def test_sin_la_linea_del_partido_no_se_descarta_nada() -> None:
    api = Api()
    api.json("/odds", _casas({"BetVictor": [(23, ["56.5"])]}))
    assert [o.line for o in _provider(api).odds("1")] == [Decimal("56.5")]


def test_el_handicap_trae_la_linea_del_local_y_la_del_visitante_es_la_contraria() -> None:
    # "Home +2" y "Away +2" son las dos caras de la misma linea: el local con +2
    # y el visitante con -2 (sus probabilidades implicitas suman 1 mas el margen).
    api = Api()
    api.json(
        "/odds",
        _cuotas([_bet(3, "Asian Handicap", [("Home +2", "2.42"), ("Away +2", "1.62"), ("Home -1.5", "2.80"), ("Away -1.5", "1.45")])]),
    )
    assert _todas(api) == {
        ("basketball.handicap", Period.full, "home", Decimal("2")): Decimal("2.42"),
        ("basketball.handicap", Period.full, "away", Decimal("-2")): Decimal("1.62"),
        ("basketball.handicap", Period.full, "home", Decimal("-1.5")): Decimal("2.80"),
        ("basketball.handicap", Period.full, "away", Decimal("1.5")): Decimal("1.45"),
    }


def test_cuota_invalida_linea_de_cuarto_o_valor_raro_se_descarta() -> None:
    api = Api()
    api.json(
        "/odds",
        _cuotas(
            [
                _bet(4, "Over/Under", [("Over 210.25", "1.9"), ("Over 210.5", "1.0"), ("Over 210.5", "x"), ("Mas de 3", "2")]),
                _bet(3, "Asian Handicap", [("Home -2.75", "1.9"), ("Draw +2", "15"), ("Home +2", "2.0")]),
                _bet(2, "Home/Away", [("Draw", "15"), ("Home", "0.9")]),
            ]
        ),
    )
    assert _todas(api) == {("basketball.handicap", Period.full, "home", Decimal("2")): Decimal("2.0")}


def test_sin_cuotas_no_hay_cuotas() -> None:
    api = Api()
    api.json("/odds", _envelope("odds", []))
    assert _provider(api).odds("535639") == []
    assert dict(api.calls[0].url.params) == {"game": "535639"}


# --------------------------------------------------------------------------
# HTTP comun con el futbol, y el proveedor de la aplicacion
# --------------------------------------------------------------------------


def test_error_429_reintenta_con_espera_y_la_llave_va_en_la_cabecera() -> None:
    api = Api()
    respuestas = iter([httpx.Response(429), httpx.Response(200, json=_envelope("games", [_game()]))])
    api.routes["/games"] = lambda _r: next(respuestas)
    sleeps: list[float] = []
    assert _provider(api, sleeps).result("535639").provider_ref == "535639"
    assert sleeps == [2.0]
    assert all(LLAVE not in str(c.url) for c in api.calls)
    assert str(api.calls[0].url).startswith("https://v1.basketball.api-sports.io/games")


def test_get_provider_apisports_da_el_baloncesto(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SPORTS_PROVIDER", "apisports")
    monkeypatch.setenv("APISPORTS_KEY", LLAVE)
    assert isinstance(get_provider(Sport.basketball), ApiSportsBasketball)


def test_el_estado_no_distingue_mayusculas() -> None:
    api = Api()
    api.json("/games", _envelope("games", [
        _game(game_id=1, short="Canc"),
        _game(game_id=2, short="aot", home=TERMINADO_LOCAL, away=TERMINADO_VISITANTE),
    ]))  # fmt: skip
    eventos = _provider(api).fixtures(date(2026, 12, 11))
    assert [(e.status, e.home_score) for e in eventos] == [("cancelled", None), ("finished", 109)]


# --------------------------------------------------------------------------
# Historial
# --------------------------------------------------------------------------


def test_una_liga_que_llega_vacia_es_un_error_y_no_un_historial_de_cero() -> None:
    api = Api()
    api.json("/leagues", _envelope("leagues", []))
    with pytest.raises(SportsProviderError):
        _provider(api).history_listing("12", date(2025, 12, 1), date(2026, 12, 9))


def test_historial_por_liga_y_temporada_solo_terminados_del_rango() -> None:
    api = Api()
    api.json(
        "/leagues",
        _envelope(
            "leagues",
            [_liga(12, "NBA", [("2024-2025", "2024-10-04", "2025-06-22"), ("2025-2026", "2025-10-02", "2026-06-14"), ("2026-2027", "2026-10-03", "2027-04-12")])],
        ),
    )

    def juegos(request: httpx.Request) -> httpx.Response:
        season = request.url.params["season"]
        lista = []
        if season == "2025-2026":
            dentro = _game(game_id=1, short="FT", season=season, home=TERMINADO_LOCAL, away=TERMINADO_VISITANTE)
            dentro["date"] = "2026-03-01T00:30:00+00:00"
            antes = _game(game_id=2, short="FT", season=season, home=TERMINADO_LOCAL, away=TERMINADO_VISITANTE)
            antes["date"] = "2025-11-30T23:00:00+00:00"
            aplazado = _game(game_id=3, short="POST", season=season)
            aplazado["date"] = "2026-03-02T00:00:00+00:00"
            lista = [dentro, antes, aplazado]
        else:
            fuera = _game(game_id=4, short="AOT", season=season, home=TERMINADO_LOCAL, away=TERMINADO_VISITANTE)
            fuera["date"] = "2026-12-12T00:00:00+00:00"
            lista = [fuera]
        return httpx.Response(200, json=_envelope("games", lista))

    api.routes["/games"] = juegos
    proveedor = _provider(api)
    lista = proveedor.history_listing("12", date(2025, 12, 1), date(2026, 12, 9))
    # El marcador y los cuartos vienen en la lista: no hay nada mas que pedir.
    assert [(g.data.provider_ref, g.data.home_score, g.pending) for g in lista] == [("1", 109, None)]
    assert proveedor.history_event(lista[0]) == lista[0].data
    pedidos = [(c.url.path, dict(c.url.params)) for c in api.calls]
    assert pedidos == [
        ("/leagues", {"id": "12"}),
        ("/games", {"league": "12", "season": "2025-2026", "timezone": "UTC"}),
        ("/games", {"league": "12", "season": "2026-2027", "timezone": "UTC"}),
    ]


# --------------------------------------------------------------------------
# Cuotas de jugador (NBA)
# --------------------------------------------------------------------------


def test_cuotas_de_jugador_por_nombre_de_apuesta() -> None:
    # Formas vistas con la llave el 2026-12-11 (Betano y Bet365 en la NBA).
    api = Api()
    api.json(
        "/odds",
        _cuotas(
            [
                _bet(238, "Player Points and Assists", [("Coby White - Over 22.5", "1.80"), ("Coby White - Under 22.5", "1.90")]),
                # "Player Runs" de Betano son rebotes: sus lineas son el promedio de rebotes de cada jugador.
                _bet(240, "Player Runs", [("Karl-Anthony Towns - Over 12.5", "1.93"), ("Karl-Anthony Towns - Under 12.5", "1.78")]),
                # "15" es 15 o mas: mas de 14,5, sin la otra cara.
                _bet(239, "Player Points Milestones", [("Naz Reid - 15", "1.53"), ("Naz Reid - 20.5", "3.00")]),
                _bet(206, "Home Player Points, Assists and Rebounds", [("Jalen Brunson - Over 38.5", "1.87")]),
                _bet(118, "Player Assists", [("Jalen Brunson - Over 6", "1.9"), ("raro", "2.0"), ("X - Over 5.25", "1.9")]),
                # Sin mercado nuestro: no se guarda.
                _bet(148, "Player Triple Double", [("Nikola Jokic - Yes", "3.0")]),
            ]
        ),
    )
    out = _provider(api).odds("535639")
    got = {(o.market_key, o.selection, o.line, o.player_name): o.odds for o in out}
    assert got == {
        ("basketball.player_points_assists", "over", Decimal("22.5"), "Coby White"): Decimal("1.80"),
        ("basketball.player_points_assists", "under", Decimal("22.5"), "Coby White"): Decimal("1.90"),
        ("basketball.player_rebounds", "over", Decimal("12.5"), "Karl-Anthony Towns"): Decimal("1.93"),
        ("basketball.player_rebounds", "under", Decimal("12.5"), "Karl-Anthony Towns"): Decimal("1.78"),
        ("basketball.player_points", "over", Decimal("14.5"), "Naz Reid"): Decimal("1.53"),
        ("basketball.player_pra", "over", Decimal("38.5"), "Jalen Brunson"): Decimal("1.87"),
        ("basketball.player_assists", "over", Decimal("6"), "Jalen Brunson"): Decimal("1.9"),
    }
    assert {o.period for o in out} == {Period.full}


def test_las_cuotas_de_equipo_no_llevan_jugador() -> None:
    api = Api()
    api.json("/odds", _cuotas([_bet(2, "Home/Away", [("Home", "2.65"), ("Away", "1.54")])]))
    assert {o.player_name for o in _provider(api).odds("535639")} == {None}


def test_cuotas_de_la_liga_en_bloque() -> None:
    api = Api()

    def item(partido: int) -> dict[str, Any]:
        apuesta = {"id": 2, "name": "Home/Away", "values": [{"value": "Home", "odd": "1.80"}]}
        return {"game": {"id": partido}, "bookmakers": [{"id": 1, "name": "Casa", "bets": [apuesta]}]}

    api.json("/odds", _envelope("odds", [item(5), item(6)]))
    bloque = _provider(api).odds_for_league("12", "2026-2027", {"5"})
    assert list(bloque) == ["5"]
    assert [(o.event_ref, o.market_key, o.selection, o.odds) for o in bloque["5"]] == [
        ("5", "basketball.winner", "home", Decimal("1.80"))
    ]
    assert dict(api.calls[0].url.params) == {"league": "12", "season": "2026-2027"}


# ---------- Escudos (2026-12-24) ----------


def test_el_calendario_y_las_ligas_traen_la_direccion_de_los_escudos() -> None:
    escudo = "https://media.api-sports.io/basketball/teams/151.png"
    logo = "https://media.api-sports.io/basketball/leagues/12.png"
    juego = _game(short="NS")
    juego["teams"]["away"]["logo"] = escudo
    api = Api()
    api.json("/games", _envelope("games", [juego]))
    api.json("/leagues", _envelope("leagues", [{
        "id": 12, "name": "NBA", "logo": logo, "country": {"name": "USA"},
        "seasons": [{"season": "2026-2027", "start": "2026-10-01", "end": "2027-06-30"}],
    }]))  # fmt: skip
    proveedor = _provider(api)
    (evento,) = proveedor.fixtures(date(2026, 12, 11))
    assert (evento.home_image_url, evento.away_image_url) == (None, escudo)
    assert [liga.image_url for liga in proveedor.competitions(Sport.basketball)] == [logo]
