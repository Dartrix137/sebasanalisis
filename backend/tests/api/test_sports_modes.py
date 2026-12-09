"""API de los tres modos de deportes (Fase 6, tarea 8).

Cada test arma su propia liga con un proveedor propio (`fake-<sufijo>`), su
historial y su version del modelo de corners (con un minimo de historial
chico), y usa un dia propio: la recomendacion del dia mira todas las ligas
encendidas del deporte, y asi lo que dejan otros tests no se mezcla.

El juego `deportes` nace "Proximamente"; estos tests lo abren con la fixture
`deportes_abierto` y lo devuelven a como estaba.
"""

from __future__ import annotations

import random
import uuid
from collections.abc import Iterator
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import numpy as np
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text

from app.api.v1 import sports as sports_api
from app.engine.sports.models.counts import CountModel
from app.models import (
    SportsCompetition,
    SportsEvent,
    SportsEventStat,
    SportsMarketSetting,
    SportsModelVersion,
    SportsOdds,
    SportsParticipant,
    SportsRecommendation,
)
from tests.api.conftest import auth, register_raw

EQUIPOS = ("A", "B", "C", "D", "E", "F")


@pytest.fixture
def deportes_abierto(db) -> Iterator[None]:
    antes = db.execute(text("SELECT status FROM games WHERE module = 'sports'")).scalar_one()
    db.execute(text("UPDATE games SET status = 'active' WHERE module = 'sports'"))
    db.commit()
    yield
    db.execute(text("UPDATE games SET status = :s WHERE module = 'sports'"), {"s": antes})
    db.commit()


def _ahora(monkeypatch, dia: int) -> datetime:
    """Las 10:00 de Bogota de un dia propio del test."""
    ahora = datetime(2031, 3, dia, 15, 0, tzinfo=UTC)
    monkeypatch.setattr(sports_api, "current_time", lambda: ahora)
    return ahora


class Liga:
    def __init__(self, db, ahora: datetime, *, min_history: int = 30) -> None:
        self.db = db
        sufijo = uuid.uuid4().hex[:8]
        self.comp = SportsCompetition(
            sport="football", provider=f"fake-{sufijo}", provider_ref="39", name=f"Liga {sufijo}",
            country="CO", season="2031", enabled=True,
        )  # fmt: skip
        db.add(self.comp)
        db.flush()
        self.equipos = {}
        for nombre in EQUIPOS:
            p = SportsParticipant(
                sport="football", provider=self.comp.provider, provider_ref=f"{nombre}-{sufijo}", name=nombre, kind="team"
            )
            db.add(p)
            self.equipos[nombre] = p
        db.flush()
        self._historial(ahora)
        self.version = random.randint(1000, 10**9)
        params = {"by_period": {"full": {"model": "count_negbin", **asdict(CountModel())}}, "min_history": min_history}
        db.add(SportsModelVersion(market_key="football.corners", version=self.version, params_json=params))
        self.ajuste = SportsMarketSetting(
            market_key="football.corners", competition_id=self.comp.id, active_model_version=self.version
        )
        db.add(self.ajuste)
        db.commit()

    def _historial(self, ahora: datetime) -> None:
        rng = np.random.default_rng(7)
        for semana in range(1, 21):
            orden = [str(e) for e in rng.permutation(EQUIPOS)]
            for k in range(0, 6, 2):
                ev = self._evento(orden[k], orden[k + 1], ahora - timedelta(days=7 * semana), "finished")
                ev.home_score, ev.away_score = int(rng.poisson(1.4)), int(rng.poisson(1.1))
                self.db.flush()
                for lado in (ev.home_id, ev.away_id):
                    self.db.add(
                        SportsEventStat(
                            event_id=ev.id, participant_id=lado, period="full", stat="corners",
                            value=Decimal(int(rng.poisson(5.0))),
                        )  # fmt: skip
                    )

    def _evento(self, local: str, visita: str, cuando: datetime, estado: str) -> SportsEvent:
        ev = SportsEvent(
            competition_id=self.comp.id, provider_ref=uuid.uuid4().hex[:12], starts_at=cuando, status=estado,
            home_id=self.equipos[local].id, away_id=self.equipos[visita].id,
        )  # fmt: skip
        self.db.add(ev)
        return ev

    def partido(self, cuando: datetime, local: str = "A", visita: str = "B") -> SportsEvent:
        ev = self._evento(local, visita, cuando, "scheduled")
        self.db.commit()
        return ev

    def cuotas(
        self,
        ev: SportsEvent,
        precios: dict[str, float],
        *,
        market: str = "football.corners",
        line: str | None = "9.5",
        casa: str = "Casa A",
        cuando: datetime,
    ) -> None:
        for sel, cuota in precios.items():
            self.db.add(
                SportsOdds(
                    event_id=ev.id, market_key=market, period="full", line=None if line is None else Decimal(line),
                    selection=sel, bookmaker=casa, odds=Decimal(str(cuota)), captured_at=cuando,
                )  # fmt: skip
            )
        self.db.commit()


