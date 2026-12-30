"""Tests del adaptador de API-Football (api-sports.io), sobre un transporte HTTP simulado.

Las respuestas tienen la forma de los ejemplos de la documentacion oficial
(https://www.api-football.com/documentation-v3, OpenAPI 3.9.3, leida el
2026-12-09). Ningun test sale a la red.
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
from app.sports_data.apisports_football import ApiSportsFootball
from app.sports_data.base import (
    EventData,
    SportsBudgetExceeded,
    SportsProviderError,
    SportsProviderUnavailable,
)
from app.sports_data.fake import FakeSportsProvider

LLAVE = "llave-solo-para-tests"


@pytest.fixture(autouse=True)
def _ajustes_limpios() -> Any:
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _envelope(get: str, response: Any, *, errors: Any = None, total: int = 1, current: int = 1) -> dict[str, Any]:
    return {
        "get": get,
        "parameters": {},
        "errors": [] if errors is None else errors,
        "results": len(response) if isinstance(response, list) else 1,
        "paging": {"current": current, "total": total},
        "response": response,
    }


def _fixture(
    fixture_id: int = 239625,
    short: str = "FT",
    referee: str | None = "M. Oliver, England",
    goals: tuple[int | None, int | None] = (2, 1),
    halftime: tuple[int | None, int | None] = (1, 0),
    fulltime: tuple[int | None, int | None] | None = None,
) -> dict[str, Any]:
    ft = goals if fulltime is None else fulltime
    return {
        "fixture": {
            "id": fixture_id,
            "referee": referee,
            "timezone": "UTC",
            "date": "2026-12-12T15:00:00+00:00",
            "timestamp": 1797087600,
            "status": {"long": "x", "short": short, "elapsed": 90, "extra": None},
        },
        "league": {"id": 39, "name": "Premier League", "country": "England", "season": 2026, "round": "Regular Season - 16"},
        "teams": {
            "home": {"id": 967, "name": "Rapide Oued ZEM", "winner": True},
            "away": {"id": 968, "name": "Wydad AC", "winner": False},
        },
        "goals": {"home": goals[0], "away": goals[1]},
        "score": {
            "halftime": {"home": halftime[0], "away": halftime[1]},
            "fulltime": {"home": ft[0], "away": ft[1]},
            "extratime": {"home": None, "away": None},
            "penalty": {"home": None, "away": None},
        },
    }


def _stats(
    team_id: int, full: dict[str, Any], first_half: dict[str, Any] | None, second_half: dict[str, Any] | None = None
) -> dict[str, Any]:
    item: dict[str, Any] = {
        "team": {"id": team_id, "name": "x"},
        "statistics": [{"type": k, "value": v} for k, v in full.items()],
    }
    if first_half is not None:
        item["statistics_1h"] = [{"type": k, "value": v} for k, v in first_half.items()]
        item["statistics_2h"] = [{"type": k, "value": v} for k, v in (second_half or {}).items()]
    return item


class Api:
    """API-Football simulada: rutas -> funcion que arma la respuesta."""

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


def _provider(api: Api, sleeps: list[float] | None = None) -> ApiSportsFootball:
    registro = sleeps if sleeps is not None else []
    return ApiSportsFootball(api_key=LLAVE, transport=httpx.MockTransport(api.handler), sleep=registro.append)


def _resultado(api: Api, fixture: dict[str, Any], stats: list[dict[str, Any]]) -> EventData:
    api.json("/fixtures", _envelope("fixtures", [fixture]))
    api.json("/fixtures/statistics", _envelope("fixtures/statistics", stats))
    return _provider(api).result(str(fixture["fixture"]["id"]))


# --------------------------------------------------------------------------
# Estados
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("short", "status"),
    [
        ("PST", "postponed"),
        ("CANC", "cancelled"),
        ("ABD", "abandoned"),
        ("SUSP", "suspended"),
        ("AWD", "cancelled"),
        ("WO", "cancelled"),
        ("TBD", "scheduled"),
        ("NS", "scheduled"),
        ("1H", "live"),
        ("HT", "live"),
        ("INT", "live"),
        ("FT", "finished"),
        ("AET", "finished"),
        ("PEN", "finished"),
    ],
)
def test_traduce_estado(short: str, status: str) -> None:
    api = Api()
    api.json("/fixtures", _envelope("fixtures", [_fixture(short=short)]))
    api.json("/fixtures/statistics", _envelope("fixtures/statistics", []))
    assert _provider(api).result("239625").status == status


def test_el_estado_no_distingue_mayusculas() -> None:
    # API-Football mando "Canc" en tres partidos (1278083, 1423487 y 1423511; 2026-12-11).
    api = Api()
    api.json("/fixtures", _envelope("fixtures", [_fixture(1, short="Canc"), _fixture(2, short="ft")]))
    assert [(e.provider_ref, e.status) for e in _provider(api).fixtures(date(2026, 12, 12))] == [
        ("1", "cancelled"),
        ("2", "finished"),
    ]


def test_un_terminado_en_minusculas_trae_marcador_y_estadisticas() -> None:
    evento = _resultado(Api(), _fixture(short="ft"), [_stats(967, {"Corner Kicks": 7}, None)])
    assert (evento.home_score, evento.away_score) == (2, 1)
    assert ("home", "corners", Decimal(7)) in {(s.side, s.stat, s.value) for s in evento.stats}


def test_traduce_estado_aplazado() -> None:
    api = Api()
    api.json("/fixtures", _envelope("fixtures", [_fixture(short="PST", goals=(None, None), halftime=(None, None))]))
    evento = _provider(api).result("239625")
    assert evento.status == "postponed"
    assert evento.home_score is None and evento.away_score is None
    # Un partido sin terminar no gasta una consulta en estadisticas.
    assert [c.url.path for c in api.calls] == ["/fixtures"]


def test_estado_desconocido_es_un_error_y_no_se_adivina() -> None:
    api = Api()
    api.json("/fixtures", _envelope("fixtures", [_fixture(short="XYZ")]))
    with pytest.raises(SportsProviderError):
        _provider(api).result("239625")


# --------------------------------------------------------------------------
# Resultado y estadisticas
# --------------------------------------------------------------------------


def test_resultado_trae_marcador_arbitro_y_equipos() -> None:
    api = Api()
    evento = _resultado(api, _fixture(), [])
    assert (evento.provider_ref, evento.competition_ref, evento.season) == ("239625", "39", "2026")
    assert (evento.home_ref, evento.home_name, evento.away_ref, evento.away_name) == (
        "967", "Rapide Oued ZEM", "968", "Wydad AC",
    )  # fmt: skip
    assert evento.starts_at == datetime(2026, 12, 12, 15, 0, tzinfo=UTC)
    assert (evento.home_score, evento.away_score) == (2, 1)
    assert evento.referee_name == "M. Oliver, England"
    stats = {(s.side, s.period, s.stat): s.value for s in evento.stats}
    assert stats[("home", Period.first_half, "goals")] == Decimal(1)
    assert stats[("away", Period.first_half, "goals")] == Decimal(0)


def test_estadisticas_del_primer_tiempo_si_vienen() -> None:
    api = Api()
    full = {"Fouls": 12, "Corner Kicks": 6, "Yellow Cards": 2, "Ball Possession": "54%"}
    half = {"Fouls": 5, "Corner Kicks": 2, "Yellow Cards": 1, "Ball Possession": "50%"}
    evento = _resultado(api, _fixture(), [_stats(967, full, half), _stats(968, full, half)])
    stats = {(s.side, s.period, s.stat): s.value for s in evento.stats}
    assert stats[("home", Period.full, "fouls")] == Decimal(12)
    assert stats[("away", Period.full, "corners")] == Decimal(6)
    assert stats[("home", Period.first_half, "fouls")] == Decimal(5)
    assert stats[("away", Period.first_half, "yellow_cards")] == Decimal(1)
    # La posesion no la usa ningun mercado.
    assert not any(s.stat.startswith("ball") for s in evento.stats)
    # Las estadisticas se piden con la mitad (half=true).
    pedido = [c for c in api.calls if c.url.path == "/fixtures/statistics"][0]
    assert pedido.url.params["half"] == "true"
    assert pedido.url.params["fixture"] == "239625"


def test_sin_estadisticas_por_mitad_no_inventa_ceros() -> None:
    api = Api()
    # Antes de 2024 no hay mitad; y aun con ella, un valor puede venir en null.
    evento = _resultado(
        api,
        _fixture(),
        [
            _stats(967, {"Fouls": 12, "Yellow Cards": None}, None),
            _stats(968, {"Fouls": 10, "Yellow Cards": 3}, {"Fouls": None, "Yellow Cards": 1}),
        ],
    )
    stats = {(s.side, s.period, s.stat): s.value for s in evento.stats}
    assert ("home", Period.first_half, "fouls") not in stats
    assert ("away", Period.first_half, "fouls") not in stats
    assert ("home", Period.full, "yellow_cards") not in stats
    assert stats[("away", Period.first_half, "yellow_cards")] == Decimal(1)
    assert stats[("home", Period.full, "fouls")] == Decimal(12)


def test_tras_prorroga_el_marcador_es_el_de_los_90_minutos_y_sin_estadisticas_del_partido() -> None:
    api = Api()
    fx = _fixture(short="AET", goals=(3, 2), fulltime=(2, 2))
    evento = _resultado(api, fx, [_stats(967, {"Fouls": 20}, {"Fouls": 8}), _stats(968, {"Fouls": 18}, {"Fouls": 7})])
    assert (evento.home_score, evento.away_score) == (2, 2)
    stats = {(s.side, s.period, s.stat): s.value for s in evento.stats}
    # Las del partido incluyen la prorroga: no son de los 90 minutos.
    assert ("home", Period.full, "fouls") not in stats
    assert stats[("home", Period.first_half, "fouls")] == Decimal(8)


def test_tras_prorroga_las_de_los_90_minutos_son_la_suma_de_los_dos_tiempos() -> None:
    """Las cifras son las del partido 1508942 (Conference League), leidas el 2026-12-24."""
    api = Api()
    fx = _fixture(short="AET", goals=(3, 2), fulltime=(2, 2))
    full = {"Fouls": 20, "Corner Kicks": 6, "Total Shots": 22, "Red Cards": 1}
    primero = {"Fouls": None, "Corner Kicks": 2, "Total Shots": 4, "Red Cards": 0}
    segundo = {"Fouls": None, "Corner Kicks": 2, "Total Shots": 9, "Red Cards": 0}
    evento = _resultado(api, fx, [_stats(967, full, primero, segundo), _stats(968, full, None)])
    stats = {(s.side, s.stat): s.value for s in evento.stats if s.period is Period.full}
    # Sin los dos tiempos no hay dato: ni las faltas del local, ni nada del visitante.
    assert stats == {("home", "corners"): 4, ("home", "shots"): 13, ("home", "red_cards"): 0}


def test_guarda_tiros_y_rojas_del_partido_y_del_primer_tiempo() -> None:
    api = Api()
    full = {"Total Shots": 16, "Shots on Goal": 5, "Red Cards": 1, "Shots off Goal": 8}
    half = {"Total Shots": 3, "Shots on Goal": 0, "Red Cards": None}
    evento = _resultado(api, _fixture(), [_stats(967, full, half), _stats(968, full, half)])
    stats = {(s.period, s.stat): s.value for s in evento.stats if s.side == "home" and s.stat != "goals"}
    # Unas rojas en null no son cero: varias ligas las mandan asi.
    assert stats == {
        (Period.full, "shots"): 16, (Period.full, "shots_on_target"): 5, (Period.full, "red_cards"): 1,
        (Period.first_half, "shots"): 3, (Period.first_half, "shots_on_target"): 0,
    }  # fmt: skip


def test_estadistica_de_un_equipo_ajeno_se_ignora() -> None:
    api = Api()
    evento = _resultado(api, _fixture(), [_stats(999, {"Fouls": 12}, None)])
    assert not any(s.stat == "fouls" for s in evento.stats)


def test_partido_que_no_existe_es_un_error() -> None:
    api = Api()
    api.json("/fixtures", _envelope("fixtures", []))
    with pytest.raises(SportsProviderError):
        _provider(api).result("1")


# --------------------------------------------------------------------------
# Calendario y ligas
# --------------------------------------------------------------------------


def test_calendario_pide_un_dia_de_todas_las_ligas_en_utc() -> None:
    # El plan gratis no admite `season` de la temporada en curso; por fecha,
    # una consulta trae todas las ligas (comprobado con la llave, 2026-12-09).
    api = Api()
    api.json("/fixtures", _envelope("fixtures", [_fixture(short="NS", goals=(None, None), halftime=(None, None))]))
    eventos = _provider(api).fixtures(date(2026, 12, 12))
    assert len(eventos) == 1 and eventos[0].status == "scheduled"
    assert (eventos[0].competition_ref, eventos[0].season) == ("39", "2026")
    assert eventos[0].stats == ()
    assert dict(api.calls[0].url.params) == {"date": "2026-12-12", "timezone": "UTC"}


def test_ligas() -> None:
    api = Api()
    api.json(
        "/leagues",
        _envelope(
            "leagues",
            [
                {
                    "league": {"id": 39, "name": "Premier League", "type": "League"},
                    "country": {"name": "England", "code": "GB"},
                    "seasons": [
                        {"year": 2025, "current": False, "coverage": {}},
                        {"year": 2026, "current": True, "coverage": {"fixtures": {"statistics_fixtures": True}}},
                    ],
                },
                {
                    "league": {"id": 296, "name": "Thai League Cup", "type": "Cup"},
                    "country": {"name": "Thailand", "code": "TH"},
                    "seasons": [{"year": 2026, "current": True, "coverage": {"fixtures": {"statistics_fixtures": False}}}],
                },
                {
                    "league": {"id": 7, "name": "Sin cobertura", "type": "Cup"},
                    "country": {"name": "World"},
                    "seasons": [{"year": 2026, "current": True}],
                },
            ],
        ),
    )
    ligas = _provider(api).competitions(Sport.football)
    assert [(c.provider_ref, c.name, c.country, c.season, c.has_statistics) for c in ligas] == [
        ("39", "Premier League", "England", "2026", True),
        ("296", "Thai League Cup", "Thailand", "2026", False),
        ("7", "Sin cobertura", "World", "2026", None),
    ]
    assert api.calls[0].url.params["current"] == "true"


def test_ligas_de_otro_deporte_no_se_piden() -> None:
    with pytest.raises(ValueError):
        _provider(Api()).competitions(Sport.basketball)


# --------------------------------------------------------------------------
# Cuotas
# --------------------------------------------------------------------------


def _odds_body(bets: list[dict[str, Any]], current: int = 1, total: int = 1) -> dict[str, Any]:
    return _envelope(
        "odds",
        [
            {
                "league": {"id": 39, "season": 2026},
                "fixture": {"id": 239625, "timezone": "UTC", "date": "2026-12-12T15:00:00+00:00"},
                "update": "2026-12-11T09:49:32+00:00",
                "bookmakers": [{"id": 6, "name": "Bwin", "bets": bets}],
            }
        ],
        current=current,
        total=total,
    )


def test_cuota_decimal_se_guarda_como_decimal() -> None:
    api = Api()
    api.json(
        "/odds",
        _odds_body(
            [
                {"id": 5, "name": "Goals Over/Under", "values": [
                    {"value": "Over 2.5", "odd": "2.35"}, {"value": "Under 2.5", "odd": "1.55"},
                ]},
                {"id": 6, "name": "Goals Over/Under First Half", "values": [{"value": "Over 0.5", "odd": "1.40"}]},
                {"id": 45, "name": "Corners Over Under", "values": [{"value": "Under 10", "odd": "1.909"}]},
                {"id": 9, "name": "Handicap Result", "values": [{"value": "Home -1", "odd": "2.50"}]},
            ]
        ),
    )
    cuotas = _provider(api).odds("239625")
    vistas = {(o.market_key, o.period, o.selection, o.line): o.odds for o in cuotas}
    assert vistas == {
        ("football.goals", Period.full, "over", Decimal("2.5")): Decimal("2.35"),
        ("football.goals", Period.full, "under", Decimal("2.5")): Decimal("1.55"),
        ("football.goals", Period.first_half, "over", Decimal("0.5")): Decimal("1.40"),
        ("football.corners", Period.full, "under", Decimal("10")): Decimal("1.909"),
    }
    assert all(isinstance(o.odds, Decimal) for o in cuotas)
    assert all(o.bookmaker == "Bwin" and o.event_ref == "239625" for o in cuotas)
    assert cuotas[0].captured_at == datetime(2026, 12, 11, 9, 49, 32, tzinfo=UTC)


def test_cuotas_de_tiros_y_ninguna_de_tarjetas_con_rojas() -> None:
    api = Api()
    valores = [{"value": "Over 9.5", "odd": "1.80"}, {"value": "Under 9.5", "odd": "1.90"}]
    apuestas = {
        87: "Total ShotOnGoal", 211: "Total Shots", 276: "Away Player Shots Total", 80: "Cards Over/Under",
        82: "Home Team Total Cards", 83: "Away Team Total Cards",
    }  # fmt: skip
    api.json("/odds", _odds_body([{"id": i, "name": n, "values": valores} for i, n in apuestas.items()]))
    vistas = {(o.market_key, o.period, o.selection) for o in _provider(api).odds("239625")}
    assert vistas == {
        (clave, Period.full, lado) for clave in ("football.shots", "football.shots_on_target") for lado in ("over", "under")
    }


def test_el_handicap_asiatico_llega_con_la_linea_del_local() -> None:
    api = Api()
    valores = [
        {"value": "Home -0.75", "odd": "2.05"}, {"value": "Away -0.75", "odd": "1.80"},
        {"value": "Home +0", "odd": "1.50"}, {"value": "Away +0", "odd": "2.50"},
        {"value": "Home -0.6", "odd": "1.90"}, {"value": "Draw -1", "odd": "3.40"},
    ]  # fmt: skip
    apuestas = [{"id": i, "name": n, "values": valores} for i, n in ((4, "Asian Handicap"), (19, "Asian Handicap First Half"))]
    api.json("/odds", _odds_body(apuestas))
    vistas = {(o.market_key, o.period, o.selection, str(o.line)) for o in _provider(api).odds("239625")}
    clave = ("football.handicap", Period.full)
    assert vistas == {(*clave, "home", "-0.75"), (*clave, "away", "0.75"), (*clave, "home", "0"), (*clave, "away", "0")}


def test_cuota_invalida_o_valor_raro_se_descarta() -> None:
    api = Api()
    api.json(
        "/odds",
        _odds_body(
            [
                {"id": 5, "name": "Goals Over/Under", "values": [
                    {"value": "Over 2.5", "odd": "1.00"},
                    {"value": "Over 2.5", "odd": "x"},
                    {"value": "Exactly 3", "odd": "4.0"},
                ]},
            ]
        ),
    )
    assert _provider(api).odds("239625") == []


def test_cuotas_recorren_las_paginas() -> None:
    api = Api()

    def paginas(request: httpx.Request) -> httpx.Response:
        page = int(request.url.params.get("page", "1"))
        valor = {"value": f"Over {page}.5", "odd": "1.90"}
        return httpx.Response(200, json=_odds_body([{"id": 5, "name": "x", "values": [valor]}], current=page, total=2))

    api.routes["/odds"] = paginas
    cuotas = _provider(api).odds("239625")
    assert sorted(o.line for o in cuotas if o.line is not None) == [Decimal("1.5"), Decimal("2.5")]


# --------------------------------------------------------------------------
# Errores, reintentos y cuota diaria
# --------------------------------------------------------------------------


def test_error_429_reintenta_con_espera() -> None:
    api = Api()
    respuestas = iter([httpx.Response(429), httpx.Response(429)])

    def limitado(_r: httpx.Request) -> httpx.Response:
        return next(respuestas, None) or httpx.Response(200, json=_envelope("leagues", []))

    api.routes["/leagues"] = limitado
    esperas: list[float] = []
    assert _provider(api, esperas).competitions(Sport.football) == []
    assert len(api.calls) == 3
    assert len(esperas) == 2 and esperas[1] > esperas[0] > 0


@pytest.mark.parametrize("status", [499, 500])
def test_errores_documentados_499_y_500_reintentan(status: int) -> None:
    api = Api()
    api.json("/leagues", {}, status=status)
    esperas: list[float] = []
    with pytest.raises(SportsProviderError):
        _provider(api, esperas).competitions(Sport.football)
    assert len(api.calls) == 3


def test_errores_en_el_cuerpo_no_se_reintentan_ni_se_toman_como_vacio() -> None:
    api = Api()
    api.json("/leagues", _envelope("leagues", [], errors={"requests": "limite"}))
    with pytest.raises(SportsProviderError):
        _provider(api).competitions(Sport.football)
    assert len(api.calls) == 1


def test_la_llave_va_en_la_cabecera_y_no_en_el_error() -> None:
    api = Api()
    api.json("/leagues", {}, status=500)
    with pytest.raises(SportsProviderError) as err:
        _provider(api).competitions(Sport.football)
    assert LLAVE not in str(err.value)
    assert all(c.headers["x-apisports-key"] == LLAVE for c in api.calls)
    assert all(LLAVE not in str(c.url) for c in api.calls)


def test_sin_consultas_del_dia_no_se_sigue_pidiendo() -> None:
    api = Api()
    api.json("/leagues", _envelope("leagues", []), headers={"x-ratelimit-requests-remaining": "0"})
    proveedor = _provider(api)
    proveedor.competitions(Sport.football)
    with pytest.raises(SportsProviderError):
        proveedor.competitions(Sport.football)
    assert len(api.calls) == 1


def test_sin_consultas_del_minuto_espera_un_minuto() -> None:
    api = Api()
    api.json("/leagues", _envelope("leagues", []), headers={"X-RateLimit-Remaining": "0"})
    esperas: list[float] = []
    proveedor = _provider(api, esperas)
    proveedor.competitions(Sport.football)
    proveedor.competitions(Sport.football)
    assert esperas == [60.0]


def test_204_es_respuesta_vacia() -> None:
    api = Api()
    api.routes["/leagues"] = lambda _r: httpx.Response(204)
    assert _provider(api).competitions(Sport.football) == []


# --------------------------------------------------------------------------
# Eleccion del proveedor
# --------------------------------------------------------------------------


def test_get_provider_fake(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SPORTS_PROVIDER", "fake")
    assert isinstance(get_provider(Sport.football), FakeSportsProvider)


def test_get_provider_apisports_necesita_la_llave(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SPORTS_PROVIDER", "apisports")
    monkeypatch.setenv("APISPORTS_KEY", "")
    with pytest.raises(SportsProviderUnavailable):
        get_provider(Sport.football)
    monkeypatch.setenv("APISPORTS_KEY", LLAVE)
    get_settings.cache_clear()
    assert isinstance(get_provider(Sport.football), ApiSportsFootball)


def test_get_provider_apagado(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SPORTS_PROVIDER", "none")
    with pytest.raises(SportsProviderUnavailable):
        get_provider(Sport.football)


# --------------------------------------------------------------------------
# Revision final de la rama (2026-12-09)
# --------------------------------------------------------------------------


def test_partido_mal_formado_en_el_calendario_se_salta_sin_perder_la_liga() -> None:
    api = Api()
    sin_fecha = _fixture(fixture_id=2, short="NS", goals=(None, None), halftime=(None, None))
    sin_fecha["fixture"]["date"] = None
    sin_equipo = _fixture(fixture_id=3, short="NS", goals=(None, None), halftime=(None, None))
    sin_equipo["teams"]["away"]["id"] = None
    mismo_equipo = _fixture(fixture_id=4, short="NS", goals=(None, None), halftime=(None, None))
    mismo_equipo["teams"]["away"]["id"] = 967
    desconocido = _fixture(fixture_id=5, short="XYZ")
    bueno = _fixture(fixture_id=1, short="NS", goals=(None, None), halftime=(None, None))
    api.json("/fixtures", _envelope("fixtures", [sin_fecha, sin_equipo, mismo_equipo, desconocido, bueno]))
    eventos = _provider(api).fixtures(date(2026, 12, 12))
    assert [e.provider_ref for e in eventos] == ["1"]


def test_resultado_mal_formado_es_error_del_proveedor() -> None:
    api = Api()
    fx = _fixture(short="NS", goals=(None, None), halftime=(None, None))
    fx["fixture"]["date"] = None
    api.json("/fixtures", _envelope("fixtures", [fx]))
    with pytest.raises(SportsProviderError):
        _provider(api).result("239625")


def test_paginacion_rara_es_error_del_proveedor() -> None:
    api = Api()
    cuerpo = _envelope("leagues", [])
    cuerpo["paging"] = {"current": 1, "total": "muchas"}
    api.json("/leagues", cuerpo)
    with pytest.raises(SportsProviderError):
        _provider(api).competitions(Sport.football)


def test_linea_de_cuarto_se_descarta() -> None:
    # La base guarda la linea con un decimal, y el motor no liquida apuestas
    # divididas: 2,25 no se guarda; 2 y 2,5 si.
    api = Api()
    api.json(
        "/odds",
        _odds_body(
            [
                {"id": 5, "name": "Goals Over/Under", "values": [
                    {"value": "Over 2.25", "odd": "1.90"},
                    {"value": "Over 2", "odd": "1.70"},
                    {"value": "Under 2.5", "odd": "1.60"},
                ]},
            ]
        ),
    )
    assert sorted(o.line for o in _provider(api).odds("239625") if o.line is not None) == [Decimal("2"), Decimal("2.5")]


def test_cuotas_del_resultado_del_partido() -> None:
    # Ids y nombres leidos de /odds/bets y /odds con la llave (2026-12-24).
    def apuesta(bet_id: int, name: str, **valores: str) -> dict[str, Any]:
        return {"id": bet_id, "name": name, "values": [
            {"value": v.replace("_", "/"), "odd": o} for v, o in valores.items()
        ]}  # fmt: skip

    api = Api()
    api.json(
        "/odds",
        _odds_body([
            apuesta(1, "Match Winner", Home="2.50", Draw="3.30", Away="2.90"),
            apuesta(2, "Home/Away", Home="1.80", Away="2.05"),
            apuesta(8, "Both Teams Score", Yes="1.67", No="2.10"),
            apuesta(12, "Double Chance", Home_Draw="1.40", Home_Away="1.33", Draw_Away="1.55"),
            # Las del primer tiempo son otras apuestas, y el handicap asiatico del primer tiempo tampoco entra.
            apuesta(13, "First Half Winner", Home="3.10", Draw="2.05"),
            apuesta(19, "Asian Handicap First Half", **{"Home -0.5": "2.50"}),
        ]),
    )
    vistos = {(o.market_key, o.selection): o.odds for o in _provider(api).odds("239625")}
    assert vistos == {
        ("football.result", "home"): Decimal("2.50"),
        ("football.result", "draw"): Decimal("3.30"),
        ("football.result", "away"): Decimal("2.90"),
        ("football.draw_no_bet", "home"): Decimal("1.80"),
        ("football.draw_no_bet", "away"): Decimal("2.05"),
        ("football.both_score", "yes"): Decimal("1.67"),
        ("football.both_score", "no"): Decimal("2.10"),
        ("football.double_chance", "home_draw"): Decimal("1.40"),
        ("football.double_chance", "home_away"): Decimal("1.33"),
        ("football.double_chance", "draw_away"): Decimal("1.55"),
    }
    assert all(o.line is None and o.period is Period.full for o in _provider(api).odds("239625"))


def test_una_opcion_que_no_es_del_mercado_se_descarta() -> None:
    api = Api()
    valores = [{"value": "Draw", "odd": "3.0"}, {"value": "Home", "odd": "1.00"}, {"value": "Away", "odd": "2.00"}]
    api.json("/odds", _odds_body([{"id": 2, "name": "Home/Away", "values": valores}]))
    assert [(o.selection, o.odds) for o in _provider(api).odds("239625")] == [("away", Decimal("2.00"))]


def test_cuotas_de_amarillas_faltas_y_corners_del_primer_tiempo() -> None:
    # Ids leidos de /odds/bets con la llave (2026-12-09). La 80 ("Cards
    # Over/Under") cuenta tambien las rojas: no es nuestro dato.
    def ou(bet_id: int, name: str, linea: str) -> dict[str, Any]:
        return {"id": bet_id, "name": name, "values": [
            {"value": f"Over {linea}", "odd": "1.90"}, {"value": f"Under {linea}", "odd": "1.90"},
        ]}  # fmt: skip

    api = Api()
    api.json(
        "/odds",
        _odds_body([
            ou(153, "Yellow Over/Under", "4.5"),
            ou(155, "Yellow Over/Under (1st Half)", "1.5"),
            ou(173, "Fouls. Total", "22.5"),
            ou(77, "Total Corners (1st Half)", "4.5"),
            ou(80, "Cards Over/Under", "4.5"),
        ]),
    )
    vistos = {(o.market_key, o.period, o.line) for o in _provider(api).odds("239625")}
    assert vistos == {
        ("football.yellow_cards", Period.full, Decimal("4.5")),
        ("football.yellow_cards", Period.first_half, Decimal("1.5")),
        ("football.fouls", Period.full, Decimal("22.5")),
        ("football.corners", Period.first_half, Decimal("4.5")),
    }


@pytest.mark.parametrize(
    ("bet_id", "nombre", "mercado", "tramo", "lado"),
    [
        (26, "Goals Over/Under - Second Half", "goals", Period.second_half, ""),
        (16, "Total - Home", "team_goals", Period.full, "home_"),
        (17, "Total - Away", "team_goals", Period.full, "away_"),
        (105, "Home Team Total Goals(1st Half)", "team_goals", Period.first_half, "home_"),
        (106, "Away Team Total Goals(1st Half)", "team_goals", Period.first_half, "away_"),
        (107, "Home Team Total Goals(2nd Half)", "team_goals", Period.second_half, "home_"),
        (108, "Away Team Total Goals(2nd Half)", "team_goals", Period.second_half, "away_"),
        (57, "Home Corners Over/Under", "team_corners", Period.full, "home_"),
        (58, "Away Corners Over/Under", "team_corners", Period.full, "away_"),
    ],
)
def test_cuotas_por_equipo_y_del_segundo_tiempo(
    bet_id: int, nombre: str, mercado: str, tramo: Period, lado: str
) -> None:
    # Ids y nombres leidos de `/odds` con la llave el 2026-12-26.
    bet = {"id": bet_id, "name": nombre, "values": [{"value": "Over 1.5", "odd": "2.10"}, {"value": "Under 1.5", "odd": "1.75"},
           {"value": "Over 1.75", "odd": "2.40"}]}  # fmt: skip
    api = Api()
    api.json("/odds", _odds_body([bet]))
    vistas = {(o.market_key, o.period, o.selection, o.line): o.odds for o in _provider(api).odds("239625")}
    # La linea de cuarto no se guarda.
    assert vistas == {
        (f"football.{mercado}", tramo, f"{lado}over", Decimal("1.5")): Decimal("2.10"),
        (f"football.{mercado}", tramo, f"{lado}under", Decimal("1.5")): Decimal("1.75"),
    }


# --------------------------------------------------------------------------
# Historial (carga de una vez, `core/sports_history`)
# --------------------------------------------------------------------------


def _con_fecha(fixture: dict[str, Any], cuando: str, season: int) -> dict[str, Any]:
    fixture["fixture"]["date"] = cuando
    fixture["league"]["season"] = season
    return fixture


def test_historial_por_liga_y_temporada_con_estadisticas_por_mitad() -> None:
    api = Api()
    api.json("/leagues", _envelope("leagues", [{
        "league": {"id": 39, "name": "Premier League"},
        "country": {"name": "England"},
        "seasons": [
            {"year": 2023, "start": "2023-08-11", "end": "2024-05-19", "coverage": {"fixtures": {"statistics_fixtures": True}}},
            {"year": 2024, "start": "2024-08-16", "end": "2025-05-25", "coverage": {"fixtures": {"statistics_fixtures": True}}},
        ],
    }]))  # fmt: skip
    temporada_2024 = [
        _con_fecha(_fixture(1), "2024-08-16T19:00:00+00:00", 2024),
        _con_fecha(_fixture(2, short="PST"), "2024-08-17T14:00:00+00:00", 2024),
        _con_fecha(_fixture(3), "2025-06-30T14:00:00+00:00", 2024),  # fuera del rango
    ]

    def fixtures(request: httpx.Request) -> httpx.Response:
        assert dict(request.url.params) == {"league": "39", "season": "2024", "timezone": "UTC"}
        return httpx.Response(200, json=_envelope("fixtures", temporada_2024))

    def stats(request: httpx.Request) -> httpx.Response:
        assert dict(request.url.params) == {"fixture": "1", "half": "true"}
        return httpx.Response(200, json=_envelope("fixtures/statistics", [
            _stats(967, {"Corner Kicks": 7, "Fouls": 12, "Yellow Cards": 2}, {"Corner Kicks": 2, "Fouls": None, "Yellow Cards": 2}),
            _stats(968, {"Corner Kicks": 8, "Fouls": 10, "Yellow Cards": 3}, {"Corner Kicks": 1, "Fouls": None, "Yellow Cards": 1}),
        ]))  # fmt: skip

    api.routes["/fixtures"] = fixtures
    api.routes["/fixtures/statistics"] = stats
    proveedor = _provider(api)
    lista = proveedor.history_listing("39", date(2024, 8, 1), date(2025, 6, 1))
    # La lista no pide ninguna estadistica: una consulta por liga y una por temporada.
    assert [c.url.path for c in api.calls] == ["/leagues", "/fixtures"]
    assert [(g.data.provider_ref, g.pending is None) for g in lista] == [("1", False)]
    p = proveedor.history_event(lista[0])
    assert (p.competition_ref, p.season, p.status, p.home_score, p.away_score) == ("39", "2024", "finished", 2, 1)
    valores = {(s.side, s.period.value, s.stat): s.value for s in p.stats}
    assert valores[("home", "full", "corners")] == 7
    assert valores[("away", "first_half", "yellow_cards")] == 1
    assert ("home", "first_half", "fouls") not in valores
    assert valores[("home", "first_half", "goals")] == 1
    # La temporada 2023 no toca el rango: ni se pide.
    assert [c.url.params.get("season") for c in api.calls if c.url.path == "/fixtures"] == ["2024"]


def test_una_liga_que_llega_vacia_es_un_error_y_no_un_historial_de_cero() -> None:
    api = Api()
    api.json("/leagues", _envelope("leagues", []))
    with pytest.raises(SportsProviderError):
        _provider(api).history_listing("39", date(2024, 8, 1), date(2025, 6, 1))


def test_historial_no_pierde_el_tope_de_consultas_en_un_partido() -> None:
    # El tope corta la carga entera; no es un partido que falla.
    api = Api()
    api.json("/leagues", _envelope("leagues", [{"league": {"id": 39}, "seasons": [
        {"year": 2024, "start": "2024-08-16", "end": "2025-05-25"}]}]))  # fmt: skip
    api.json("/fixtures", _envelope("fixtures", [_con_fecha(_fixture(1), "2024-08-16T19:00:00+00:00", 2024)]))
    proveedor = _provider(api)
    with proveedor.limited(2, reserve=0):
        lista = proveedor.history_listing("39", date(2024, 8, 1), date(2025, 6, 1))
        with pytest.raises(SportsBudgetExceeded):
            proveedor.history_event(lista[0])


def test_historial_de_una_liga_sin_estadisticas_no_las_pide() -> None:
    api = Api()
    api.json("/leagues", _envelope("leagues", [{
        "league": {"id": 296}, "country": {"name": "Thailand"},
        "seasons": [{"year": 2025, "start": "2025-01-01", "end": "2025-12-31", "coverage": {"fixtures": {"statistics_fixtures": False}}}],
    }]))  # fmt: skip
    api.json("/fixtures", _envelope("fixtures", [_con_fecha(_fixture(5), "2025-03-01T12:00:00+00:00", 2025)]))
    proveedor = _provider(api)
    lista = proveedor.history_listing("296", date(2025, 1, 1), date(2025, 12, 31))
    assert [(g.data.provider_ref, g.pending) for g in lista] == [("5", None)]
    assert proveedor.history_event(lista[0]) == lista[0].data
    assert all(c.url.path != "/fixtures/statistics" for c in api.calls)


# --------------------------------------------------------------------------
# En vivo (2026-12-14): forma de /odds/live leida con la llave ese dia
# --------------------------------------------------------------------------


def _en_vivo(
    fase: str = "Second Half",
    minuto: int = 57,
    marcador: tuple[Any, Any] = (1, 0),
    estado: dict[str, bool] | None = None,
    odds: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    return {
        "fixture": {"id": 239625, "status": {"long": fase, "elapsed": minuto, "seconds": f"{minuto}:10"}},
        "league": {"id": 39, "season": 2026},
        "teams": {"home": {"id": 1, "goals": marcador[0]}, "away": {"id": 2, "goals": marcador[1]}},
        "status": estado or {"stopped": False, "blocked": False, "finished": False},
        "update": "2026-12-14T18:01:52+00:00",
        "odds": [] if odds is None else odds,
    }


def _valores(*filas: tuple[str, str, str, bool]) -> list[dict[str, Any]]:
    return [{"value": v, "odd": o, "handicap": h, "main": None, "suspended": s} for v, o, h, s in filas]


def _leer_en_vivo(item: dict[str, Any]) -> Any:
    pedidas: list[httpx.Request] = []

    def responder(request: httpx.Request) -> httpx.Response:
        pedidas.append(request)
        return httpx.Response(200, json=_envelope("odds/live", [item]))

    proveedor = ApiSportsFootball(api_key=LLAVE, transport=httpx.MockTransport(responder), sleep=lambda _: None)
    datos = proveedor.live()
    assert [r.url.path for r in pedidas] == ["/odds/live"]
    return datos


def test_en_vivo_trae_minuto_marcador_y_cuotas_de_goles() -> None:
    [dato] = _leer_en_vivo(
        _en_vivo(
            odds=[
                {"id": 25, "name": "Match Goals", "values": _valores(
                    ("Over", "1.9", "2.5", False), ("Under", "1.95", "2.5", False),
                    ("Over", "4.5", "3.5", True), ("Under", "1.2", "3.5", False))},
                {"id": 36, "name": "Over/Under Line", "values": _valores(
                    ("Over", "1.8", "2.5", False), ("Under", "2.0", "2.5", False),
                    ("Over", "1.4", "2", False), ("Under", "2.9", "2", False),
                    ("Over", "1.6", "2.25", False), ("Under", "2.3", "2.25", False))},
                {"id": 49, "name": "Over/Under (1st Half)", "values": _valores(
                    ("Over", "2.4", "1.5", False), ("Under", "1.5", "1.5", False))},
                {"id": 20, "name": "Match Corners", "values": _valores(
                    ("Over", "1.9", "8", False), ("Exactly", "6", "8", False), ("Under", "2.5", "8", False))},
            ]
        )
    )  # fmt: skip
    assert (dato.event_ref, dato.phase, dato.minute) == ("239625", "second_half", 57)
    assert (dato.home_goals, dato.away_goals, dato.suspended) == (1, 0, False)
    lineas = {(o.period, o.line): (o.over, o.under) for o in dato.goals}
    # La 2,5 sale de "Match Goals" y no se repite; la 3,5 esta suspendida a un lado; la de
    # cuarto no se liquida; los corners no son de este mercado.
    assert lineas == {
        (Period.full, Decimal("2.5")): (Decimal("1.9"), Decimal("1.95")),
        (Period.full, Decimal("2")): (Decimal("1.4"), Decimal("2.9")),
        (Period.first_half, Decimal("1.5")): (Decimal("2.4"), Decimal("1.5")),
    }


def test_en_vivo_suspendido_si_la_casa_bloquea_o_el_juego_esta_detenido() -> None:
    for estado, fase, suspendido in (
        ({"stopped": False, "blocked": True, "finished": False}, "Second Half", True),
        ({"stopped": True, "blocked": False, "finished": False}, "First Half", True),
        # En el descanso el reloj esta detenido, y las cuotas siguen abiertas.
        ({"stopped": True, "blocked": False, "finished": False}, "Halftime", False),
        ({"stopped": True, "blocked": True, "finished": False}, "Halftime", True),
    ):
        [dato] = _leer_en_vivo(_en_vivo(fase, 45, estado=estado))
        assert dato.suspended is suspendido, (estado, fase)


def test_en_vivo_sin_fase_que_se_entienda_no_trae_fase() -> None:
    for fase in ("Not Started", "Extra Time", "Penalty In Progress", "Match Finished", None):
        [dato] = _leer_en_vivo(_en_vivo(fase))  # type: ignore[arg-type]
        assert dato.phase is None
    [terminado] = _leer_en_vivo(_en_vivo(estado={"stopped": True, "blocked": False, "finished": True}))
    assert terminado.phase is None


def test_en_vivo_un_partido_mal_formado_se_salta() -> None:
    assert _leer_en_vivo(_en_vivo(marcador=(None, 0))) == []
    assert _leer_en_vivo({"fixture": None}) == []
    assert _leer_en_vivo({**_en_vivo(), "odds": "x"}) == []


def test_en_vivo_no_reintenta_ni_espera() -> None:
    from app.sports_data.apisports_football import live_client

    llamadas: list[int] = []

    def caido(_: httpx.Request) -> httpx.Response:
        llamadas.append(1)
        return httpx.Response(503)

    proveedor = live_client(LLAVE, transport=httpx.MockTransport(caido))
    with pytest.raises(SportsProviderError):
        proveedor.live()
    assert len(llamadas) == 1


# --------------------------------------------------------------------------
# Cuotas en bloque
# --------------------------------------------------------------------------


def _item_cuotas(partido: int, linea: str) -> dict[str, Any]:
    cuerpo = _odds_body([{"id": 5, "name": "x", "values": [{"value": f"Over {linea}", "odd": "1.90"}]}])
    item: dict[str, Any] = cuerpo["response"][0]
    item["fixture"]["id"] = partido
    return item


def test_cuotas_del_dia_en_bloque_solo_de_los_partidos_pedidos() -> None:
    api = Api()
    paginas = {1: [_item_cuotas(1, "1.5"), _item_cuotas(2, "2.5")], 2: [_item_cuotas(3, "3.5")]}

    def responder(request: httpx.Request) -> httpx.Response:
        page = int(request.url.params.get("page", "1"))
        assert request.url.params["date"] == "2026-12-26" and request.url.params["timezone"] == "UTC"
        return httpx.Response(200, json=_envelope("odds", paginas[page], current=page, total=2))

    api.routes["/odds"] = responder
    bloque = _provider(api).odds_for_day(date(2026, 12, 26), {"1", "3", "9"})
    assert {ref: [o.line for o in cuotas] for ref, cuotas in bloque.items()} == {
        "1": [Decimal("1.5")],
        "3": [Decimal("3.5")],
    }
    assert len(api.calls) == 2


def test_el_bloque_da_las_mismas_cuotas_que_el_partido() -> None:
    api = Api()
    api.json("/odds", _envelope("odds", [_item_cuotas(7, "2.5")]))
    p = _provider(api)
    assert p.odds_for_day(date(2026, 12, 26), {"7"})["7"] == p.odds("7")


def test_un_bloque_a_medias_es_un_error() -> None:
    api = Api()

    def responder(request: httpx.Request) -> httpx.Response:
        if request.url.params.get("page") == "2":
            return httpx.Response(500)
        return httpx.Response(200, json=_envelope("odds", [_item_cuotas(1, "1.5")], total=2))

    api.routes["/odds"] = responder
    with pytest.raises(SportsProviderError):
        _provider(api).odds_for_day(date(2026, 12, 26), {"1"})


# ---------- Escudos (2026-12-24) ----------


def test_el_calendario_y_las_ligas_traen_la_direccion_de_los_escudos() -> None:
    escudo = "https://media.api-sports.io/football/teams/967.png"
    logo = "https://media.api-sports.io/football/leagues/39.png"
    partido = _fixture(short="NS", goals=(None, None), halftime=(None, None))
    partido["teams"]["home"]["logo"] = escudo
    partido["teams"]["away"]["logo"] = "https://otro.example/968.png"
    api = Api()
    api.json("/fixtures", _envelope("fixtures", [partido]))
    api.json("/leagues", _envelope("leagues", [{
        "league": {"id": 39, "name": "Premier League", "logo": logo}, "country": {"name": "England"},
        "seasons": [{"year": 2026, "current": True}],
    }]))  # fmt: skip
    proveedor = _provider(api)
    (evento,) = proveedor.fixtures(date(2026, 12, 12))
    assert (evento.home_image_url, evento.away_image_url) == (escudo, None)
    assert [liga.image_url for liga in proveedor.competitions(Sport.football)] == [logo]


# --------------------------------------------------------------------------
# Las faltas del primer tiempo, con el partido en juego (2026-12-30)
# --------------------------------------------------------------------------


def _faltas(*equipos: dict[str, Any]) -> tuple[Any, ...]:
    api = Api()
    api.json("/fixtures/statistics", _envelope("fixtures/statistics", list(equipos)))
    leidas = _provider(api).first_half_fouls("1557538", "967", "968")
    assert [c.url.params.get("half") for c in api.calls] == ["true"]
    return leidas


def test_en_el_segundo_tiempo_se_leen_las_faltas_del_primero() -> None:
    """Las cifras son las de Coventry-Brentford (1557538) en el minuto 88, el 2026-12-30."""
    leidas = _faltas(
        _stats(967, {"Fouls": 10}, {"Fouls": 6}, {"Fouls": 4}), _stats(968, {"Fouls": 9}, {"Fouls": 5}, {"Fouls": 4})
    )
    assert {(s.side, s.period, s.stat, s.value) for s in leidas} == {
        ("home", Period.first_half, "fouls", Decimal(6)),
        ("away", Period.first_half, "fouls", Decimal(5)),
    }


def test_un_segundo_tiempo_recien_empezado_llega_en_cero_y_sirve() -> None:
    # Ipswich-Chelsea (1557543) en el minuto 46.
    leidas = _faltas(
        _stats(967, {"Fouls": 1}, {"Fouls": 1}, {"Fouls": 0}), _stats(968, {"Fouls": 7}, {"Fouls": 7}, {"Fouls": 0})
    )
    assert [s.value for s in leidas] == [1, 7]


def test_sin_empezar_el_segundo_tiempo_el_primero_puede_no_estar_completo() -> None:
    # En el primer tiempo y en el descanso, las del segundo llegan en null.
    assert _faltas(
        _stats(967, {"Fouls": 4}, {"Fouls": 4}, {"Fouls": None}), _stats(968, {"Fouls": 5}, {"Fouls": 5}, {"Fouls": None})
    ) == ()


@pytest.mark.parametrize(
    "visitante",
    [
        _stats(968, {"Fouls": 9}, {"Fouls": None}, {"Fouls": None}),
        # Los dos tiempos no suman el partido: no se sabe cual esta mal.
        _stats(968, {"Fouls": 9}, {"Fouls": 5}, {"Fouls": 2}),
        _stats(999, {"Fouls": 9}, {"Fouls": 5}, {"Fouls": 4}),
    ],
)
def test_a_un_equipo_le_falta_el_dato_o_no_cuadra_y_no_se_guarda_ninguno(visitante: dict[str, Any]) -> None:
    assert _faltas(_stats(967, {"Fouls": 10}, {"Fouls": 6}, {"Fouls": 4}), visitante) == ()
