"""Los ultimos mercados en la API: handicap asiatico, rebotes y asistencias por equipo de la
NBA, y juegos por jugador y por set."""

from __future__ import annotations

import random
import uuid
from collections.abc import Iterator
from datetime import timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.sports_analysis import Analyzer
from app.core.sports_performance import Filters, load
from app.core.sports_settlement import settle_pending
from app.core.sports_snapshots import capture
from app.engine.sports.markets import Sport
from app.models import (
    SportsBet,
    SportsEvent,
    SportsMarketSetting,
    SportsModelVersion,
    SportsParticipant,
    SportsPlayerStat,
)
from tests.api.conftest import auth
from tests.api.deportes_util import Liga, LigaNba, _ahora
from tests.api.test_sports_bets import _capital
from tests.api.test_sports_tennis import Circuito


@pytest.fixture
def version(db) -> Iterator:
    """Una version con minimo de historial bajo, solo para la liga de la prueba."""
    creadas: list[object] = []

    def crear(comp, clave: str, **tramos) -> None:
        numero = random.randint(1000, 10**9)
        params = {"by_period": tramos, "min_history": 10}
        creadas.extend([
            SportsModelVersion(market_key=clave, version=numero, params_json=params),
            SportsMarketSetting(market_key=clave, competition_id=comp.id, active_model_version=numero),
        ])  # fmt: skip
        db.add_all(creadas[-2:])
        db.commit()

    yield crear
    db.rollback()
    for fila in creadas:
        db.delete(fila)
    db.commit()


def _cuerpo(ev, clave: str, opcion: str, linea: str, **cambios) -> dict:
    return {"event_id": str(ev.id), "market_key": clave, "period": "full", "selection": opcion, "line": linea,
            "odds": "1.90", **cambios}  # fmt: skip


def _evaluar(client: TestClient, token: str, cuerpo: dict) -> dict:
    r = client.post("/sports/evaluate", json=cuerpo, headers=auth(token))
    assert r.status_code == 200, r.text
    return r.json()["evaluation"]


def _apostar(client: TestClient, token: str, cuerpo: dict) -> str:
    r = client.post("/sports/bets", json=cuerpo, headers=auth(token))
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _codigo(r) -> str:
    assert r.status_code == 422, r.text
    return r.json()["detail"]["code"]


# ---------- Handicap asiatico ----------


def test_el_handicap_asiatico_de_la_cuota_a_la_media_apuesta(
    client: TestClient, owner: dict, db, version, deportes_abierto, monkeypatch
) -> None:
    ahora = _ahora(monkeypatch, 21)
    liga = Liga(db, ahora)
    version(liga.comp, "football.handicap", full={"model": "dixon_coles"})
    ev = liga.partido(ahora + timedelta(minutes=30))
    # Cada opcion llega con su propia linea.
    for opcion, linea in (("home", "-0.75"), ("away", "0.75")):
        liga.cuotas(ev, {opcion: 1.95}, market="football.handicap", line=linea, cuando=ahora, visto=ahora)

    token = owner["token"]
    r = client.get(f"/sports/events/{ev.id}/analysis", headers=auth(token)).json()
    local, visita = (next(e for e in r["evaluations"] if e["selection"] == s) for s in ("home", "away"))
    assert (local["line"], visita["line"]) == (-0.75, 0.75)
    assert local["margin_removed"] and local["missing"] == []
    # La parte que se espera de vuelta es la misma para los dos lados.
    assert local["void_probability"] == pytest.approx(visita["void_probability"]) and local["void_probability"] > 0
    assert local["model_probability"] + visita["model_probability"] + local["void_probability"] == pytest.approx(1.0)
    assert local["edge"] == pytest.approx(local["model_probability"] * 1.95 + local["void_probability"] - 1)

    assert capture(db, Sport.football, liga.comp.provider, ahora) == (1, 0)
    _capital(client, token, initial_cents=1_000_000, loss_limit_cents=None)
    ids = {
        opcion: _apostar(client, token, {**_cuerpo(ev, "football.handicap", opcion, linea), "stake_cents": 10_000})
        for opcion, linea in (("home", "-0.75"), ("away", "0.75"))
    }
    ev.status, ev.home_score, ev.away_score = "finished", 2, 1
    db.commit()
    settle_pending(db, ahora + timedelta(hours=3))
    db.expire_all()
    cierres = {k: db.get_one(SportsBet, uuid.UUID(i)) for k, i in ids.items()}
    assert {k: (b.status, b.profit_cents, b.line) for k, b in cierres.items()} == {
        "home": ("half_won", 4_500, Decimal("-0.75")),
        "away": ("half_lost", -5_000, Decimal("0.75")),
    }
    total = client.get("/sports/stats?simulated=false", headers=auth(token)).json()["total"]
    assert (total["won"], total["lost"], total["profit_cents"]) == (0.5, 0.5, -500)

    # En el desempeno, el dinero de media apuesta y fuera de la calibracion.
    filas = [x for x in load(db, Filters(source="snapshot", market_key="football.handicap")) if x.event.id == ev.id]
    assert {x.selection: x.graded.net for x in filas} == {"home": pytest.approx(0.475), "away": -0.5}
    assert all(x.graded.split for x in filas)


