"""Admin de deportes (Fase 6, tarea 10): ajustes de los mercados, versiones del
modelo con sus informes, ligas encendidas y el desempeno de lo emitido.

Cada test toca solo lo suyo: los ajustes de la liga propia (`Liga.ajuste`), no
el general del mercado, que comparten todas las ligas de la base de tests.
"""

from __future__ import annotations

import random
import uuid
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.core.config import get_settings
from app.engine.sports.markets import CATALOG
from app.engine.sports.models.counts import CountModel
from app.models import (
    SportsCompetition,
    SportsHistoryLoad,
    SportsModelVersion,
    SportsRecommendation,
)
from tests.api.conftest import auth
from tests.api.deportes_util import Liga, _ahora

MOTIVO = "Prueba del admin de deportes"


def _bitacora(db, target_id: object) -> list[tuple]:
    return list(
        db.execute(
            text(
                "SELECT action, before, after, reason FROM admin_audit_log "
                "WHERE target_id = :t ORDER BY created_at"
            ),
            {"t": str(target_id)},
        ).all()
    )


def _ajuste(client: TestClient, admin_token: str, setting_id: object) -> dict:
    mercados = client.get("/admin/sports/markets", headers=auth(admin_token)).json()["markets"]
    return next(m for m in mercados if m["id"] == str(setting_id))


def test_una_cuenta_normal_no_entra(client: TestClient, user_token: str) -> None:
    for ruta in ("/admin/sports/markets", "/admin/sports/performance", "/admin/sports/competitions"):
        assert client.get(ruta, headers=auth(user_token)).status_code == 403


def test_cada_mercado_tiene_su_ajuste_general(client: TestClient, admin_token: str) -> None:
    r = client.get("/admin/sports/markets", headers=auth(admin_token))
    assert r.status_code == 200, r.text
    cuerpo = r.json()
    generales = {m["market_key"]: m for m in cuerpo["markets"] if m["competition"] is None}
    assert set(generales) == set(CATALOG)
    goles = generales["football.goals"]
    assert (goles["sport"], goles["enabled"], goles["min_edge"], goles["active_model_version"]) == (
        "football", True, None, None,
    )  # fmt: skip
    # Sin version fijada, el motor usa la ultima; el veredicto es el del ultimo informe, tal cual.
    assert goles["effective_version"] == max(goles["versions"])
    assert (goles["report_version"], goles["verdict"]) == (1, "sin medir")
    assert cuerpo["defaults"] == {
        "min_edge": 0.05, "band_medium": 0.08, "band_strong": 0.12, "max_odds": 2.5,
    }  # fmt: skip


def test_volver_a_una_version_anterior_queda_en_la_bitacora(
    client: TestClient, admin_token: str, user_token: str, db, deportes_abierto, monkeypatch
) -> None:
    ahora = _ahora(monkeypatch, 29)
    liga = Liga(db, ahora)
    ev = liga.partido(ahora + timedelta(hours=5))
    liga.cuotas(ev, {"over": 2.5, "under": 1.5}, cuando=ahora - timedelta(hours=1))
    # Una version nueva que pide mas historial del que tiene la liga.
    nueva = liga.version + random.randint(1, 1000)
    params = {"by_period": {"full": {"model": "count_negbin", **asdict(CountModel())}}, "min_history": 10_000}
    db.add(SportsModelVersion(market_key="football.corners", version=nueva, params_json=params))
    db.commit()

    def versiones_usadas() -> set:
        analisis = client.get(f"/sports/events/{ev.id}/analysis", headers=auth(user_token)).json()
        return {e["model_version"] for e in analisis["evaluations"] if e["market_key"] == "football.corners"}

    assert versiones_usadas() == {liga.version}
    url = f"/admin/sports/markets/{liga.ajuste.id}"
    r = client.patch(url, json={"active_model_version": nueva, "reason": MOTIVO}, headers=auth(admin_token))
    assert r.status_code == 200, r.text
    assert r.json()["active_model_version"] == nueva
    assert versiones_usadas() == {nueva}

    r = client.patch(url, json={"active_model_version": liga.version, "reason": MOTIVO}, headers=auth(admin_token))
    assert r.status_code == 200, r.text
    assert versiones_usadas() == {liga.version}
    assert [(a, b, d, m) for a, b, d, m in _bitacora(db, liga.ajuste.id)] == [
        ("sports.market.update", {"active_model_version": liga.version}, {"active_model_version": nueva}, MOTIVO),
        ("sports.market.update", {"active_model_version": nueva}, {"active_model_version": liga.version}, MOTIVO),
    ]

    # Una version que no existe para el mercado se rechaza sin tocar nada.
    r = client.patch(url, json={"active_model_version": 7, "reason": MOTIVO}, headers=auth(admin_token))
    assert r.status_code == 422
    assert r.json()["detail"]["code"] == "unknown_version"
    assert _ajuste(client, admin_token, liga.ajuste.id)["active_model_version"] == liga.version


