"""Liquidacion programada de deportes (Fase 6, tarea 7). La corre `scripts/run_sports_settlement.py`.

Liquida las recomendaciones (`sports_recommendations.settlement`) y las
apuestas (`sports_bets.status`) pendientes de los partidos que ya no estan
abiertos, con las reglas puras de `engine/sports/settlement.settle`:

- terminado (o con retiro en el tenis): ganada, perdida o devuelta;
- aplazado, suspendido, cancelado o abandonado: devolucion. En el tenis, un
  suspendido (lluvia, luz) casi siempre se reanuda: se sigue hasta el final
  (decidido por el usuario el 2026-12-10) y solo se devuelve si a los
  `UNFINISHED_WAIT` (7 dias) del inicio sigue suspendido. Mientras tanto la
  ingesta lo vuelve a consultar, como mucho cada hora;
- en cualquier deporte, un partido que a los `UNFINISHED_WAIT` (7 dias) de su
  inicio sigue abierto (`scheduled`, `live`: el proveedor nunca dio el final):
  devolucion (decidido por el usuario el 2026-12-10). Su estado no se toca;
- si faltan datos para decidir (`settle` devuelve None), queda `pending` y se
  anota en el log. Nunca se liquida con un dato inventado.

Lo ya liquidado no se vuelve a tocar: solo se leen filas `pending`, bloqueadas
con `FOR UPDATE SKIP LOCKED`, y el script corre con su propio candado.

Lo que se lee del partido: el marcador, las estadisticas por (lado, periodo,
dato) y, en el tenis, `periods_json` con `sets` (una lista de [local,
visitante] por set, en orden) y `retired_in_set` (el set del retiro, desde 1).
La ingesta del tenis (tarea 6) escribe ese formato.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.core.renewals import advisory_lock
from app.engine.sports.markets import Period, market
from app.engine.sports.settlement import EventResult, Settlement, profit_cents, settle
from app.models import (
    SportsBet,
    SportsCompetition,
    SportsEvent,
    SportsEventStat,
    SportsPlayerStat,
    SportsRecommendation,
)

logger = logging.getLogger("app.sports_settlement")

SETTLEMENT_LOCK_KEY = 6_006_202_613

#: Estados en los que ya se puede decidir algo (liquidar o devolver).
CLOSED_STATUSES = ("finished", "retired", "postponed", "suspended", "cancelled", "abandoned")
#: Deportes en los que un partido suspendido se sigue hasta que termine.
RESUMES_AFTER_SUSPENSION = frozenset({"tennis"})
#: Cuanto se espera, desde el inicio, a que un partido termine: despues, lo que
#: sigue suspendido (en esos deportes) o abierto se devuelve.
UNFINISHED_WAIT = timedelta(days=7)
#: Estados de un partido que todavia no termino.
OPEN_STATUSES = ("scheduled", "live")


@contextmanager
def settlement_lock(engine: Engine) -> Iterator[bool]:
    with advisory_lock(engine, SETTLEMENT_LOCK_KEY) as acquired:
        yield acquired


def _sets(periods: dict[str, object] | None) -> tuple[tuple[int, int], ...]:
    raw = (periods or {}).get("sets")
    if not isinstance(raw, list):
        return ()
    out: list[tuple[int, int]] = []
    for item in raw:
        if isinstance(item, list | tuple) and len(item) == 2 and all(isinstance(v, int) for v in item):
            out.append((int(item[0]), int(item[1])))
    return tuple(out)


def event_result(db: Session, event: SportsEvent) -> EventResult:
    """El resultado del partido como lo lee `settle`."""
    stats: dict[tuple[str, str, str], float] = {}
    rows = db.execute(select(SportsEventStat).where(SportsEventStat.event_id == event.id)).scalars()
    for row in rows:
        if row.participant_id == event.home_id:
            side = "home"
        elif row.participant_id == event.away_id:
            side = "away"
        else:
            continue
        stats[(side, row.period, row.stat)] = float(row.value)
    players: dict[str, dict[str, float]] | None = None
    if event.players_loaded_at is not None:
        players = {}
        for st in db.execute(select(SportsPlayerStat).where(SportsPlayerStat.event_id == event.id)).scalars():
            values = {"minutes": st.minutes, "points": st.points, "rebounds": st.rebounds, "assists": st.assists}
            players[str(st.player_id)] = {k: float(v) for k, v in values.items() if v is not None}
    periods = event.periods_json if isinstance(event.periods_json, dict) else None
    retired = (periods or {}).get("retired_in_set")
    return EventResult(
        status=event.status,
        home_score=event.home_score,
        away_score=event.away_score,
        stats=stats,
        sets=_sets(periods),
        retired_in_set=retired if isinstance(retired, int) else None,
        players=players,
    )


def _settle_row(
    market_key: str,
    period: str,
    selection: str,
    line: Decimal | None,
    set_number: int | None,
    result: EventResult,
    player_id: uuid.UUID | None = None,
) -> Settlement | None:
    try:
        spec = market(market_key)
        player = None if player_id is None else str(player_id)
        return settle(
            spec, Period(period), selection, None if line is None else float(line), result, set_number, player
        )
    except (KeyError, ValueError) as exc:
        logger.error("Liquidacion: %s %s %s no se puede liquidar: %s", market_key, period, selection, exc)
        return None


def settle_pending(db: Session, now: datetime) -> int:
    """Liquida lo pendiente de los partidos cerrados. Devuelve cuantas filas cerro."""
    events = (
        db.execute(
            select(SportsEvent)
            .join(SportsCompetition, SportsCompetition.id == SportsEvent.competition_id)
            .where(
                (
                    SportsEvent.status.in_(CLOSED_STATUSES)
                    & ~(
                        (SportsEvent.status == "suspended")
                        & SportsCompetition.sport.in_(RESUMES_AFTER_SUSPENSION)
                        & (SportsEvent.starts_at > now - UNFINISHED_WAIT)
                    )
                )
                | (SportsEvent.status.in_(OPEN_STATUSES) & (SportsEvent.starts_at <= now - UNFINISHED_WAIT)),
                SportsEvent.id.in_(
                    select(SportsRecommendation.event_id).where(SportsRecommendation.settlement == "pending")
                )
                | SportsEvent.id.in_(select(SportsBet.event_id).where(SportsBet.status == "pending")),
            )
        )
        .scalars()
        .all()
    )
    closed = 0
    for event in events:
        result = event_result(db, event)
        # Abierto a los 7 dias: el proveedor nunca dio el final, se devuelve.
        stale = event.status in OPEN_STATUSES
        # Mercados de jugador: si a los 7 dias todavia no se puede liquidar (no llego el detalle
        # de los jugadores, o le falta un dato al jugador), tambien se devuelve.
        players_late = event.starts_at <= now - UNFINISHED_WAIT
        if stale:
            logger.warning("Liquidacion: partido %s sigue %s a los 7 dias: devolucion", event.id, event.status)
        left: list[uuid.UUID] = []

        recs = db.execute(
            select(SportsRecommendation)
            .where(SportsRecommendation.event_id == event.id, SportsRecommendation.settlement == "pending")
            .with_for_update(skip_locked=True)
        ).scalars()
        for rec in recs:
            outcome = (
                Settlement.void
                if stale
                else _settle_row(
                    rec.market_key, rec.period, rec.selection, rec.line, rec.set_number, result, rec.player_id
                )
            )
            if outcome is None and players_late and rec.player_id is not None:
                outcome = Settlement.void
            if outcome is None:
                left.append(rec.id)
                continue
            rec.settlement = outcome.value
            closed += 1

        bets = db.execute(
            select(SportsBet)
            .where(SportsBet.event_id == event.id, SportsBet.status == "pending")
            .with_for_update(skip_locked=True)
        ).scalars()
        for bet in bets:
            outcome = (
                Settlement.void
                if stale
                else _settle_row(
                    bet.market_key, bet.period, bet.selection, bet.line, bet.set_number, result, bet.player_id
                )
            )
            if outcome is None and players_late and bet.player_id is not None:
                outcome = Settlement.void
            if outcome is None:
                left.append(bet.id)
                continue
            bet.status = outcome.value
            bet.profit_cents = profit_cents(bet.stake_cents, bet.odds, outcome)
            bet.settled_at = now
            closed += 1
        db.commit()
        if left:
            logger.info(
                "Liquidacion: partido %s (%s) con %d filas pendientes por datos que faltan",
                event.id,
                event.status,
                len(left),
            )
    return closed
