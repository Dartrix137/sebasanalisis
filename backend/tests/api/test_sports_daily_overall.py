"""La recomendacion del dia general y la lista del admin, una por una.

Usan dias de abril de 2031: los de marzo son de `test_sports_modes.py`, y la
recomendacion del dia mira todas las ligas encendidas del deporte.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.api.v1 import sports as sports_api
from app.models import SportsRecommendation
from app.schemas.sports import (
    SportsCompetitionItem,
    SportsDailyRecommendation,
    SportsDailyResponse,
    SportsEvaluationItem,
    SportsEventItem,
)
from tests.api.conftest import auth
from tests.api.deportes_util import Liga


def _ahora(monkeypatch, dia: int) -> datetime:
    """Las 12:00 de Bogota de un dia de abril propio del test."""
    ahora = datetime(2031, 4, dia, 17, 0, tzinfo=UTC)
    monkeypatch.setattr(sports_api, "current_time", lambda: ahora)
    return ahora


def _respuesta(sport: str, market_key: str, p: float, q: float | None, band: str = "medium") -> SportsDailyResponse:
    """Una recomendacion del dia armada a mano; sin `q`, "No apostar"."""
    rec = None
    if q is not None:
        rec = SportsDailyRecommendation(
            id=uuid.uuid4(),
            event=SportsEventItem(
                id=uuid.uuid4(), sport=sport,
                competition=SportsCompetitionItem(id=uuid.uuid4(), name="Liga", country=None, season="2031"),
                starts_at=datetime(2031, 4, 1, 20, tzinfo=UTC), status="scheduled", home="A", away="B",
                home_score=None, away_score=None,
            ),  # fmt: skip
            evaluation=SportsEvaluationItem(
                market_key=market_key, period="full", set_number=None, line=None, selection="home",
                player_id=None, player_name=None, model_probability=p, market_probability=q,
                margin_removed=True, odds=1.9, min_odds=1.8, fair_odds=None, edge=0.06,
                void_probability=0.0, band=band, decision="RECOMMEND", shortfall=None, missing=[], model_version=1,
                bookmakers=None, history_matches=None, measured=False,
            ),  # fmt: skip
        )
    return SportsDailyResponse(
        sport=sport, day=date(2031, 4, 1), status="published" if rec else "empty",
        decision="RECOMMEND" if rec else "NO_BET", recommendation=rec,
        odds_captured_at=None, updated_at=datetime(2031, 4, 1, 16, tzinfo=UTC),
    )  # fmt: skip


def test_general_elige_la_mayor_diferencia_entre_deportes(
    client: TestClient, user_token: str, deportes_abierto, monkeypatch
) -> None:
    por_deporte = {
        "football": _respuesta("football", "football.fouls", 0.55, 0.50),
        "basketball": _respuesta("basketball", "basketball.winner", 0.60, 0.51),
        "tennis": _respuesta("tennis", "tennis.winner", 0.70, None),
    }
    monkeypatch.setattr(sports_api, "_daily_response", lambda db, sport: por_deporte[sport])
    r = client.get("/sports/daily/overall", headers=auth(user_token))
    assert r.status_code == 200, r.text
    dia = r.json()
    assert (dia["decision"], dia["sport"]) == ("RECOMMEND", "basketball")
    assert dia["recommendation"]["evaluation"]["market_key"] == "basketball.winner"
    # Lo revisado de cada deporte viaja con la elegida, en el orden de siempre.
    assert [d["sport"] for d in dia["sports"]] == ["football", "basketball", "tennis"]


def test_general_prefiere_el_nivel_fuerte_de_otro_deporte(
    client: TestClient, user_token: str, deportes_abierto, monkeypatch
) -> None:
    por_deporte = {
        "football": _respuesta("football", "football.fouls", 0.55, 0.50, "strong"),
        "basketball": _respuesta("basketball", "basketball.winner", 0.60, 0.51),
        "tennis": _respuesta("tennis", "tennis.winner", 0.70, None),
    }
    monkeypatch.setattr(sports_api, "_daily_response", lambda db, sport: por_deporte[sport])
    dia = client.get("/sports/daily/overall", headers=auth(user_token)).json()
    assert dia["sport"] == "football"


def test_general_sin_recomendaciones_dice_no_apostar(
    client: TestClient, user_token: str, deportes_abierto, monkeypatch
) -> None:
    monkeypatch.setattr(sports_api, "_daily_response", lambda db, sport: _respuesta(sport, f"{sport}.winner", 0.5, None))
    dia = client.get("/sports/daily/overall", headers=auth(user_token)).json()
    assert (dia["decision"], dia["sport"], dia["recommendation"]) == ("NO_BET", None, None)


def test_general_sale_de_lo_publicado_y_no_guarda_nada_aparte(
    client: TestClient, user_token: str, db, deportes_abierto, monkeypatch
) -> None:
    ahora = _ahora(monkeypatch, 1)
    liga = Liga(db, ahora)
    ev = liga.partido(ahora + timedelta(hours=5))
    liga.cuotas(ev, {"over": 2.5, "under": 1.5}, cuando=ahora - timedelta(hours=1))
    general = client.get("/sports/daily/overall", headers=auth(user_token)).json()
    futbol = client.get("/sports/daily", params={"sport": "football"}, headers=auth(user_token)).json()
    assert general["decision"] == "RECOMMEND" and general["sport"] == "football"
    assert general["recommendation"] == futbol["recommendation"]
    filas = db.execute(select(SportsRecommendation).where(SportsRecommendation.event_id == ev.id)).scalars().all()
    assert len(filas) == 1 and filas[0].mode == "daily"


def test_general_cerrada_a_un_cliente_mientras_es_proximamente(client: TestClient, user_token: str) -> None:
    r = client.get("/sports/daily/overall", headers=auth(user_token))
    assert r.status_code == 409


def test_admin_lista_las_recomendaciones_del_dia_una_por_una(
    client: TestClient, admin_token: str, user_token: str, db, deportes_abierto, monkeypatch
) -> None:
    ahora = _ahora(monkeypatch, 2)
    liga = Liga(db, ahora)
    ev = liga.partido(ahora + timedelta(hours=5))
    liga.cuotas(ev, {"over": 2.5, "under": 1.5}, cuando=ahora - timedelta(hours=1))
    client.get("/sports/daily", params={"sport": "football"}, headers=auth(user_token))

    r = client.get(
        "/admin/sports/recommendations",
        params={"sport": "football", "date_from": "2031-04-02", "date_to": "2031-04-02"},
        headers=auth(admin_token),
    )
    assert r.status_code == 200, r.text
    filas = r.json()["rows"]
    assert len(filas) == 1
    fila = filas[0]
    assert (fila["day"], fila["home"], fila["away"], fila["market_key"], fila["selection"]) == (
        "2031-04-02", "A", "B", "football.fouls", "over",
    )  # fmt: skip
    assert (fila["decision"], fila["settlement"], fila["odds"], fila["line"]) == ("RECOMMEND", "pending", 2.5, 9.5)
    assert fila["stat_total"] is None and fila["home_score"] is None

    # Otro dia no la trae.
    otro = client.get(
        "/admin/sports/recommendations",
        params={"sport": "football", "date_from": "2031-04-03", "date_to": "2031-04-03"},
        headers=auth(admin_token),
    ).json()
    assert all(f["event_id"] != str(ev.id) for f in otro["rows"])


def test_admin_lista_con_el_resultado_y_el_dato_del_mercado(
    client: TestClient, admin_token: str, user_token: str, db, deportes_abierto, monkeypatch
) -> None:
    from decimal import Decimal

    from app.models import SportsEventStat

    ahora = _ahora(monkeypatch, 4)
    liga = Liga(db, ahora)
    ev = liga.partido(ahora + timedelta(hours=5))
    liga.cuotas(ev, {"over": 2.5, "under": 1.5}, cuando=ahora - timedelta(hours=1))
    client.get("/sports/daily", params={"sport": "football"}, headers=auth(user_token))
    ev.home_score, ev.away_score, ev.status = 2, 1, "finished"
    db.add_all([
        SportsEventStat(event_id=ev.id, participant_id=ev.home_id, period="full", stat="fouls", value=Decimal(6)),
        SportsEventStat(event_id=ev.id, participant_id=ev.away_id, period="full", stat="fouls", value=Decimal(5)),
    ])  # fmt: skip
    db.commit()
    fila = client.get(
        "/admin/sports/recommendations",
        params={"date_from": "2031-04-04", "date_to": "2031-04-04"},
        headers=auth(admin_token),
    ).json()["rows"]
    fila = next(f for f in fila if f["event_id"] == str(ev.id))
    assert (fila["home_score"], fila["away_score"], fila["event_status"], fila["stat_total"]) == (2, 1, "finished", 11.0)


def test_admin_lista_rechaza_un_rango_al_reves_o_muy_largo(client: TestClient, admin_token: str) -> None:
    r = client.get(
        "/admin/sports/recommendations",
        params={"date_from": "2031-04-05", "date_to": "2031-04-01"},
        headers=auth(admin_token),
    )
    assert r.status_code == 422 and r.json()["detail"]["code"] == "invalid_range"
    r = client.get(
        "/admin/sports/recommendations",
        params={"date_from": "2031-01-01", "date_to": "2031-04-01"},
        headers=auth(admin_token),
    )
    assert r.status_code == 422 and r.json()["detail"]["code"] == "range_too_long"


def test_admin_lista_cerrada_a_una_cuenta_normal(client: TestClient, user_token: str) -> None:
    assert client.get("/admin/sports/recommendations", headers=auth(user_token)).status_code == 403
