"""Tests del adaptador de API-NBA (api-sports.io, v2), sobre un transporte HTTP simulado.

Las respuestas tienen la forma de las que dio la API con la llave el
2026-12-11 (`/games`, `/players/statistics`), recortadas. Ningun test sale a la red.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import httpx
import pytest

from app.sports_data.apisports_nba import ApiSportsNba, player_key, same_team
from app.sports_data.base import SportsProviderError

LLAVE = "llave-solo-para-tests"


def _envelope(get: str, response: Any, *, errors: Any = None) -> dict[str, Any]:
    return {"get": get, "parameters": {}, "errors": errors or [], "results": len(response), "response": response}


def _team(team_id: int, name: str, nickname: str) -> dict[str, Any]:
    return {"id": team_id, "name": name, "nickname": nickname, "code": name[:3].upper()}


def _game(game_id: int, start: str, home: dict[str, Any], away: dict[str, Any], status: int = 3, stage: int = 2) -> dict[str, Any]:
    return {
        "id": game_id,
        "league": "standard",
        "season": 2026,
        "date": {"start": start, "end": None},
        "stage": stage,
        "status": {"short": status, "long": "Finished"},
        "teams": {"home": home, "visitors": away},
    }


def _row(player_id: int, first: str, last: str, team: dict[str, Any], game_id: int, minutes: Any, pts: Any, reb: Any, ast: Any) -> dict[str, Any]:
    return {
        "player": {"id": player_id, "firstname": first, "lastname": last},
        "team": team,
        "game": {"id": game_id},
        "points": pts,
        "min": minutes,
        "totReb": reb,
        "assists": ast,
        "comment": None,
    }


HORNETS = _team(5, "Charlotte Hornets", "Hornets")
KNICKS = _team(24, "New York Knicks", "Knicks")
CLIPPERS = _team(16, "LA Clippers", "Clippers")


class Api:
    def __init__(self) -> None:
        self.calls: list[httpx.Request] = []
        self.routes: dict[tuple[str, tuple[tuple[str, str], ...]], Any] = {}

    def json(self, path: str, params: dict[str, str], body: Any) -> None:
        self.routes[(path, tuple(sorted(params.items())))] = body

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request)
        key = (request.url.path, tuple(sorted(request.url.params.items())))
        if key not in self.routes:
            return httpx.Response(404)
        return httpx.Response(200, json=self.routes[key])


def _provider(api: Api) -> ApiSportsNba:
    return ApiSportsNba(api_key=LLAVE, transport=httpx.MockTransport(api.handler), sleep=lambda _: None)


def test_detalle_del_partido_por_fecha_y_equipos() -> None:
    api = Api()
    api.json(
        "/games",
        {"date": "2026-12-11"},
        _envelope("games", [_game(18156, "2026-12-11T00:00:00.000Z", HORNETS, KNICKS), _game(18166, "2026-12-11T03:30:00.000Z", CLIPPERS, HORNETS)]),
    )
    api.json(
        "/players/statistics",
        {"game": "18156"},
        _envelope(
            "players/statistics",
            [
                _row(3431, "Moussa", "Diabate", HORNETS, 18156, "36", 15, 9, 3),
                _row(2146, "Jalen", "Brunson", KNICKS, 18156, "34:30", 30, 3, 7),
                _row(99, "Sin", "Datos", KNICKS, 18156, None, None, None, None),
            ],
        ),
    )
    box = _provider(api).box_score(datetime(2026, 12, 11, 0, 0, tzinfo=UTC), "Charlotte Hornets", "New York Knicks")
    assert box is not None
    assert box.game_ref == "18156"
    by_name = {p.name: p for p in box.players}
    assert by_name["Moussa Diabate"].side == "home"
    assert by_name["Moussa Diabate"].minutes == Decimal("36")
    assert (by_name["Moussa Diabate"].points, by_name["Moussa Diabate"].rebounds, by_name["Moussa Diabate"].assists) == (15, 9, 3)
    assert by_name["Jalen Brunson"].side == "away"
    assert by_name["Jalen Brunson"].minutes == Decimal("34.5")
    # Sin minutos ni datos: el proveedor no dice nada de el, no va.
    assert "Sin Datos" not in by_name
    for request in api.calls:
        assert request.headers["x-apisports-key"] == LLAVE
        assert LLAVE not in str(request.url)


def test_sin_terminar_o_sin_partido_no_hay_detalle() -> None:
    api = Api()
    api.json("/games", {"date": "2026-12-12"}, _envelope("games", [_game(1, "2026-12-12T01:00:00.000Z", HORNETS, KNICKS, status=2)]))
    nba = _provider(api)
    assert nba.box_score(datetime(2026, 12, 12, 1, 0, tzinfo=UTC), "Charlotte Hornets", "New York Knicks") is None
    assert nba.box_score(datetime(2026, 12, 12, 1, 0, tzinfo=UTC), "Boston Celtics", "San Antonio Spurs") is None


def test_el_calendario_de_un_dia_se_pide_una_sola_vez() -> None:
    api = Api()
    api.json("/games", {"date": "2026-12-11"}, _envelope("games", [_game(18156, "2026-12-11T00:00:00.000Z", HORNETS, KNICKS)]))
    api.json("/players/statistics", {"game": "18156"}, _envelope("players/statistics", []))
    nba = _provider(api)
    nba.box_score(datetime(2026, 12, 11, tzinfo=UTC), "Charlotte Hornets", "New York Knicks")
    nba.box_score(datetime(2026, 12, 11, tzinfo=UTC), "LA Clippers", "Charlotte Hornets")
    assert [c.url.path for c in api.calls].count("/games") == 1


def test_temporada_completa_por_equipo_sin_pretemporada() -> None:
    api = Api()
    api.json(
        "/games",
        {"league": "standard", "season": "2025"},
        _envelope(
            "games",
            [
                _game(10, "2025-10-02T16:00:00.000Z", HORNETS, KNICKS, stage=1),
                _game(11, "2025-10-22T00:00:00.000Z", HORNETS, KNICKS, stage=2),
                _game(12, "2026-05-01T00:00:00.000Z", KNICKS, HORNETS, stage=3),
            ],
        ),
    )
    for team in (HORNETS, KNICKS):
        rows = [_row(team["id"] * 100, "A", str(team["id"]), team, g, "30", 10, 5, 2) for g in (10, 11, 12)]
        api.json("/players/statistics", {"season": "2025", "team": str(team["id"])}, _envelope("players/statistics", rows))
    boxes = list(_provider(api).season_box_scores(2025))
    assert [b.game_ref for b in boxes] == ["11", "12"]
    assert {b.season for b in boxes} == {"2025"}
    assert boxes[1].home_name == "New York Knicks"
    assert {p.side for p in boxes[1].players} == {"home", "away"}


def test_la_temporada_pide_solo_los_equipos_de_los_partidos_que_faltan() -> None:
    api = Api()
    api.json("/games", {"league": "standard", "season": "2025"}, _envelope("games", [
        _game(11, "2026-01-10T00:00:00.000Z", HORNETS, KNICKS),
        _game(12, "2026-01-12T00:00:00.000Z", KNICKS, HORNETS),
        _game(13, "2026-01-12T03:30:00.000Z", CLIPPERS, HORNETS),
    ]))  # fmt: skip
    for team in (HORNETS, KNICKS):
        rows = [_row(team["id"] * 100, "A", str(team["id"]), team, g, "30", 10, 5, 2) for g in (11, 12, 13)]
        api.json("/players/statistics", {"season": "2025", "team": str(team["id"])}, _envelope("players/statistics", rows))
    # Solo falta el 12, y la base lo tiene con local y visitante al reves.
    faltan = [(datetime(2026, 1, 12, 0, 30, tzinfo=UTC), "Charlotte Hornets", "New York Knicks")]
    assert [b.game_ref for b in _provider(api).season_box_scores(2025, faltan)] == ["12"]
    # Una de partidos y una por cada uno de los dos equipos: los Clippers no se piden.
    assert len(api.calls) == 3


FALTA = [(datetime(2026, 1, 10, tzinfo=UTC), "Charlotte Hornets", "New York Knicks")]


def test_una_temporada_que_llega_vacia_es_un_error() -> None:
    # Sin esto, todos sus partidos quedarian como "la API-NBA no los tiene".
    api = Api()
    api.json("/games", {"league": "standard", "season": "2025"}, _envelope("games", []))
    with pytest.raises(SportsProviderError):
        list(_provider(api).season_box_scores(2025, FALTA))


def test_un_partido_con_los_jugadores_de_un_solo_equipo_va_sin_jugadores() -> None:
    api = Api()
    api.json("/games", {"league": "standard", "season": "2025"}, _envelope("games", [_game(11, "2026-01-10T00:00:00.000Z", HORNETS, KNICKS)]))
    api.json("/players/statistics", {"season": "2025", "team": "5"}, _envelope("x", [_row(1, "A", "B", HORNETS, 11, "30", 1, 1, 1)]))
    api.json("/players/statistics", {"season": "2025", "team": "24"}, _envelope("x", []))
    assert [(b.game_ref, b.players) for b in _provider(api).season_box_scores(2025, FALTA)] == [("11", ())]


def test_si_ningun_partido_que_falta_esta_en_la_temporada_no_pide_equipos() -> None:
    api = Api()
    api.json("/games", {"league": "standard", "season": "2025"}, _envelope("games", [_game(11, "2026-01-10T00:00:00.000Z", HORNETS, KNICKS)]))
    faltan = [(datetime(2025, 10, 5, tzinfo=UTC), "Charlotte Hornets", "New York Knicks")]
    assert list(_provider(api).season_box_scores(2025, faltan)) == []
    assert len(api.calls) == 1


def test_error_de_la_api_es_un_error() -> None:
    api = Api()
    api.json("/games", {"date": "2026-12-11"}, _envelope("games", [], errors={"token": "Invalid"}))
    with pytest.raises(SportsProviderError):
        _provider(api).box_score(datetime(2026, 12, 11, tzinfo=UTC), "Charlotte Hornets", "New York Knicks")


@pytest.mark.parametrize(
    ("basket", "team", "same"),
    [
        ("Los Angeles Clippers", CLIPPERS, True),
        ("Portland Trail Blazers", _team(29, "Portland Trail Blazers", "Trail Blazers"), True),
        ("Charlotte Hornets", HORNETS, True),
        ("New York Knicks", HORNETS, False),
    ],
)
def test_mismo_equipo_por_nombre_o_apodo(basket: str, team: dict[str, Any], same: bool) -> None:
    assert same_team(basket, team) is same


def test_clave_del_nombre_del_jugador() -> None:
    assert player_key("Nikola Jokić") == player_key("Nikola Jokic")
    assert player_key("Jaren Jackson Jr.") == player_key("Jaren Jackson")
    assert player_key("Karl-Anthony Towns") == player_key("karl anthony towns")
    assert player_key("Kelly Oubre Jr") == player_key("Kelly Oubre")
    assert player_key("De'Aaron Fox") == player_key("DeAaron Fox")


def test_local_y_visitante_al_reves_se_alinean_con_el_partido() -> None:
    # Copa en cancha neutral: API-NBA puede poner de local al que API-Basketball pone de visitante.
    api = Api()
    api.json("/games", {"date": "2026-12-12"}, _envelope("games", [_game(7, "2026-12-12T01:00:00.000Z", KNICKS, HORNETS)]))
    api.json(
        "/players/statistics",
        {"game": "7"},
        _envelope("players/statistics", [
            _row(2146, "Jalen", "Brunson", KNICKS, 7, "36", 30, 3, 7),
            _row(3431, "Moussa", "Diabate", HORNETS, 7, "30", 15, 9, 3),
        ]),
    )  # fmt: skip
    box = _provider(api).box_score(datetime(2026, 12, 12, 1, 0, tzinfo=UTC), "Charlotte Hornets", "New York Knicks")
    assert box is not None
    assert (box.home_name, box.away_name) == ("Charlotte Hornets", "New York Knicks")
    lados = {p.name: p.side for p in box.players}
    assert lados == {"Moussa Diabate": "home", "Jalen Brunson": "away"}


def test_dos_partidos_de_los_mismos_equipos_el_mismo_dia_utc() -> None:
    # Miami y Chicago, 1-feb-2026 UTC: uno a la 01:00 (noche del 31 en EE. UU.) y otro a las 23:00.
    api = Api()
    api.json("/games", {"date": "2026-02-01"}, _envelope("games", [
        _game(16220, "2026-02-01T01:00:00.000Z", HORNETS, KNICKS),
        _game(16233, "2026-02-01T23:00:00.000Z", HORNETS, KNICKS),
    ]))  # fmt: skip
    api.json("/players/statistics", {"game": "16220"}, _envelope("players/statistics", [
        _row(3431, "Moussa", "Diabate", HORNETS, 16220, "36", 15, 9, 3)]))  # fmt: skip
    api.json("/players/statistics", {"game": "16233"}, _envelope("players/statistics", [
        _row(3431, "Moussa", "Diabate", HORNETS, 16233, "30", 4, 2, 1)]))  # fmt: skip
    nba = _provider(api)
    tarde = nba.box_score(datetime(2026, 2, 1, 23, 0, tzinfo=UTC), "Charlotte Hornets", "New York Knicks")
    temprano = nba.box_score(datetime(2026, 2, 1, 1, 0, tzinfo=UTC), "Charlotte Hornets", "New York Knicks")
    assert tarde is not None and tarde.game_ref == "16233"
    assert temprano is not None and temprano.game_ref == "16220"
    # Un partido que no esta a menos de 3 horas de ninguno no toma el detalle de otro.
    assert nba.box_score(datetime(2026, 2, 1, 12, 0, tzinfo=UTC), "Charlotte Hornets", "New York Knicks") is None
