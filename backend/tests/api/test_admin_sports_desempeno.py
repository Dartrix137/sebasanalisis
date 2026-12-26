"""Motor > Deportes: desempeno con filtros, Excel y estado de las APIs (bloque F).

Cada test mide solo su liga (`competition_id`): la base la comparten todos.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app.core import sports_sync
from app.core.sports_ingest import STATS_VERSION
from app.core.sports_workbook import MARKET_LABELS, SELECTION_LABELS
from app.engine.sports.markets import CATALOG
from app.models import (
    SportsCompetition,
    SportsMarketSnapshot,
    SportsRecommendation,
    SportsSyncStatus,
)
from tests.api.conftest import auth
from tests.api.deportes_util import Liga

AHORA = datetime(2031, 11, 20, 17, 0, tzinfo=UTC)


def _rec(ev, **kw: object) -> SportsRecommendation:
    base: dict = {
        "mode": "daily", "event_id": ev.id, "market_key": "football.fouls", "period": "full", "line": Decimal("9.5"),
        "selection": "over", "model_probability": 0.6, "market_probability": 0.5, "odds": Decimal("2.0"),
        "odds_source": "provider", "min_odds": Decimal("1.8"), "edge": 0.2, "band": "strong", "decision": "RECOMMEND",
        "review_json": {"day": "2031-11-19"}, "settlement": "won", "model_version": 1,
        "published_at": ev.starts_at - timedelta(hours=3),
    }  # fmt: skip
    return SportsRecommendation(**{**base, **kw})


def _foto(ev, seleccion: str, p: float, cuota: str, m: float, **kw: object) -> SportsMarketSnapshot:
    base: dict = {
        "event_id": ev.id, "market_key": "football.fouls", "period": "full", "line": Decimal("9.5"),
        "selection": seleccion, "model_probability": p, "void_probability": 0.0, "market_probability": m,
        "odds": Decimal(cuota), "model_version": 1, "captured_at": ev.starts_at - timedelta(minutes=20),
    }  # fmt: skip
    return SportsMarketSnapshot(**{**base, **kw})


def _medir(client: TestClient, token: str, liga: Liga, **params: object) -> dict:
    r = client.get(
        "/admin/sports/performance", params={"competition_id": str(liga.comp.id), **params}, headers=auth(token)
    )
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture()
def liga(db) -> Liga:
    return Liga(db, AHORA)


def test_los_filtros_y_el_resumen(client: TestClient, admin_token: str, db, liga: Liga) -> None:
    uno, dos, tres = (liga.partido(AHORA - timedelta(days=d)) for d in (3, 2, 1))
    db.add_all([
        _rec(uno, odds=Decimal("3.0"), edge=0.8),
        _rec(dos, settlement="lost", model_version=2),
        _rec(tres, settlement="lost", period="first_half"),
        _rec(tres, decision="NO_BET", band="none", settlement="won"),
    ])  # fmt: skip
    db.commit()
    todo = _medir(client, admin_token, liga)
    t = todo["total"]
    assert (t["recommended"], t["won"], t["lost"], t["no_bet"]) == (3, 1, 2, 1)
    assert (t["profit_units"], t["roi"], t["max_drawdown"]) == (0.0, 0.0, 2.0)
    assert (t["mean_odds"], t["expected_won"], t["compared"]) == (2.3333, 1.8, 3)
    # Con tres partidos no hay intervalo que dar.
    assert (todo["roi_low"], todo["roi_high"]) == (None, None)
    assert [(b["low"], b["count"], b["model"]) for b in todo["calibration"]] == [(0.6, 3, 0.6)]
    assert todo["comparison"]["options"] == 3 and todo["comparison"]["diff_low"] is None
    assert [c["name"] for c in todo["competitions"] if c["id"] == str(liga.comp.id)] == [liga.comp.name]
    assert todo["versions"] == []

    def cuantas(**params: object) -> int:
        return _medir(client, admin_token, liga, **params)["total"]["recommended"]

    assert cuantas(sport="basketball") == 0
    assert cuantas(market_key="football.fouls") == 3
    assert cuantas(market_key="football.corners") == 0
    assert cuantas(period="first_half") == 1
    assert (cuantas(odds_min=2.5), cuantas(odds_max=2), cuantas(odds_min=2, odds_max=3)) == (1, 2, 3)
    assert (cuantas(version=1), cuantas(version=2)) == (2, 1)
    assert cuantas(date_from="2031-11-18", date_to="2031-11-18") == 1
    assert cuantas(date_to="2031-11-18") == 2


def test_el_filtro_no_mete_otra_recomendacion_del_mismo_partido(
    client: TestClient, admin_token: str, db, liga: Liga
) -> None:
    ev = liga.partido(AHORA - timedelta(days=1))
    db.add_all([
        _rec(ev, odds=Decimal("1.5"), settlement="lost"),
        _rec(ev, odds=Decimal("2.4"), published_at=ev.starts_at - timedelta(hours=1)),
    ])  # fmt: skip
    db.commit()
    assert _medir(client, admin_token, liga)["total"]["lost"] == 1
    assert _medir(client, admin_token, liga, odds_min=2)["total"]["recommended"] == 0


def test_la_liga_junta_sus_temporadas(client: TestClient, admin_token: str, db, liga: Liga) -> None:
    nueva = SportsCompetition(
        sport="football", provider=liga.comp.provider, provider_ref=liga.comp.provider_ref, name=liga.comp.name,
        season="2032", enabled=True,
    )  # fmt: skip
    db.add(nueva)
    db.flush()
    viejo, reciente = liga.partido(AHORA - timedelta(days=9)), liga.partido(AHORA - timedelta(days=1))
    reciente.competition_id = nueva.id
    db.add_all([_rec(viejo), _rec(reciente)])
    db.commit()
    r = _medir(client, admin_token, liga)
    assert r["total"]["recommended"] == 2
    assert [c["id"] for c in r["competitions"] if c["name"] == liga.comp.name] == [str(nueva.id)]


def test_la_foto_mide_todas_las_opciones_y_calcula_su_cierre(
    client: TestClient, admin_token: str, db, liga: Liga
) -> None:
    jugado, por_jugar, aplazado = (liga.partido(AHORA - timedelta(days=d)) for d in (3, 2, 1))
    pasado = next(e for e in db.query(type(jugado)).filter_by(competition_id=liga.comp.id, status="finished"))
    aplazado.status = "postponed"
    from app.models import SportsEventStat

    db.query(SportsEventStat).filter_by(event_id=pasado.id, stat="fouls").update({"value": 8})
    pasado.starts_at = AHORA - timedelta(days=4)
    for ev in (pasado, por_jugar, aplazado):
        db.add_all([_foto(ev, "over", 0.6, "1.9", 0.5), _foto(ev, "under", 0.4, "1.9", 0.5)])
    db.commit()
    r = _medir(
        client, admin_token, liga, source="snapshot", market_key="football.fouls",
        date_from="2031-11-01", date_to="2031-11-30",
    )  # fmt: skip
    # 16 faltas: gano "mas de 9,5". Recomendada, la que llegaba al 5 % (0,6 x 1,9 = 1,14).
    t = r["total"]
    assert (t["recommended"], t["won"], t["void"], t["pending"], t["no_bet"]) == (3, 1, 1, 1, 3)
    assert r["min_edge"] == 0.05
    # La calibracion y la comparacion, con las dos opciones del partido cerrado.
    assert sum(b["count"] for b in r["calibration"]) == 2
    assert (r["comparison"]["events"], r["comparison"]["options"]) == (1, 2)
    assert r["comparison"]["diff"] < 0
    assert r["versions"] and 1 in r["versions"]


def test_lo_que_no_se_puede_pedir(client: TestClient, admin_token: str) -> None:
    def codigo(**params: object) -> str:
        r = client.get("/admin/sports/performance", params=params, headers=auth(admin_token))
        assert r.status_code == 422, r.text
        return r.json()["detail"]["code"]

    assert codigo(source="snapshot") == "market_required"
    assert codigo(market_key="football.nada") == "unknown_market"
    assert codigo(date_from="2031-02-02", date_to="2031-02-01") == "invalid_range"
    assert codigo(odds_min=3, odds_max=2) == "invalid_odds_range"
    assert codigo(source="snapshot", market_key="football.fouls", date_from="2031-01-01", date_to="2031-06-01") == (
        "range_too_long"
    )


def test_el_excel_lleva_los_filtros_el_detalle_y_los_veredictos(
    client: TestClient, admin_token: str, user_token: str, db, liga: Liga
) -> None:
    liga.equipos["A"].name = '=HYPERLINK("http://malo")'
    ev = liga.partido(AHORA - timedelta(days=1))
    db.add(_rec(ev))
    db.commit()
    url = "/admin/sports/performance/export"
    params = {"competition_id": str(liga.comp.id), "market_key": "football.fouls"}
    assert client.get(url, params=params, headers=auth(user_token)).status_code == 403
    r = client.get(url, params=params, headers=auth(admin_token))
    assert r.status_code == 200, r.text
    assert "deportes-daily-" in r.headers["content-disposition"]
    libro = load_workbook(BytesIO(r.content))
    assert libro.sheetnames == ["Resumen", "Por mercado", "Calibración", "Detalle", "Informes"]
    resumen = {a.value: b.value for a, b in libro["Resumen"].iter_rows(min_row=2)}
    assert (resumen["Liga"], resumen["Mercado"], resumen["Recomendadas"]) == (liga.comp.name, "Faltas", 1)
    assert "No reemplaza el backtest" in resumen["Nota"]
    titulos, fila = libro["Detalle"].iter_rows()
    detalle = {t.value: c for t, c in zip(titulos, fila, strict=True)}
    # 17:00 UTC son las 12:00 en Colombia.
    assert detalle["Partido (hora de Colombia)"].value == datetime(2031, 11, 19, 12, 0)
    assert (detalle["Local"].value, detalle["Local"].data_type) == ('=HYPERLINK("http://malo")', "s")
    assert (detalle["Opción"].value, detalle["Línea"].value, detalle["Resultado"].value) == ("Más", 9.5, "Ganada")
    informes = list(libro["Informes"].iter_rows(min_row=2, values_only=True))
    assert {i[0] for i in informes} == {"Faltas"}
    assert "sin medir" in {i[5] for i in informes}


def test_el_excel_sin_nada_que_mostrar_tambien_sale(client: TestClient, admin_token: str, liga: Liga) -> None:
    r = client.get(
        "/admin/sports/performance/export", params={"competition_id": str(liga.comp.id)}, headers=auth(admin_token)
    )
    assert r.status_code == 200
    assert load_workbook(BytesIO(r.content))["Detalle"].max_row == 1


def test_cada_mercado_y_cada_opcion_tienen_su_nombre() -> None:
    assert set(MARKET_LABELS) == set(CATALOG)
    assert {s for spec in CATALOG.values() for s in spec.selections} <= set(SELECTION_LABELS)


# --------------------------------------------------------------------------
# Estado de las APIs
# --------------------------------------------------------------------------


def _pasos(client: TestClient, token: str, provider: str) -> dict[str, dict]:
    r = client.get("/admin/sports/status", headers=auth(token))
    assert r.status_code == 200, r.text
    return {s["kind"]: s for s in r.json()["steps"] if s["provider"] == provider}


def test_el_estado_de_cada_paso(client: TestClient, admin_token: str, db) -> None:
    ahora = datetime.now(UTC)
    nombre = f"t-{uuid.uuid4().hex[:10]}"
    comp = SportsCompetition(
        sport="football", provider=nombre, provider_ref="1", name="Liga", season="2031", enabled=True
    )
    db.add(comp)

    def paso(kind: str, bien: timedelta | None, falla: timedelta | None = None, **kw: object) -> SportsSyncStatus:
        return SportsSyncStatus(
            provider=nombre, sport="football", kind=kind, last_success_at=None if bien is None else ahora - bien,
            failing_since=None if falla is None else ahora - falla,
            last_error="el proveedor no responde" if falla else None, **{"day": ahora.date(), "requests": 12, **kw},
        )  # fmt: skip

    db.add_all([
        paso(sports_sync.FIXTURES, timedelta(hours=3)),
        paso(sports_sync.ODDS, timedelta(hours=8), timedelta(hours=7)),
        paso(sports_sync.RESULTS, timedelta(hours=30), day=ahora.date() - timedelta(days=1)),
        paso(sports_sync.FIXTURES_FAR, timedelta(hours=7), timedelta(minutes=20), requests=None),
    ])  # fmt: skip
    db.commit()
    pasos = _pasos(client, admin_token, nombre)
    # Los resultados de hace 30 horas no estan atrasados: pudo no haber partidos.
    assert {k: p["state"] for k, p in pasos.items()} == {
        "fixtures": "late", "odds": "alert", "results": "ok", "fixtures_far": "failing",
    }  # fmt: skip
    assert {k: p["requests_today"] for k, p in pasos.items()} == {
        "fixtures": 12, "odds": 12, "results": 0, "fixtures_far": None,
    }  # fmt: skip
    assert pasos["odds"]["last_error"] == "el proveedor no responde"

    # Con sus ligas apagadas ya no se piden: sus filas viejas no son una alarma.
    comp.enabled = False
    db.commit()
    assert _pasos(client, admin_token, nombre) == {}


def test_los_partidos_que_faltan_por_recargar(client: TestClient, admin_token: str, db) -> None:
    def faltan() -> int:
        return client.get("/admin/sports/status", headers=auth(admin_token)).json()["to_reload"]

    antes = faltan()
    liga = Liga(db, datetime.now(UTC))
    assert faltan() - antes == 60
    db.query(type(liga.partido(AHORA))).filter_by(competition_id=liga.comp.id).update({"stats_version": STATS_VERSION})
    db.commit()
    assert faltan() == antes


def test_el_estado_es_solo_del_administrador(client: TestClient, user_token: str) -> None:
    assert client.get("/admin/sports/status", headers=auth(user_token)).status_code == 403
