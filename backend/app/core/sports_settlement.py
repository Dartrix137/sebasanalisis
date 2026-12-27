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
  anota en el log. Nunca se liquida con un dato inventado. Si a los
  `UNFINISHED_WAIT` (7 dias) del inicio sigue sin poder decidirse, se devuelve,
  en cualquier mercado (decidido por el usuario el 2026-12-18; antes, solo en los
  de jugador). El caso tipico: las faltas de un partido de futbol con
  prorroga, que el proveedor no suele dar por tiempos, y sin eso no se sabe
  cuantas hubo en los 90 minutos (`sports_data/apisports_football.py`).

Tambien liquida las selecciones de las combinadas y cierra las combinadas ya
decidibles (`settle_parlays`). Una combinada que ya no esta pendiente (por
ejemplo, corregida a mano) no se toca, aunque sus selecciones sigan liquidandose.

Lo ya liquidado no se vuelve a tocar: solo se leen filas `pending`, bloqueadas
con `FOR UPDATE SKIP LOCKED`, y el script corre con su propio candado.

Lo que se lee del partido: el marcador, las estadisticas por (lado, periodo,
dato), los rebotes y las asistencias de cada equipo de la NBA (la suma del detalle de sus
jugadores) y, en el tenis, `periods_json` con `sets` (una lista de [local,
visitante] por set, en orden) y `retired_in_set` (el set del retiro, desde 1).
La ingesta del tenis (tarea 6) escribe ese formato.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.core.renewals import advisory_lock
from app.core.sports_bets import bet_profit
from app.core.sports_players import team_boxes
from app.engine.sports.markets import Period, market
from app.engine.sports.parlay import settle_parlay
from app.engine.sports.periods import with_periods
from app.engine.sports.settlement import EventResult, Settlement, settle
from app.models import (
    SportsBet,
    SportsCompetition,
    SportsEvent,
    SportsEventStat,
    SportsParlay,
    SportsParlayLeg,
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


def _with_periods(
    stats: dict[tuple[str, str, str], float], ev: SportsEvent, periods: dict[str, object] | None
) -> dict[tuple[str, str, str], float]:
    """Los datos por lado, con los tramos que se calculan (`engine/sports/periods.py`)."""
    pairs: dict[tuple[Period, str], tuple[float | None, float | None]] = {
        (Period(period), stat): (stats.get(("home", period, stat)), stats.get(("away", period, stat)))
        for _, period, stat in stats
    }
    if (Period.first_half, "goals") in pairs and ev.home_score is not None and ev.away_score is not None:
        pairs[(Period.full, "goals")] = (float(ev.home_score), float(ev.away_score))
    return {
        (side, period.value, stat): value
        for (period, stat), pair in with_periods(pairs, periods).items()
        for side, value in zip(("home", "away"), pair, strict=True)
        if value is not None
    }


def event_result(db: Session, event: SportsEvent) -> EventResult:
    """El resultado del partido como lo lee `settle`."""
    return event_results(db, [event], players=True)[event.id]


def event_results(db: Session, events: Sequence[SportsEvent], *, players: bool = False) -> dict[uuid.UUID, EventResult]:
    """Los resultados de varios partidos, por id. El detalle de los jugadores solo se lee con `players`."""
    ids = [ev.id for ev in events]
    sides = {ev.id: {ev.away_id: "away", ev.home_id: "home"} for ev in events}
    stats: dict[uuid.UUID, dict[tuple[str, str, str], float]] = {i: {} for i in ids}
    for row in db.execute(select(SportsEventStat).where(SportsEventStat.event_id.in_(ids))).scalars():
        side = sides[row.event_id].get(row.participant_id)
        if side is not None:
            stats[row.event_id][(side, row.period, row.stat)] = float(row.value)
    detailed = [ev.id for ev in events if ev.players_loaded_at is not None]
    if detailed:
        for event_id, box in team_boxes(db, SportsEvent.id.in_(detailed)).items():
            for stat, pair in box.items():
                for side, value in zip(("home", "away"), pair, strict=True):
                    stats[event_id][(side, Period.full.value, stat)] = value
    boxes: dict[uuid.UUID, dict[str, dict[str, float]]] = {
        ev.id: {} for ev in events if players and ev.players_loaded_at is not None
    }
    if boxes:
        for st in db.execute(select(SportsPlayerStat).where(SportsPlayerStat.event_id.in_(boxes))).scalars():
            values = {"minutes": st.minutes, "points": st.points, "rebounds": st.rebounds, "assists": st.assists}
            boxes[st.event_id][str(st.player_id)] = {k: float(v) for k, v in values.items() if v is not None}
    out: dict[uuid.UUID, EventResult] = {}
    for ev in events:
        periods = ev.periods_json if isinstance(ev.periods_json, dict) else None
        retired = (periods or {}).get("retired_in_set")
        out[ev.id] = EventResult(
            status=ev.status,
            home_score=ev.home_score,
            away_score=ev.away_score,
            stats=_with_periods(stats[ev.id], ev, periods),
            sets=_sets(periods),
            retired_in_set=retired if isinstance(retired, int) else None,
            players=boxes.get(ev.id),
        )
    return out


def settle_option(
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


def _row_outcome(
    row: SportsRecommendation | SportsBet | SportsParlayLeg,
    result: EventResult,
    *,
    stale: bool,
    late: bool,
) -> Settlement | None:
    """Como termina una fila de un partido cerrado: None si aun no se puede decidir."""
    outcome = (
        Settlement.void
        if stale
        else settle_option(row.market_key, row.period, row.selection, row.line, row.set_number, result, row.player_id)
    )
    if outcome is None and late:
        outcome = Settlement.void
    return outcome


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
                | SportsEvent.id.in_(select(SportsBet.event_id).where(SportsBet.status == "pending"))
                | SportsEvent.id.in_(
                    select(SportsParlayLeg.event_id).where(SportsParlayLeg.status == "pending")
                ),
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
        # A los 7 dias, lo que todavia no se puede liquidar (falta el detalle de los
        # jugadores, un dato de un jugador, o las estadisticas de un partido con
        # prorroga) tambien se devuelve.
        late = event.starts_at <= now - UNFINISHED_WAIT
        if stale:
            logger.warning("Liquidacion: partido %s sigue %s a los 7 dias: devolucion", event.id, event.status)
        left: list[uuid.UUID] = []

        recs = db.execute(
            select(SportsRecommendation)
            .where(SportsRecommendation.event_id == event.id, SportsRecommendation.settlement == "pending")
            .with_for_update(skip_locked=True)
        ).scalars()
        for rec in recs:
            outcome = _row_outcome(rec, result, stale=stale, late=late)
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
            outcome = _row_outcome(bet, result, stale=stale, late=late)
            if outcome is None:
                left.append(bet.id)
                continue
            bet.status = outcome.value
            bet.profit_cents = bet_profit(bet.stake_cents, bet.odds, outcome)
            bet.settled_at = now
            closed += 1

        legs = db.execute(
            select(SportsParlayLeg)
            .where(SportsParlayLeg.event_id == event.id, SportsParlayLeg.status == "pending")
            .with_for_update(skip_locked=True)
        ).scalars()
        for leg in legs:
            outcome = _row_outcome(leg, result, stale=stale, late=late)
            if outcome is None:
                left.append(leg.id)
                continue
            leg.status = outcome.value
            closed += 1
        db.commit()
        if left:
            logger.info(
                "Liquidacion: partido %s (%s) con %d filas pendientes por datos que faltan",
                event.id,
                event.status,
                len(left),
            )
    return closed + settle_parlays(db, now)


def settle_parlays(db: Session, now: datetime) -> int:
    """Cierra las combinadas pendientes que ya se pueden decidir (`settle_parlay`).

    Una combinada que ya no esta pendiente (corregida a mano) no se toca; sus
    selecciones si se siguen liquidando, para el historial.
    """
    lost_leg = select(SportsParlayLeg.parlay_id).where(SportsParlayLeg.status == "lost")
    pending_leg = select(SportsParlayLeg.parlay_id).where(SportsParlayLeg.status == "pending")
    parlays = (
        db.execute(
            select(SportsParlay)
            .where(
                SportsParlay.status == "pending",
                SportsParlay.id.in_(lost_leg) | SportsParlay.id.not_in(pending_leg),
            )
            .with_for_update(skip_locked=True)
        )
        .scalars()
        .all()
    )
    # Las selecciones de todas las elegidas, en una sola consulta.
    legs_by_parlay: dict[uuid.UUID, list[SportsParlayLeg]] = {}
    if parlays:
        for leg in db.execute(
            select(SportsParlayLeg).where(SportsParlayLeg.parlay_id.in_([p.id for p in parlays]))
        ).scalars():
            legs_by_parlay.setdefault(leg.parlay_id, []).append(leg)
    closed = 0
    for parlay in parlays:
        legs = legs_by_parlay.get(parlay.id, [])
        if not legs:
            continue
        outcome = settle_parlay(
            parlay.total_odds,
            [(leg.odds, None if leg.status == "pending" else Settlement(leg.status)) for leg in legs],
        )
        if outcome is None:
            continue
        parlay.status = outcome.status.value
        parlay.effective_odds = outcome.effective_odds
        parlay.profit_cents = bet_profit(parlay.stake_cents, outcome.effective_odds, outcome.status)
        parlay.settled_at = now
        closed += 1
    db.commit()
    return closed