def test_suspender_un_mercado_pide_motivo_y_lo_saca_de_los_modos(
    client: TestClient, admin_token: str, user_token: str, db, deportes_abierto, monkeypatch
) -> None:
    ahora = _ahora(monkeypatch, 30)
    liga = Liga(db, ahora)
    ev = liga.partido(ahora + timedelta(hours=5))
    liga.cuotas(ev, {"over": 2.5, "under": 1.5}, cuando=ahora - timedelta(hours=1))
    url = f"/admin/sports/markets/{liga.ajuste.id}"

    r = client.patch(url, json={"enabled": False}, headers=auth(admin_token))
    assert r.status_code == 422
    assert _bitacora(db, liga.ajuste.id) == []

    r = client.patch(url, json={"enabled": False, "reason": MOTIVO}, headers=auth(admin_token))
    assert r.status_code == 200, r.text
    analisis = client.get(f"/sports/events/{ev.id}/analysis", headers=auth(user_token)).json()
    assert [e for e in analisis["evaluations"] if e["market_key"] == "football.corners"] == []
    dia = client.get("/sports/daily", params={"sport": "football"}, headers=auth(user_token)).json()
    assert dia["recommendation"] is None and dia["markets_reviewed"] == 0
    assert _bitacora(db, liga.ajuste.id) == [
        ("sports.market.update", {"enabled": True}, {"enabled": False}, MOTIVO)
    ]

    # Lo mismo otra vez no es un cambio.
    r = client.patch(url, json={"enabled": False, "reason": MOTIVO}, headers=auth(admin_token))
    assert r.status_code == 409


def test_las_bandas_tienen_que_ir_en_orden(client: TestClient, admin_token: str, db, monkeypatch) -> None:
    liga = Liga(db, _ahora(monkeypatch, 29))
    url = f"/admin/sports/markets/{liga.ajuste.id}"
    for cuerpo in (
        {"min_edge": "0.10", "band_medium": "0.08"},
        # La fuerte que queda es la del motor (0,12): la media no puede pasarla.
        {"band_medium": "0.20"},
    ):
        r = client.patch(url, json={**cuerpo, "reason": MOTIVO}, headers=auth(admin_token))
        assert r.status_code == 422, r.text
        assert r.json()["detail"]["code"] == "invalid_bands"
    assert _bitacora(db, liga.ajuste.id) == []

    cuerpo = {"min_edge": "0.06", "band_medium": "0.09", "band_strong": "0.15", "reason": MOTIVO}
    r = client.patch(url, json=cuerpo, headers=auth(admin_token))
    assert r.status_code == 200, r.text
    ajuste = r.json()
    assert (ajuste["min_edge"], ajuste["band_medium"], ajuste["band_strong"]) == (0.06, 0.09, 0.15)
    [(accion, antes, despues, _)] = _bitacora(db, liga.ajuste.id)
    assert antes == {"min_edge": None, "band_medium": None, "band_strong": None}
    assert despues == {"min_edge": "0.060", "band_medium": "0.090", "band_strong": "0.150"}

    # Null vuelve al valor del motor.
    r = client.patch(url, json={"band_strong": None, "reason": MOTIVO}, headers=auth(admin_token))
    assert r.status_code == 200, r.text
    assert r.json()["band_strong"] is None


