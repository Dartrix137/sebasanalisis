"""Bloque E (2026-12-26): antes del partido y en vivo por separado, la mejor
recomendacion en vivo y su interruptor en el admin.

`/sports/live/best` mira todos los partidos en juego de la base, asi que cada test
borra las lecturas de los demas.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from datetime import timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from app.api.v1 import sports as sports_api
from app.core import sports_live
from app.core.sports_daily import run_daily
from app.engine.sports.markets import Period, Sport
from app.models import (
    AdminAuditLog,
    SportsEvent,
    SportsLiveFetch,
    SportsLiveState,
    SportsModality,
    SportsRecommendation,
    User,
)
from app.sports_data.base import LiveData, LiveLine, SportsProviderError
from app.sports_data.fake import FakeSportsProvider
from tests.api.conftest import auth
from tests.api.deportes_util import Liga, _ahora


class EnJuego:
    """Varios partidos en juego de una liga, con su proveedor."""

    def __init__(self, db, monkeypatch, dia: int, client: TestClient, token: str) -> None:
        self.db, self.monkeypatch, self.client, self.token = db, monkeypatch, client, token
        self.ahora = _ahora(monkeypatch, dia)
        self.liga = Liga(db, self.ahora)
        self.proveedor = FakeSportsProvider(self.liga.comp.provider)
        self.datos: dict[str, LiveData] = {}
        monkeypatch.setattr(sports_live, "get_live_provider", lambda: self.proveedor)

    def partido(self) -> SportsEvent:
        ev = self.liga.partido(self.ahora - timedelta(minutes=70))
        self.liga.cuotas(ev, {"over": 1.9, "under": 1.9}, market="football.goals", line="2.5",
                         cuando=self.ahora - timedelta(hours=3))  # fmt: skip
        return ev

    def va(self, ev: SportsEvent, mas: str, goles: int = 0, suspendido: bool = False) -> None:
        """Minuto 60. "Mas" de un gol mas de los que van tiene 66 %."""
        linea = LiveLine(Period.full, Decimal(f"{goles}.5"), Decimal(mas), Decimal("1.80"))
        self.datos[ev.provider_ref] = LiveData(ev.provider_ref, "second_half", 60, goles, 0, suspendido, (linea,))
        self.proveedor.live_data = list(self.datos.values())

    def pasan(self, segundos: int = 30) -> None:
        self.ahora += timedelta(seconds=segundos)
        self.monkeypatch.setattr(sports_api, "current_time", lambda: self.ahora)

    def mejor(self) -> dict:
        r = self.client.get("/sports/live/best", headers=auth(self.token))
        assert r.status_code == 200, r.text
        return r.json()

    def id_mejor(self) -> str | None:
        rec = self.mejor()["recommendation"]
        return None if rec is None else rec["event"]["id"]


@pytest.fixture
def limpio(db) -> Iterator[None]:
    def borrar() -> None:
        db.rollback()
        for tabla in (SportsLiveState, SportsLiveFetch, SportsModality):
            db.execute(delete(tabla))
        db.commit()

    borrar()
    yield
    borrar()


@pytest.fixture
def juego(db, monkeypatch, deportes_abierto, limpio, client, user_token):
    return lambda dia: EnJuego(db, monkeypatch, dia, client, user_token)


# ---------- La mejor en vivo ----------


def test_una_sola_entre_los_partidos_en_juego(juego, db) -> None:
    j = juego(5)
    a, b = j.partido(), j.partido()
    # 66 %: a 1,75 paga un 15 % mas; a 1,90, un 25 %.
    j.va(a, "1.75")
    j.va(b, "1.90")
    r = j.mejor()
    assert (r["status"], r["matches"], r["recommendation"]["event"]["id"]) == ("published", 2, str(b.id))
    assert (r["live"]["status"], r["live"]["minute"], r["refresh_seconds"]) == ("open", 60, 30)
    assert r["recommendation"]["evaluation"]["decision"] == "RECOMMEND"
    fila = db.get(SportsRecommendation, r["recommendation"]["id"])
    assert (fila.mode, fila.market_key, fila.odds) == ("live", "football.goals", Decimal("1.900"))
    assert "featured_at" in fila.review_json
    # Una fila sola: consultarla otra vez no guarda nada nuevo.
    assert j.mejor()["recommendation"]["id"] == r["recommendation"]["id"]
    assert len(db.scalars(select(SportsRecommendation.id).where(SportsRecommendation.event_id.in_([a.id, b.id]))).all()) == 1


def test_otra_del_mismo_nivel_no_la_reemplaza_y_una_superior_si(juego) -> None:
    j = juego(6)
    a, b = j.partido(), j.partido()
    j.va(a, "1.70")  # 11,5 %: media.
    assert j.id_mejor() == str(a.id)
    j.va(b, "1.75")  # 14,8 %: tambien media, y con mas diferencia.
    j.pasan()
    assert j.id_mejor() == str(a.id)
    j.va(b, "2.00")  # 31 %: fuerte.
    j.pasan()
    assert j.id_mejor() == str(b.id)


def test_un_gol_la_retira_y_pasa_a_la_siguiente(juego) -> None:
    j = juego(7)
    a, b = j.partido(), j.partido()
    j.va(a, "2.00")
    j.va(b, "1.90")
    assert j.id_mejor() == str(a.id)
    j.va(a, "1.20", goles=1)
    j.pasan()
    assert j.id_mejor() == str(b.id)
    j.va(b, "1.90", suspendido=True)
    j.pasan()
    r = j.mejor()
    assert (r["status"], r["matches"], r["recommendation"], r["live"]) == ("empty", 2, None, None)


def test_no_pasa_la_cuota_maxima_del_mercado_y_el_partido_si_la_muestra(juego, monkeypatch) -> None:
    j = juego(8)
    a = j.partido()
    j.va(a, "2.60")
    assert j.mejor()["status"] == "empty"
    analisis = j.client.get(f"/sports/events/{a.id}/analysis", headers=auth(j.token)).json()
    assert (analisis["decision"], analisis["best"]["odds"]) == ("RECOMMEND", 2.6)


def test_sin_partidos_no_es_lo_mismo_que_sin_datos(juego, monkeypatch) -> None:
    j = juego(9)
    r = j.mejor()
    assert (r["status"], r["matches"], r["refresh_seconds"]) == ("no_matches", 0, 30)
    assert r["read_at"] is not None

    def caido() -> list[LiveData]:
        raise SportsProviderError("sin respuesta")

    monkeypatch.setattr(j.proveedor, "live", caido)
    j.pasan(60)
    assert j.mejor()["status"] == "no_matches"  # La lectura anterior todavia vale.
    j.pasan(60)
    r = j.mejor()
    assert (r["status"], r["read_at"]) == ("unavailable", None)


def test_la_simulada_se_registra_con_la_mejor_en_vivo(juego) -> None:
    j = juego(10)
    a = j.partido()
    j.va(a, "2.00")
    rec = j.mejor()["recommendation"]
    apuesta = {
        "event_id": str(a.id), "market_key": "football.goals", "period": "full", "line": "0.5", "selection": "over",
        "odds": "2.00", "recommendation_id": rec["id"], "simulated": True,
    }  # fmt: skip
    assert j.client.post("/sports/bets", json=apuesta, headers=auth(j.token)).status_code == 201


def test_se_mide_aparte_y_cada_partido_cuenta_una_vez(juego, admin_token: str) -> None:
    j = juego(11)

    def cuantas(modo: str) -> int:
        r = j.client.get("/admin/sports/performance", params={"sport": "football", "source": modo}, headers=auth(admin_token))
        return sum(m["recommended"] for m in r.json()["markets"])

    antes = {m: cuantas(m) for m in ("daily", "live", "live_best")}
    a, b = j.partido(), j.partido()
    j.va(a, "2.00")
    j.va(b, "1.90")
    j.mejor()
    # Otro marcador es otra fila, del mismo partido.
    j.va(a, "2.00", goles=1)
    j.pasan()
    assert j.id_mejor() == str(a.id) or j.id_mejor() == str(b.id)
    j.client.get(f"/sports/events/{a.id}/analysis", headers=auth(j.token))
    j.client.get(f"/sports/events/{b.id}/analysis", headers=auth(j.token))
    assert cuantas("daily") == antes["daily"]
    assert cuantas("live") == antes["live"] + 3
    partidos = {j.id_mejor(), str(a.id)}
    assert cuantas("live_best") == antes["live_best"] + len(partidos)


# ---------- Que cubre cada deporte, y el interruptor ----------


def _estados(client: TestClient, token: str) -> dict[str, tuple[str, str]]:
    r = client.get("/sports/modalities", headers=auth(token))
    assert r.status_code == 200, r.text
    return {s["sport"]: (s["prematch"], s["live"]) for s in r.json()["sports"]}


def _poner(client: TestClient, admin_token: str, sport: str, modality: str, enabled: bool, estado: int = 200) -> None:
    r = client.patch(
        "/admin/sports/modalities",
        json={"sport": sport, "modality": modality, "enabled": enabled, "reason": "prueba"},
        headers=auth(admin_token),
    )
    assert r.status_code == estado, r.text


def test_solo_el_futbol_tiene_cobertura_en_vivo(
    client: TestClient, user_token: str, admin_token: str, db, deportes_abierto, limpio
) -> None:
    assert _estados(client, user_token) == {
        "football": ("on", "on"), "basketball": ("on", "none"), "tennis": ("on", "none"),
    }  # fmt: skip
    # Lo que no se cubre no se enciende, y sin cambio no se guarda nada.
    _poner(client, admin_token, "tennis", "live", True, 409)
    _poner(client, admin_token, "football", "live", True, 409)
    _poner(client, admin_token, "football", "live", False)
    assert _estados(client, user_token)["football"] == ("on", "off")
    fila = db.scalars(
        select(AdminAuditLog).where(AdminAuditLog.action == "sports.modality.update").order_by(AdminAuditLog.created_at.desc())
    ).first()
    assert (fila.target_id, fila.before, fila.after) == ("football:live", {"enabled": True}, {"enabled": False})
    _poner(client, admin_token, "football", "live", True)
    assert _estados(client, user_token)["football"] == ("on", "on")


def test_en_vivo_apagado_no_lista_ni_recomienda_ni_consulta(juego, admin_token: str, monkeypatch) -> None:
    j = juego(12)
    a = j.partido()
    j.va(a, "2.00")
    _poner(j.client, admin_token, "football", "live", False)

    def prohibido() -> list[LiveData]:
        raise AssertionError("no se consulta al proveedor")

    monkeypatch.setattr(j.proveedor, "live", prohibido)
    assert j.mejor()["status"] == "unavailable"
    lista = j.client.get("/sports/events", params={"sport": "football", "modality": "live"}, headers=auth(j.token))
    assert lista.json()["events"] == []
    analisis = j.client.get(f"/sports/events/{a.id}/analysis", headers=auth(j.token)).json()
    assert (analisis["live"]["status"], analisis["best"]) == ("unavailable", None)


def test_antes_del_partido_apagado_no_analiza_y_deja_registrar(juego, db, admin_token: str) -> None:
    j = juego(13)
    ev = j.liga.partido(j.ahora + timedelta(hours=4))
    j.liga.cuotas(ev, {"over": 2.4, "under": 1.6}, cuando=j.ahora - timedelta(hours=1))
    ruta = f"/sports/events/{ev.id}/analysis"
    assert j.client.get(ruta, headers=auth(j.token)).status_code == 200
    _poner(j.client, admin_token, "football", "prematch", False)

    opcion = {"event_id": str(ev.id), "market_key": "football.fouls", "period": "full", "line": "9.5",
              "selection": "over", "odds": "2.40"}  # fmt: skip
    for r in (
        j.client.get(ruta, headers=auth(j.token)),
        j.client.post("/sports/evaluate", json=opcion, headers=auth(j.token)),
    ):
        assert (r.status_code, r.json()["detail"]["code"]) == (409, "modality_off")
    lista = j.client.get("/sports/events", params={"sport": "football"}, headers=auth(j.token)).json()
    assert lista["events"] == []
    dia = j.client.get("/sports/daily", params={"sport": "football"}, headers=auth(j.token)).json()
    assert (dia["status"], dia["recommendation"]) == ("empty", None)
    assert run_daily(db, j.proveedor, Sport.football, lambda: j.ahora) is False
    # Anotar una apuesta que ya se hizo en la casa no depende de esto.
    assert j.client.post("/sports/bets", json=opcion, headers=auth(j.token)).status_code == 201

    _poner(j.client, admin_token, "football", "prematch", True)
    assert j.client.get(ruta, headers=auth(j.token)).status_code == 200


def test_el_admin_lee_las_modalidades_con_un_documento_legal_por_aceptar(
    client: TestClient, admin_token: str, db
) -> None:
    """Publicar una politica deja a todos pendientes de aceptarla, tambien al administrador:
    el panel no puede depender de una ruta de cliente, que en ese momento responde 403."""
    admin = db.get_one(User, uuid.UUID(client.get("/auth/me", headers=auth(admin_token)).json()["id"]))
    antes = admin.adult_confirmed_at
    admin.adult_confirmed_at = None
    db.commit()
    try:
        cliente = client.get("/sports/modalities", headers=auth(admin_token))
        assert (cliente.status_code, cliente.json()["detail"]["code"]) == (403, "consent_required")
        assert _del_admin(client, admin_token) == {
            "football": ("on", "on"), "basketball": ("on", "none"), "tennis": ("on", "none"),
        }  # fmt: skip
        _poner(client, admin_token, "tennis", "prematch", False)
        assert _del_admin(client, admin_token)["tennis"] == ("off", "none")
        _poner(client, admin_token, "tennis", "prematch", True)
    finally:
        admin.adult_confirmed_at = antes
        db.commit()


def _del_admin(client: TestClient, admin_token: str) -> dict[str, tuple[str, str]]:
    r = client.get("/admin/sports/modalities", headers=auth(admin_token))
    assert r.status_code == 200, r.text
    return {s["sport"]: (s["prematch"], s["live"]) for s in r.json()["sports"]}
