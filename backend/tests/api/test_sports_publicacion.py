"""Estados de un partido, analisis preliminar y publicacion a hora fija
(correcciones del cliente, bloque A, entrega 2). Dias de agosto de 2031."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.api.v1 import sports as sports_api
from app.core.sports_daily import run_daily
from app.engine.sports.markets import Period, Sport
from app.models import SportsRecommendation, SportsSyncStatus
from app.sports_data.base import OddsData, SportsProviderError
from app.sports_data.fake import FakeSportsProvider
from tests.api.conftest import auth
from tests.api.deportes_util import Liga


@pytest.fixture(autouse=True)
def _sin_revision_del_job(db):
    """El registro del job es uno por deporte: cada test empieza sin el."""
    db.query(SportsSyncStatus).filter(SportsSyncStatus.kind == "daily").delete()
    db.commit()


def _hora(monkeypatch, dia: int, hora: int, minuto: int = 0) -> datetime:
    """Una hora de Bogota de un dia de agosto propio del test."""
    ahora = datetime(2031, 8, dia, hora + 5, minuto, tzinfo=UTC)
    monkeypatch.setattr(sports_api, "current_time", lambda: ahora)
    return ahora


def _dia(client: TestClient, token: str) -> dict:
    r = client.get("/sports/daily", params={"sport": "football"}, headers=auth(token))
    assert r.status_code == 200, r.text
    return r.json()


def _analisis(client: TestClient, token: str, ev) -> dict:
    r = client.get(f"/sports/events/{ev.id}/analysis", headers=auth(token))
    assert r.status_code == 200, r.text
    return r.json()


class Proveedor(FakeSportsProvider):
    def __init__(self, liga: Liga) -> None:
        super().__init__(name=liga.comp.provider)
        self.pedidos: list[str] = []
        self.caido = False

    def odds(self, event_ref: str) -> list[OddsData]:
        self.pedidos.append(event_ref)
        if self.caido:
            raise SportsProviderError("caido")
        return super().odds(event_ref)

    def ofrece(self, ev, precios: dict[str, str], cuando: datetime) -> None:
        self.odds_data[ev.provider_ref] = [
            OddsData(ev.provider_ref, "football.corners", Period.full, s, Decimal("9.5"), "Casa", Decimal(o), cuando)
            for s, o in precios.items()
        ]


# ---------- Publicacion ----------


def test_antes_de_la_hora_esta_pendiente_y_nadie_la_publica(
    client: TestClient, user_token: str, db, deportes_abierto, monkeypatch
) -> None:
    ahora = _hora(monkeypatch, 1, 10, 59)
    liga = Liga(db, ahora)
    ev = liga.partido(ahora + timedelta(hours=5))
    liga.cuotas(ev, {"over": 2.5, "under": 1.5}, cuando=ahora - timedelta(hours=1))
    dia = _dia(client, user_token)
    assert (dia["status"], dia["recommendation"], dia["published_at"]) == ("pending", None, None)
    assert datetime.fromisoformat(dia["publish_at"]) == datetime(2031, 8, 1, 16, tzinfo=UTC)
    # A la hora en punto todavia espera al job.
    _hora(monkeypatch, 1, 11, 29)
    assert _dia(client, user_token)["status"] == "pending"
    assert db.scalar(select(SportsRecommendation).where(SportsRecommendation.event_id == ev.id)) is None


def test_si_el_job_no_corrio_la_publica_la_primera_consulta(
    client: TestClient, user_token: str, db, deportes_abierto, monkeypatch
) -> None:
    ahora = _hora(monkeypatch, 2, 11, 30)
    liga = Liga(db, ahora)
    ev = liga.partido(ahora + timedelta(hours=5))
    liga.cuotas(ev, {"over": 2.5, "under": 1.5}, cuando=ahora - timedelta(hours=1))
    dia = _dia(client, user_token)
    assert (dia["status"], dia["decision"]) == ("published", "RECOMMEND")


def test_el_job_refresca_las_cuotas_y_publica_una_sola_vez(
    client: TestClient, user_token: str, db, deportes_abierto, monkeypatch
) -> None:
    ahora = _hora(monkeypatch, 3, 11)
    liga = Liga(db, ahora)
    ev = liga.partido(ahora + timedelta(hours=5))
    manana = liga.partido(ahora + timedelta(days=1))
    # Las guardadas no recomiendan nada; las nuevas, si.
    liga.cuotas(ev, {"over": 1.2, "under": 1.2}, cuando=ahora - timedelta(hours=2), visto=ahora - timedelta(hours=2))
    p = Proveedor(liga)
    p.ofrece(ev, {"over": "2.50", "under": "1.50"}, ahora - timedelta(minutes=5))
    # `Casa A`, la de antes, ya no la ofrece: deja de contar.
    assert not run_daily(db, p, Sport.football, lambda: ahora - timedelta(minutes=1))
    assert p.pedidos == []
    assert run_daily(db, p, Sport.football, lambda: ahora)
    assert p.pedidos == [ev.provider_ref] and manana.provider_ref not in p.pedidos
    dia = _dia(client, user_token)
    assert (dia["status"], dia["decision"]) == ("published", "RECOMMEND")
    assert dia["recommendation"]["evaluation"]["odds"] == 2.5
    assert not run_daily(db, p, Sport.football, lambda: ahora + timedelta(minutes=15))
    assert len(p.pedidos) == 1


def test_sin_nada_que_evaluar_el_job_lo_vuelve_a_intentar_sin_pedir_todo_otra_vez(
    client: TestClient, user_token: str, db, deportes_abierto, monkeypatch
) -> None:
    ahora = _hora(monkeypatch, 4, 11)
    liga = Liga(db, ahora)
    ev = liga.partido(ahora + timedelta(hours=5))
    p = Proveedor(liga)
    assert not run_daily(db, p, Sport.football, lambda: ahora)
    assert _dia(client, user_token)["status"] == "empty"
    liga.cuotas(ev, {"over": 2.5, "under": 1.5}, cuando=ahora + timedelta(minutes=10))
    assert run_daily(db, p, Sport.football, lambda: ahora + timedelta(minutes=15))
    assert len(p.pedidos) == 1


def test_con_el_proveedor_caido_se_publica_con_lo_guardado(db, deportes_abierto, monkeypatch) -> None:
    ahora = _hora(monkeypatch, 5, 11)
    liga = Liga(db, ahora)
    ev = liga.partido(ahora + timedelta(hours=5))
    liga.cuotas(ev, {"over": 2.5, "under": 1.5}, cuando=ahora - timedelta(hours=1), visto=ahora - timedelta(hours=1))
    p = Proveedor(liga)
    p.caido = True
    assert run_daily(db, p, Sport.football, lambda: ahora)


def test_la_general_espera_a_que_esten_todos_los_deportes(
    client: TestClient, user_token: str, db, deportes_abierto, monkeypatch
) -> None:
    ahora = _hora(monkeypatch, 6, 11, 5)
    liga = Liga(db, ahora)
    ev = liga.partido(ahora + timedelta(hours=5))
    liga.cuotas(ev, {"over": 2.5, "under": 1.5}, cuando=ahora - timedelta(hours=1), visto=ahora - timedelta(hours=1))
    p = Proveedor(liga)
    p.ofrece(ev, {"over": "2.50", "under": "1.50"}, ahora - timedelta(minutes=5))

    def general() -> dict:
        return client.get("/sports/daily/overall", headers=auth(user_token)).json()

    run_daily(db, p, Sport.football, lambda: ahora)
    assert (general()["status"], general()["recommendation"]) == ("pending", None)
    for otro in (Sport.basketball, Sport.tennis):
        run_daily(db, FakeSportsProvider(name=f"fake-{uuid.uuid4().hex[:8]}"), otro, lambda: ahora)
    dia = general()
    assert (dia["status"], dia["sport"], dia["decision"]) == ("published", "football", "RECOMMEND")


# ---------- Estados y preliminar: los cuatro casos del cliente (p. 13) ----------


def test_sin_cuotas_esta_pendiente_y_trae_la_estimacion_preliminar(
    client: TestClient, user_token: str, db, deportes_abierto, monkeypatch
) -> None:
    ahora = _hora(monkeypatch, 7, 9)
    liga = Liga(db, ahora)
    ev = liga.partido(ahora + timedelta(hours=5))
    ev.odds_checked_at = ahora - timedelta(minutes=20)
    db.commit()
    a = _analisis(client, user_token, ev)
    assert (a["data_status"], a["best"], a["evaluations"]) == ("pending_odds", None, [])
    assert datetime.fromisoformat(a["odds_checked_at"]) == ahora - timedelta(minutes=20)
    # Solo los corners tienen historial suficiente en esta liga.
    assert [(p["market_key"], p["selection"]) for p in a["preliminary"]] == [
        ("football.corners", "over"), ("football.corners", "under"),
    ]  # fmt: skip
    mas, menos = a["preliminary"]
    assert mas["line"] == menos["line"] and mas["line"] % 1 == 0.5
    assert mas["model_probability"] + menos["model_probability"] == pytest.approx(1)
    # La mas pareja: las dos cerca de la mitad.
    assert abs(mas["model_probability"] - 0.5) < 0.1
    for p in (mas, menos):
        assert p["max_odds"] == 2.5
        assert p["min_odds"] == pytest.approx(1.05 / p["model_probability"], abs=0.002)
        assert "band" not in p and "decision" not in p
    # Y no se guarda como recomendacion.
    assert db.scalar(select(SportsRecommendation).where(SportsRecommendation.event_id == ev.id)) is None


def test_con_cuotas_vencidas_lo_dice_y_trae_la_preliminar(
    client: TestClient, user_token: str, db, deportes_abierto, monkeypatch
) -> None:
    ahora = _hora(monkeypatch, 8, 9)
    liga = Liga(db, ahora)
    ev = liga.partido(ahora + timedelta(hours=5))
    visto = ahora - timedelta(hours=7)
    liga.cuotas(ev, {"over": 2.5, "under": 1.5}, cuando=visto, visto=visto)
    a = _analisis(client, user_token, ev)
    assert (a["data_status"], a["best"]) == ("stale_odds", None)
    assert len(a["preliminary"]) == 2


def test_sin_historial_suficiente_esta_pendiente_de_estadisticas(
    client: TestClient, user_token: str, db, deportes_abierto, monkeypatch
) -> None:
    ahora = _hora(monkeypatch, 9, 9)
    liga = Liga(db, ahora, min_history=500)
    ev = liga.partido(ahora + timedelta(hours=5))
    liga.cuotas(ev, {"over": 2.5, "under": 1.5}, cuando=ahora - timedelta(hours=1))
    a = _analisis(client, user_token, ev)
    assert (a["data_status"], a["best"], a["preliminary"]) == ("pending_stats", None, [])


@pytest.mark.parametrize(("precios", "decision"), [({"over": 1.2, "under": 1.2}, "NO_BET"), ({"over": 2.5, "under": 1.5}, "RECOMMEND")])
def test_con_cuotas_vigentes_esta_listo_con_o_sin_opcion_favorable(
    client: TestClient, user_token: str, db, deportes_abierto, monkeypatch, precios, decision
) -> None:
    ahora = _hora(monkeypatch, 10, 9)
    liga = Liga(db, ahora)
    ev = liga.partido(ahora + timedelta(hours=5))
    liga.cuotas(ev, precios, cuando=ahora - timedelta(hours=1))
    a = _analisis(client, user_token, ev)
    assert (a["data_status"], a["decision"], a["preliminary"]) == ("ready", decision, [])


def test_la_lista_dice_el_estado_de_las_cuotas_de_cada_partido(
    client: TestClient, user_token: str, db, deportes_abierto, monkeypatch
) -> None:
    ahora = _hora(monkeypatch, 11, 9)
    liga = Liga(db, ahora)
    listo, vencido, sin = (liga.partido(ahora + timedelta(hours=h)) for h in (3, 4, 5))
    jugado = liga.partido(ahora - timedelta(hours=1))
    liga.cuotas(listo, {"over": 2.5, "under": 1.5}, cuando=ahora - timedelta(hours=9), visto=ahora - timedelta(hours=1))
    liga.cuotas(vencido, {"over": 2.5, "under": 1.5}, cuando=ahora - timedelta(hours=9), visto=ahora - timedelta(hours=9))
    r = client.get(
        "/sports/events",
        params={"sport": "football", "date": "2031-08-11", "competition": str(liga.comp.id)},
        headers=auth(user_token),
    )
    estados = {e["id"]: e["data_status"] for e in r.json()["events"]}
    assert estados == {
        str(listo.id): "ready", str(vencido.id): "stale_odds", str(sin.id): "pending_odds", str(jugado.id): None,
    }  # fmt: skip
