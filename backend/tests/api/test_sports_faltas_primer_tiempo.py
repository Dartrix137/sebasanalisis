"""Las faltas del primer tiempo: se leen en juego, se estiman y se liquidan (2026-12-30)."""

from __future__ import annotations

import uuid
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.api.v1 import sports as sports_api
from app.core.sports_ingest import ingest
from app.core.sports_settlement import settle_pending
from app.engine.sports.markets import Period, Sport
from app.engine.sports.models.counts import CountShare
from app.models import (
    SportsBet,
    SportsCompetition,
    SportsEvent,
    SportsEventStat,
    SportsModelVersion,
)
from app.sports_data.base import SportsProviderError, StatData
from app.sports_data.fake import FakeSportsProvider
from tests.api.conftest import auth
from tests.api.deportes_util import Liga
from tests.api.test_sports_ingest import AHORA, _evento, _liga, _partido, _proveedor

FALTAS = (
    StatData("home", Period.first_half, "fouls", Decimal(6)),
    StatData("away", Period.first_half, "fouls", Decimal(5)),
)


class ProveedorConFaltas(FakeSportsProvider):
    def __init__(self, name: str) -> None:
        super().__init__(name=name)
        self.leidos: list[str] = []
        self.cae = False

    def first_half_fouls(self, event_ref: str, home_ref: str, away_ref: str) -> tuple[StatData, ...]:
        self.leidos.append(event_ref)
        assert (home_ref, away_ref) == ("L", "V")
        if self.cae:
            raise SportsProviderError("caido")
        return super().first_half_fouls(event_ref, home_ref, away_ref)


def _guardadas(db, ev: SportsEvent) -> dict[uuid.UUID, Decimal]:
    db.expire_all()
    return {
        s.participant_id: s.value
        for s in db.scalars(
            select(SportsEventStat).where(
                SportsEventStat.event_id == ev.id, SportsEventStat.stat == "fouls", SportsEventStat.period == "first_half"
            )
        )
    }


def _en_juego(db, minutos: int, **liga_kw) -> tuple[ProveedorConFaltas, SportsEvent]:
    p = _proveedor(ProveedorConFaltas)
    assert isinstance(p, ProveedorConFaltas)
    liga: SportsCompetition = _liga(db, p, **liga_kw)
    p.events["1"] = _partido("1", AHORA - timedelta(minutes=minutos))
    ingest(db, p, Sport.football, AHORA - timedelta(minutes=minutos + 60))
    p.events["1"] = _partido("1", AHORA - timedelta(minutes=minutos), status="live")
    p.first_half_data["1"] = FALTAS
    return p, _evento(db, liga, "1")


def test_se_leen_una_vez_en_el_segundo_tiempo_y_quedan_guardadas(db) -> None:
    p, ev = _en_juego(db, 80)
    r = ingest(db, p, Sport.football, AHORA)
    assert r.errors == 0 and p.leidos == ["1"]
    assert _guardadas(db, ev) == {ev.home_id: 6, ev.away_id: 5}
    # Ya guardadas, no se vuelven a pedir.
    ingest(db, p, Sport.football, AHORA + timedelta(minutes=5))
    assert p.leidos == ["1"]


def test_el_resultado_sin_ese_dato_no_lo_borra_y_con_el_lo_corrige(db) -> None:
    p, ev = _en_juego(db, 80)
    ingest(db, p, Sport.football, AHORA)
    final = (StatData("home", Period.full, "fouls", Decimal(12)), StatData("away", Period.full, "fouls", Decimal(11)))
    p.events["1"] = _partido("1", ev.starts_at, "finished", (1, 0), final)
    ingest(db, p, Sport.football, AHORA + timedelta(minutes=45))
    assert _guardadas(db, ev) == {ev.home_id: 6, ev.away_id: 5}

    q, otro = _en_juego(db, 80)
    ingest(db, q, Sport.football, AHORA)
    corregidas = tuple(replace(s, value=s.value + 1) for s in FALTAS)
    q.events["1"] = _partido("1", otro.starts_at, "finished", (1, 0), final + corregidas)
    ingest(db, q, Sport.football, AHORA + timedelta(minutes=45))
    assert _guardadas(db, otro) == {otro.home_id: 7, otro.away_id: 6}


@pytest.mark.parametrize("minutos", [20, 60, 120])
def test_sin_nada_pendiente_solo_se_pide_en_una_ventana_corta(db, minutos: int) -> None:
    p, _ = _en_juego(db, minutos)
    ingest(db, p, Sport.football, AHORA)
    assert p.leidos == []


@pytest.mark.parametrize(("minutos", "veces"), [(45, 0), (60, 1), (120, 1), (200, 0)])
def test_con_una_apuesta_pendiente_se_insiste_todo_el_segundo_tiempo(db, owner: dict, minutos: int, veces: int) -> None:
    p, ev = _en_juego(db, minutos)
    _apuesta(db, owner, ev, "first_half")
    p.first_half_data.clear()
    ingest(db, p, Sport.football, AHORA)
    assert len(p.leidos) == veces
    # No llegaron: la corrida siguiente las vuelve a pedir, si todavia es a tiempo.
    ingest(db, p, Sport.football, AHORA + timedelta(minutes=15))
    assert len(p.leidos) == (2 if minutos in (60, 120) else 1 if minutos == 45 else 0)


