"""Lo que a los 7 dias sigue sin poder liquidarse se devuelve, en cualquier mercado.

Decidido por el usuario el 2026-12-18 (antes, solo en los mercados de jugador).
El caso que lo motivo: un partido de futbol con prorroga, cuyas estadisticas del
partido no se guardan, deja sin dato los corners del partido completo. Dias de
julio de 2031: los de marzo, abril y junio son de otros archivos.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from fastapi.testclient import TestClient

from app.api.v1 import sports as sports_api
from app.core.sports_settlement import settle_pending
from app.models import SportsBet, SportsEventStat
from tests.api.conftest import auth
from tests.api.deportes_util import Liga


def _ahora(monkeypatch, dia: int) -> datetime:
    ahora = datetime(2031, 7, dia, 15, 0, tzinfo=UTC)
    monkeypatch.setattr(sports_api, "current_time", lambda: ahora)
    return ahora


def _apuesta(client: TestClient, token: str, event_id: uuid.UUID, period: str) -> uuid.UUID:
    r = client.post("/sports/bets", json={
        "event_id": str(event_id), "market_key": "football.corners", "period": period, "line": "9.5",
        "selection": "over", "odds": "1.90", "stake_cents": 10_000_00, "simulated": True,
    }, headers=auth(token))  # fmt: skip
    assert r.status_code == 201, r.text
    return uuid.UUID(r.json()["id"])


def test_corners_de_un_partido_con_prorroga_se_devuelven_a_los_7_dias(
    client: TestClient, owner: dict, db, deportes_abierto, monkeypatch
) -> None:
    ahora = _ahora(monkeypatch, 2)
    liga = Liga(db, ahora)
    ev = liga.partido(ahora + timedelta(hours=1))
    token = owner["token"]
    client.put("/sports/bankroll", json={"currency": "COP", "initial_cents": 100_000_00, "stake_mode": "fixed",
                                         "stake_value": "10000"}, headers=auth(token))  # fmt: skip
    partido = _apuesta(client, token, ev.id, "full")
    primer_tiempo = _apuesta(client, token, ev.id, "first_half")

    # Termino tras la prorroga: marcador de los 90 minutos y solo las estadisticas del primer tiempo.
    ev.status, ev.home_score, ev.away_score = "finished", 1, 1
    for lado, valor in ((ev.home_id, 6), (ev.away_id, 4)):
        db.add(SportsEventStat(event_id=ev.id, participant_id=lado, period="first_half", stat="corners",
                               value=Decimal(valor)))  # fmt: skip
    db.commit()

    settle_pending(db, ahora + timedelta(days=6))
    db.expire_all()
    # El primer tiempo tiene su dato y se liquida; el partido completo espera.
    assert db.get(SportsBet, primer_tiempo).status == "won"
    assert db.get(SportsBet, partido).status == "pending"

    settle_pending(db, ahora + timedelta(days=7, hours=2))
    db.expire_all()
    assert db.get(SportsBet, partido).status == "void"
