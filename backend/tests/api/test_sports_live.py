"""Partidos de futbol en vivo (2026-12-14): pedir, evaluar, emitir y registrar.

El proveedor es el simulado, con el nombre de la liga de cada test. Con 1,90 y
1,90 en la linea 2,5 antes del inicio, la media del partido es 2,67 goles; al
minuto 60 quedan 1,07, y "mas de 0,5" con 0-0 tiene 66 %.
"""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.api.v1 import sports as sports_api
from app.core import sports_live
from app.engine.sports.markets import Period
from app.models import SportsLiveFetch, SportsLiveState, SportsOdds, SportsRecommendation
from app.sports_data.base import LiveData, LiveLine, SportsProviderError
from app.sports_data.fake import FakeSportsProvider
from tests.api.conftest import auth
from tests.api.deportes_util import Liga, _ahora


class Vivo:
    """Un partido que empezo hace 70 minutos, con sus cuotas previas y un proveedor propio."""

    def __init__(self, db, monkeypatch, dia: int, *, previas: bool = True) -> None:
        self.monkeypatch = monkeypatch
        self.ahora = _ahora(monkeypatch, dia)
        self.liga = Liga(db, self.ahora)
        self.ev = self.liga.partido(self.ahora - timedelta(minutes=70))
        if previas:
            antes = self.ahora - timedelta(hours=3)
            self.liga.cuotas(self.ev, {"over": 1.9, "under": 1.9}, market="football.goals", line="2.5", cuando=antes)
            # Una linea menos pareja: no es la que se usa.
            self.liga.cuotas(self.ev, {"over": 1.05, "under": 9.0}, market="football.goals", line="0.5", cuando=antes)
        self.proveedor = FakeSportsProvider(self.liga.comp.provider)
        self.consultas = 0
        original = self.proveedor.live

        def contar() -> list[LiveData]:
            self.consultas += 1
            return original()

        self.proveedor.live = contar  # type: ignore[method-assign]
        monkeypatch.setattr(sports_live, "get_live_provider", lambda: self.proveedor)

    def va(
        self, minuto: int = 60, marcador: tuple[int, int] = (0, 0), fase: str | None = "second_half",
        suspendido: bool = False, lineas: tuple[tuple[str, str, str], ...] = (("0.5", "2.00", "1.80"),),
        tramo: Period = Period.full,
    ) -> None:  # fmt: skip
        goles = tuple(LiveLine(tramo, Decimal(linea), Decimal(mas), Decimal(menos)) for linea, mas, menos in lineas)
        self.proveedor.live_data = [
            LiveData(self.ev.provider_ref, fase, minuto, marcador[0], marcador[1], suspendido, goles)
        ]

    def pasan(self, segundos: int) -> None:
        self.ahora += timedelta(seconds=segundos)
        self.monkeypatch.setattr(sports_api, "current_time", lambda: self.ahora)

    def analizar(self, client: TestClient, token: str) -> dict:
        r = client.get(f"/sports/events/{self.ev.id}/analysis", headers=auth(token))
        assert r.status_code == 200, r.text
        return r.json()

    def opcion(self, **cambios: object) -> dict:
        base = {"event_id": str(self.ev.id), "market_key": "football.goals", "period": "full", "line": "0.5",
                "selection": "over", "odds": "2.00"}  # fmt: skip
        return {**base, **cambios}


@pytest.fixture
def vivo(db, monkeypatch, deportes_abierto) -> Vivo:
    v = Vivo(db, monkeypatch, 15)
    v.va()
    return v


def test_recomienda_con_el_minuto_y_el_marcador(client: TestClient, user_token: str, db, vivo: Vivo) -> None:
    analisis = vivo.analizar(client, user_token)
    assert analisis["live"] == {
        "status": "open", "phase": "second_half", "minute": 60, "home_goals": 0, "away_goals": 0,
        "age_seconds": 0, "refresh_seconds": 30,
    }  # fmt: skip
    assert analisis["decision"] == "RECOMMEND"
    mejor = analisis["best"]
    assert (mejor["market_key"], mejor["line"], mejor["selection"], mejor["odds"]) == ("football.goals", 0.5, "over", 2.0)
    assert mejor["model_probability"] == pytest.approx(0.656, abs=0.005)
    # El umbral en vivo es 0,10, no el 0,05 de antes del partido.
    assert mejor["min_odds"] == pytest.approx(1.1 / mejor["model_probability"], abs=0.002)
    # Solo lo que va en vivo: ninguna cuota previa se evalua con el partido empezado.
    assert {(e["market_key"], e["line"]) for e in analisis["evaluations"]} == {("football.goals", 0.5)}

    fila = db.get(SportsRecommendation, analisis["recommendation_id"])
    assert (fila.mode, fila.user_id, fila.odds, fila.settlement) == ("live", None, Decimal("2.000"), "pending")
    assert (fila.review_json["minute"], fila.review_json["score"]) == (60, "0-0")