def test_una_apuesta_del_partido_completo_no_la_adelanta(db, owner: dict) -> None:
    p, ev = _en_juego(db, 60)
    _apuesta(db, owner, ev, "full")
    ingest(db, p, Sport.football, AHORA)
    assert p.leidos == []


def test_una_liga_apagada_solo_se_lee_si_hay_algo_pendiente(db, owner: dict) -> None:
    p, ev = _en_juego(db, 80)
    comp = db.get(SportsCompetition, ev.competition_id)
    comp.enabled = False
    db.commit()
    ingest(db, p, Sport.football, AHORA)
    assert p.leidos == []
    _apuesta(db, owner, ev, "first_half")
    ingest(db, p, Sport.football, AHORA)
    assert p.leidos == ["1"] and len(_guardadas(db, ev)) == 2


def test_una_liga_sin_estadisticas_no_gasta_consultas(db) -> None:
    p, ev = _en_juego(db, 80)
    comp = db.get(SportsCompetition, ev.competition_id)
    comp.has_statistics = False
    db.commit()
    ingest(db, p, Sport.football, AHORA)
    assert p.leidos == []


def test_si_la_lectura_falla_la_corrida_sigue(db) -> None:
    p, ev = _en_juego(db, 80)
    p.cae = True
    r = ingest(db, p, Sport.football, AHORA)
    assert (p.leidos, r.errors, _guardadas(db, ev)) == (["1"], 1, {})


def _apuesta(db, owner: dict, ev: SportsEvent, period: str) -> SportsBet:
    apuesta = SportsBet(
        user_id=uuid.UUID(owner["id"]), event_id=ev.id, market_key="football.fouls", period=period,
        line=Decimal("9.5"), selection="over", odds=Decimal("1.9"), simulated=True, status="pending",
    )  # fmt: skip
    db.add(apuesta)
    db.commit()
    return apuesta


def test_la_version_nueva_agrega_el_primer_tiempo_y_no_toca_el_partido(db) -> None:
    v1, v2 = db.scalars(
        select(SportsModelVersion)
        .where(SportsModelVersion.market_key == "football.fouls", SportsModelVersion.version.in_((1, 2)))
        .order_by(SportsModelVersion.version)
    )
    assert v2.params_json["by_period"]["full"] == v1.params_json["by_period"]["full"]
    assert v2.report_json == v1.report_json and "first_half" not in v1.params_json["by_period"]
    primero = v2.params_json["by_period"]["first_half"]
    assert (primero["model"], primero["share"]) == ("count_share", 0.45)
    assert {k: v for k, v in primero.items() if k not in ("model", "share")} == {
        k: v for k, v in v1.params_json["by_period"]["full"].items() if k != "model"
    }
    assert "sin medir" in v2.params_json["not_measured"]["first_half"]


def test_se_analiza_con_la_cuota_del_usuario_y_se_liquida_con_lo_leido(
    client: TestClient, owner: dict, db, deportes_abierto, monkeypatch
) -> None:
    ahora = datetime(2031, 8, 3, 15, 0, tzinfo=UTC)
    monkeypatch.setattr(sports_api, "current_time", lambda: ahora)
    liga = Liga(db, ahora)
    version = db.scalar(
        select(SportsModelVersion).where(
            SportsModelVersion.market_key == "football.fouls", SportsModelVersion.version == liga.version
        )
    )
    completo = version.params_json["by_period"]["full"]
    version.params_json = {
        **version.params_json,
        "by_period": {"full": completo, "first_half": {**completo, "model": "count_share", "share": CountShare().share}},
    }
    ev = liga.partido(ahora + timedelta(hours=1))
    liga.cuotas(ev, {"over": 2.5, "under": 1.5}, cuando=ahora - timedelta(minutes=30))
    token = owner["token"]

    # Con las cuotas de las casas no aparece: no hay de ese tramo.
    analisis = client.get(f"/sports/events/{ev.id}/analysis", headers=auth(token)).json()
    assert {e["period"] for e in analisis["evaluations"]} == {"full"}

    opcion = {"event_id": str(ev.id), "market_key": "football.fouls", "period": "first_half", "line": "4.5",
              "selection": "over", "odds": "2.10"}  # fmt: skip
    r = client.post("/sports/evaluate", json=opcion, headers=auth(token))
    assert r.status_code == 200, r.text
    e = r.json()["evaluation"]
    assert e["missing"] == [] and e["measured"] is False
    # Unas 10 faltas por partido: unas 4,5 en el primer tiempo.
    assert 0.35 < e["model_probability"] < 0.60

    apuesta = client.post("/sports/bets", json={**opcion, "simulated": True}, headers=auth(token))
    assert apuesta.status_code == 201, apuesta.text
    # Lo leido en el segundo tiempo, y un resultado final que ya no trae el dato.
    for lado, valor in ((ev.home_id, 3), (ev.away_id, 2)):
        db.add(SportsEventStat(event_id=ev.id, participant_id=lado, period="first_half", stat="fouls", value=Decimal(valor)))
    ev.status, ev.home_score, ev.away_score = "finished", 1, 1
    db.commit()
    settle_pending(db, ahora + timedelta(hours=4))
    db.expire_all()
    assert db.get(SportsBet, uuid.UUID(apuesta.json()["id"])).status == "won"