def test_lista_los_partidos_del_dia(client: TestClient, user_token: str, db, deportes_abierto, monkeypatch) -> None:
    ahora = _ahora(monkeypatch, 3)
    liga = Liga(db, ahora)
    ev = liga.partido(ahora + timedelta(hours=5))
    liga.partido(ahora + timedelta(days=1))
    r = client.get(
        "/sports/events",
        params={"sport": "football", "date": "2031-03-03", "competition": str(liga.comp.id)},
        headers=auth(user_token),
    )
    assert r.status_code == 200, r.text
    eventos = r.json()["events"]
    assert [e["id"] for e in eventos] == [str(ev.id)]
    assert (eventos[0]["home"], eventos[0]["away"], eventos[0]["competition"]["name"]) == ("A", "B", liga.comp.name)


def test_dia_sin_oportunidades_lo_dice(client: TestClient, user_token: str, db, deportes_abierto, monkeypatch) -> None:
    ahora = _ahora(monkeypatch, 4)
    liga = Liga(db, ahora)
    ev = liga.partido(ahora + timedelta(hours=5))
    liga.cuotas(ev, {"over": 1.2, "under": 1.2}, cuando=ahora - timedelta(hours=1))
    r = client.get("/sports/daily", params={"sport": "football"}, headers=auth(user_token))
    assert r.status_code == 200, r.text
    dia = r.json()
    assert dia["recommendation"] is None
    assert dia["decision"] == "NO_BET"
    assert (dia["events_reviewed"], dia["markets_reviewed"]) == (1, 1)
    assert dia["day"] == "2031-03-04"
    # Se guarda el "No apostar" con el mejor candidato: sin esa fila no se mide cuando callo.
    fila = db.execute(select(SportsRecommendation).where(SportsRecommendation.event_id == ev.id)).scalar_one()
    assert (fila.mode, fila.decision, fila.band) == ("daily", "NO_BET", "none")


def test_dia_queda_congelado(client: TestClient, user_token: str, db, deportes_abierto, monkeypatch) -> None:
    ahora = _ahora(monkeypatch, 5)
    liga = Liga(db, ahora)
    ev = liga.partido(ahora + timedelta(hours=5))
    liga.cuotas(ev, {"over": 3.0, "under": 1.3}, cuando=ahora - timedelta(hours=1))
    primera = client.get("/sports/daily", params={"sport": "football"}, headers=auth(user_token)).json()
    rec = primera["recommendation"]
    assert primera["decision"] == "RECOMMEND"
    assert (rec["evaluation"]["market_key"], rec["evaluation"]["selection"]) == ("football.corners", "over")
    assert rec["evaluation"]["odds"] == 3.0

    # Las cuotas cambian despues de publicar: lo publicado no cambia.
    liga.cuotas(ev, {"over": 1.2, "under": 1.2}, cuando=ahora + timedelta(minutes=30))
    monkeypatch.setattr(sports_api, "current_time", lambda: ahora + timedelta(hours=1))
    segunda = client.get("/sports/daily", params={"sport": "football"}, headers=auth(user_token)).json()
    assert segunda == primera
    filas = db.execute(select(SportsRecommendation).where(SportsRecommendation.event_id == ev.id)).scalars().all()
    assert len(filas) == 1


def test_analisis_trae_no_apostar_si_ninguno_llega(
    client: TestClient, user_token: str, db, deportes_abierto, monkeypatch
) -> None:
    ahora = _ahora(monkeypatch, 6)
    liga = Liga(db, ahora)
    ev = liga.partido(ahora + timedelta(hours=5))
    liga.cuotas(ev, {"over": 1.2, "under": 1.2}, cuando=ahora - timedelta(hours=1))
    # Goles tiene su version 1 (minimo de 100 partidos): esta liga no llega.
    liga.cuotas(ev, {"over": 1.9, "under": 1.9}, market="football.goals", line="2.5", cuando=ahora - timedelta(hours=1))
    r = client.get(f"/sports/events/{ev.id}/analysis", headers=auth(user_token))
    assert r.status_code == 200, r.text
    analisis = r.json()
    assert analisis["best"] is None and analisis["decision"] == "NO_BET"
    corners = [e for e in analisis["evaluations"] if e["market_key"] == "football.corners"]
    assert {e["selection"] for e in corners} == {"over", "under"}
    assert all(e["decision"] == "NO_BET" and e["model_probability"] is not None for e in corners)
    goles = [e for e in analisis["evaluations"] if e["market_key"] == "football.goals"]
    assert goles and all(e["missing"] == ["historial"] and e["model_probability"] is None for e in goles)