def test_la_cuota_maxima_se_edita_con_motivo(client: TestClient, admin_token: str, db, monkeypatch) -> None:
    liga = Liga(db, _ahora(monkeypatch, 29))
    url = f"/admin/sports/markets/{liga.ajuste.id}"
    assert _ajuste(client, admin_token, liga.ajuste.id)["max_odds"] is None
    for mala in ("1", "0.5", "1000.5"):
        assert client.patch(url, json={"max_odds": mala, "reason": MOTIVO}, headers=auth(admin_token)).status_code == 422
    r = client.patch(url, json={"max_odds": "3.2", "reason": MOTIVO}, headers=auth(admin_token))
    assert r.status_code == 200, r.text
    assert r.json()["max_odds"] == 3.2
    # La misma cuota escrita de otra forma no es un cambio.
    assert client.patch(url, json={"max_odds": "3.200", "reason": MOTIVO}, headers=auth(admin_token)).status_code == 409
    # Null vuelve a la del motor.
    r = client.patch(url, json={"max_odds": None, "reason": MOTIVO}, headers=auth(admin_token))
    assert r.status_code == 200 and r.json()["max_odds"] is None
    assert [(a, d) for _, a, d, _ in _bitacora(db, liga.ajuste.id)] == [
        ({"max_odds": None}, {"max_odds": "3.200"}),
        ({"max_odds": "3.200"}, {"max_odds": None}),
    ]


def test_ajuste_que_no_existe_da_404(client: TestClient, admin_token: str) -> None:
    r = client.patch(
        f"/admin/sports/markets/{uuid.uuid4()}", json={"enabled": False, "reason": MOTIVO}, headers=auth(admin_token)
    )
    assert r.status_code == 404


def test_suspender_una_liga_la_saca_de_los_modos_1_y_2(
    client: TestClient, admin_token: str, user_token: str, db, deportes_abierto, monkeypatch
) -> None:
    ahora = _ahora(monkeypatch, 31)
    liga = Liga(db, ahora)
    ev = liga.partido(ahora + timedelta(hours=5))
    liga.cuotas(ev, {"over": 2.5, "under": 1.5}, cuando=ahora - timedelta(hours=1))

    lista = client.get(
        "/admin/sports/competitions", params={"q": liga.comp.name}, headers=auth(admin_token)
    ).json()["competitions"]
    assert [(c["id"], c["enabled"]) for c in lista] == [(str(liga.comp.id), True)]

    url = f"/admin/sports/competitions/{liga.comp.id}"
    assert client.patch(url, json={"enabled": False}, headers=auth(admin_token)).status_code == 422
    r = client.patch(url, json={"enabled": False, "reason": MOTIVO}, headers=auth(admin_token))
    assert r.status_code == 200, r.text
    assert r.json()["enabled"] is False

    partidos = client.get(
        "/sports/events", params={"sport": "football", "date": "2031-03-31"}, headers=auth(user_token)
    ).json()["events"]
    assert str(ev.id) not in [e["id"] for e in partidos]
    assert client.get(f"/sports/events/{ev.id}/analysis", headers=auth(user_token)).status_code == 404
    dia = client.get("/sports/daily", params={"sport": "football"}, headers=auth(user_token)).json()
    assert dia["recommendation"] is None and dia["events_reviewed"] == 0
    assert _bitacora(db, liga.comp.id) == [
        ("sports.competition.update", {"enabled": True}, {"enabled": False}, MOTIVO)
    ]


def test_informes_por_version(client: TestClient, admin_token: str) -> None:
    r = client.get("/admin/sports/reports/football.goals", headers=auth(admin_token))
    assert r.status_code == 200, r.text
    versiones = {v["version"]: v for v in r.json()["versions"]}
    uno = versiones[1]
    assert uno["verdict"] == "sin medir"
    assert {(p["period"], p["tramo_a_passed"]) for p in uno["report"]["reports"]} == {
        ("full", False), ("first_half", False),
    }  # fmt: skip
    assert uno["params"]["min_history"] > 0
    assert client.get("/admin/sports/reports/football.nada", headers=auth(admin_token)).status_code == 404


