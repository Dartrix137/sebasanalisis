"""Las tablas de las combinadas (Fase 6, combinadas, tarea 2)."""

import uuid
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from sqlalchemy.exc import IntegrityError

from app.models import (
    SportsCompetition,
    SportsEvent,
    SportsParlay,
    SportsParlayLeg,
    SportsParticipant,
)


def _partido(db) -> SportsEvent:
    sufijo = uuid.uuid4().hex[:8]
    liga = SportsCompetition(
        sport="football", provider="fake", provider_ref=f"liga-{sufijo}", name="Liga", season="2026"
    )
    equipos = [
        SportsParticipant(
            sport="football", provider="fake", provider_ref=f"{lado}-{sufijo}", name=lado, kind="team"
        )
        for lado in ("local", "visitante")
    ]
    db.add_all([liga, *equipos])
    db.flush()
    evento = SportsEvent(
        competition_id=liga.id,
        provider_ref=f"partido-{sufijo}",
        starts_at=datetime.now(UTC),
        status="scheduled",
        home_id=equipos[0].id,
        away_id=equipos[1].id,
    )
    db.add(evento)
    db.commit()
    return evento


def _seleccion(parlay: SportsParlay, evento: SportsEvent, position: int) -> SportsParlayLeg:
    return SportsParlayLeg(
        parlay_id=parlay.id, position=position, event_id=evento.id, market_key="football.1x2",
        period="full", selection="home", odds=Decimal("1.500"),
    )  # fmt: skip


def test_una_seleccion_por_partido(db, owner) -> None:
    evento = _partido(db)
    parlay = SportsParlay(
        user_id=uuid.UUID(owner["id"]), total_odds=Decimal("2.250"), stake_cents=1000, currency="COP"
    )
    db.add(parlay)
    db.flush()
    db.add_all([_seleccion(parlay, evento, 0), _seleccion(parlay, evento, 1)])
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()