def test_la_cuota_es_el_promedio_de_las_casas(
    client: TestClient, user_token: str, db, deportes_abierto, monkeypatch
) -> None:
    ahora = _ahora(monkeypatch, 7)
    liga = Liga(db, ahora)
    ev = liga.partido(ahora + timedelta(hours=5))
    liga.cuotas(ev, {"over": 1.5, "under": 2.0}, casa="Casa A", cuando=ahora - timedelta(hours=3))
    liga.cuotas(ev, {"over": 1.9, "under": 1.8}, casa="Casa A", cuando=ahora - timedelta(hours=1))
    liga.cuotas(ev, {"over": 2.1, "under": 1.7}, casa="Casa B", cuando=ahora - timedelta(hours=2))
    analisis = client.get(f"/sports/events/{ev.id}/analysis", headers=auth(user_token)).json()
    cuotas = {e["selection"]: e["odds"] for e in analisis["evaluations"]}
    # La ultima de cada casa, promediada.
    assert cuotas == pytest.approx({"over": 2.0, "under": 1.75})
    assert all(e["margin_removed"] for e in analisis["evaluations"])


def test_evaluar_mercado_incompatible_da_422(
    client: TestClient, user_token: str, db, deportes_abierto, monkeypatch
) -> None:
    ahora = _ahora(monkeypatch, 8)
    liga = Liga(db, ahora)
    ev = liga.partido(ahora + timedelta(hours=5))
    base = {"event_id": str(ev.id), "market_key": "football.corners", "period": "full", "line": "9.5",
            "selection": "over", "odds": "1.90"}  # fmt: skip
    casos = {
        "unknown_market": {"market_key": "football.offsides"},
        "invalid_period": {"period": "set"},
        "invalid_selection": {"selection": "draw"},
        "line_required": {"line": None},
        "wrong_sport": {"market_key": "basketball.points"},
    }
    for code, cambio in casos.items():
        r = client.post("/sports/evaluate", json={**base, **cambio}, headers=auth(user_token))
        assert r.status_code == 422, (code, r.text)
        assert r.json()["detail"]["code"] == code
    r = client.post("/sports/evaluate", json={**base, "odds": "1.00"}, headers=auth(user_token))
    assert r.status_code == 422
    assert db.execute(select(SportsRecommendation).where(SportsRecommendation.event_id == ev.id)).first() is None


def test_evaluar_no_cambia_la_linea(client: TestClient, owner: dict, db, deportes_abierto, monkeypatch) -> None:
    ahora = _ahora(monkeypatch, 9)
    liga = Liga(db, ahora)
    ev = liga.partido(ahora + timedelta(hours=5))
    liga.cuotas(ev, {"over": 1.9, "under": 1.9}, cuando=ahora - timedelta(hours=1))
    body = {"event_id": str(ev.id), "market_key": "football.corners", "period": "full", "line": "8.5",
            "selection": "under", "odds": "2.35"}  # fmt: skip
    r = client.post("/sports/evaluate", json=body, headers=auth(owner["token"]))
    assert r.status_code == 200, r.text
    ev_json = r.json()["evaluation"]
    assert (ev_json["line"], ev_json["odds"], ev_json["selection"]) == (8.5, 2.35, "under")
    assert ev_json["margin_removed"] is False
    fila = db.get(SportsRecommendation, uuid.UUID(r.json()["id"]))
    assert (fila.mode, str(fila.user_id), fila.line, fila.odds, fila.odds_source) == (
        "user_bet", owner["id"], Decimal("8.5"), Decimal("2.350"), "user",
    )  # fmt: skip