def test_las_lineas_de_cuarto_van_solo_en_el_handicap_y_en_una_sencilla(
    client: TestClient, owner: dict, db, version, deportes_abierto, monkeypatch
) -> None:
    ahora = _ahora(monkeypatch, 22)
    liga = Liga(db, ahora)
    version(liga.comp, "football.handicap", full={"model": "dixon_coles"})
    ev, otro = liga.partido(ahora + timedelta(hours=4)), liga.partido(ahora + timedelta(hours=5), "C", "D")
    token = owner["token"]

    def evaluar(cuerpo: dict):
        return client.post("/sports/evaluate", json=cuerpo, headers=auth(token))

    assert _codigo(evaluar(_cuerpo(ev, "football.fouls", "over", "9.25"))) == "invalid_line"
    assert _codigo(evaluar(_cuerpo(ev, "football.handicap", "home", "-0.6"))) == "invalid_line"
    assert evaluar(_cuerpo(ev, "football.handicap", "home", "-1.25")).status_code == 200

    combinada = [_cuerpo(ev, "football.handicap", "home", "-0.75"), _cuerpo(otro, "football.handicap", "away", "0.5")]
    r = client.post("/sports/parlays/evaluate", json={"legs": combinada}, headers=auth(token))
    assert _codigo(r) == "quarter_line_in_parlay" and r.json()["detail"]["leg"] == 0
    combinada[0]["line"] = "-1"
    r = client.post("/sports/parlays/evaluate", json={"legs": combinada}, headers=auth(token))
    assert r.status_code == 200, r.text


def test_corregir_a_media_ganada_pide_una_linea_de_cuarto(
    client: TestClient, owner: dict, db, version, deportes_abierto, monkeypatch
) -> None:
    ahora = _ahora(monkeypatch, 23)
    liga = Liga(db, ahora)
    version(liga.comp, "football.handicap", full={"model": "dixon_coles"})
    ev = liga.partido(ahora + timedelta(hours=4))
    token = owner["token"]
    cuarto, media = (
        _apostar(client, token, {**_cuerpo(ev, "football.handicap", "home", linea), "stake_cents": 1_000, "currency": "COP"})
        for linea in ("-0.25", "-0.5")
    )

    def corregir(bet: str):
        cuerpo = {"status": "half_lost", "reason": "El acta decia otra cosa"}
        return client.patch(f"/sports/bets/{bet}", json=cuerpo, headers=auth(token))

    assert _codigo(corregir(media)) == "half_needs_quarter_line"
    r = corregir(cuarto)
    assert r.status_code == 200 and (r.json()["status"], r.json()["profit_cents"]) == ("half_lost", -500)


# ---------- Rebotes y asistencias por equipo ----------


def _suplentes(db, nba: LigaNba, *partidos: SportsEvent) -> None:
    """El resto de los minutos de cada equipo, sin rebotes ni asistencias: sin ellos el
    detalle esta incompleto y no hay total."""
    for lado in ("home", "away"):
        p = SportsParticipant(sport="basketball", provider="apisports-nba", provider_ref=uuid.uuid4().hex[:12],
                              name=f"Suplentes {lado}", kind="player")  # fmt: skip
        db.add(p)
        db.flush()
        for ev in partidos:
            db.add(SportsPlayerStat(event_id=ev.id, player_id=p.id, side=lado, minutes=Decimal(206), points=80,
                                    rebounds=0, assists=0))  # fmt: skip
    db.commit()


def _jugados(db, nba: LigaNba) -> list[SportsEvent]:
    return list(db.scalars(select(SportsEvent).where(SportsEvent.competition_id == nba.comp.id,
                                                     SportsEvent.status == "finished")))  # fmt: skip