def test_desempeno_de_lo_emitido(client: TestClient, admin_token: str, db, monkeypatch) -> None:
    ahora = _ahora(monkeypatch, 29)
    liga = Liga(db, ahora)

    def corners() -> dict:
        filas = client.get(
            "/admin/sports/performance", params={"sport": "football"}, headers=auth(admin_token)
        ).json()["markets"]
        vacio = {"recommended": 0, "won": 0, "lost": 0, "void": 0, "pending": 0, "no_bet": 0, "profit_units": 0.0}
        return next((f for f in filas if f["market_key"] == "football.corners"), vacio)

    antes = corners()
    for decision, cuota, cierre in (
        ("RECOMMEND", "3.0", "won"),
        ("RECOMMEND", "2.0", "lost"),
        ("RECOMMEND", "2.5", "void"),
        ("RECOMMEND", "2.0", "pending"),
        ("NO_BET", "1.2", "lost"),
    ):
        ev = liga.partido(ahora - timedelta(days=1))
        db.add(
            SportsRecommendation(
                mode="daily", event_id=ev.id, market_key="football.corners", period="full",
                line=Decimal("9.5"), selection="over", model_probability=0.6, market_probability=0.4,
                odds=Decimal(cuota), odds_source="provider", min_odds=Decimal("1.8"), edge=0.1,
                band="medium" if decision == "RECOMMEND" else "none", decision=decision,
                review_json={"day": "2031-03-28", "events": 1, "markets": 1}, settlement=cierre,
            )  # fmt: skip
        )
    db.commit()
    despues = corners()
    delta = {k: despues[k] - antes[k] for k in ("recommended", "won", "lost", "void", "pending", "no_bet")}
    assert delta == {"recommended": 4, "won": 1, "lost": 1, "void": 1, "pending": 1, "no_bet": 1}
    # A una unidad por recomendacion: +2 la ganada, -1 la perdida, 0 la devuelta.
    assert despues["profit_units"] - antes["profit_units"] == pytest.approx(1.0)
    cerradas = despues["won"] + despues["lost"] + despues["void"]
    assert despues["roi"] == round(despues["profit_units"] / cerradas, 4)


def test_los_mercados_de_jugador_traen_su_informe_del_tramo_a(db) -> None:
    from sqlalchemy import select as _select

    from app.api.v1.admin_sports import verdict_of
    from app.models import SportsModelVersion

    filas = db.execute(
        _select(SportsModelVersion).where(SportsModelVersion.market_key.like("basketball.player_%"), SportsModelVersion.version == 1)
    ).scalars().all()
    assert len(filas) == 7
    for fila in filas:
        parte = fila.report_json["reports"][0]
        assert parte["market_key"] == fila.market_key
        assert parte["events"] >= 1000 and isinstance(parte["tramo_a_passed"], bool)
        assert verdict_of(fila.report_json) == "sin medir"
        assert fila.params_json["by_period"]["full"]["model"] == "player_props"


# --------------------------------------------------------------------------
# El historial de cada liga (2026-12-14)
# --------------------------------------------------------------------------


def _liga_suelta(db, sport: str = "football", enabled: bool = True, ref: str = "39", provider: str | None = None) -> SportsCompetition:
    nombre = uuid.uuid4().hex[:10]
    comp = SportsCompetition(sport=sport, provider=provider or f"t-{nombre}", provider_ref=ref, name=f"Liga {nombre}", season="2026", enabled=enabled)
    db.add(comp)
    db.commit()
    return comp


def _historial(client: TestClient, admin_token: str, comp: SportsCompetition) -> dict | None:
    r = client.get("/admin/sports/competitions", params={"q": comp.name}, headers=auth(admin_token))
    return r.json()["competitions"][0]["history"]


def _carga_de(comp: SportsCompetition, **kw: object) -> SportsHistoryLoad:
    return SportsHistoryLoad(sport=comp.sport, provider=comp.provider, provider_ref=comp.provider_ref, **kw)


