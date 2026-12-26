"""Bloques O1 y O2 en la API: datos por equipo, segundo tiempo, mitades y cuartos, y tiros.

Del historial guardado a la estimacion, y del marcador a la liquidacion: los tramos
que el proveedor no manda (el segundo tiempo, la segunda mitad y los cuartos) se
calculan igual en los dos lados.
"""

from __future__ import annotations

import random
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import numpy as np
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.api.v1 import sports as sports_api
from app.core.sports_analysis import Analyzer
from app.core.sports_settlement import settle_pending
from app.engine.sports.markets import Period
from app.models import (
    SportsBet,
    SportsCompetition,
    SportsEvent,
    SportsEventStat,
    SportsMarketSetting,
    SportsModelVersion,
    SportsOdds,
    SportsParticipant,
)
from tests.api.conftest import auth
from tests.api.deportes_util import Liga

DC = {"model": "dixon_coles"}
CONTEO = {"model": "count_negbin"}
TIEMPOS = ("full", "first_half", "second_half")
PUNTOS = {"model": "points_normal", "xi": 0.01}
TRAMOS_BASKET = ("full", "first_half", "second_half", "q1", "q2", "q3", "q4")
VERSIONES = {
    "football.goals": {p: DC for p in ("full", "first_half", "second_half")},
    "football.team_goals": {p: DC for p in ("full", "first_half", "second_half")},
    **{
        clave: {p: CONTEO for p in TIEMPOS}
        for clave in (
            "football.corners", "football.team_corners", "football.shots", "football.team_shots",
            "football.shots_on_target", "football.team_shots_on_target", "football.team_yellow_cards",
        )
    },
    "football.team_fouls": {"full": CONTEO},
    "basketball.points": {p: PUNTOS for p in TRAMOS_BASKET},
    "basketball.team_points": {p: PUNTOS for p in TRAMOS_BASKET},
}


def _ahora(monkeypatch, dia: int) -> datetime:
    """Las 12:00 de Bogota de un dia de un mes que no usa ninguna otra prueba."""
    ahora = datetime(2033, 5, dia, 17, 0, tzinfo=UTC)
    monkeypatch.setattr(sports_api, "current_time", lambda: ahora)
    return ahora


@pytest.fixture
def versiones(db) -> Iterator:
    """Una version con minimo de historial bajo, solo para la liga de la prueba."""
    creadas: list[object] = []

    def crear(comp: SportsCompetition) -> None:
        for clave, tramos in VERSIONES.items():
            if not clave.startswith(comp.sport):
                continue
            version = random.randint(1000, 10**9)
            creadas.extend([
                SportsModelVersion(market_key=clave, version=version, params_json={"by_period": tramos, "min_history": 20}),
                SportsMarketSetting(market_key=clave, competition_id=comp.id, active_model_version=version),
            ])  # fmt: skip
        db.add_all(creadas)
        db.commit()

    yield crear
    db.rollback()
    for fila in creadas:
        db.delete(fila)
    db.commit()


def _gol_del_primer_tiempo(db, ev: SportsEvent, local: int, visita: int) -> None:
    for equipo, valor in ((ev.home_id, local), (ev.away_id, visita)):
        db.add(SportsEventStat(event_id=ev.id, participant_id=equipo, period="first_half", stat="goals", value=Decimal(valor)))


