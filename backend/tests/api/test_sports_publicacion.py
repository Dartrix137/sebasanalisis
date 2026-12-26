"""Estados de un partido y analisis preliminar (correcciones del cliente, bloque A,
entrega 2). Dias de agosto de 2031."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.api.v1 import sports as sports_api
from app.models import SportsRecommendation
from tests.api.conftest import auth
from tests.api.deportes_util import Liga


def _hora(monkeypatch, dia: int, hora: int, minuto: int = 0) -> datetime:
    """Una hora de Bogota de un dia de agosto propio del test."""
    ahora = datetime(2031, 8, dia, hora + 5, minuto, tzinfo=UTC)
    monkeypatch.setattr(sports_api, "current_time", lambda: ahora)
    return ahora


def _analisis(client: TestClient, token: str, ev) -> dict:
    r = client.get(f"/sports/events/{ev.id}/analysis", headers=auth(token))
    assert r.status_code == 200, r.text
    return r.json()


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
        assert "max_odds" not in p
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
    liga.cuotas(listo, {"over": 2.5, "under": 1.5}, cuando=ahora - timedelta(hours=9), visto=ahora - timedelta(hours=1))
    liga.cuotas(vencido, {"over": 2.5, "under": 1.5}, cuando=ahora - timedelta(hours=9), visto=ahora - timedelta(hours=9))
    r = client.get(
        "/sports/events",
        params={"sport": "football", "date": "2031-08-11", "competition": str(liga.comp.id)},
        headers=auth(user_token),
    )
    estados = {e["id"]: e["data_status"] for e in r.json()["events"]}
    assert estados == {
        str(listo.id): "ready", str(vencido.id): "stale_odds", str(sin.id): "pending_odds",
    }
