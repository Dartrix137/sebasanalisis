"""Cuotas vencidas (requerimientos del cliente: "bloquear cuotas vencidas").

Antes del partido no se evalua una cuota que el proveedor no confirmo en las
ultimas `ODDS_MAX_AGE` (`core/sports_analysis.py`). Se mide con la ultima
consulta del partido (`last_seen_at`), no con la hora de la casa. Dias de junio
de 2031: los de marzo y abril son de otros archivos.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from app.api.v1 import sports as sports_api
from app.core.sports_analysis import ODDS_MAX_AGE
from tests.api.conftest import auth
from tests.api.deportes_util import Liga


def _ahora(monkeypatch, dia: int) -> datetime:
    ahora = datetime(2031, 6, dia, 17, 0, tzinfo=UTC)
    monkeypatch.setattr(sports_api, "current_time", lambda: ahora)
    return ahora


def test_una_cuota_vencida_no_se_evalua(client: TestClient, user_token: str, db, deportes_abierto, monkeypatch) -> None:
    ahora = _ahora(monkeypatch, 2)
    liga = Liga(db, ahora)
    ev = liga.partido(ahora + timedelta(hours=5))
    visto = ahora - ODDS_MAX_AGE - timedelta(minutes=1)
    liga.cuotas(ev, {"over": 2.5, "under": 1.5}, cuando=visto - timedelta(days=2), visto=visto)

    analisis = client.get(f"/sports/events/{ev.id}/analysis", headers=auth(user_token)).json()
    assert analisis["evaluations"] == [] and analisis["best"] is None
    assert analisis["decision"] == "NO_BET" and analisis["markets_reviewed"] == 0
    assert datetime.fromisoformat(analisis["odds_stale_since"]) == visto

    # La recomendacion del dia tampoco la usa.
    dia = client.get("/sports/daily", params={"sport": "football"}, headers=auth(user_token)).json()
    assert dia["recommendation"] is None and dia["markets_reviewed"] == 0


def test_una_cuota_que_no_cambio_sigue_vigente_si_se_confirmo(
    client: TestClient, user_token: str, db, deportes_abierto, monkeypatch
) -> None:
    ahora = _ahora(monkeypatch, 3)
    liga = Liga(db, ahora)
    ev = liga.partido(ahora + timedelta(hours=5))
    # La casa la puso hace dos dias, pero la consulta de hace 3 horas la confirmo.
    liga.cuotas(ev, {"over": 2.5, "under": 1.5}, cuando=ahora - timedelta(days=2), visto=ahora - timedelta(hours=3))

    analisis = client.get(f"/sports/events/{ev.id}/analysis", headers=auth(user_token)).json()
    assert analisis["odds_stale_since"] is None
    assert analisis["markets_reviewed"] == 1 and analisis["decision"] == "RECOMMEND"
