"""El estado de las APIs de deportes, para el administrador (bloque F, 2026-12-26).

Lee lo que la ingesta ya anota (`core/sports_sync.py`): no le pregunta nada a ningun
proveedor ni gasta consultas.

- `failing`: el paso esta fallando. `alert`: lleva fallando mas de su plazo.
- `late`: no falla, pero hace rato que no corre. Es lo que se ve si el job de la ingesta
  dejo de ejecutarse, que no deja ningun error. Solo se puede decir de los pasos que
  piden algo en cada corrida; los resultados y las cuotas pueden no tener que pedir.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Literal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import sports_sync
from app.core.sports_analysis import DataStatus, day_bounds, last_odds, local_day, status_of
from app.core.sports_history import AUTO_SPORTS, HISTORY_DAYS
from app.core.sports_ingest import STATS_VERSION
from app.core.sports_modalities import is_on
from app.models import (
    SportsApiUsage,
    SportsCompetition,
    SportsEvent,
    SportsLiveFetch,
    SportsSyncStatus,
)

StepState = Literal["ok", "failing", "alert", "late"]

#: La ingesta corre cada 15 minutos, y el calendario lejano cada 6 horas.
LATE_AFTER = {
    sports_sync.FIXTURES: timedelta(hours=1),
    sports_sync.DAILY: timedelta(hours=1),
    sports_sync.FIXTURES_FAR: timedelta(hours=12),
}


@dataclass(frozen=True)
class Step:
    row: SportsSyncStatus
    state: StepState
    #: Las consultas de hoy (UTC); None si el proveedor no las cuenta.
    requests_today: int | None


def steps(db: Session, now: datetime) -> list[Step]:
    """Los pasos de los deportes con ligas encendidas, con su estado."""
    in_use = set(
        db.execute(
            select(SportsCompetition.sport, SportsCompetition.provider)
            .where(SportsCompetition.enabled.is_(True))
            .distinct()
        ).tuples()
    )
    sports = {sport for sport, _ in in_use}
    today = now.astimezone(UTC).date()
    overdue = {(r.provider, r.sport, r.kind) for r in sports_sync.overdue(db, now)}
    rows = db.scalars(
        select(SportsSyncStatus).order_by(SportsSyncStatus.sport, SportsSyncStatus.provider, SportsSyncStatus.kind)
    )
    out = []
    for row in rows:
        own = row.provider == sports_sync.OWN
        if (own and row.sport not in sports) or (not own and (row.sport, row.provider) not in in_use):
            continue
        state: StepState = "ok"
        if (row.provider, row.sport, row.kind) in overdue:
            state = "alert"
        elif row.failing_since is not None:
            state = "failing"
        elif _is_late(row, now) and (not own or is_on(db, row.sport, "prematch")):
            state = "late"
        requests = row.requests if row.day == today else None if row.requests is None else 0
        out.append(Step(row, state, requests))
    return out


def _is_late(row: SportsSyncStatus, now: datetime) -> bool:
    limit = LATE_AFTER.get(row.kind)
    return limit is not None and (row.last_success_at is None or row.last_success_at <= now - limit)


def history_usage(db: Session, day: date) -> dict[str, int]:
    """Las consultas que gasto hoy la carga del historial, por API."""
    rows = db.execute(select(SportsApiUsage.api, SportsApiUsage.requests).where(SportsApiUsage.day == day)).tuples()
    return dict(rows.all())


def to_reload(db: Session, now: datetime) -> int:
    """Partidos terminados de las ligas encendidas que la carga del historial todavia tiene
    que volver a pedir (`STATS_VERSION`). Incluye los que el proveedor no tiene y no llegaran."""
    leagues = (
        select(SportsCompetition.sport, SportsCompetition.provider, SportsCompetition.provider_ref)
        .where(
            SportsCompetition.enabled.is_(True), SportsCompetition.sport.in_([s.value for s in AUTO_SPORTS])
        )
        .distinct()
        .subquery()
    )
    return (
        db.scalar(
            select(func.count())
            .select_from(SportsEvent)
            .join(SportsCompetition, SportsCompetition.id == SportsEvent.competition_id)
            .join(
                leagues,
                (leagues.c.sport == SportsCompetition.sport)
                & (leagues.c.provider == SportsCompetition.provider)
                & (leagues.c.provider_ref == SportsCompetition.provider_ref),
            )
            .where(
                SportsEvent.status == "finished",
                SportsEvent.stats_version < STATS_VERSION,
                SportsEvent.starts_at >= now - timedelta(days=HISTORY_DAYS),
            )
        )
        or 0
    )


def stale_today(db: Session, now: datetime) -> dict[str, tuple[int, int]]:
    """Por deporte, cuantos partidos que faltan por jugar hoy (de Bogota) tienen las cuotas
    vencidas, y cuantos tienen cuotas. Es lo que se ve si las cuotas dejan de renovarse sin
    que ningun paso falle, como el 2026-12-29."""
    events = db.execute(
        select(SportsEvent.id, SportsCompetition.sport)
        .join(SportsCompetition, SportsCompetition.id == SportsEvent.competition_id)
        .where(
            SportsCompetition.enabled.is_(True),
            SportsEvent.status == "scheduled",
            SportsEvent.starts_at > now,
            SportsEvent.starts_at < day_bounds(local_day(now))[1],
        )
    ).tuples().all()  # fmt: skip
    seen = last_odds(db, [event_id for event_id, _ in events], now)
    out: dict[str, tuple[int, int]] = {}
    for event_id, sport in events:
        if event_id in seen:
            stale, total = out.get(sport, (0, 0))
            out[sport] = (stale + (status_of(seen, event_id, now) is DataStatus.stale_odds), total + 1)
    return out


def live_fetches(db: Session) -> list[SportsLiveFetch]:
    return list(db.scalars(select(SportsLiveFetch).order_by(SportsLiveFetch.provider)))