def test_cada_liga_encendida_muestra_el_estado_de_su_historial(client: TestClient, admin_token: str, db) -> None:
    ahora = datetime.now(UTC)
    sin_empezar, cargando, completa, en_pausa, de_ayer = (_liga_suelta(db) for _ in range(5))
    db.add_all([
        _carga_de(cargando, loaded=320, total=760),
        _carga_de(completa, loaded=760, total=760, completed_at=ahora),
        _carga_de(en_pausa, loaded=100, total=760, paused_at=ahora),
        _carga_de(de_ayer, loaded=100, total=760, paused_at=ahora - timedelta(days=1)),
    ])  # fmt: skip
    db.commit()
    assert _historial(client, admin_token, sin_empezar) == {"status": "loading", "loaded": 0, "total": None, "retry_at": None}
    assert _historial(client, admin_token, cargando) == {"status": "loading", "loaded": 320, "total": 760, "retry_at": None}
    assert _historial(client, admin_token, completa) == {"status": "complete", "loaded": 760, "total": 760, "retry_at": None}
    assert _historial(client, admin_token, en_pausa) == {"status": "paused", "loaded": 100, "total": 760, "retry_at": None}
    # El tope se reinicia con el dia (UTC).
    assert _historial(client, admin_token, de_ayer)["status"] == "loading"


def test_una_liga_que_espera_por_un_fallo_dice_hasta_cuando(client: TestClient, admin_token: str, db) -> None:
    hasta = datetime.now(UTC) + timedelta(hours=5)
    espera, ya_paso = _liga_suelta(db), _liga_suelta(db)
    db.add_all([
        _carga_de(espera, loaded=7, total=9, retry_after=hasta),
        _carga_de(ya_paso, loaded=7, total=9, retry_after=hasta - timedelta(hours=6)),
    ])  # fmt: skip
    db.commit()
    h = _historial(client, admin_token, espera)
    assert (h["status"], datetime.fromisoformat(h["retry_at"])) == ("waiting", hasta)
    h = _historial(client, admin_token, ya_paso)
    assert (h["status"], h["retry_at"]) == ("loading", None)


def test_con_la_carga_apagada_el_panel_lo_dice(client: TestClient, admin_token: str, db, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "sports_history_daily_requests", 0)
    sin_empezar, en_pausa, completa = (_liga_suelta(db) for _ in range(3))
    ahora = datetime.now(UTC)
    db.add_all([_carga_de(en_pausa, loaded=1, total=3, paused_at=ahora), _carga_de(completa, loaded=3, total=3, completed_at=ahora)])
    db.commit()
    assert [_historial(client, admin_token, c)["status"] for c in (sin_empezar, en_pausa, completa)] == ["off", "off", "complete"]


def test_una_liga_apagada_o_de_tenis_no_muestra_historial(client: TestClient, admin_token: str, db) -> None:
    assert _historial(client, admin_token, _liga_suelta(db, enabled=False)) is None
    assert _historial(client, admin_token, _liga_suelta(db, sport="tennis")) is None


def test_encender_una_liga_revisa_su_historial_otra_vez(client: TestClient, admin_token: str, db) -> None:
    nba = _liga_suelta(db, sport="basketball", ref="12")
    copa = _liga_suelta(db, sport="basketball", ref="422", provider=nba.provider, enabled=False)
    otra = _liga_suelta(db)
    cargas = [_carga_de(c, loaded=5, total=5, completed_at=datetime.now(UTC)) for c in (nba, copa, otra)]
    db.add_all(cargas)
    db.commit()
    r = client.patch(f"/admin/sports/competitions/{copa.id}", json={"enabled": True, "reason": MOTIVO}, headers=auth(admin_token))
    assert r.status_code == 200, r.text
    assert r.json()["history"] == {"status": "loading", "loaded": 0, "total": None, "retry_at": None}
    # La NBA y la copa comparten historial: se revisan las dos. Las demas no.
    db.expire_all()
    assert [c.completed_at is None for c in cargas] == [True, True, False]

    # Suspenderla no toca el avance.
    r = client.patch(f"/admin/sports/competitions/{otra.id}", json={"enabled": False, "reason": MOTIVO}, headers=auth(admin_token))
    assert r.json()["history"] is None
    db.expire_all()
    assert cargas[2].completed_at is not None