def test_lo_que_llega_sirve_a_todos_durante_30_segundos(client: TestClient, user_token: str, db, vivo: Vivo) -> None:
    primero = vivo.analizar(client, user_token)
    vivo.pasan(20)
    segundo = vivo.analizar(client, user_token)
    assert vivo.consultas == 1
    assert segundo["live"]["age_seconds"] == 20
    # La misma recomendacion con el mismo marcador no se guarda dos veces.
    assert segundo["recommendation_id"] == primero["recommendation_id"]
    vivo.pasan(10)
    vivo.analizar(client, user_token)
    assert vivo.consultas == 2
    total = select(func.count()).select_from(SportsRecommendation).where(SportsRecommendation.event_id == vivo.ev.id)
    assert db.scalar(total) == 1


def test_un_gol_retira_la_recomendacion(client: TestClient, user_token: str, vivo: Vivo) -> None:
    primero = vivo.analizar(client, user_token)
    vivo.va(minuto=61, marcador=(1, 0), lineas=(("1.5", "1.60", "2.30"),))
    vivo.pasan(30)
    despues = vivo.analizar(client, user_token)
    assert despues["live"]["home_goals"] == 1
    assert despues["recommendation_id"] != primero["recommendation_id"]
    assert all(e["line"] == 1.5 for e in despues["evaluations"])


def test_suspendido_tarde_o_sin_datos_no_recomienda(client: TestClient, user_token: str, vivo: Vivo) -> None:
    casos = (
        (dict(suspendido=True), "suspended"),
        (dict(lineas=()), "suspended"),
        (dict(minuto=76), "closed"),
        (dict(fase=None), "closed"),
    )
    for cambios, estado in casos:
        vivo.va(**cambios)  # type: ignore[arg-type]
        vivo.pasan(31)
        analisis = vivo.analizar(client, user_token)
        assert (analisis["live"]["status"], analisis["best"], analisis["recommendation_id"]) == (estado, None, None)
        assert analisis["evaluations"] == [] and analisis["decision"] == "NO_BET"


def test_un_dato_viejo_no_se_usa(client: TestClient, user_token: str, vivo: Vivo) -> None:
    vivo.analizar(client, user_token)

    def caido() -> list[LiveData]:
        raise SportsProviderError("sin respuesta")

    vivo.proveedor.live = caido  # type: ignore[method-assign]
    vivo.pasan(60)
    assert vivo.analizar(client, user_token)["live"]["status"] == "open"
    vivo.pasan(31)
    analisis = vivo.analizar(client, user_token)
    assert (analisis["live"]["status"], analisis["best"]) == ("unavailable", None)


def test_sin_cuotas_previas_es_informacion_insuficiente(
    client: TestClient, user_token: str, db, monkeypatch, deportes_abierto
) -> None:
    v = Vivo(db, monkeypatch, 16, previas=False)
    v.va()
    analisis = v.analizar(client, user_token)
    assert analisis["live"]["status"] == "open" and analisis["best"] is None
    assert {tuple(e["missing"]) for e in analisis["evaluations"]} == {("cuotas_previas",)}


def test_el_primer_tiempo_se_cierra_antes(client: TestClient, user_token: str, vivo: Vivo) -> None:
    for minuto, hay in ((20, True), (36, False)):
        vivo.va(minuto, fase="first_half", tramo=Period.first_half, lineas=(("0.5", "2.50", "1.50"),))
        vivo.pasan(31)
        analisis = vivo.analizar(client, user_token)
        assert bool(analisis["evaluations"]) is hay


def test_la_reserva_de_la_ingesta_no_se_toca(client: TestClient, user_token: str, db, vivo: Vivo) -> None:
    vivo.proveedor.day_remaining = 2500
    vivo.analizar(client, user_token)
    vivo.pasan(31)
    vivo.analizar(client, user_token)
    assert vivo.consultas == 1
    # Al dia siguiente (UTC) la cuota es nueva.
    db.expire_all()
    fila = db.get(SportsLiveFetch, vivo.proveedor.name)
    fila.requested_at -= timedelta(days=1)
    db.commit()
    vivo.analizar(client, user_token)
    assert vivo.consultas == 2


def test_apagado_o_sin_proveedor_no_consulta(client: TestClient, user_token: str, vivo: Vivo, monkeypatch) -> None:
    monkeypatch.setattr(sports_live.get_settings(), "sports_live_seconds", 0)
    analisis = vivo.analizar(client, user_token)
    assert vivo.consultas == 0 and analisis["live"]["status"] == "unavailable"


