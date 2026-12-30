"""El selector de ligas y torneos (revision final del cliente, p. 8): el mismo catalogo en
las dos funciones, con las que hoy no tienen partidos. Dias de agosto de 2031."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest

from app.api.v1 import sports as sports_api
from app.models import SportsCompetition
from tests.api.conftest import auth
from tests.api.deportes_util import Liga

AHORA = datetime(2031, 8, 5, 17, 0, tzinfo=UTC)


@pytest.fixture(autouse=True)
def _hora(monkeypatch, deportes_abierto) -> None:
    monkeypatch.setattr(sports_api, "current_time", lambda: AHORA)


def _catalogo(client, token: str, sport: str = "football") -> dict:
    r = client.get("/sports/competitions", params={"sport": sport}, headers=auth(token))
    assert r.status_code == 200, r.text
    return r.json()


def _partidos(client, token: str, **params) -> list[str]:
    r = client.get("/sports/events", params={"sport": "football", **params}, headers=auth(token))
    assert r.status_code == 200, r.text
    return [e["id"] for e in r.json()["events"]]


def _fila(catalogo: dict, comp: SportsCompetition) -> dict | None:
    return next((c for c in catalogo["competitions"] if c["id"] == str(comp.id)), None)


def test_una_liga_sin_partidos_sale_y_dice_cuantos_quedan(client, user_token, db) -> None:
    con, sin, apagada = Liga(db, AHORA), Liga(db, AHORA), Liga(db, AHORA)
    apagada.comp.enabled = False
    primero = AHORA + timedelta(days=2)
    con.partido(primero + timedelta(days=1))
    con.partido(primero)
    # Uno que ya empezo no es proximo.
    con.partido(AHORA - timedelta(hours=1))
    db.commit()

    catalogo = _catalogo(client, user_token)
    fila = _fila(catalogo, con.comp)
    assert fila is not None
    assert (fila["name"], fila["country"], fila["upcoming"]) == (con.comp.name, "CO", 2)
    assert datetime.fromisoformat(fila["next_at"]) == primero
    vacia = _fila(catalogo, sin.comp)
    assert vacia is not None and (vacia["upcoming"], vacia["next_at"]) == (0, None)
    assert _fila(catalogo, apagada.comp) is None
    assert catalogo["tournaments"] == []


def test_dos_temporadas_de_una_liga_son_una_sola(client, user_token, db) -> None:
    liga = Liga(db, AHORA)
    c = liga.comp
    nueva = SportsCompetition(
        sport=c.sport, provider=c.provider, provider_ref=c.provider_ref, name=c.name, country=c.country,
        season="2032", enabled=True,
    )  # fmt: skip
    db.add(nueva)
    db.flush()
    vieja = liga.partido(AHORA + timedelta(days=1))
    siguiente = liga.partido(AHORA + timedelta(days=3))
    siguiente.competition_id = nueva.id
    db.commit()

    filas = [f for f in _catalogo(client, user_token)["competitions"] if f["name"] == c.name]
    assert [f["upcoming"] for f in filas] == [2]
    ids = _partidos(client, user_token, competition=filas[0]["id"], all_days=True)
    assert ids == [str(vieja.id), str(siguiente.id)]


def test_todos_los_dias_busca_en_el_calendario_cargado(client, user_token, db) -> None:
    liga = Liga(db, AHORA)
    hoy = liga.partido(AHORA + timedelta(hours=2))
    despues = liga.partido(AHORA + timedelta(days=4))
    # Fuera del calendario que se carga.
    liga.partido(AHORA + timedelta(days=60))
    db.commit()
    una = str(liga.comp.id)
    assert _partidos(client, user_token, competition=una) == [str(hoy.id)]
    assert _partidos(client, user_token, competition=una, all_days=True) == [str(hoy.id), str(despues.id)]


def test_el_tenis_se_busca_por_torneo(client, user_token, db) -> None:
    liga = Liga(db, AHORA)
    liga.comp.sport = "tennis"
    torneo = f"Torneo {uuid.uuid4().hex[:6]}"
    con = liga.partido(AHORA + timedelta(hours=2))
    con.tournament = torneo
    # Uno anterior a la migracion no lo tiene, y no rompe nada.
    sin = liga.partido(AHORA + timedelta(hours=3))
    db.commit()

    catalogo = _catalogo(client, user_token, "tennis")
    propio = [t for t in catalogo["tournaments"] if t["name"] == torneo]
    assert [(t["upcoming"], datetime.fromisoformat(t["next_at"])) for t in propio] == [(1, con.starts_at)]
    r = client.get(
        "/sports/events", params={"sport": "tennis", "tournament": torneo, "all_days": True}, headers=auth(user_token)
    )
    assert [(e["id"], e["tournament"]) for e in r.json()["events"]] == [(str(con.id), torneo)]
    r = client.get("/sports/events", params={"sport": "tennis", "competition": str(liga.comp.id)}, headers=auth(user_token))
    assert {e["id"]: e["tournament"] for e in r.json()["events"]} == {str(con.id): torneo, str(sin.id): None}
