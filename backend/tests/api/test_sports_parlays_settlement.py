"""Liquidar las combinadas (Fase 6, combinadas, tarea 5)."""

import uuid
from datetime import UTC, datetime
from decimal import Decimal

from app.core.sports_settlement import settle_pending
from app.models import SportsEvent, SportsParlay, SportsParlayLeg
from tests.api.test_sports_parlays import _partido


def _cierra(db, evento: SportsEvent, status: str, marcador: tuple[int, int] | None = None) -> None:
    evento.status = status
    if marcador is not None:
        evento.home_score, evento.away_score = marcador
    db.commit()


def _combinada(
    db, owner, partidos: list[SportsEvent], cuotas: list[str], total: str, monto: int = 1000
) -> SportsParlay:
    parlay = SportsParlay(
        user_id=uuid.UUID(owner["id"]), total_odds=Decimal(total), stake_cents=monto, currency="COP"
    )
    db.add(parlay)
    db.flush()
    for i, (ev, cuota) in enumerate(zip(partidos, cuotas, strict=True)):
        db.add(
            SportsParlayLeg(
                parlay_id=parlay.id, position=i, event_id=ev.id, market_key="football.goals",
                period="full", line=Decimal("2.5"), selection="over", odds=Decimal(cuota),
            )  # fmt: skip
        )
    db.commit()
    return parlay


def _liquida(db) -> int:
    return settle_pending(db, datetime.now(UTC))


def _estado(db, parlay: SportsParlay) -> tuple[SportsParlay, list[SportsParlayLeg]]:
    db.expire_all()
    p = db.get(SportsParlay, parlay.id)
    legs = sorted(
        db.query(SportsParlayLeg).filter(SportsParlayLeg.parlay_id == parlay.id).all(),
        key=lambda x: x.position,
    )
    return p, legs


def test_ganada_con_todas_ganadas(db, owner) -> None:
    a, b = _partido(db), _partido(db)
    parlay = _combinada(db, owner, [a, b], ["2.000", "1.500"], "3.000")
    _cierra(db, a, "finished", (2, 1))
    _cierra(db, b, "finished", (3, 0))
    _liquida(db)
    p, _ = _estado(db, parlay)
    assert p.status == "won"
    assert p.effective_odds == Decimal("3.000")
    assert p.profit_cents == 2000
    assert p.settled_at is not None


def test_perdida_apenas_pierde_una(db, owner) -> None:
    a, b = _partido(db), _partido(db)
    parlay = _combinada(db, owner, [a, b], ["2.000", "1.500"], "3.000")
    _cierra(db, a, "finished", (0, 0))
    _liquida(db)
    p, legs = _estado(db, parlay)
    assert p.status == "lost"
    assert p.profit_cents == -1000
    assert [leg.status for leg in legs] == ["lost", "pending"]


def test_perdida_sigue_perdida_cuando_la_otra_se_liquida(db, owner) -> None:
    a, b = _partido(db), _partido(db)
    parlay = _combinada(db, owner, [a, b], ["2.000", "1.500"], "3.000")
    _cierra(db, a, "finished", (0, 0))
    _liquida(db)
    _cierra(db, b, "finished", (3, 0))
    _liquida(db)
    p, legs = _estado(db, parlay)
    assert (p.status, p.profit_cents) == ("lost", -1000)
    assert [leg.status for leg in legs] == ["lost", "won"]


def test_aplazado_sale_y_se_recalcula(db, owner) -> None:
    a, b = _partido(db), _partido(db)
    parlay = _combinada(db, owner, [a, b], ["2.000", "1.500"], "3.000")
    _cierra(db, a, "postponed")
    _cierra(db, b, "finished", (2, 1))
    _liquida(db)
    p, _ = _estado(db, parlay)
    assert p.status == "won"
    assert p.effective_odds == Decimal("1.500")
    assert p.profit_cents == 500


def test_cuota_corregida_y_devuelta(db, owner) -> None:
    a, b = _partido(db), _partido(db)
    parlay = _combinada(db, owner, [a, b], ["1.700", "2.000"], "3.400")
    parlay.total_odds = Decimal("4.123")
    db.commit()
    _cierra(db, a, "postponed")
    _cierra(db, b, "finished", (2, 1))
    _liquida(db)
    p, _ = _estado(db, parlay)
    assert p.status == "won"
    assert p.effective_odds == Decimal("2.425")


def test_corregida_a_mano_no_se_toca(db, owner) -> None:
    a, b = _partido(db), _partido(db)
    parlay = _combinada(db, owner, [a, b], ["2.000", "1.500"], "3.000")
    parlay.status = "won"
    parlay.effective_odds = Decimal("3.000")
    parlay.profit_cents = 2000
    parlay.settled_at = datetime.now(UTC)
    parlay.corrected_at = datetime.now(UTC)
    parlay.correction_reason = "corregida"
    db.commit()
    _cierra(db, a, "finished", (0, 0))
    _cierra(db, b, "finished", (0, 0))
    _liquida(db)
    p, legs = _estado(db, parlay)
    assert (p.status, p.profit_cents) == ("won", 2000)
    assert [leg.status for leg in legs] == ["lost", "lost"]