def test_mercado_suspendido_no_aparece(
    client: TestClient, user_token: str, db, deportes_abierto, monkeypatch
) -> None:
    ahora = _ahora(monkeypatch, 10)
    liga = Liga(db, ahora)
    ev = liga.partido(ahora + timedelta(hours=5))
    liga.cuotas(ev, {"over": 3.0, "under": 1.3}, cuando=ahora - timedelta(hours=1))
    liga.ajuste.enabled = False
    db.commit()
    analisis = client.get(f"/sports/events/{ev.id}/analysis", headers=auth(user_token)).json()
    assert [e for e in analisis["evaluations"] if e["market_key"] == "football.corners"] == []
    dia = client.get("/sports/daily", params={"sport": "football"}, headers=auth(user_token)).json()
    assert dia["recommendation"] is None and dia["markets_reviewed"] == 0
    body = {"event_id": str(ev.id), "market_key": "football.corners", "period": "full", "line": "9.5",
            "selection": "over", "odds": "3.0"}  # fmt: skip
    r = client.post("/sports/evaluate", json=body, headers=auth(user_token))
    assert r.status_code == 409
    assert r.json()["detail"] == {"code": "market_unavailable", "message": "Mercado no disponible"}


def test_sin_suscripcion_da_403(client: TestClient, deportes_abierto) -> None:
    token = register_raw(client, f"sin-{uuid.uuid4().hex[:10]}@ejemplo.com")["access_token"]
    r = client.get("/sports/daily", params={"sport": "football"}, headers=auth(token))
    assert r.status_code == 403
    assert r.json()["detail"]["code"] == "no_access"


def test_evaluar_linea_negativa_en_un_total_da_422(
    client: TestClient, user_token: str, db, deportes_abierto, monkeypatch
) -> None:
    ahora = _ahora(monkeypatch, 11)
    liga = Liga(db, ahora)
    ev = liga.partido(ahora + timedelta(hours=5))
    body = {"event_id": str(ev.id), "market_key": "football.corners", "period": "full", "line": "-2.5",
            "selection": "over", "odds": "1.90"}  # fmt: skip
    r = client.post("/sports/evaluate", json=body, headers=auth(user_token))
    assert r.status_code == 422, r.text
    assert r.json()["detail"]["code"] == "invalid_line"


def test_un_modelo_que_no_sirve_al_mercado_es_informacion_insuficiente(
    client: TestClient, user_token: str, db, deportes_abierto, monkeypatch
) -> None:
    ahora = _ahora(monkeypatch, 12)
    liga = Liga(db, ahora)
    ev = liga.partido(ahora + timedelta(hours=5))
    liga.cuotas(ev, {"over": 1.9, "under": 1.9}, cuando=ahora - timedelta(hours=1))
    # Una version con un modelo del ganador para los corners: un error de datos del admin.
    mala = liga.version + 1
    db.add(SportsModelVersion(market_key="football.corners", version=mala,
                              params_json={"by_period": {"full": {"model": "elo"}}, "min_history": 0}))  # fmt: skip
    liga.ajuste.active_model_version = mala
    db.commit()
    r = client.get(f"/sports/events/{ev.id}/analysis", headers=auth(user_token))
    assert r.status_code == 200, r.text
    assert {tuple(e["missing"]) for e in r.json()["evaluations"]} == {("modelo",)}
    dia = client.get("/sports/daily", params={"sport": "football"}, headers=auth(user_token))
    assert dia.status_code == 200 and dia.json()["recommendation"] is None
    body = {"event_id": str(ev.id), "market_key": "football.corners", "period": "full", "line": "9.5",
            "selection": "over", "odds": "1.90"}  # fmt: skip
    r = client.post("/sports/evaluate", json=body, headers=auth(user_token))
    assert r.status_code == 200 and r.json()["evaluation"]["missing"] == ["modelo"]


def test_el_dia_en_preparacion_no_hace_esperar(
    client: TestClient, user_token: str, db, deportes_abierto, monkeypatch, test_database: str
) -> None:
    """Si otra consulta esta preparando el dia, se responde 503 enseguida en vez
    de esperar el candado con una conexion tomada."""
    from sqlalchemy import create_engine

    from app.core.sports_analysis import _daily_lock_key

    ahora = _ahora(monkeypatch, 13)
    engine = create_engine(test_database)
    try:
        with engine.begin() as conn:
            conn.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"),
                         {"k": _daily_lock_key("football", ahora.date())})  # fmt: skip
            r = client.get("/sports/daily", params={"sport": "football"}, headers=auth(user_token))
            assert r.status_code == 503, r.text
            assert r.json()["detail"]["code"] == "daily_in_progress"
            assert r.headers["Retry-After"] == "5"
    finally:
        engine.dispose()
