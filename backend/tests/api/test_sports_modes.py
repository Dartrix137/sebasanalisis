"""API de los tres modos de deportes (Fase 6, tarea 8).

Cada test arma su propia liga con un proveedor propio (`fake-<sufijo>`), su
historial y su version del modelo de faltas (con un minimo de historial
chico), y usa un dia propio: la recomendacion del dia mira todas las ligas
encendidas del deporte, y asi lo que dejan otros tests no se mezcla.

El juego `deportes` nace "Proximamente"; estos tests lo abren con la fixture
`deportes_abierto` y lo devuelven a como estaba.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.api.v1 import sports as sports_api
from app.core.sports_analysis import Analyzer
from app.models import (
    SportsModelVersion,
    SportsParticipant,
    SportsRecommendation,
)
from tests.api.conftest import auth, register_raw
from tests.api.deportes_util import Liga, _ahora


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


def test_busca_por_equipo_en_todo_el_calendario(
    client: TestClient, user_token: str, db, deportes_abierto, monkeypatch
) -> None:
    ahora = _ahora(monkeypatch, 28)
    liga = Liga(db, ahora)
    ev = liga.partido(ahora + timedelta(days=4))
    pasado = liga.partido(ahora - timedelta(days=3))
    local = db.get(SportsParticipant, ev.home_id)
    antes, local.name = local.name, "Atlético 100%"
    db.commit()

    def buscar(texto: str) -> set[str]:
        r = client.get("/sports/events", params={"sport": "football", "team": texto}, headers=auth(user_token))
        assert r.status_code == 200, r.text
        return {e["id"] for e in r.json()["events"]}

    try:
        # Sin tildes ni mayusculas, y sin tomar el % como comodin.
        for texto in ("atletico", "ATLÉTICO", "o 100%"):
            assert str(ev.id) in buscar(texto)
            assert str(pasado.id) not in buscar(texto)
        assert buscar("a%o") == set()
        r = client.get("/sports/events", params={"sport": "football", "team": "a"}, headers=auth(user_token))
        assert r.status_code == 422
    finally:
        local.name = antes
        db.commit()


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
    assert dia["status"] == "empty" and "evaluated" not in dia
    general = client.get("/sports/daily/overall", headers=auth(user_token)).json()
    assert (general["status"], general["recommendation"]) == ("empty", None)
    assert dia["day"] == "2031-03-04"
    # Se guarda el "No apostar" con el mejor candidato: sin esa fila no se mide cuando callo.
    fila = db.execute(select(SportsRecommendation).where(SportsRecommendation.event_id == ev.id)).scalar_one()
    assert (fila.mode, fila.decision, fila.band) == ("daily", "NO_BET", "none")


def test_lo_emitido_no_cambia_y_la_vigente_si(client: TestClient, user_token: str, db, deportes_abierto, monkeypatch) -> None:
    ahora = _ahora(monkeypatch, 5)
    liga = Liga(db, ahora)
    ev = liga.partido(ahora + timedelta(hours=5))
    liga.cuotas(ev, {"over": 2.5, "under": 1.5}, cuando=ahora - timedelta(hours=1))
    primera = client.get("/sports/daily", params={"sport": "football"}, headers=auth(user_token)).json()
    rec = primera["recommendation"]
    assert primera["decision"] == "RECOMMEND"
    assert (rec["evaluation"]["market_key"], rec["evaluation"]["selection"]) == ("football.fouls", "over")
    # El tope de 2,50 es inclusivo, y es un criterio interno: no viaja al cliente.
    assert rec["evaluation"]["odds"] == 2.5 and "max_odds" not in rec["evaluation"]

    # Las cuotas cambian despues y deja de cumplir: ya no se muestra, y lo emitido queda.
    liga.cuotas(ev, {"over": 1.2, "under": 1.2}, cuando=ahora + timedelta(minutes=30))
    monkeypatch.setattr(sports_api, "current_time", lambda: ahora + timedelta(hours=1))
    segunda = client.get("/sports/daily", params={"sport": "football"}, headers=auth(user_token)).json()
    assert (segunda["status"], segunda["recommendation"]) == ("empty", None)
    filas = db.scalars(
        select(SportsRecommendation).where(SportsRecommendation.event_id == ev.id).order_by(SportsRecommendation.published_at)
    ).all()
    assert [(f.decision, float(f.odds)) for f in filas] == [("RECOMMEND", 2.5), ("NO_BET", 1.2)]


def test_un_partido_por_su_id_solo_si_su_liga_esta_encendida(
    client: TestClient, user_token: str, db, deportes_abierto, monkeypatch
) -> None:
    ahora = _ahora(monkeypatch, 6)
    liga = Liga(db, ahora)
    ev = liga.partido(ahora + timedelta(hours=5))
    r = client.get(f"/sports/events/{ev.id}", headers=auth(user_token))
    assert r.status_code == 200, r.text
    assert (r.json()["id"], r.json()["home"], r.json()["status"]) == (str(ev.id), "A", "scheduled")
    assert client.get(f"/sports/events/{uuid.uuid4()}", headers=auth(user_token)).status_code == 404
    liga.comp.enabled = False
    db.commit()
    assert client.get(f"/sports/events/{ev.id}", headers=auth(user_token)).status_code == 404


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
    faltas = [e for e in analisis["evaluations"] if e["market_key"] == "football.fouls"]
    assert {e["selection"] for e in faltas} == {"over", "under"}
    assert all(e["decision"] == "NO_BET" and e["model_probability"] is not None for e in faltas)
    assert analisis["closest"] == max(faltas, key=lambda e: e["model_probability"] - e["market_probability"])
    # La lista llega ordenada de la mejor a la peor, con lo que no se pudo evaluar al final.
    assert analisis["evaluations"][0] == analisis["closest"]
    assert [e["market_key"] for e in analisis["evaluations"]] == ["football.fouls"] * 2 + ["football.goals"] * 2
    assert all(e["band"] == "none" and e["shortfall"] in ("near", "low", "severe") for e in faltas)
    goles = [e for e in analisis["evaluations"] if e["market_key"] == "football.goals"]
    assert goles and all(e["missing"] == ["historial"] and e["model_probability"] is None for e in goles)
    assert all(e["shortfall"] is None for e in goles)


def test_el_tope_de_cuota_solo_vale_en_la_del_dia(
    client: TestClient, user_token: str, db, deportes_abierto, monkeypatch
) -> None:
    ahora = _ahora(monkeypatch, 14)
    liga = Liga(db, ahora)
    ev = liga.partido(ahora + timedelta(hours=5))
    # "Mas de 9,5" a 6,00 paga muy por encima de la estimacion; "mas de 8,5" a 1,10, no.
    liga.cuotas(ev, {"over": 6.0, "under": 1.05}, cuando=ahora - timedelta(hours=1))
    liga.cuotas(ev, {"over": 1.1, "under": 1.1}, line="8.5", cuando=ahora - timedelta(hours=1))
    # Analizar un partido: la alta lleva su nivel real y se recomienda.
    analisis = client.get(f"/sports/events/{ev.id}/analysis", headers=auth(user_token)).json()
    mejor = analisis["best"]
    assert (mejor["line"], mejor["selection"], mejor["odds"]) == (9.5, "over", 6.0)
    assert (mejor["decision"], mejor["band"]) == ("RECOMMEND", "strong")
    assert "max_odds" not in mejor

    # Analizar mi apuesta, tambien.
    body = {"event_id": str(ev.id), "market_key": "football.fouls", "period": "full", "line": "9.5",
            "selection": "over", "odds": "6.00"}  # fmt: skip
    mia = client.post("/sports/evaluate", json=body, headers=auth(user_token)).json()["evaluation"]
    assert (mia["decision"], mia["band"], mia["shortfall"]) == ("RECOMMEND", "strong", None)

    # La del dia no la recomienda: guarda el "No apostar" con una opcion dentro del tope.
    dia = client.get("/sports/daily", params={"sport": "football"}, headers=auth(user_token)).json()
    assert dia["recommendation"] is None
    fila = db.execute(
        select(SportsRecommendation).where(SportsRecommendation.event_id == ev.id, SportsRecommendation.mode == "daily")
    ).scalar_one()
    assert fila.decision == "NO_BET" and fila.odds <= Decimal("2.5")
    assert fila.review_json["max_odds"] == 2.5


def test_el_tope_del_dia_es_un_ajuste_del_mercado(
    client: TestClient, user_token: str, db, deportes_abierto, monkeypatch
) -> None:
    ahora = _ahora(monkeypatch, 15)
    liga = Liga(db, ahora)
    ev = liga.partido(ahora + timedelta(hours=5))
    liga.cuotas(ev, {"over": 6.0, "under": 1.05}, cuando=ahora - timedelta(hours=1))
    liga.ajuste.max_odds = Decimal("6")
    db.commit()
    dia = client.get("/sports/daily", params={"sport": "football"}, headers=auth(user_token)).json()
    assert dia["recommendation"]["evaluation"]["odds"] == 6.0


def test_si_todas_pasan_el_tope_la_del_dia_no_muestra_ninguna(
    client: TestClient, user_token: str, db, deportes_abierto, monkeypatch
) -> None:
    ahora = _ahora(monkeypatch, 16)
    liga = Liga(db, ahora)
    ev = liga.partido(ahora + timedelta(hours=5))
    liga.cuotas(ev, {"over": 6.0, "under": 1.05}, cuando=ahora - timedelta(hours=1))
    liga.ajuste.max_odds = Decimal("1.01")
    db.commit()
    dia = client.get("/sports/daily", params={"sport": "football"}, headers=auth(user_token)).json()
    assert (dia["status"], dia["recommendation"]) == ("empty", None)
    assert db.scalar(select(SportsRecommendation.decision).where(SportsRecommendation.event_id == ev.id)) == "NO_BET"


def test_ambos_marcan_no_entra_en_la_del_dia(
    client: TestClient, user_token: str, db, deportes_abierto, monkeypatch
) -> None:
    ahora = _ahora(monkeypatch, 17)
    liga = Liga(db, ahora)
    ev = liga.partido(ahora + timedelta(hours=5))
    liga.cuotas(ev, {"over": 1.2, "under": 1.2}, cuando=ahora - timedelta(hours=1))
    liga.cuotas(ev, {"yes": 2.4, "no": 2.4}, market="football.both_score", line=None, cuando=ahora - timedelta(hours=1))
    analisis = client.get(f"/sports/events/{ev.id}/analysis", headers=auth(user_token)).json()
    assert "football.both_score" in {e["market_key"] for e in analisis["evaluations"]}
    assert analisis["markets_reviewed"] == 2
    dia = client.get("/sports/daily", params={"sport": "football"}, headers=auth(user_token)).json()
    # A 2,40 las dos, una superaria a las faltas: no se miro.
    assert dia["recommendation"] is None
    fila = db.execute(select(SportsRecommendation).where(SportsRecommendation.event_id == ev.id)).scalar_one()
    assert (fila.market_key, fila.review_json["markets"]) == ("football.fouls", 1)


@pytest.mark.parametrize(
    ("market", "period", "selections", "entra"),
    [
        ("football.corners", "full", ("over", "under"), False),
        ("football.shots", "full", ("over", "under"), False),
        ("football.shots_on_target", "full", ("over", "under"), False),
        ("football.yellow_cards", "full", ("over", "under"), True),
        ("football.goals", "first_half", ("over", "under"), False),
        ("football.goals", "second_half", ("over", "under"), False),
        ("football.goals", "full", ("over", "under"), True),
        ("football.team_goals", "first_half", ("away_over", "away_under"), False),
        ("football.team_goals", "first_half", ("home_over", "home_under"), True),
        ("football.team_goals", "full", ("away_over", "away_under"), True),
    ],
)
def test_las_series_excluidas_no_entran_en_la_del_dia(db, market, period, selections, entra) -> None:
    # Decidido el 2026-12-26. Es por mercado, tramo y lado, y solo en la del dia.
    ahora = datetime(2033, 7, 5, 17, 0, tzinfo=UTC)
    liga = Liga(db, ahora)
    ev = liga.partido(ahora + timedelta(hours=5))
    liga.cuotas(ev, dict.fromkeys(selections, 1.9), market=market, period=period, line="1.5", cuando=ahora - timedelta(hours=1))

    def revisadas(for_daily: bool) -> set[str]:
        analisis = Analyzer(db, ahora).analyze(ev, liga.comp, for_daily=for_daily)
        return {a.evaluation.selection for a in analisis.analyzed}

    assert revisadas(False) == set(selections)
    assert revisadas(True) == (set(selections) if entra else set())


def test_una_fila_debil_de_antes_se_muestra_con_nivel_medio(
    client: TestClient, user_token: str, db, deportes_abierto, monkeypatch
) -> None:
    # La del dia del despliegue pudo publicarse con la banda que ya no existe.
    ahora = _ahora(monkeypatch, 18)
    liga = Liga(db, ahora)
    ev = liga.partido(ahora + timedelta(hours=5))
    liga.cuotas(ev, {"over": 2.5, "under": 1.5}, cuando=ahora - timedelta(hours=1))
    client.get("/sports/daily", params={"sport": "football"}, headers=auth(user_token))
    fila = db.execute(select(SportsRecommendation).where(SportsRecommendation.event_id == ev.id)).scalar_one()
    fila.band = "weak"
    db.commit()
    dia = client.get("/sports/daily", params={"sport": "football"}, headers=auth(user_token)).json()
    assert dia["recommendation"]["evaluation"]["band"] == "medium"
    general = client.get("/sports/daily/overall", headers=auth(user_token)).json()
    assert general["recommendation"] == dia["recommendation"]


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
    base = {"event_id": str(ev.id), "market_key": "football.fouls", "period": "full", "line": "9.5",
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
    body = {"event_id": str(ev.id), "market_key": "football.fouls", "period": "full", "line": "8.5",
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
    liga.cuotas(ev, {"over": 2.5, "under": 1.5}, cuando=ahora - timedelta(hours=1))
    liga.ajuste.enabled = False
    db.commit()
    analisis = client.get(f"/sports/events/{ev.id}/analysis", headers=auth(user_token)).json()
    assert [e for e in analisis["evaluations"] if e["market_key"] == "football.fouls"] == []
    dia = client.get("/sports/daily", params={"sport": "football"}, headers=auth(user_token)).json()
    assert dia["recommendation"] is None
    body = {"event_id": str(ev.id), "market_key": "football.fouls", "period": "full", "line": "9.5",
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
    body = {"event_id": str(ev.id), "market_key": "football.fouls", "period": "full", "line": "-2.5",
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
    # Una version con un modelo del ganador para las faltas: un error de datos del admin.
    mala = liga.version + 1
    db.add(SportsModelVersion(market_key="football.fouls", version=mala,
                              params_json={"by_period": {"full": {"model": "elo"}}, "min_history": 0}))  # fmt: skip
    liga.ajuste.active_model_version = mala
    db.commit()
    r = client.get(f"/sports/events/{ev.id}/analysis", headers=auth(user_token))
    assert r.status_code == 200, r.text
    assert {tuple(e["missing"]) for e in r.json()["evaluations"]} == {("modelo",)}
    dia = client.get("/sports/daily", params={"sport": "football"}, headers=auth(user_token))
    assert dia.status_code == 200 and dia.json()["recommendation"] is None
    body = {"event_id": str(ev.id), "market_key": "football.fouls", "period": "full", "line": "9.5",
            "selection": "over", "odds": "1.90"}  # fmt: skip
    r = client.post("/sports/evaluate", json=body, headers=auth(user_token))
    assert r.status_code == 200 and r.json()["evaluation"]["missing"] == ["modelo"]


def test_la_lista_dice_hasta_que_dia_se_cargan_partidos(
    client: TestClient, user_token: str, deportes_abierto, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Las 02:00 UTC del dia 11 son todavia el 10 en Bogota.
    monkeypatch.setattr(sports_api, "current_time", lambda: datetime(2031, 3, 11, 2, tzinfo=UTC))
    r = client.get("/sports/events", params={"sport": "football", "date": "2031-05-01"}, headers=auth(user_token))
    assert r.status_code == 200, r.text
    assert r.json() == {"events": [], "last_day": "2031-03-17", "live_read_at": None}