def test_otro_deporte_o_un_partido_que_no_empezo_no_van_en_vivo(client: TestClient, user_token: str, db, vivo: Vivo) -> None:
    antes = vivo.liga.partido(vivo.ahora + timedelta(hours=2), "E", "F")
    r = client.get(f"/sports/events/{antes.id}/analysis", headers=auth(user_token)).json()
    assert r["live"] is None and r["recommendation_id"] is None
    viejo = vivo.liga.partido(vivo.ahora - timedelta(hours=4), "C", "D")
    r = client.get(f"/sports/events/{viejo.id}/analysis", headers=auth(user_token)).json()
    assert r["live"] is None
    assert vivo.consultas == 0


def test_mercado_suspendido_por_el_admin(client: TestClient, user_token: str, db, vivo: Vivo) -> None:
    from app.models import SportsMarketSetting

    db.add(SportsMarketSetting(market_key="football.goals", competition_id=vivo.liga.comp.id, enabled=False))
    db.commit()
    analisis = vivo.analizar(client, user_token)
    assert (analisis["live"]["status"], analisis["evaluations"]) == ("unavailable", [])


def test_analizar_mi_apuesta_en_vivo(client: TestClient, user_token: str, db, vivo: Vivo) -> None:
    r = client.post("/sports/evaluate", json=vivo.opcion(odds="1.85"), headers=auth(user_token))
    assert r.status_code == 200, r.text
    assert r.json()["live"]["minute"] == 60
    ev = r.json()["evaluation"]
    assert (ev["decision"], ev["odds"], ev["margin_removed"]) == ("RECOMMEND", 1.85, False)
    assert db.get(SportsRecommendation, r.json()["id"]).mode == "user_bet"

    # En vivo solo hay goles; y con las apuestas suspendidas, nada.
    r = client.post("/sports/evaluate", json=vivo.opcion(market_key="football.corners", line="9.5"), headers=auth(user_token))
    assert (r.status_code, r.json()["detail"]["code"]) == (409, "live_market_unavailable")
    vivo.va(suspendido=True)
    vivo.pasan(31)
    r = client.post("/sports/evaluate", json=vivo.opcion(), headers=auth(user_token))
    assert (r.status_code, r.json()["detail"]["code"]) == (409, "live_unavailable")


def test_registrar_la_recomendacion_en_vivo(client: TestClient, owner: dict, vivo: Vivo) -> None:
    token = owner["token"]
    r = client.put("/sports/bankroll", headers=auth(token), json={
        "currency": "COP", "initial_cents": 1_000_000, "stake_mode": "fixed", "stake_value": 10_000})  # fmt: skip
    assert r.status_code == 200, r.text
    rec = vivo.analizar(client, token)["recommendation_id"]
    cuerpo = vivo.opcion(stake_cents=10_000, recommendation_id=rec)
    for simulada in (True, False):
        r = client.post("/sports/bets", json={**cuerpo, "simulated": simulada}, headers=auth(token))
        assert r.status_code == 201, r.text

    # Con otra cuota se vuelve a evaluar como va el partido en ese momento.
    r = client.post("/sports/bets", json={**cuerpo, "odds": "1.50", "simulated": False}, headers=auth(token))
    assert (r.status_code, r.json()["detail"]["code"]) == (409, "odds_changed")
    assert r.json()["detail"]["evaluation"]["decision"] == "NO_BET"

    # Despues de un gol, anotar la simulada la inflaria. La real ya se hizo en la casa: se anota.
    vivo.va(minuto=62, marcador=(0, 1), lineas=(("1.5", "2.00", "1.80"),))
    vivo.pasan(31)
    r = client.post("/sports/bets", json={**cuerpo, "simulated": True}, headers=auth(token))
    assert (r.status_code, r.json()["detail"]["code"]) == (409, "event_started")
    r = client.post("/sports/bets", json={**cuerpo, "simulated": False}, headers=auth(token))
    assert r.status_code == 201, r.text


def test_guarda_una_sola_foto_por_partido(client: TestClient, user_token: str, db, vivo: Vivo) -> None:
    vivo.analizar(client, user_token)
    vivo.va(minuto=61)
    vivo.pasan(30)
    vivo.analizar(client, user_token)
    fotos = db.execute(select(SportsLiveState).where(SportsLiveState.event_id == vivo.ev.id)).scalars().all()
    assert [f.minute for f in fotos] == [61]
    # Las cuotas en vivo no se mezclan con las previas.
    assert db.scalar(select(func.count()).select_from(SportsOdds).where(SportsOdds.event_id == vivo.ev.id)) == 4


def test_el_desempeno_en_vivo_va_aparte(client: TestClient, user_token: str, admin_token: str, vivo: Vivo) -> None:
    def goles(modo: str) -> int:
        filas = client.get(
            "/admin/sports/performance", params={"sport": "football", "mode": modo}, headers=auth(admin_token)
        ).json()["markets"]
        return sum(f["recommended"] for f in filas if f["market_key"] == "football.goals")

    antes = goles("live"), goles("daily")
    vivo.analizar(client, user_token)
    assert (goles("live"), goles("daily")) == (antes[0] + 1, antes[1])
