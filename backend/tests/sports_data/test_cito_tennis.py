"""Tests del adaptador de tenis de Cito (TennisAPI.dev), sobre un transporte HTTP simulado.

Las respuestas tienen la forma de las que dio la API real con la cuenta gratis
el 2026-12-10 (calendario, detalle de un partido terminado y de uno retirado,
cuotas), recortadas a los campos que se leen. Documentacion leida el mismo
dia: https://citoapi.com/docs/api/tennis/. Ningun test sale a la red.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

import httpx
import pytest

from app.core.config import get_settings
from app.engine.sports.markets import Period, Sport
from app.sports_data import get_provider
from app.sports_data.base import SportsProviderError, SportsProviderUnavailable
from app.sports_data.cito_tennis import CitoTennis

LLAVE = "cito_llave-solo-para-tests"


@pytest.fixture(autouse=True)
def _ajustes_limpios() -> Any:
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _jugador(ref: str, nombre: str) -> dict[str, Any]:
    return {"id": ref, "name": nombre, "ioc": "ARG", "canonical_id": ref}


def _fila_calendario(
    ref: str = "4911775",
    *,
    tour: str = "ATP",
    circuit: str = "tour",
    status: str = "SCHEDULED",
    surface: str = "Clay",
    match_type: str = "singles",
    tournament_id: str = "atp_2026_2813",
    qualifying_round: object = None,
) -> dict[str, Any]:
    return {
        "id": f"m_{ref}",
        "match_id": f"m_{ref}",
        "canonical_id": f"m_2026_{ref}",
        "canonical_tournament_id": tournament_id,
        "tournament_id": tournament_id,
        "tournament_name": "Rio de Janeiro",
        "circuit": circuit,
        "tour": tour,
        "match_type": match_type,
        "status": status,
        "outcome": None,
        "surface": surface,
        "qualifying_round": qualifying_round,
        "scheduled_at": "2026-12-11T13:00:00+00:00",
        "starts_at": "2026-12-11T13:00:00+00:00",
        "player1": _jugador("atp_144973", "Santiago Rodriguez Taverna"),
        "player2": _jugador("atp_106380", "Otro Jugador"),
        "score": None,
    }


def _calendario(items: list[dict[str, Any]], *, page: int = 1, has_next: bool = False) -> dict[str, Any]:
    return {
        "success": True,
        "date": "2026-12-11",
        "total": len(items),
        "page": page,
        "page_size": 50,
        "has_next": has_next,
        "items": items,
    }


def _sets(*juegos: tuple[int, int]) -> list[dict[str, Any]]:
    return [
        {"set_number": i, "player1_games": a, "player2_games": b, "tiebreak": None, "tiebreak_points": None}
        for i, (a, b) in enumerate(juegos, start=1)
    ]


def _detalle(
    *,
    status: str = "COMPLETED",
    score: str = "6-4 1-6 6-3",
    sets: list[dict[str, Any]] | None = None,
    ganador: str = "atp_106290",
    stats: dict[str, Any] | None = None,
    best_of: int | None = 3,
    level: str = "C",
) -> dict[str, Any]:
    return {
        "success": True,
        "id": "m_2026_4908224",
        "canonical_id": "m_2026_4908224",
        "status": status,
        "outcome": status,
        "score": score,
        "best_of": best_of,
        "surface": "Hard",
        "tour": "ATP",
        "circuit": None,
        "starts_at": "2026-12-10T04:00:00+00:00",
        "scheduled_at": "2026-12-10T04:00:00+00:00",
        "winner_id": ganador,
        "tournament_id": "atp_2026_2900",
        "tournament": {"id": "atp_2026_2900", "level": level, "category": "challenger"},
        "player1": _jugador("atp_106290", "Filip Peliwo"),
        "player2": _jugador("atp_129911", "Marat Sharipov"),
        "sets": _sets((6, 4), (1, 6), (6, 3)) if sets is None else sets,
        "stats": {
            "winner": {"service_points_played": 90, "service_points_won": 56, "aces": 1},
            "loser": {"service_points_played": 70, "service_points_won": 49, "aces": 15},
        }
        if stats is None
        else stats,
    }


def _mercado(
    key: str,
    outcomes: list[tuple[str, float, float | None, str | None]],
    *,
    line: float | None = None,
    set_number: int | None = None,
    status: str = "open",
    last_update: str = "2026-12-10T16:06:25.646000+00:00",
) -> dict[str, Any]:
    return {
        "key": key,
        "set_number": set_number,
        "line": line,
        "status": status,
        "is_closing": False,
        "captured_at": "2026-12-10T17:09:34.375689+00:00",
        "last_update": last_update,
        "outcomes": [{"name": n, "price": p, "point": pt, "player_id": pid} for n, p, pt, pid in outcomes],
    }


P1, P2 = "atp_210382", "atp_106034"


def _cuotas(bookmakers: list[dict[str, Any]], *, home: str = P1, away: str = P2) -> dict[str, Any]:
    return {
        "success": True,
        "match_id": "m_2026_4911837",
        "available": True,
        "home": {"name": "Maximus Jones", "player_id": home},
        "away": {"name": "Yasutaka Uchiyama", "player_id": away},
        "bookmakers": bookmakers,
    }


def _pinnacle() -> dict[str, Any]:
    return {
        "key": "pinnacle",
        "markets": [
            _mercado("h2h", [("Maximus Jones", 1.7194, None, P1), ("Yasutaka Uchiyama", 2.21, None, P2)]),
            _mercado(
                "set_winner",
                [("Maximus Jones", 1.7519, None, P1), ("Yasutaka Uchiyama", 2.14, None, P2)],
                set_number=1,
            ),
            _mercado("spreads", [("Maximus Jones", 1.8929, -1.5, P1), ("Yasutaka Uchiyama", 1.9615, 1.5, P2)], line=-1.5),
            _mercado(
                "spreads",
                [("Maximus Jones", 1.885, -1, P1), ("Yasutaka Uchiyama", 1.9524, 1, P2)],
                line=-1,
                status="suspended",
            ),
            _mercado("totals", [("Over", 1.9615, 23, None), ("Under", 1.9091, 23, None)], line=23),
            _mercado("set_totals", [("Over", 2.39, 2.5, None), ("Under", 1.625, 2.5, None)], line=2.5),
            _mercado(
                "set_handicap",
                [("Maximus Jones", 2.73, -1.5, P1), ("Yasutaka Uchiyama", 1.5, 1.5, P2)],
                line=-1.5,
            ),
            _mercado("totals", [], line=21.5, status="illiquid"),
        ],
    }


class Api:
    """La API simulada: respuestas por ruta, y lo que se pidio."""

    def __init__(self, routes: dict[str, list[httpx.Response]]) -> None:
        self.routes = routes
        self.requests: list[httpx.Request] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        queue = self.routes.get(request.url.path)
        if not queue:
            return httpx.Response(404, json={"success": False, "error": {"code": "NOT_FOUND"}})
        return queue.pop(0) if len(queue) > 1 else queue[0]


def _ok(body: dict[str, Any], **headers: str) -> httpx.Response:
    return httpx.Response(200, json=body, headers=headers)


def _provider(api: Api, sleeps: list[float] | None = None) -> CitoTennis:
    registro = sleeps if sleeps is not None else []
    return CitoTennis(api_key=LLAVE, transport=httpx.MockTransport(api.handler), sleep=registro.append)


BASE = "/api/v1/tennis"


# ---------- Resultados ----------


def test_retiro_se_lee_del_proveedor() -> None:
    # "4-6 4-1 RET": el proveedor manda solo el set terminado; el retiro fue en el 2.
    detalle = _detalle(status="RETIREMENT", score="4-6 4-1 RET", sets=_sets((4, 6)), ganador="atp_106290")
    api = Api({f"{BASE}/matches/m_2026_4908224": [_ok(detalle)]})
    data = _provider(api).result("m_2026_4908224")
    assert data.status == "retired"
    assert data.periods_json == {"sets": [[4, 6]], "retired_in_set": 2}
    assert (data.home_score, data.away_score) == (0, 1)


def test_partido_terminado_con_sets_y_saque() -> None:
    api = Api({f"{BASE}/matches/m_2026_4908224": [_ok(_detalle())]})
    data = _provider(api).result("m_2026_4908224")
    assert data.provider_ref == "m_2026_4908224"
    assert data.status == "finished"
    assert (data.competition_ref, data.season) == ("ATP", "2026")
    assert data.starts_at == datetime(2026, 12, 10, 4, 0, tzinfo=UTC)
    assert (data.home_ref, data.away_ref) == ("atp_106290", "atp_129911")
    assert (data.surface, data.best_of) == ("Hard", 3)
    assert (data.home_score, data.away_score) == (2, 1)
    assert data.periods_json == {"sets": [[6, 4], [1, 6], [6, 3]]}
    stats = {(s.side, s.period, s.stat): s.value for s in data.stats}
    # El ganador es el jugador 1: su saque es el del local.
    assert stats == {
        ("home", Period.full, "service_points_played"): Decimal(90),
        ("home", Period.full, "service_points_won"): Decimal(56),
        ("away", Period.full, "service_points_played"): Decimal(70),
        ("away", Period.full, "service_points_won"): Decimal(49),
    }


def test_las_estadisticas_del_ganador_van_con_su_lado() -> None:
    detalle = _detalle(ganador="atp_129911", sets=_sets((4, 6), (6, 1), (3, 6)))
    data = _provider(Api({f"{BASE}/matches/x": [_ok(detalle)]})).result("x")
    stats = {(s.side, s.stat): s.value for s in data.stats}
    assert stats[("away", "service_points_won")] == Decimal(56)
    assert stats[("home", "service_points_won")] == Decimal(49)
    assert (data.home_score, data.away_score) == (1, 2)


def test_un_dato_de_saque_que_falta_no_se_inventa() -> None:
    stats = {"winner": {"service_points_played": 90, "service_points_won": None}, "loser": {}}
    data = _provider(Api({f"{BASE}/matches/x": [_ok(_detalle(stats=stats))]})).result("x")
    assert [(s.side, s.stat) for s in data.stats] == [("home", "service_points_played")]


@pytest.mark.parametrize(
    ("status", "esperado"),
    [
        ("WALKOVER", "cancelled"),
        ("DEFAULT", "retired"),
        ("ABANDONED", "abandoned"),
        ("CANCELLED", "cancelled"),
        ("POSTPONED", "postponed"),
        ("SUSPENDED", "suspended"),
        ("SCHEDULED", "scheduled"),
        ("LIVE", "live"),
    ],
)
def test_estados_del_proveedor(status: str, esperado: str) -> None:
    detalle = _detalle(status=status, sets=[] if status != "LIVE" else _sets((3, 2)))
    data = _provider(Api({f"{BASE}/matches/x": [_ok(detalle)]})).result("x")
    assert data.status == esperado


def test_estado_desconocido_es_error() -> None:
    with pytest.raises(SportsProviderError):
        _provider(Api({f"{BASE}/matches/x": [_ok(_detalle(status="RARO"))]})).result("x")


def test_terminado_sin_sets_no_inventa_marcador() -> None:
    data = _provider(Api({f"{BASE}/matches/x": [_ok(_detalle(sets=[]))]})).result("x")
    assert (data.home_score, data.away_score, data.periods_json) == (None, None, None)


def test_grand_slam_al_mejor_de_5_si_el_proveedor_no_lo_dice() -> None:
    data = _provider(Api({f"{BASE}/matches/x": [_ok(_detalle(best_of=None, level="G"))]})).result("x")
    assert data.best_of == 5


# ---------- Calendario ----------


def test_calendario_trae_individuales_del_circuito_y_pagina() -> None:
    pagina1 = [
        _fila_calendario("1"),
        _fila_calendario("2", surface="Unknown"),  # exhibicion
        _fila_calendario("3", match_type="doubles"),
        _fila_calendario("4", circuit="itf"),
        _fila_calendario("5", status="COMPLETED"),  # su resultado llega por result()
    ]
    pagina2 = [_fila_calendario("6", tour="WTA", surface="Hard", tournament_id="wta_2026_808")]
    api = Api({f"{BASE}/schedule": [_ok(_calendario(pagina1, has_next=True)), _ok(_calendario(pagina2, page=2))]})
    eventos = _provider(api).fixtures(date(2026, 12, 11))
    assert [e.provider_ref for e in eventos] == ["m_2026_1", "m_2026_6"]
    primero = eventos[0]
    assert (primero.competition_ref, primero.season, primero.status) == ("ATP", "2026", "scheduled")
    assert (primero.surface, primero.best_of) == ("Clay", 3)
    assert primero.home_name == "Santiago Rodriguez Taverna"
    assert eventos[1].competition_ref == "WTA"
    assert [r.url.params["page"] for r in api.requests] == ["1", "2"]
    assert api.requests[0].url.params["date"] == "2026-12-11"


def test_cuadro_principal_de_un_grand_slam_masculino_al_mejor_de_5() -> None:
    filas = [
        _fila_calendario("1", surface="Hard", tournament_id="atp_2027_580"),
        _fila_calendario("2", surface="Hard", tournament_id="atp_2027_580", qualifying_round="Q1"),
        _fila_calendario("3", surface="Hard", tour="WTA", tournament_id="wta_2027_580"),
    ]
    eventos = _provider(Api({f"{BASE}/schedule": [_ok(_calendario(filas))]})).fixtures(date(2027, 1, 20))
    assert [e.best_of for e in eventos] == [5, 3, 3]


def test_competiciones_son_los_circuitos_por_anio(monkeypatch: pytest.MonkeyPatch) -> None:
    provider = _provider(Api({}))
    monkeypatch.setattr("app.sports_data.cito_tennis.current_year", lambda: 2026)
    comps = provider.competitions(Sport.tennis)
    assert {(c.provider_ref, c.season) for c in comps} == {
        ("ATP", "2026"),
        ("WTA", "2026"),
        ("ATP", "2027"),
        ("WTA", "2027"),
    }
    assert provider.competitions(Sport.football) == []


# ---------- Cuotas ----------


def test_cuotas_por_jugador_y_mercado() -> None:
    api = Api({f"{BASE}/odds/m_2026_4911837": [_ok(_cuotas([_pinnacle()]))]})
    cuotas = _provider(api).odds("m_2026_4911837")
    vistas = {(o.market_key, o.period, o.set_number, o.line, o.selection): o.odds for o in cuotas}
    assert vistas == {
        ("tennis.winner", Period.full, None, None, "home"): Decimal("1.7194"),
        ("tennis.winner", Period.full, None, None, "away"): Decimal("2.21"),
        ("tennis.set_winner", Period.set, 1, None, "home"): Decimal("1.7519"),
        ("tennis.set_winner", Period.set, 1, None, "away"): Decimal("2.14"),
        # Cada opcion del handicap con su propia linea, como la liquidacion.
        ("tennis.games_handicap", Period.full, None, Decimal("-1.5"), "home"): Decimal("1.8929"),
        ("tennis.games_handicap", Period.full, None, Decimal("1.5"), "away"): Decimal("1.9615"),
        ("tennis.games", Period.full, None, Decimal("23"), "over"): Decimal("1.9615"),
        ("tennis.games", Period.full, None, Decimal("23"), "under"): Decimal("1.9091"),
        ("tennis.sets", Period.full, None, Decimal("2.5"), "over"): Decimal("2.39"),
        ("tennis.sets", Period.full, None, Decimal("2.5"), "under"): Decimal("1.625"),
    }
    assert {o.bookmaker for o in cuotas} == {"pinnacle"}
    assert all(o.captured_at == datetime(2026, 12, 10, 16, 6, 25, 646000, tzinfo=UTC) for o in cuotas)


def test_el_lado_sale_del_id_del_jugador_del_partido() -> None:
    # La API de cuotas pone a los jugadores al reves que el partido: manda el partido.
    calendario = _fila_calendario("4911837")
    calendario["player1"] = _jugador(P2, "Yasutaka Uchiyama")
    calendario["player2"] = _jugador(P1, "Maximus Jones")
    api = Api(
        {
            f"{BASE}/schedule": [_ok(_calendario([calendario]))],
            f"{BASE}/odds/m_2026_4911837": [_ok(_cuotas([_pinnacle()]))],
        }
    )
    provider = _provider(api)
    provider.fixtures(date(2026, 12, 11))
    ganador = {o.selection: o.odds for o in provider.odds("m_2026_4911837") if o.market_key == "tennis.winner"}
    assert ganador == {"home": Decimal("2.21"), "away": Decimal("1.7194")}


def test_la_fuente_de_contratos_entre_usuarios_no_entra_al_promedio() -> None:
    mercado = {"key": "prediction-market", "markets": _pinnacle()["markets"]}
    cuotas = _provider(Api({f"{BASE}/odds/x": [_ok(_cuotas([mercado]))]})).odds("x")
    assert cuotas == []


def test_partido_sin_cuotas() -> None:
    body = {"success": True, "match_id": "x", "available": False, "bookmakers": [], "markets": []}
    assert _provider(Api({f"{BASE}/odds/x": [_ok(body)]})).odds("x") == []


# ---------- HTTP ----------


def test_la_llave_va_en_la_cabecera_y_nunca_en_un_error() -> None:
    api = Api({f"{BASE}/matches/x": [httpx.Response(401, json={"error": {"message": f"bad key {LLAVE}"}})]})
    with pytest.raises(SportsProviderError) as exc:
        _provider(api).result("x")
    assert LLAVE not in str(exc.value)
    assert api.requests[0].headers["x-api-key"] == LLAVE
    assert LLAVE not in str(api.requests[0].url)


def test_reintenta_lo_pasajero() -> None:
    sleeps: list[float] = []
    api = Api({f"{BASE}/matches/x": [httpx.Response(503), httpx.Response(429), _ok(_detalle())]})
    assert _provider(api, sleeps).result("x").status == "finished"
    assert len(sleeps) == 2


def test_sin_creditos_del_mes_no_sigue_pidiendo() -> None:
    api = Api({f"{BASE}/matches/x": [_ok(_detalle(), **{"x-ratelimit-monthly-remaining": "0"})]})
    provider = _provider(api)
    provider.result("x")
    with pytest.raises(SportsProviderError):
        provider.result("x")
    assert len(api.requests) == 1


# ---------- Eleccion del proveedor ----------


def test_get_provider_tenis_necesita_la_llave_de_cito(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SPORTS_PROVIDER", "apisports")
    monkeypatch.setenv("APISPORTS_KEY", "otra")
    monkeypatch.setenv("CITO_API_KEY", "")
    with pytest.raises(SportsProviderUnavailable):
        get_provider(Sport.tennis)
    monkeypatch.setenv("CITO_API_KEY", LLAVE)
    get_settings.cache_clear()
    assert isinstance(get_provider(Sport.tennis), CitoTennis)


# ---------- Revision final ----------


def test_retiro_en_el_primer_set_no_cuenta_el_set_a_medias() -> None:
    # Forma real ("4-2 RET"): en el primer set el proveedor manda el set en curso.
    detalle = _detalle(status="RETIREMENT", score="4-2 RET", sets=_sets((4, 2)))
    data = _provider(Api({f"{BASE}/matches/x": [_ok(detalle)]})).result("x")
    assert data.status == "retired"
    assert data.periods_json == {"sets": [], "retired_in_set": 1}
    assert (data.home_score, data.away_score) == (0, 0)


def test_retiro_con_un_set_a_medias_despues_de_uno_terminado() -> None:
    detalle = _detalle(status="RETIREMENT", score="7-6 3-1 RET", sets=_sets((7, 6), (3, 1)))
    data = _provider(Api({f"{BASE}/matches/x": [_ok(detalle)]})).result("x")
    assert data.periods_json == {"sets": [[7, 6]], "retired_in_set": 2}
    assert (data.home_score, data.away_score) == (1, 0)


def test_el_desenlace_manda_sobre_el_estado() -> None:
    detalle = _detalle(status="COMPLETED", sets=_sets((6, 4), (2, 1)))
    detalle["outcome"] = "RETIREMENT"
    data = _provider(Api({f"{BASE}/matches/x": [_ok(detalle)]})).result("x")
    assert data.status == "retired"
    assert data.periods_json == {"sets": [[6, 4]], "retired_in_set": 2}


def test_las_estadisticas_van_por_el_lado_del_ganador() -> None:
    # El id del ganador viene en otra forma que el canonico del jugador: manda winner_side.
    detalle = _detalle(ganador="atp_106290-viejo")
    detalle["winner_side"] = 1
    data = _provider(Api({f"{BASE}/matches/x": [_ok(detalle)]})).result("x")
    stats = {(s.side, s.stat): s.value for s in data.stats}
    assert stats[("home", "service_points_won")] == Decimal(56)
    assert stats[("away", "service_points_won")] == Decimal(49)


# ---------- Historial (carga de los ultimos 90 dias, 2026-12-10) ----------


def _fila_historial(ref: str, **kw: Any) -> dict[str, Any]:
    """Una fila de /matches con include=stats: el ganador viene como jugador 1."""
    fila = _detalle()
    fila.pop("success")
    fila.update(id=f"m_2026_{ref}", canonical_id=f"m_2026_{ref}", category="challenger",
                winner_partner_id=None, loser_partner_id=None)  # fmt: skip
    fila.update(kw)
    return fila


class ApiHistorial:
    """/matches por circuito y pagina; registra los parametros de cada consulta."""

    def __init__(self, pages: dict[tuple[str, str], dict[str, Any]], **headers: str) -> None:
        self.pages = pages
        self.headers = headers
        self.params: list[dict[str, str]] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        assert request.url.path == f"{BASE}/matches"
        params = dict(request.url.params)
        self.params.append(params)
        body = self.pages.get((params["tour"], params["page"]), {"items": [], "has_next": False})
        return httpx.Response(200, json={"success": True, **body}, headers=self.headers)


def _historial(api: ApiHistorial) -> CitoTennis:
    return CitoTennis(api_key=LLAVE, transport=httpx.MockTransport(api.handler), sleep=lambda s: None)


def test_historial_trae_terminados_y_retiros_del_circuito_con_su_saque() -> None:
    api = ApiHistorial({
        ("ATP", "1"): {"has_next": True, "items": [
            _fila_historial("1"),
            _fila_historial("2", status="WALKOVER", outcome="WALKOVER", sets=[], stats=None),
            _fila_historial("3", category="itf_m25"),
            _fila_historial("4", winner_partner_id="atp_9"),
            _fila_historial("5", surface="Unknown"),
        ]},
        ("ATP", "2"): {"has_next": False, "items": [
            _fila_historial("6", status="RETIREMENT", outcome="RETIREMENT", score="6-4 2-1 RET",
                            sets=_sets((6, 4), (2, 1))),
        ]},
        ("WTA", "1"): {"has_next": False, "items": [_fila_historial("7", tour="WTA")]},
    })  # fmt: skip
    eventos = list(_historial(api).history(date(2026, 9, 13), date(2026, 9, 19)))
    assert [(e.provider_ref, e.status, e.competition_ref) for e in eventos] == [
        ("m_2026_1", "finished", "ATP"),
        ("m_2026_6", "retired", "ATP"),
        ("m_2026_7", "finished", "WTA"),
    ]
    assert eventos[0].periods_json == {"sets": [[6, 4], [1, 6], [6, 3]]}
    assert {(s.side, s.stat) for s in eventos[0].stats} >= {("home", "service_points_won"), ("away", "service_points_won")}
    assert eventos[1].periods_json == {"sets": [[6, 4]], "retired_in_set": 2}
    primera = api.params[0]
    assert (primera["date_start"], primera["date_end"], primera["include"], primera["page_size"]) == (
        "2026-09-13", "2026-09-19", "stats", "100",
    )


def test_historial_va_por_semanas() -> None:
    api = ApiHistorial({})
    list(_historial(api).history(date(2026, 9, 13), date(2026, 9, 28)))
    ventanas = sorted({(p["date_start"], p["date_end"]) for p in api.params})
    assert ventanas == [("2026-09-13", "2026-09-19"), ("2026-09-20", "2026-09-26"), ("2026-09-27", "2026-09-28")]


def test_historial_se_detiene_si_cito_cobra_como_antiguo() -> None:
    api = ApiHistorial({("ATP", "1"): {"has_next": True, "items": [_fila_historial("1")]}},
                       **{"x-cito-credit-multiplier": "15"})  # fmt: skip
    with pytest.raises(SportsProviderError, match="antiguo"):
        list(_historial(api).history(date(2026, 9, 13), date(2026, 9, 19)))
    assert len(api.params) == 1


# ---------- Ranking de la semana del partido (version 2 del tenis, 2026-12-15) ----------


def test_el_resultado_trae_el_ranking_de_cada_jugador() -> None:
    detalle = _detalle()
    detalle["player1"] = {**detalle["player1"], "rank": 640, "rank_source": "cito"}
    detalle["player2"] = {**detalle["player2"], "rank": 1694, "rank_source": "cito"}
    data = _provider(Api({f"{BASE}/matches/x": [_ok(detalle)]})).result("x")
    assert (data.home_rank, data.away_rank) == (640, 1694)


def test_un_ranking_que_falta_o_no_sirve_no_se_inventa() -> None:
    detalle = _detalle()
    detalle["player1"] = {**detalle["player1"], "rank": None}
    detalle["player2"] = {**detalle["player2"], "rank": 0}
    data = _provider(Api({f"{BASE}/matches/x": [_ok(detalle)]})).result("x")
    assert (data.home_rank, data.away_rank) == (None, None)
    # El calendario de Cito no trae el ranking: el partido por jugar queda sin el.
    api = Api({f"{BASE}/schedule": [_ok(_calendario([_fila_calendario("1")]))]})
    (evento,) = _provider(api).fixtures(date(2026, 12, 11))
    assert (evento.home_rank, evento.away_rank) == (None, None)


def test_el_historial_trae_el_ranking() -> None:
    fila = _fila_historial("1")
    fila["player1"] = {**fila["player1"], "rank": 76}
    fila["player2"] = {**fila["player2"], "rank": 59}
    api = ApiHistorial({("ATP", "1"): {"has_next": False, "items": [fila]}})
    (evento,) = list(_historial(api).history(date(2026, 9, 13), date(2026, 9, 19)))
    assert (evento.home_rank, evento.away_rank) == (76, 59)


# ---------- Partidos que Cito retira (2026-12-15) ----------


def test_un_partido_que_cito_no_tiene_es_un_partido_retirado() -> None:
    from app.sports_data.base import SportsEventGone

    with pytest.raises(SportsEventGone):
        _provider(Api({})).result("m_2026_4999999")
    # Otro error del detalle sigue siendo un error del proveedor, no un retiro.
    api = Api({f"{BASE}/matches/x": [httpx.Response(403, json={"success": False})]})
    with pytest.raises(SportsProviderError) as exc:
        _provider(api).result("x")
    assert not isinstance(exc.value, SportsEventGone)


def test_el_listado_del_dia_trae_todos_los_partidos_con_sus_jugadores() -> None:
    from app.sports_data.base import ListedMatch

    terminado = _fila_calendario("7", status="COMPLETED")
    terminado["player1"] = _jugador("atp_1", "Uno")
    pagina1 = [_fila_calendario("1"), _fila_calendario("3", match_type="doubles"), terminado]
    api = Api({f"{BASE}/schedule": [_ok(_calendario(pagina1, has_next=True)), _ok(_calendario([], page=2))]})
    listado = _provider(api).listing(date(2026, 12, 13))
    assert listado == [
        ListedMatch("m_2026_1", "atp_144973", "atp_106380"),
        ListedMatch("m_2026_7", "atp_1", "atp_106380"),
    ]
    assert api.requests[0].url.params["date"] == "2026-12-13"


def test_un_listado_incompleto_no_sirve() -> None:
    api = Api({f"{BASE}/schedule": [_ok(_calendario([_fila_calendario("1")], has_next=True))]})
    with pytest.raises(SportsProviderError):
        _provider(api).listing(date(2026, 12, 13))


# ---------- Fotos (2026-12-24) ----------


def test_la_foto_del_jugador_sale_de_su_ficha() -> None:
    foto = "https://api.citoapi.com/api/v1/public/tennis/players/atp_207989-p1.jpg"
    api = Api({f"{BASE}/players/atp_207989": [_ok({"success": True, "proxied_image_url": foto})]})
    assert _provider(api).photo_url("atp_207989") == foto


@pytest.mark.parametrize("valor", [None, "https://otro.example/foto.jpg"])
def test_sin_foto_o_de_otro_servidor_no_hay_foto(valor: str | None) -> None:
    api = Api({f"{BASE}/players/atp_1": [_ok({"success": True, "proxied_image_url": valor})]})
    assert _provider(api).photo_url("atp_1") is None


def test_el_partido_trae_el_nombre_de_su_torneo() -> None:
    sin_nombre = _fila_calendario("2")
    sin_nombre["tournament_name"] = None
    api = Api({f"{BASE}/schedule": [_ok(_calendario([_fila_calendario("1"), sin_nombre]))]})
    assert [e.tournament for e in _provider(api).fixtures(date(2026, 12, 11))] == ["Rio de Janeiro", None]