def test_los_rebotes_de_un_equipo_salen_de_sus_jugadores(
    client: TestClient, owner: dict, db, version, deportes_abierto, monkeypatch
) -> None:
    ahora = _ahora(monkeypatch, 24)
    nba = LigaNba(db, ahora)
    _suplentes(db, nba, *_jugados(db, nba))
    conteo = {"model": "count_negbin", "xi": 0.01, "min_matches": 10, "max_count": 100}
    for clave in ("basketball.team_rebounds", "basketball.team_assists"):
        version(nba.comp, clave, full=conteo)
    ev = nba.partido(ahora + timedelta(hours=5))
    token = owner["token"]

    evaluada = _evaluar(client, token, _cuerpo(ev, "basketball.team_rebounds", "home_over", "7.5"))
    assert evaluada["missing"] == [] and 0.2 < evaluada["model_probability"] < 0.8
    ids = {
        "rebotes": _apostar(client, token, _cuerpo(ev, "basketball.team_rebounds", "home_over", "10.5")),
        "asistencias": _apostar(client, token, _cuerpo(ev, "basketball.team_assists", "away_under", "5")),
    }

    ev.status, ev.home_score, ev.away_score = "finished", 101, 99
    db.commit()
    settle_pending(db, ahora + timedelta(hours=8))
    db.expire_all()
    # Sin el detalle de los jugadores no se decide nada.
    assert {db.get_one(SportsBet, uuid.UUID(i)).status for i in ids.values()} == {"pending"}

    brown, wemby = nba.jugadores["Jaylen Brown"], nba.jugadores["Victor Wembanyama"]
    for jugador, lado, rebotes, asistencias in ((brown, "home", 11, 3), (wemby, "away", 9, 5)):
        db.add(SportsPlayerStat(event_id=ev.id, player_id=jugador.id, side=lado, minutes=Decimal(35), points=20,
                                rebounds=rebotes, assists=asistencias))  # fmt: skip
    ev.players_loaded_at = ahora
    db.commit()
    settle_pending(db, ahora + timedelta(hours=9))
    db.expire_all()
    # Un detalle al que le faltan jugadores tampoco decide: la suma quedaria corta.
    assert {db.get_one(SportsBet, uuid.UUID(i)).status for i in ids.values()} == {"pending"}

    _suplentes(db, nba, ev)
    settle_pending(db, ahora + timedelta(hours=10))
    db.expire_all()
    assert {k: db.get_one(SportsBet, uuid.UUID(i)).status for k, i in ids.items()} == {
        "rebotes": "won", "asistencias": "void",
    }  # fmt: skip


def test_un_dato_corregido_de_un_jugador_cambia_la_estimacion_del_equipo(db, version, monkeypatch) -> None:
    ahora = _ahora(monkeypatch, 25)
    nba = LigaNba(db, ahora)
    _suplentes(db, nba, *_jugados(db, nba))
    version(nba.comp, "basketball.team_rebounds", full={"model": "count_negbin", "min_matches": 10})
    dia = ahora.date()
    antes = {r.event_id: r.stats for r in Analyzer(db, ahora).team_box_history(nba.comp, dia)}
    assert len(antes) == 30
    fila = db.scalars(
        select(SportsPlayerStat).where(SportsPlayerStat.player_id == nba.jugadores["Jaylen Brown"].id)
    ).first()
    fila.rebounds += 20
    db.commit()
    despues = {r.event_id: r.stats for r in Analyzer(db, ahora).team_box_history(nba.comp, dia)}
    assert {k for k in antes if antes[k] != despues[k]} == {str(fila.event_id)}


# ---------- Juegos del tenis ----------


def test_los_juegos_por_jugador_y_por_set(
    client: TestClient, owner: dict, db, version, deportes_abierto, monkeypatch
) -> None:
    ahora = _ahora(monkeypatch, 26)
    circuito = Circuito(db, ahora)
    markov = {"model": "tennis_markov", "min_matches": 5}
    version(circuito.comp, "tennis.player_games", full=markov, set=markov)
    ev = circuito.partido(ahora + timedelta(hours=4))
    token = owner["token"]

    partido = _evaluar(client, token, _cuerpo(ev, "tennis.player_games", "home_over", "12.5"))
    assert partido["missing"] == [] and 0.0 < partido["model_probability"] < 1.0
    tercero = _evaluar(
        client, token, _cuerpo(ev, "tennis.player_games", "away_over", "4.5", period="set", set_number=3)
    )
    # Puede no jugarse: esa parte es devolucion.
    assert tercero["void_probability"] > 0.3

    sin_set = client.post(
        "/sports/evaluate", json=_cuerpo(ev, "tennis.player_games", "home_over", "4.5", period="set"), headers=auth(token)
    )
    assert _codigo(sin_set) == "set_number"

    ids = {
        n: _apostar(client, token, _cuerpo(ev, "tennis.player_games", "home_over", "5.5", period="set", set_number=n))
        for n in (1, 2, 3)
    }
    ev.status, ev.home_score, ev.away_score = "finished", 2, 0
    ev.periods_json = {"sets": [[6, 3], [7, 5]]}
    db.commit()
    settle_pending(db, ahora + timedelta(hours=8))
    db.expire_all()
    assert {n: db.get_one(SportsBet, uuid.UUID(i)).status for n, i in ids.items()} == {1: "won", 2: "won", 3: "void"}


def test_los_informes_dicen_lo_que_se_midio(client: TestClient, admin_token: str) -> None:
    mercados = client.get("/admin/sports/markets", headers=auth(admin_token)).json()["markets"]
    veredictos = {m["market_key"]: m["verdict"] for m in mercados if m["competition"] is None}
    assert veredictos["football.handicap"] == "no supera al mercado"
    for clave in ("basketball.team_rebounds", "basketball.team_assists", "tennis.player_games", "tennis.games"):
        assert veredictos[clave] == "sin medir"
