"""La recomendacion vigente del dia: se revisa en cada corrida de la ingesta (bloque K,
N5). Dias de mayo de 2032, uno por test: la del dia mira todas las ligas encendidas."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text

from app.api.v1 import sports as sports_api
from app.core import sports_daily
from app.core.sports_daily import run_daily
from app.engine.sports.markets import Period, Sport
from app.models import SportsRecommendation, SportsSyncStatus
from app.sports_data.base import OddsData, SportsProviderError
from app.sports_data.fake import FakeSportsProvider
from tests.api.conftest import auth
from tests.api.deportes_util import Liga

# Con el historial de `Liga`, "mas de 9,5" del A-B queda en 0,674: a 2,50 el nivel es
# fuerte; a 1,60, medio (+7,8 %); a 1,20, bajo.
FUERTE = {"over": "2.50", "under": "1.50"}
MEDIO = {"over": "1.60", "under": "2.30"}
BAJO = {"over": "1.20", "under": "1.20"}


@pytest.fixture(autouse=True)
def _sin_revisiones(db):
    """El registro de la revision es uno por deporte: cada test empieza sin el."""
    db.query(SportsSyncStatus).filter(SportsSyncStatus.kind == "daily").delete()
    db.commit()


class Dia:
    """Un dia con su liga, su proveedor y su reloj."""

    def __init__(self, client: TestClient, token: str, db, monkeypatch, dia: int, hora: int = 9) -> None:
        self.client, self.token, self.db = client, token, db
        self.ahora = datetime(2032, 5, dia, hora + 5, tzinfo=UTC)
        monkeypatch.setattr(sports_api, "current_time", lambda: self.ahora)
        self.liga = Liga(db, self.ahora)
        self.p = Proveedor(self.liga)

    def partido(self, horas: float, precios: dict[str, str] | None):
        """Un partido con esas cuotas ya guardadas, y las mismas en el proveedor."""
        ev = self.liga.partido(self.ahora + timedelta(hours=horas))
        if precios:
            self.liga.cuotas(ev, {k: float(v) for k, v in precios.items()}, casa="Casa",
                             cuando=self.ahora - timedelta(minutes=30), visto=self.ahora - timedelta(minutes=30))  # fmt: skip
            self.p.ofrece(ev, precios, self.ahora - timedelta(minutes=30))
            ev.odds_checked_at = self.ahora - timedelta(minutes=30)
            self.db.commit()
        return ev

    def pasan(self, minutos: int) -> None:
        self.ahora += timedelta(minutes=minutos)

    def job(self) -> bool:
        return run_daily(self.db, self.p, Sport.football, lambda: self.ahora)

    def ver(self) -> dict:
        r = self.client.get("/sports/daily", params={"sport": "football"}, headers=auth(self.token))
        assert r.status_code == 200, r.text
        return r.json()

    def filas(self) -> list[SportsRecommendation]:
        self.db.expire_all()
        rec = SportsRecommendation
        return list(self.db.scalars(
            select(rec).where(rec.mode == "daily", rec.review_json["day"].astext == self.ahora.date().isoformat())
            .order_by(rec.published_at, rec.id)
        ))  # fmt: skip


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
            OddsData(ev.provider_ref, "football.fouls", Period.full, s, Decimal("9.5"), "Casa", Decimal(o), cuando)
            for s, o in precios.items()
        ]


@pytest.fixture
def dia(client: TestClient, user_token: str, db, deportes_abierto, monkeypatch):
    return lambda n, hora=9: Dia(client, user_token, db, monkeypatch, n, hora)


def test_se_publica_de_madrugada_y_dice_la_hora_de_la_revision(dia) -> None:
    d = dia(1, 0)
    assert (d.ver()["status"], d.ver()["updated_at"]) == ("pending", None)
    ev = d.partido(5, MEDIO)
    assert d.job()
    visto = d.ver()
    assert (visto["status"], visto["decision"]) == ("published", "RECOMMEND")
    assert visto["recommendation"]["event"]["id"] == str(ev.id)
    assert datetime.fromisoformat(visto["updated_at"]) == d.ahora
    assert "publish_at" not in visto and "evaluated" not in visto


def test_la_vigente_se_mantiene_aunque_aparezca_otra_del_mismo_nivel(dia) -> None:
    d = dia(2)
    ev = d.partido(5, MEDIO)
    assert d.job()
    d.pasan(15)
    # Otra media, con una diferencia mayor: no la reemplaza.
    d.partido(6, {"over": "1.62", "under": "2.10"})
    antes = d.ver()["recommendation"]
    assert antes["evaluation"]["band"] == "medium"
    assert not d.job()
    assert d.ver()["recommendation"] == antes and antes["event"]["id"] == str(ev.id)
    assert datetime.fromisoformat(d.ver()["updated_at"]) == d.ahora
    assert len(d.filas()) == 1


def test_una_de_nivel_superior_reemplaza_a_la_vigente(dia) -> None:
    d = dia(3)
    d.partido(5, MEDIO)
    assert d.job()
    d.pasan(15)
    mejor = d.partido(6, None)
    # Lo guardado de un bloque puede venir con retraso: antes de publicarla se confirma.
    d.liga.cuotas(mejor, {"over": 2.5, "under": 1.5}, casa="Casa", cuando=d.ahora, visto=d.ahora)
    d.p.ofrece(mejor, FUERTE, d.ahora)
    mejor.odds_checked_at = d.ahora
    d.db.commit()
    assert d.job()
    assert d.p.pedidos[-1] == mejor.provider_ref
    visto = d.ver()["recommendation"]
    assert (visto["event"]["id"], visto["evaluation"]["band"]) == (str(mejor.id), "strong")
    primera, segunda = d.filas()
    assert primera.review_json["ended_reason"] == "better" and "ended_at" not in segunda.review_json


def test_una_cuota_de_bloque_que_ya_no_esta_no_se_publica(dia) -> None:
    d = dia(4)
    ev = d.partido(5, FUERTE)
    d.p.ofrece(ev, BAJO, d.ahora)
    assert d.job()
    assert d.ver()["status"] == "empty"
    assert [f.decision for f in d.filas()] == ["NO_BET"]


def test_si_deja_de_cumplir_pasa_a_la_siguiente(dia) -> None:
    d = dia(5)
    primero = d.partido(5, FUERTE)
    otro = d.partido(6, MEDIO)
    assert d.job()
    assert d.ver()["recommendation"]["event"]["id"] == str(primero.id)
    d.pasan(15)
    d.p.ofrece(primero, BAJO, d.ahora)
    assert d.job()
    assert d.ver()["recommendation"]["event"]["id"] == str(otro.id)
    assert d.filas()[0].review_json["ended_reason"] == "no_longer"


def test_al_empezar_su_partido_se_retira_sin_esperar_al_job(dia) -> None:
    d = dia(6)
    d.partido(1, FUERTE)
    otro = d.partido(6, MEDIO)
    assert d.job()
    d.pasan(45)
    assert not d.job()
    d.pasan(16)
    visto = d.ver()
    assert (visto["status"], visto["recommendation"], visto["decision"]) == ("empty", None, "NO_BET")
    assert d.job()
    assert d.ver()["recommendation"]["event"]["id"] == str(otro.id)
    assert d.filas()[0].review_json["ended_reason"] == "started"


def test_con_las_cuotas_vencidas_no_se_muestra(dia) -> None:
    d = dia(7)
    d.partido(10, FUERTE)
    assert d.job()
    d.p.caido = True
    d.pasan(6 * 60 + 15)
    assert not d.ver()["recommendation"]


def test_un_cambio_de_cuota_grande_la_vuelve_a_emitir_y_uno_chico_no(dia) -> None:
    d = dia(8)
    ev = d.partido(8, {"over": "2.40", "under": "1.50"})
    assert d.job()
    d.pasan(15)
    d.p.ofrece(ev, {"over": "2.45", "under": "1.50"}, d.ahora)
    assert not d.job()
    assert d.ver()["recommendation"]["evaluation"]["odds"] == 2.4
    d.pasan(15)
    d.p.ofrece(ev, {"over": "2.30", "under": "1.50"}, d.ahora)
    assert d.job()
    assert d.ver()["recommendation"]["evaluation"]["odds"] == 2.3
    assert [f.review_json.get("ended_reason") for f in d.filas()] == ["updated", None]


def test_sin_recomendacion_no_repite_el_no_apostar(dia) -> None:
    d = dia(9)
    d.partido(5, BAJO)
    assert d.job()
    d.pasan(15)
    assert not d.job()
    assert [f.decision for f in d.filas()] == ["NO_BET"]
    assert (d.ver()["status"], d.ver()["recommendation"]) == ("empty", None)


def test_con_la_fuerte_vigente_solo_se_vuelve_a_pedir_su_partido(dia) -> None:
    d = dia(10)
    ev = d.partido(5, FUERTE)
    d.partido(6, MEDIO)
    assert d.job()
    d.p.pedidos.clear()
    d.pasan(15)
    assert not d.job()
    assert d.p.pedidos == [ev.provider_ref]


def test_con_el_proveedor_caido_espera_y_despues_sale_con_lo_guardado(dia) -> None:
    d = dia(11)
    d.partido(5, FUERTE)
    d.p.caido = True
    assert not d.job()
    # Sin confirmar no se emite, y la revision no cuenta como hecha. Con el dia ya
    # avanzado, la primera consulta la publica con lo que hay guardado.
    assert d.filas() == []
    assert d.ver()["status"] == "published"


def test_si_el_job_se_detiene_revisa_la_primera_consulta_a_los_30_minutos(dia) -> None:
    d = dia(12)
    d.partido(1, FUERTE)
    otro = d.partido(6, MEDIO)
    assert d.job()
    d.pasan(75)
    visto = d.ver()
    assert visto["recommendation"]["event"]["id"] == str(otro.id)
    assert datetime.fromisoformat(visto["updated_at"]) == d.ahora


def test_mientras_otro_revisa_se_responde_lo_que_hay(dia, test_database: str) -> None:
    """Sin esperar el candado con una conexion tomada."""
    from sqlalchemy import create_engine

    d = dia(13)
    d.partido(5, FUERTE)
    engine = create_engine(test_database)
    try:
        with engine.begin() as conn:
            conn.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"),
                         {"k": sports_daily._lock_key("football", d.ahora.date())})  # fmt: skip
            assert d.ver()["status"] == "pending"
    finally:
        engine.dispose()
    assert d.ver()["status"] == "published"


def test_la_general_muestra_la_que_haya_sin_esperar_a_los_demas(dia) -> None:
    # A las 00:10 nadie ha revisado el baloncesto ni el tenis.
    d = dia(14, 0)
    d.pasan(10)
    d.partido(5, FUERTE)

    def general() -> dict:
        return d.client.get("/sports/daily/overall", headers=auth(d.token)).json()

    assert (general()["status"], general()["updated_at"]) == ("pending", None)
    assert d.job()
    visto = general()
    assert (visto["status"], visto["sport"], visto["decision"]) == ("published", "football", "RECOMMEND")
    assert datetime.fromisoformat(visto["updated_at"]) == d.ahora


def test_la_general_sin_ninguna_espera_a_que_esten_todos(dia) -> None:
    d = dia(15, 0)
    d.pasan(10)

    def general() -> str:
        return d.client.get("/sports/daily/overall", headers=auth(d.token)).json()["status"]

    d.job()
    assert general() == "pending"
    for otro in (Sport.basketball, Sport.tennis):
        run_daily(d.db, FakeSportsProvider(name=f"fake-{uuid.uuid4().hex[:8]}"), otro, lambda: d.ahora)
    assert general() == "empty"


# ---------- La medicion: cada partido cuenta una vez ----------


def test_el_admin_cuenta_una_vez_cada_partido(dia, admin_token: str) -> None:
    d = dia(16)
    ev = d.partido(8, {"over": "2.40", "under": "1.50"})
    assert d.job()
    d.pasan(15)
    d.p.ofrece(ev, {"over": "2.10", "under": "1.60"}, d.ahora)
    assert d.job()
    filas = d.filas()
    assert len(filas) == 2
    for f in filas:
        f.settlement = "won"

    def faltas() -> dict:
        r = d.client.get("/admin/sports/performance", params={"sport": "football"}, headers=auth(admin_token)).json()
        return next(
            (m for m in r["markets"] if m["market_key"] == "football.fouls"),
            {"won": 0, "profit_units": 0.0, "recommended": 0},
        )

    # Los dos cierres entran juntos: antes no cuentan ganancia.
    antes = faltas()
    d.db.commit()
    despues = faltas()
    assert despues["won"] - antes["won"] == 1
    # Con la cuota de la primera, la que se emitio antes de saber nada mas.
    assert despues["profit_units"] - antes["profit_units"] == pytest.approx(1.4)

    r = d.client.get("/admin/sports/recommendations", headers=auth(admin_token),
                     params={"sport": "football", "date_from": "2032-05-16", "date_to": "2032-05-16"})  # fmt: skip
    assert [(x["odds"], x["counted"]) for x in r.json()["rows"]] == [(2.1, False), (2.4, True)]


# ---------- Los terminados salen de los listados (N6) ----------


def _lista(d: Dia, **params) -> set[str]:
    r = d.client.get("/sports/events", params={"sport": "football", **params}, headers=auth(d.token))
    assert r.status_code == 200, r.text
    return {e["id"] for e in r.json()["events"]}


def test_la_lista_separa_los_proximos_de_los_que_van_en_vivo(dia, monkeypatch) -> None:
    from app.core import sports_live
    from app.models import SportsLiveState

    d = dia(17)
    proximo = d.partido(3, None)
    for estado in ("finished", "postponed", "cancelled"):
        d.partido(2, None).status = estado

    def empezado(minutos: int, *, cuotas: bool = True, estado: str = "live", hace: int = 0, **foto):
        ev = d.partido(-minutos / 60, None)
        ev.status = estado
        if cuotas:
            d.liga.cuotas(ev, {"over": 1.9, "under": 1.9}, market="football.goals", line="2.5",
                          cuando=ev.starts_at - timedelta(hours=1))  # fmt: skip
        if foto:
            lineas = [{"period": "full", "line": "2.5", "over": "1.9", "under": "1.9"}]
            d.db.add(SportsLiveState(event_id=ev.id, home_goals=1, away_goals=0, odds_json=lineas,
                                     fetched_at=d.ahora - timedelta(seconds=hace), **foto))  # fmt: skip
        return ev

    abierto = empezado(30, phase="first_half", minute=30, suspended=False)
    # El calendario puede tardar en decir que empezo.
    suspendido = empezado(10, estado="scheduled", phase="first_half", minute=10, suspended=True)
    empezado(30, cuotas=False, phase="first_half", minute=30, suspended=False)
    empezado(80, phase="second_half", minute=80, suspended=False)
    empezado(110, phase=None, minute=90, suspended=False)
    empezado(30, hace=120, phase="first_half", minute=28, suspended=False)
    empezado(30, estado="finished", phase="second_half", minute=60, suspended=False)
    empezado(20)  # Sin lectura.
    d.db.commit()
    liga = {"competition": str(d.liga.comp.id)}
    monkeypatch.setattr(sports_live, "get_live_provider", lambda: None)

    assert _lista(d, **liga) == {str(proximo.id)}
    assert _lista(d, **liga, modality="live") == {str(abierto.id), str(suspendido.id)}
    # En vivo no mira el dia, y se puede buscar por equipo.
    assert _lista(d, **liga, modality="live", date="2031-01-01") == {str(abierto.id), str(suspendido.id)}
    assert _lista(d, **liga, modality="live", team="ninguno con este nombre") == set()

    r = d.client.get("/sports/events", params={"sport": "football", "modality": "live", **liga}, headers=auth(d.token))
    fila = next(e for e in r.json()["events"] if e["id"] == str(abierto.id))
    assert (fila["data_status"], fila["live"]["minute"], fila["live"]["home_goals"]) == (None, 30, 1)
    assert r.json()["live_read_at"] is not None


def test_un_partido_empezado_de_otro_deporte_no_se_lista(dia) -> None:
    d = dia(18)
    d.liga.comp.sport = "tennis"
    ev = d.partido(-0.5, None)
    ev.status = "live"
    d.db.commit()
    for modality in ("prematch", "live"):
        r = d.client.get("/sports/events", params={"sport": "tennis", "modality": modality}, headers=auth(d.token)).json()
        assert str(ev.id) not in {e["id"] for e in r["events"]}
    d.liga.comp.sport = "football"
    d.db.commit()
