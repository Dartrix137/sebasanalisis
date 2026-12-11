"""Los mercados de jugador de la NBA en la API (pedido del 2026-12-11).

Modos 2 y 3 con el jugador, los jugadores de un partido, el registro de la
apuesta con su jugador y la liquidacion con el detalle del partido. Usan dias
de abril de 2031, propios de este archivo (los de marzo son de otros tests).
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.api.v1 import sports as sports_api
from app.core.sports_settlement import settle_pending
from app.models import SportsBet, SportsPlayerStat, SportsRecommendation
from tests.api.conftest import auth
from tests.api.deportes_util import LigaNba


def _ahora(monkeypatch, dia: int) -> datetime:
    ahora = datetime(2031, 4, dia, 15, 0, tzinfo=UTC)
    monkeypatch.setattr(sports_api, "current_time", lambda: ahora)
    return ahora


def _evaluar(liga: LigaNba, ev, jugador: str | None, **cambios) -> dict:
    body = {
        "event_id": str(ev.id), "market_key": "basketball.player_points", "period": "full", "line": "24.5",
        "selection": "over", "odds": "1.90",
        "player_id": None if jugador is None else str(liga.jugadores[jugador].id),
    }  # fmt: skip
    return {**body, **cambios}


def test_los_jugadores_de_un_partido(client: TestClient, owner: dict, db, deportes_abierto, monkeypatch) -> None:
    ahora = _ahora(monkeypatch, 1)
    liga = LigaNba(db, ahora)
    ev = liga.partido(ahora + timedelta(hours=5))
    r = client.get(f"/sports/events/{ev.id}/players", headers=auth(owner["token"]))
    assert r.status_code == 200, r.text
    assert [(p["name"], p["side"]) for p in r.json()["players"]] == [
        ("Jaylen Brown", "home"),
        ("Victor Wembanyama", "away"),
    ]


def test_el_analisis_del_partido_trae_las_opciones_de_jugador(
    client: TestClient, owner: dict, db, deportes_abierto, monkeypatch
) -> None:
    ahora = _ahora(monkeypatch, 2)
    liga = LigaNba(db, ahora)
    ev = liga.partido(ahora + timedelta(hours=5))
    liga.cuotas(ev, "Jaylen Brown", {"over": 1.85, "under": 1.95}, cuando=ahora - timedelta(hours=1))
    r = client.get(f"/sports/events/{ev.id}/analysis", headers=auth(owner["token"]))
    assert r.status_code == 200, r.text
    opciones = [e for e in r.json()["evaluations"] if e["market_key"] == "basketball.player_points"]
    assert {(e["selection"], e["player_name"]) for e in opciones} == {("over", "Jaylen Brown"), ("under", "Jaylen Brown")}
    assert all(e["player_id"] == str(liga.jugadores["Jaylen Brown"].id) for e in opciones)
    assert all(e["model_probability"] is not None for e in opciones)


def test_analizar_mi_apuesta_con_jugador(client: TestClient, owner: dict, db, deportes_abierto, monkeypatch) -> None:
    ahora = _ahora(monkeypatch, 3)
    liga = LigaNba(db, ahora)
    ev = liga.partido(ahora + timedelta(hours=5))
    r = client.post("/sports/evaluate", json=_evaluar(liga, ev, "Victor Wembanyama"), headers=auth(owner["token"]))
    assert r.status_code == 200, r.text
    assert r.json()["evaluation"]["player_name"] == "Victor Wembanyama"
    assert r.json()["evaluation"]["model_probability"] is not None
    fila = db.get(SportsRecommendation, uuid.UUID(r.json()["id"]))
    assert fila.player_id == liga.jugadores["Victor Wembanyama"].id


def test_el_jugador_va_solo_en_los_mercados_de_jugador_y_tiene_que_jugar_ese_partido(
    client: TestClient, owner: dict, db, deportes_abierto, monkeypatch
) -> None:
    ahora = _ahora(monkeypatch, 4)
    liga = LigaNba(db, ahora)
    ev = liga.partido(ahora + timedelta(hours=5))
    casos = {
        "player_required": _evaluar(liga, ev, None),
        "player_not_allowed": _evaluar(liga, ev, "Jaylen Brown", market_key="basketball.points", line="210.5"),
        "unknown_player": _evaluar(liga, ev, None, player_id=str(uuid.uuid4())),
    }
    for code, body in casos.items():
        r = client.post("/sports/evaluate", json=body, headers=auth(owner["token"]))
        assert r.status_code == 422, (code, r.text)
        assert r.json()["detail"]["code"] == code


def test_la_apuesta_de_jugador_se_registra_con_su_jugador(
    client: TestClient, owner: dict, db, deportes_abierto, monkeypatch
) -> None:
    ahora = _ahora(monkeypatch, 5)
    liga = LigaNba(db, ahora)
    ev = liga.partido(ahora + timedelta(hours=5))
    token = owner["token"]
    client.put("/sports/bankroll", json={"currency": "COP", "initial_cents": 100_000_00, "stake_mode": "fixed",
                                         "stake_value": "10000"}, headers=auth(token))  # fmt: skip
    analisis = client.post("/sports/evaluate", json=_evaluar(liga, ev, "Jaylen Brown"), headers=auth(token)).json()
    apuesta = {
        "event_id": str(ev.id), "market_key": "basketball.player_points", "period": "full", "line": "24.5",
        "selection": "over", "odds": "1.90", "stake_cents": 10_000_00, "simulated": True,
        "recommendation_id": analisis["id"], "player_id": str(liga.jugadores["Victor Wembanyama"].id),
    }  # fmt: skip
    r = client.post("/sports/bets", json=apuesta, headers=auth(token))
    assert r.status_code == 422 and r.json()["detail"]["code"] == "recommendation_mismatch", r.text
    apuesta["player_id"] = str(liga.jugadores["Jaylen Brown"].id)
    r = client.post("/sports/bets", json=apuesta, headers=auth(token))
    assert r.status_code == 201, r.text
    assert r.json()["player_name"] == "Jaylen Brown"
    bet = db.get(SportsBet, uuid.UUID(r.json()["id"]))
    assert bet.player_id == liga.jugadores["Jaylen Brown"].id
    lista = client.get("/sports/bets?simulated=true", headers=auth(token)).json()["bets"]
    assert lista[0]["player_name"] == "Jaylen Brown"


def test_se_liquida_con_el_detalle_del_jugador(client: TestClient, owner: dict, db, deportes_abierto, monkeypatch) -> None:
    ahora = _ahora(monkeypatch, 6)
    liga = LigaNba(db, ahora)
    ev = liga.partido(ahora + timedelta(hours=1))
    token = owner["token"]
    client.put("/sports/bankroll", json={"currency": "COP", "initial_cents": 100_000_00, "stake_mode": "fixed",
                                         "stake_value": "10000"}, headers=auth(token))  # fmt: skip
    base = {"event_id": str(ev.id), "market_key": "basketball.player_points", "period": "full", "line": "24.5",
            "selection": "over", "odds": "1.90", "stake_cents": 10_000_00, "simulated": True}  # fmt: skip
    gana = client.post("/sports/bets", json={**base, "player_id": str(liga.jugadores["Jaylen Brown"].id)}, headers=auth(token))
    devuelta = client.post("/sports/bets", json={**base, "player_id": str(liga.jugadores["Victor Wembanyama"].id)}, headers=auth(token))
    assert gana.status_code == devuelta.status_code == 201, (gana.text, devuelta.text)

    ev.status, ev.home_score, ev.away_score = "finished", 101, 99
    db.commit()
    despues = ahora + timedelta(hours=4)
    settle_pending(db, despues)
    db.expire_all()
    # Sin el detalle de los jugadores, siguen pendientes.
    assert db.get(SportsBet, uuid.UUID(gana.json()["id"])).status == "pending"

    db.add(SportsPlayerStat(event_id=ev.id, player_id=liga.jugadores["Jaylen Brown"].id, side="home",
                            minutes=Decimal(36), points=31, rebounds=5, assists=4))  # fmt: skip
    ev.players_loaded_at = despues
    db.commit()
    settle_pending(db, despues)
    db.expire_all()
    assert db.get(SportsBet, uuid.UUID(gana.json()["id"])).status == "won"
    # Wembanyama no jugo: devolucion.
    assert db.get(SportsBet, uuid.UUID(devuelta.json()["id"])).status == "void"
    assert db.execute(select(SportsBet).where(SportsBet.event_id == ev.id, SportsBet.status == "pending")).first() is None


def test_sin_detalle_a_los_7_dias_se_devuelve(client: TestClient, owner: dict, db, deportes_abierto, monkeypatch) -> None:
    ahora = _ahora(monkeypatch, 7)
    liga = LigaNba(db, ahora)
    ev = liga.partido(ahora + timedelta(hours=1))
    token = owner["token"]
    client.put("/sports/bankroll", json={"currency": "COP", "initial_cents": 100_000_00, "stake_mode": "fixed",
                                         "stake_value": "10000"}, headers=auth(token))  # fmt: skip
    r = client.post("/sports/bets", json={
        "event_id": str(ev.id), "market_key": "basketball.player_points", "period": "full", "line": "24.5",
        "selection": "over", "odds": "1.90", "stake_cents": 10_000_00, "simulated": True,
        "player_id": str(liga.jugadores["Jaylen Brown"].id),
    }, headers=auth(token))  # fmt: skip
    assert r.status_code == 201, r.text
    ev.status, ev.home_score, ev.away_score = "finished", 101, 99
    db.commit()
    settle_pending(db, ahora + timedelta(days=6))
    db.expire_all()
    assert db.get(SportsBet, uuid.UUID(r.json()["id"])).status == "pending"
    settle_pending(db, ahora + timedelta(days=7, hours=2))
    db.expire_all()
    assert db.get(SportsBet, uuid.UUID(r.json()["id"])).status == "void"


def test_un_dato_que_nunca_llega_se_devuelve_a_los_7_dias(
    client: TestClient, owner: dict, db, deportes_abierto, monkeypatch
) -> None:
    ahora = _ahora(monkeypatch, 8)
    liga = LigaNba(db, ahora)
    ev = liga.partido(ahora + timedelta(hours=1))
    token = owner["token"]
    client.put("/sports/bankroll", json={"currency": "COP", "initial_cents": 100_000_00, "stake_mode": "fixed",
                                         "stake_value": "10000"}, headers=auth(token))  # fmt: skip
    r = client.post("/sports/bets", json={
        "event_id": str(ev.id), "market_key": "basketball.player_pra", "period": "full", "line": "35.5",
        "selection": "over", "odds": "1.90", "stake_cents": 10_000_00, "simulated": True,
        "player_id": str(liga.jugadores["Jaylen Brown"].id),
    }, headers=auth(token))  # fmt: skip
    assert r.status_code == 201, r.text
    ev.status, ev.home_score, ev.away_score = "finished", 101, 99
    db.add(SportsPlayerStat(event_id=ev.id, player_id=liga.jugadores["Jaylen Brown"].id, side="home",
                            minutes=Decimal(36), points=31, rebounds=None, assists=4))  # fmt: skip
    ev.players_loaded_at = ahora + timedelta(hours=4)
    db.commit()
    settle_pending(db, ahora + timedelta(days=6))
    db.expire_all()
    assert db.get(SportsBet, uuid.UUID(r.json()["id"])).status == "pending"
    settle_pending(db, ahora + timedelta(days=7, hours=2))
    db.expire_all()
    assert db.get(SportsBet, uuid.UUID(r.json()["id"])).status == "void"
