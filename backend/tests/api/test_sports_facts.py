"""`GET /sports/events/{id}/facts`: los ultimos partidos que acompanian a una opcion."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import or_, select

from app.models import SportsEvent, SportsEventStat
from tests.api.conftest import auth
from tests.api.deportes_util import Liga, LigaNba

AHORA = datetime(2031, 6, 10, 17, 0, tzinfo=UTC)
VACIA = {"teams": [], "player": None, "referee": None}
SIN_ARBITRO = {**VACIA, "referee": {"name": None, "games": 0, "average": None}}


def _pedir(client: TestClient, token: str, ev_id: object, estado: int = 200, **params) -> dict:
    r = client.get(f"/sports/events/{ev_id}/facts", params=params, headers=auth(token))
    assert r.status_code == estado, r.text
    return r.json()


def test_cuenta_los_ultimos_diez_de_cada_equipo(client: TestClient, user_token: str, db, deportes_abierto) -> None:
    liga = Liga(db, AHORA)
    ev = liga.partido(AHORA + timedelta(hours=5))
    datos = _pedir(client, user_token, ev.id, market_key="football.fouls", selection="over", line="9.5")
    assert datos["player"] is None
    assert [t["side"] for t in datos["teams"]] == ["home", "away"]
    # La misma cuenta, a mano sobre la base.
    for fila, equipo in zip(datos["teams"], (ev.home_id, ev.away_id), strict=True):
        ultimos = db.execute(
            select(SportsEvent)
            .where(
                SportsEvent.status == "finished",
                SportsEvent.competition_id == liga.comp.id,
                or_(SportsEvent.home_id == equipo, SportsEvent.away_id == equipo),
            )
            .order_by(SportsEvent.starts_at.desc())
            .limit(10)
        ).scalars()
        propios, rivales = [], []
        for p in ultimos:
            for s in db.execute(select(SportsEventStat).where(SportsEventStat.event_id == p.id, SportsEventStat.stat == "fouls")).scalars():
                (propios if s.participant_id == equipo else rivales).append(float(s.value))
        assert fila["games"] == 10 and fila["voids"] == 0 and fila["as_rival"] is False
        assert fila["averages"] == {"games": 10, "own": sum(propios) / 10, "rival": sum(rivales) / 10}
        assert fila["hits"] == sum(a + b > 9.5 for a, b in zip(propios, rivales, strict=True))


def test_sin_datos_suficientes_va_vacia(client: TestClient, user_token: str, db, deportes_abierto) -> None:
    liga = Liga(db, AHORA)
    ev = liga.partido(AHORA + timedelta(hours=5))
    # La liga no trae amarillas, y a mas de un anio de sus partidos no queda ninguno.
    assert _pedir(client, user_token, ev.id, market_key="football.yellow_cards", selection="over", line="4.5") == SIN_ARBITRO
    lejos = liga.partido(AHORA + timedelta(days=400))
    assert _pedir(client, user_token, lejos.id, market_key="football.fouls", selection="over", line="9.5") == SIN_ARBITRO


def test_no_cuenta_partidos_posteriores_al_del_analisis(client: TestClient, user_token: str, db, deportes_abierto) -> None:
    liga = Liga(db, AHORA)
    # Antes de este partido solo hay tres fechas: no alcanza, aunque despues haya mas.
    viejo = liga.partido(AHORA - timedelta(days=7 * 18, hours=-1))
    assert _pedir(client, user_token, viejo.id, market_key="football.fouls", selection="over", line="9.5") == SIN_ARBITRO


def test_mercado_de_jugador(client: TestClient, user_token: str, db, deportes_abierto) -> None:
    liga = LigaNba(db, AHORA)
    ev = liga.partido(AHORA + timedelta(hours=5))
    jugador = str(liga.jugadores["Jaylen Brown"].id)
    base = {"market_key": "basketball.player_points", "selection": "over", "line": "24.5"}
    datos = _pedir(client, user_token, ev.id, player_id=jugador, **base)
    assert datos["teams"] == []
    assert (datos["player"]["games"], datos["player"]["minutes"]) == (10, 34.0)
    assert 0 <= datos["player"]["hits"] <= 10 and 15 < datos["player"]["average"] < 35
    assert _pedir(client, user_token, ev.id, player_id=str(uuid.uuid4()), **base) == VACIA
    assert _pedir(client, user_token, ev.id, 422, **base)["detail"]["code"] == "player_required"


def test_valida_la_opcion_y_el_partido(client: TestClient, user_token: str, db, deportes_abierto) -> None:
    liga = Liga(db, AHORA)
    ev = liga.partido(AHORA + timedelta(hours=5))
    faltas = {"market_key": "football.fouls", "selection": "over"}
    assert _pedir(client, user_token, ev.id, 422, **faltas)["detail"]["code"] == "line_required"
    assert _pedir(client, user_token, ev.id, 422, market_key="x", selection="over")["detail"]["code"] == "unknown_market"
    _pedir(client, user_token, uuid.uuid4(), 404, **faltas, line="9.5")


def test_el_arbitro_va_con_su_promedio_en_faltas(client: TestClient, user_token: str, db, deportes_abierto) -> None:
    liga = Liga(db, AHORA)
    ev = liga.partido(AHORA + timedelta(hours=5))
    ev.referee_name = "A. Rojas"
    pasados = db.execute(
        select(SportsEvent)
        .where(SportsEvent.status == "finished", SportsEvent.competition_id == liga.comp.id)
        .order_by(SportsEvent.starts_at.desc())
    ).scalars().all()  # fmt: skip
    suyos = [p for i, p in enumerate(pasados) if i % 3 == 0][:12]
    for p in suyos:
        p.referee_name = "A. Rojas"
    db.commit()

    def total(p: SportsEvent) -> float:
        filas = db.execute(select(SportsEventStat.value).where(SportsEventStat.event_id == p.id, SportsEventStat.stat == "fouls"))
        return float(sum(filas.scalars()))

    opcion = {"selection": "over", "line": "9.5"}
    arbitro = _pedir(client, user_token, ev.id, market_key="football.fouls", **opcion)["referee"]
    assert arbitro == {"name": "A. Rojas", "games": 10, "average": sum(total(p) for p in suyos[:10]) / 10}
    assert _pedir(client, user_token, ev.id, market_key="football.corners", **opcion)["referee"] is None