@pytest.fixture
def futbol(db, versiones, monkeypatch) -> tuple[Liga, datetime]:
    ahora = _ahora(monkeypatch, 3)
    liga = Liga(db, ahora)
    versiones(liga.comp)
    for ev in db.execute(select(SportsEvent).where(SportsEvent.competition_id == liga.comp.id)).scalars():
        _gol_del_primer_tiempo(db, ev, ev.home_score // 2, ev.away_score // 2)
    db.commit()
    return liga, ahora


class Baloncesto:
    """Una liga de cuatro equipos con sus cuartos en `periods_json`."""

    def __init__(self, db, ahora: datetime) -> None:
        self.db, self.ahora = db, ahora
        sufijo = uuid.uuid4().hex[:8]
        self.comp = SportsCompetition(sport="basketball", provider=f"fake-{sufijo}", provider_ref="120", name=f"Liga {sufijo}",
                                      country="Europe", season="2032", enabled=True)  # fmt: skip
        db.add(self.comp)
        db.flush()
        self.equipos = [
            SportsParticipant(sport="basketball", provider=self.comp.provider, provider_ref=f"{n}-{sufijo}", name=n, kind="team")
            for n in ("Norte", "Sur", "Este", "Oeste")
        ]  # fmt: skip
        db.add_all(self.equipos)
        db.flush()
        rng = np.random.default_rng(3)
        for i in range(60):
            a, b = rng.choice(4, 2, replace=False)
            cuartos = [[int(rng.normal(22, 4)), int(rng.normal(20, 4))] for _ in range(4)]
            self.partido(ahora - timedelta(days=61 - i), cuartos, local=int(a), visita=int(b))

    def partido(self, cuando: datetime, cuartos=None, extra=(0, 0), local: int = 0, visita: int = 1) -> SportsEvent:
        ev = SportsEvent(competition_id=self.comp.id, provider_ref=uuid.uuid4().hex[:12], starts_at=cuando, status="scheduled",
                         home_id=self.equipos[local].id, away_id=self.equipos[visita].id)  # fmt: skip
        self.db.add(ev)
        self.db.flush()
        if cuartos is not None:
            self.terminar(ev, cuartos, extra)
        self.db.commit()
        return ev

    def terminar(self, ev: SportsEvent, cuartos, extra=(0, 0)) -> None:
        mitades = [[a[0] + b[0], a[1] + b[1]] for a, b in (cuartos[:2], cuartos[2:])]
        ev.status = "finished"
        ev.home_score, ev.away_score = (sum(q[i] for q in cuartos) + extra[i] for i in (0, 1))
        ev.periods_json = {"quarters": cuartos, "halves": mitades}
        if any(extra):
            ev.periods_json = {**ev.periods_json, "over_time": list(extra)}
        for equipo, i in ((ev.home_id, 0), (ev.away_id, 1)):
            self.db.add(SportsEventStat(event_id=ev.id, participant_id=equipo, period="first_half", stat="points",
                                        value=Decimal(mitades[0][i])))  # fmt: skip


def _analisis(client: TestClient, token: str, ev: SportsEvent) -> dict:
    r = client.get(f"/sports/events/{ev.id}/analysis", headers=auth(token))
    assert r.status_code == 200, r.text
    return r.json()


def _apostar(client: TestClient, token: str, ev, clave: str, tramo: str, opcion: str, linea: str) -> str:
    cuerpo = {"event_id": str(ev.id), "market_key": clave, "period": tramo, "selection": opcion, "line": linea, "odds": "1.90"}
    r = client.post("/sports/evaluate", json=cuerpo, headers=auth(token))
    assert r.status_code == 200 and r.json()["evaluation"]["missing"] == [], r.text
    r = client.post("/sports/bets", json=cuerpo, headers=auth(token))
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _cierres(db, ids: dict) -> dict:
    db.expire_all()
    return {k: db.get_one(SportsBet, uuid.UUID(i)).status for k, i in ids.items()}


def test_analiza_y_liquida_los_goles_y_corners_por_equipo(
    client: TestClient, owner: dict, db, futbol, deportes_abierto
) -> None:
    liga, ahora = futbol
    ev = liga.partido(ahora + timedelta(hours=5))
    comunes = {"cuando": ahora - timedelta(hours=1), "visto": ahora}
    liga.cuotas(ev, {"over": 2.1, "under": 1.7}, market="football.goals", line="1.5", period="second_half", **comunes)
    for tramo in ("full", "first_half", "second_half"):
        precios = {f"{lado}_{o}": 1.9 for lado in ("home", "away") for o in ("over", "under")}
        liga.cuotas(ev, precios, market="football.team_goals", line="0.5", period=tramo, **comunes)
    liga.cuotas(ev, {"home_over": 1.9, "home_under": 1.9}, market="football.team_corners", line="4.5", **comunes)

    evaluadas = _analisis(client, owner["token"], ev)["evaluations"]
    assert len(evaluadas) == 2 + 12 + 2 and all(e["missing"] == [] for e in evaluadas)
    prob = {(e["market_key"], e["period"], e["selection"]): e["model_probability"] for e in evaluadas}
    for lado in ("home", "away"):
        # Un equipo marca en el partido al menos tan seguido como en uno de sus tiempos.
        partido, primero, segundo = (
            prob["football.team_goals", t, f"{lado}_over"] for t in ("full", "first_half", "second_half")
        )
        assert partido > max(primero, segundo)
        assert partido + prob["football.team_goals", "full", f"{lado}_under"] == pytest.approx(1.0)

    token = owner["token"]
    ids = {
        "segundo": _apostar(client, token, ev, "football.goals", "second_half", "over", "1.5"),
        "local": _apostar(client, token, ev, "football.team_goals", "second_half", "home_over", "1.5"),
        "visita": _apostar(client, token, ev, "football.team_goals", "first_half", "away_over", "0.5"),
        "corners": _apostar(client, token, ev, "football.team_corners", "full", "home_over", "4.5"),
    }
    ev.status, ev.home_score, ev.away_score = "finished", 3, 1
    db.commit()
    settle_pending(db, ahora + timedelta(hours=8))
    # Sin el marcador del primer tiempo ni los corners no se inventa nada.
    assert set(_cierres(db, ids).values()) == {"pending"}
    _gol_del_primer_tiempo(db, ev, 1, 0)
    db.add(SportsEventStat(event_id=ev.id, participant_id=ev.home_id, period="full", stat="corners", value=Decimal(4)))
    db.commit()
    settle_pending(db, ahora + timedelta(hours=9))
    assert _cierres(db, ids) == {"segundo": "won", "local": "won", "visita": "lost", "corners": "lost"}


def _datos(db, ev: SportsEvent, tramo: str, dato: str, local: int, visita: int) -> None:
    for equipo, valor in ((ev.home_id, local), (ev.away_id, visita)):
        db.add(SportsEventStat(event_id=ev.id, participant_id=equipo, period=tramo, stat=dato, value=Decimal(valor)))


@pytest.fixture
def con_tiros(db, futbol) -> tuple[Liga, datetime]:
    """La misma liga, con tiros y amarillas del partido y del primer tiempo."""
    liga, ahora = futbol
    rng = np.random.default_rng(3)
    for ev in db.execute(select(SportsEvent).where(SportsEvent.competition_id == liga.comp.id)).scalars():
        for dato, media in (("shots", 6.0), ("shots_on_target", 2.0), ("yellow_cards", 1.0), ("corners", 0.0)):
            primero, segundo = rng.poisson(media, 2), rng.poisson(media, 2)
            _datos(db, ev, "first_half", dato, *(int(v) for v in primero))
            if media:
                _datos(db, ev, "full", dato, *(int(v) for v in primero + segundo))
    db.commit()
    return liga, ahora


def test_analiza_y_liquida_tiros_faltas_y_amarillas_por_equipo(
    client: TestClient, owner: dict, db, con_tiros, deportes_abierto
) -> None:
    liga, ahora = con_tiros
    ev = liga.partido(ahora + timedelta(hours=5))
    comunes = {"cuando": ahora - timedelta(hours=1), "visto": ahora}
    liga.cuotas(ev, {"over": 1.9, "under": 1.9}, market="football.shots", line="24.5", **comunes)
    liga.cuotas(ev, {"over": 1.9, "under": 1.9}, market="football.shots_on_target", line="8.5", **comunes)
    evaluadas = _analisis(client, owner["token"], ev)["evaluations"]
    assert {(e["market_key"], tuple(e["missing"])) for e in evaluadas} == {
        ("football.shots", ()), ("football.shots_on_target", ()),
    }  # fmt: skip

    token = owner["token"]
    ids = {
        "tiros": _apostar(client, token, ev, "football.shots", "full", "over", "24.5"),
        "puerta": _apostar(client, token, ev, "football.team_shots_on_target", "second_half", "away_over", "2.5"),
        "faltas": _apostar(client, token, ev, "football.team_fouls", "full", "home_under", "10.0"),
        "amarillas": _apostar(client, token, ev, "football.team_yellow_cards", "first_half", "away_over", "0.5"),
    }
    ev.status, ev.home_score, ev.away_score = "finished", 1, 1
    _datos(db, ev, "full", "shots", 14, 11)
    _datos(db, ev, "full", "shots_on_target", 5, 4)
    _datos(db, ev, "full", "fouls", 10, 13)
    _datos(db, ev, "full", "yellow_cards", 2, 3)
    db.commit()
    settle_pending(db, ahora + timedelta(hours=8))
    # Sin los datos del primer tiempo, sus dos apuestas esperan.
    assert _cierres(db, ids) == {"tiros": "won", "puerta": "pending", "faltas": "void", "amarillas": "pending"}
    _datos(db, ev, "first_half", "shots_on_target", 1, 1)
    _datos(db, ev, "first_half", "yellow_cards", 2, 0)
    db.commit()
    settle_pending(db, ahora + timedelta(hours=9))
    assert _cierres(db, ids) == {"tiros": "won", "puerta": "won", "faltas": "void", "amarillas": "lost"}


def test_un_tiempo_sin_medir_solo_se_estima_con_la_cuota_del_usuario(
    client: TestClient, owner: dict, con_tiros, deportes_abierto
) -> None:
    liga, ahora = con_tiros
    ev = liga.partido(ahora + timedelta(hours=5))
    previas = _analisis(client, owner["token"], ev)["preliminary"]
    assert {p["period"] for p in previas if not p["market_key"].endswith("goals")} == {"full"}
    # El proveedor da cuotas de los corners del primer tiempo: no se recomiendan ni se listan.
    comunes = {"cuando": ahora - timedelta(hours=1), "visto": ahora, "market": "football.corners"}
    liga.cuotas(ev, {"over": 5.0, "under": 1.9}, line="4.5", period="first_half", **comunes)
    liga.cuotas(ev, {"over": 1.9, "under": 1.9}, line="9.5", **comunes)
    evaluadas = _analisis(client, owner["token"], ev)["evaluations"]
    assert {e["period"] for e in evaluadas} == {"full"}
    _apostar(client, owner["token"], ev, "football.shots", "second_half", "over", "12.5")


def test_la_casa_que_no_concuerda_no_llega_al_analisis(client: TestClient, user_token: str, futbol, deportes_abierto) -> None:
    # Una casa con los corners del partido como si fueran los de un equipo: "menos de 10,5"
    # a 1,90 saldria de primera, casi segura para el modelo.
    liga, ahora = futbol
    ev = liga.partido(ahora + timedelta(hours=5))
    comunes = {"market": "football.team_corners", "cuando": ahora - timedelta(hours=1), "visto": ahora}
    for casa, linea in (("A", "4.5"), ("B", "5.5"), ("C", "10.5")):
        liga.cuotas(ev, {"home_over": 1.9, "home_under": 1.9}, line=linea, casa=casa, **comunes)
    cuerpo = _analisis(client, user_token, ev)
    assert {e["line"] for e in cuerpo["evaluations"]} == {4.5, 5.5}


def test_los_datos_de_la_tarjeta_cuentan_el_segundo_tiempo(client: TestClient, user_token: str, futbol, deportes_abierto) -> None:
    liga, ahora = futbol
    ev = liga.partido(ahora + timedelta(hours=5))
    r = client.get(
        f"/sports/events/{ev.id}/facts",
        params={"market_key": "football.team_goals", "period": "second_half", "selection": "home_over", "line": "0.5"},
        headers=auth(user_token),
    )
    assert r.status_code == 200, r.text
    equipos = r.json()["teams"]
    assert [t["as_rival"] for t in equipos] == [False, True]
    assert all(t["games"] == 10 and 0 <= t["averages"]["own"] < 3 for t in equipos)


def test_el_historial_del_baloncesto_trae_los_tramos_sin_la_prorroga(db, versiones, monkeypatch) -> None:
    ahora = _ahora(monkeypatch, 5)
    liga = Baloncesto(db, ahora)
    con_prorroga = liga.partido(ahora - timedelta(hours=30), [[20, 20], [21, 19], [18, 22], [25, 23]], (9, 4))
    filas = {r.event_id: r for r in Analyzer(db, ahora).history(liga.comp, ahora.date())}
    fila = filas[str(con_prorroga.id)]
    assert fila.pair(Period.full, "points") == (93.0, 88.0)
    assert fila.pair(Period.second_half, "points") == (43.0, 45.0)
    assert [fila.pair(p, "points") for p in (Period.q1, Period.q4)] == [(20.0, 20.0), (25.0, 23.0)]


def test_analiza_y_liquida_las_mitades_y_los_cuartos(
    client: TestClient, owner: dict, db, versiones, deportes_abierto, monkeypatch
) -> None:
    ahora = _ahora(monkeypatch, 7)
    liga = Baloncesto(db, ahora)
    versiones(liga.comp)
    ev = liga.partido(ahora + timedelta(hours=5))
    # Sin cuotas, el analisis preliminar trae cada tramo, del partido y de cada equipo.
    previas = _analisis(client, owner["token"], ev)["preliminary"]
    for clave in ("basketball.points", "basketball.team_points"):
        assert {p["period"] for p in previas if p["market_key"] == clave} == set(TRAMOS_BASKET)

    for tramo, linea in (("q4", "42.5"), ("second_half", "84.5")):
        for opcion in ("over", "under"):
            db.add(SportsOdds(event_id=ev.id, market_key="basketball.points", period=tramo, line=Decimal(linea),
                              selection=opcion, bookmaker="Casa", odds=Decimal("1.90"), captured_at=ahora, last_seen_at=ahora))  # fmt: skip
    db.commit()
    evaluadas = _analisis(client, owner["token"], ev)["evaluations"]
    assert {(e["period"], tuple(e["missing"])) for e in evaluadas} == {("q4", ()), ("second_half", ())}

    token = owner["token"]
    ids = {
        "q4": _apostar(client, token, ev, "basketball.points", "q4", "over", "48.0"),
        "mitad": _apostar(client, token, ev, "basketball.points", "second_half", "over", "89.5"),
        "equipo": _apostar(client, token, ev, "basketball.team_points", "q3", "away_over", "21.5"),
        "partido": _apostar(client, token, ev, "basketball.points", "full", "over", "180.5"),
    }
    liga.terminar(ev, [[20, 20], [21, 19], [18, 22], [25, 23]], (9, 4))
    db.commit()
    settle_pending(db, ahora + timedelta(hours=8))
    # El ultimo cuarto suma 48 y la segunda mitad 88: los 13 de la prorroga solo cuentan en el partido (181).
    assert _cierres(db, ids) == {"q4": "void", "mitad": "lost", "equipo": "won", "partido": "won"}


def test_un_tramo_que_no_es_del_mercado_se_rechaza(client: TestClient, user_token: str, futbol, deportes_abierto) -> None:
    liga, ahora = futbol
    ev = liga.partido(ahora + timedelta(hours=5))
    cuerpo = {"event_id": str(ev.id), "selection": "home_over", "line": "4.5", "odds": "1.90"}
    for clave, tramo in (("football.team_corners", "q1"), ("football.team_fouls", "second_half"), ("football.team_goals", "q1")):
        r = client.post("/sports/evaluate", json={**cuerpo, "market_key": clave, "period": tramo}, headers=auth(user_token))
        assert (r.status_code, r.json()["detail"]["code"]) == (422, "invalid_period")


def test_los_mercados_nuevos_salen_encendidos_y_sin_medir(client: TestClient, admin_token: str) -> None:
    mercados = client.get("/admin/sports/markets", headers=auth(admin_token)).json()["markets"]
    generales = {m["market_key"]: m for m in mercados if m["competition"] is None}
    for clave in (*VERSIONES, "tennis.sets"):
        assert (generales[clave]["enabled"], generales[clave]["verdict"]) == (True, "sin medir"), clave
