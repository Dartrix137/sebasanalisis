"""La recomendacion del dia de cada deporte: una sola **vigente**, que se revisa en cada
corrida de la ingesta desde las 00:00 de Bogota (bloque K, 2026-12-26).

Reemplaza la publicacion a las 11:00, que dejaba fuera los partidos de la manana. Reglas:

- **La vigente se mantiene** hasta que empieza su partido, sus cuotas se vencen, deja de
  cumplir o aparece una de **nivel superior**. Otra del mismo nivel no la reemplaza,
  aunque su diferencia sea mayor: asi no cambia cada cuarto de hora.
- **Si es la misma opcion y cambia de nivel, o su cuota se mueve mas de
  `ODDS_TOLERANCE`, se vuelve a emitir** con los numeros nuevos. Un cambio menor no.
- **Nada se emite sin confirmar.** Las cuotas en bloque llegan con retraso: antes de
  emitir, el job vuelve a pedir las de ese partido y lo evalua otra vez. A la vigente se
  le piden en cada corrida.
- **Cada una que se emite queda guardada** (`mode='daily'`), y su fila no se cambia: solo
  se le anota cuando y por que termino (`ended_at`, `ended_reason` en `review_json`). Si
  ninguna se recomienda se guarda el "No apostar", una vez hasta la siguiente que se
  emita: sin esa fila no se mide cuando callo. Un mismo partido puede tener varias filas
  en el dia, y en la medicion **cuenta una vez, con la primera** (`first_per_event`).
- **Revisar cuesta**: ajustar una liga tarda segundos y cada corrida del job empieza sin
  nada en memoria. Con una vigente fuerte solo se mira su partido, porque nada la supera;
  con una media, ademas los partidos con cuotas nuevas; sin ninguna, todos los del dia.
- **La consulta solo lee**, y no muestra una vigente cuyo partido ya empezo o con las
  cuotas vencidas aunque el job no haya pasado. Si el job lleva `DAILY_FALLBACK` sin
  revisar, revisa la consulta, con lo guardado: un candado de Postgres hace que sea una
  sola, y las demas responden lo que hay sin esperar.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Literal

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from app.core import sports_sync
from app.core.sports_analysis import (
    ODDS_TOLERANCE,
    Analyzed,
    Analyzer,
    DataStatus,
    day_bounds,
    local_day,
    odds_status,
    recommendation_row,
)
from app.core.sports_ingest import refresh_event_odds
from app.core.sports_modalities import is_on
from app.engine.sports.evaluate import Band, Decision, best_of, closest_of
from app.engine.sports.markets import Sport
from app.models import SportsCompetition, SportsEvent, SportsRecommendation
from app.sports_data.base import SportsDataProvider

logger = logging.getLogger("app.sports_ingest")

#: Lo que se espera al job (corre cada 15 minutos) antes de que revise una consulta.
DAILY_FALLBACK = timedelta(minutes=30)
#: Cuantos partidos se confirman como mucho en una revision antes de emitir uno.
MAX_CONFIRMATIONS = 5

_Pair = tuple[SportsEvent, SportsCompetition]
#: Vuelve a pedir las cuotas de un partido. Devuelve si el proveedor respondio.
Refresh = Callable[[SportsEvent, SportsCompetition], bool]


@dataclass(frozen=True)
class DailyState:
    day: date
    #: `pending`, hoy todavia no se ha revisado; `published`, hay una vigente; `empty`,
    #: ya se reviso y ahora no hay ninguna.
    status: Literal["pending", "published", "empty"]
    row: SportsRecommendation | None
    updated_at: datetime | None


def _lock_key(sport: str, day: date) -> str:
    return f"sports_daily:{sport}:{day.isoformat()}"


def _rows_of(sport: str, day: date) -> Select[tuple[SportsRecommendation]]:
    """Las filas del dia de un deporte, de la mas reciente a la mas vieja."""
    return (
        select(SportsRecommendation)
        .join(SportsEvent, SportsEvent.id == SportsRecommendation.event_id)
        .join(SportsCompetition, SportsCompetition.id == SportsEvent.competition_id)
        .where(
            SportsRecommendation.mode == "daily",
            SportsCompetition.sport == sport,
            SportsRecommendation.review_json["day"].astext == day.isoformat(),
        )
        .order_by(SportsRecommendation.published_at.desc(), SportsRecommendation.id)
    )


def _last(db: Session, sport: str, day: date) -> SportsRecommendation | None:
    return db.scalars(_rows_of(sport, day).limit(1)).first()


def _open(row: SportsRecommendation | None) -> SportsRecommendation | None:
    """La fila, si es una recomendacion a la que no se le ha anotado el final."""
    if row is None or row.decision != Decision.recommend.value or "ended_at" in (row.review_json or {}):
        return None
    return row


def _last_review(db: Session, sport: str, day: date) -> datetime | None:
    """La ultima revision completa de ese dia."""
    row = sports_sync.get(db, sports_sync.OWN, sport, sports_sync.DAILY)
    if row is None or row.last_success_at is None or local_day(row.last_success_at) != day:
        return None
    return row.last_success_at


def first_per_event() -> Select[tuple[uuid.UUID]]:
    """Las filas del dia que cuentan en la medicion: la primera de cada partido y
    decision. La primera, y no la ultima ni la mejor: se elige sin mirar el resultado."""
    rec = SportsRecommendation
    return (
        select(rec.id)
        .where(rec.mode == "daily")
        .distinct(rec.event_id, rec.decision)
        .order_by(rec.event_id, rec.decision, rec.published_at, rec.id)
    )


# ---------- Para quien la consulta ----------


def daily(db: Session, sport: str, now: datetime) -> DailyState:
    """La vigente de un deporte, o en que va el dia."""
    day = local_day(now)
    if not is_on(db, sport, "prematch"):
        return DailyState(day, "empty", None, None)
    if _overdue(db, sport, day, now):
        if db.scalar(select(func.pg_try_advisory_xact_lock(func.hashtext(_lock_key(sport, day))))) and _overdue(
            db, sport, day, now
        ):
            review(db, sport, lambda: now)
        else:
            db.rollback()
    row = _open(_last(db, sport, day))
    if row is not None and not _showable(db, row, now):
        row = None
    updated = _last_review(db, sport, day)
    return DailyState(day, "published" if row else "empty" if updated else "pending", row, updated)


def _overdue(db: Session, sport: str, day: date, now: datetime) -> bool:
    db.expire_all()
    return now - (_last_review(db, sport, day) or day_bounds(day)[0]) > DAILY_FALLBACK


def _showable(db: Session, row: SportsRecommendation, now: datetime) -> bool:
    event = db.get_one(SportsEvent, row.event_id)
    return (
        event.status == "scheduled"
        and event.starts_at > now
        and db.get_one(SportsCompetition, event.competition_id).enabled
        and odds_status(db, [event.id], now)[event.id] is DataStatus.ready
    )


# ---------- La revision ----------


def run_daily(db: Session, provider: SportsDataProvider, sport: Sport, clock: Callable[[], datetime]) -> bool:
    """La revision del job. Devuelve si emitio una fila nueva."""
    if not is_on(db, sport.value, "prematch"):
        return False

    def refresh(event: SportsEvent, comp: SportsCompetition) -> bool:
        # De otro proveedor (uno que se cambio) no hay a quien pedirselas.
        return comp.provider != provider.name or refresh_event_odds(db, provider, sport, event, clock())

    return review(db, sport.value, clock, refresh)


def _pending(db: Session, sport: str, now: datetime) -> dict[uuid.UUID, _Pair]:
    """Los partidos del dia que faltan por empezar, de las ligas encendidas."""
    rows = db.execute(
        select(SportsEvent, SportsCompetition)
        .join(SportsCompetition, SportsCompetition.id == SportsEvent.competition_id)
        .where(
            SportsCompetition.sport == sport,
            SportsCompetition.enabled.is_(True),
            SportsEvent.status == "scheduled",
            SportsEvent.starts_at > now,
            SportsEvent.starts_at < day_bounds(local_day(now))[1],
        )
        .order_by(SportsEvent.starts_at, SportsEvent.id)
    ).tuples()
    return {event.id: (event, comp) for event, comp in rows}


def _same_option(row: SportsRecommendation, analyzed: list[Analyzed]) -> Analyzed | None:
    """Lo que hoy se estima de la opcion de una fila; None si ya no tiene cuota."""
    line = None if row.line is None else float(row.line)
    for a in analyzed:
        e = a.evaluation
        if (e.market_key, e.period.value, a.set_number, e.line, e.selection, a.player_id) == (
            row.market_key, row.period, row.set_number, line, row.selection, row.player_id,
        ):  # fmt: skip
            return a
    return None


def _recommended(a: Analyzed | None) -> bool:
    return a is not None and a.evaluation.decision is Decision.recommend


def _unchanged(row: SportsRecommendation, a: Analyzed) -> bool:
    odds = a.evaluation.odds
    return (
        a.evaluation.band.value == row.band
        and odds is not None
        and row.odds is not None
        and abs(odds - float(row.odds)) <= float(ODDS_TOLERANCE) + 1e-9
    )


def review(db: Session, sport: str, clock: Callable[[], datetime], refresh: Refresh | None = None) -> bool:
    """Revisa la vigente y emite la que corresponda. Hace commit. Devuelve si emitio
    una fila nueva. Sin `refresh` se usa lo guardado, sin confirmarlo."""
    now = clock()
    day = local_day(now)
    since = _last_review(db, sport, day)
    seen = _open(_last(db, sport, day))
    seen_id = None if seen is None else seen.id
    events = _pending(db, sport, now)
    found: dict[uuid.UUID, list[Analyzed]] = {}
    captured: dict[uuid.UUID, datetime | None] = {}
    markets = 0
    analyzer = Analyzer(db, now)

    def analyze(event_id: uuid.UUID, with_: Analyzer) -> None:
        nonlocal markets
        result = with_.analyze(*events[event_id], for_daily=True)
        found[event_id], captured[event_id] = result.analyzed, result.odds_captured_at
        markets += result.markets

    # 1. La vigente, con las cuotas de ahora.
    current: Analyzed | None = None
    confirmed: set[uuid.UUID] = set()
    if seen is not None and seen.event_id in events:
        if refresh is not None:
            # Si no responde se usa lo guardado, que vence solo (`ODDS_MAX_AGE`).
            refresh(*events[seen.event_id])
        confirmed.add(seen.event_id)
        analyze(seen.event_id, Analyzer(db, clock()))
        current = _same_option(seen, found[seen.event_id])
    alive = _recommended(current)

    # 2. Los demas partidos que hagan falta.
    if not alive:
        rest = list(events)
    elif current is not None and current.evaluation.band is Band.strong:
        rest = []
    else:
        rest = [
            i for i, (e, _) in events.items() if since is None or e.odds_checked_at is None or e.odds_checked_at > since
        ]
    for event_id in rest:
        if event_id not in found:
            analyze(event_id, analyzer)

    # 3. La que corresponde, confirmada.
    chosen: Analyzed | None = None
    failed = False
    for attempt in range(MAX_CONFIRMATIONS + 1):
        best = best_of([a.evaluation for found_ in found.values() for a in found_])
        chosen, event_id = next(
            ((a, i) for i, found_ in found.items() for a in found_ if a.evaluation is best), (None, None)
        )
        if chosen is None or event_id is None:
            break
        if alive and current is not None and chosen.evaluation.band is current.evaluation.band:
            chosen = current
            break
        if refresh is None or event_id in confirmed:
            break
        if attempt == MAX_CONFIRMATIONS or not refresh(*events[event_id]):
            # Sin confirmar no se emite: se prueba con las demas, y la corrida
            # siguiente vuelve a revisar.
            failed = True
            del found[event_id]
            if attempt == MAX_CONFIRMATIONS:
                chosen = current if alive else None
                break
            continue
        confirmed.add(event_id)
        analyze(event_id, Analyzer(db, clock()))

    # 4. Guardar, si nadie reviso entre tanto (`refresh` confirma y suelta los candados).
    now = clock()
    db.execute(select(func.pg_advisory_xact_lock(func.hashtext(_lock_key(sport, day)))))
    db.expire_all()
    last = _last(db, sport, day)
    seen = _open(last)
    if (None if seen is None else seen.id) != seen_id:
        db.rollback()
        return False
    row: SportsRecommendation | None = None
    if chosen is None or chosen is not current or seen is None or not _unchanged(seen, chosen):
        if chosen is None and not failed and (last is None or last.decision == Decision.recommend.value):
            closest = closest_of([a.evaluation for found_ in found.values() for a in found_])
            chosen = next((a for found_ in found.values() for a in found_ if a.evaluation is closest), None)
        if seen is not None:
            _end(db, seen, now, alive=alive, current=current, chosen=chosen)
        if chosen is not None:
            event_id = next(i for i, found_ in found.items() if any(a is chosen for a in found_))
            at = captured[event_id]
            row = recommendation_row(
                chosen, event_id, mode="daily", odds_source="provider",
                review={
                    "day": day.isoformat(),
                    "events": len(found),
                    "markets": markets,
                    "odds_captured_at": None if at is None else at.isoformat(),
                    "margin_removed": chosen.evaluation.margin_removed,
                    "void_probability": chosen.evaluation.void_probability,
                    "max_odds": chosen.evaluation.max_odds,
                },
            )  # fmt: skip
            db.add(row)
    db.commit()
    error = "No se pudieron confirmar las cuotas de un partido" if failed else None
    sports_sync.record(db, sports_sync.OWN, sport, sports_sync.DAILY, now, ok=0 if failed else 1, error=error, requests=None)
    logger.info("Dia %s: revisados=%d emitida=%s", sport, len(found), row is not None)
    return row is not None


def _end(
    db: Session, row: SportsRecommendation, now: datetime, *, alive: bool, current: Analyzed | None, chosen: Analyzed | None
) -> None:
    """Anota cuando y por que termino la vigente."""
    if db.get_one(SportsEvent, row.event_id).starts_at <= now:
        reason = "started"
    elif current is None:
        # Sin cuota vigente, con la liga o el mercado apagado, o el partido movido.
        reason = "unavailable"
    elif not alive:
        reason = "no_longer"
    else:
        reason = "updated" if chosen is current else "better"
    row.review_json = {**(row.review_json or {}), "ended_at": now.isoformat(), "ended_reason": reason}
