"""Ingesta programada de deportes (Fase 6, tarea 7). La corre `scripts/run_sports_ingest.py`.

Una corrida, por deporte y solo en las ligas encendidas (`enabled`) de ese
proveedor:

1. **Calendario**: los partidos de hoy a +3 dias (UTC). Crea o actualiza el
   partido y sus equipos.
2. **Resultados**: de los partidos que empezaron en las ultimas 48 horas y
   seguian sin terminar (`scheduled`, `live`), o que esta misma corrida vio
   pasar a terminados. Uno ya terminado no se vuelve a pedir: el plan del
   proveedor cuenta las consultas.
3. **Cuotas**: de los partidos programados que empiezan en menos de 24 horas.
   Cada cuota se guarda con la hora de la casa (`captured_at`); una que ya
   esta con la misma hora no se repite. La ultima antes del inicio hace de
   cuota de cierre (§8.5, criterio alterno, n.º 7).

Idempotente: equipos por (`sport`, `provider`, `provider_ref`), ligas por
(`sport`, `provider`, `provider_ref`, `season`), partidos por (liga,
`provider_ref`) y estadisticas por (partido, equipo, periodo, dato). Dos
corridas a la vez las impide `ingest_lock`, un candado de Postgres como el de
las renovaciones.

Un error del proveedor en una liga o en un partido se anota y la corrida sigue
con lo demas. Lo que el proveedor no manda no se escribe: nunca un cero en
lugar de un dato que falta.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.core.renewals import advisory_lock
from app.engine.sports.markets import Sport
from app.models import (
    SportsCompetition,
    SportsEvent,
    SportsEventStat,
    SportsOdds,
    SportsParticipant,
)
from app.sports_data.base import EventData, SportsDataProvider, SportsProviderError

logger = logging.getLogger("app.sports_ingest")

#: Distinto del de las renovaciones y del de la liquidacion.
INGEST_LOCK_KEY = 6_006_202_612

FIXTURE_DAYS = 3
RESULTS_WINDOW = timedelta(hours=48)
ODDS_WINDOW = timedelta(hours=24)
OPEN_STATUSES = frozenset({"scheduled", "live"})


@dataclass
class IngestReport:
    competitions: int = 0
    events: int = 0
    results: int = 0
    odds: int = 0
    errors: int = 0


@contextmanager
def ingest_lock(engine: Engine) -> Iterator[bool]:
    """Candado de la ingesta. Entrega False si otra corrida lo tiene."""
    with advisory_lock(engine, INGEST_LOCK_KEY) as acquired:
        yield acquired


def sync_competitions(db: Session, provider: SportsDataProvider, sport: Sport) -> int:
    """Trae las ligas del proveedor. Las nuevas entran apagadas: las elige el admin."""
    created = 0
    for c in provider.competitions(sport):
        exists = db.execute(
            select(SportsCompetition.id).where(
                SportsCompetition.sport == sport.value,
                SportsCompetition.provider == provider.name,
                SportsCompetition.provider_ref == c.provider_ref,
                SportsCompetition.season == c.season,
            )
        ).first()
        if exists is None:
            db.add(
                SportsCompetition(
                    sport=sport.value,
                    provider=provider.name,
                    provider_ref=c.provider_ref,
                    name=c.name,
                    country=c.country,
                    season=c.season,
                    enabled=False,
                )
            )
            created += 1
    db.commit()
    return created


def _participant(db: Session, sport: str, provider: str, ref: str, name: str) -> SportsParticipant:
    found = db.execute(
        select(SportsParticipant).where(
            SportsParticipant.sport == sport,
            SportsParticipant.provider == provider,
            SportsParticipant.provider_ref == ref,
        )
    ).scalar_one_or_none()
    if found is None:
        found = SportsParticipant(sport=sport, provider=provider, provider_ref=ref, name=name, kind="team")
        db.add(found)
        db.flush()
    elif name and found.name != name:
        found.name = name
    return found


def _upsert_event(
    db: Session, competition: SportsCompetition, provider: str, data: EventData
) -> tuple[SportsEvent, bool]:
    """Crea o actualiza el partido. Devuelve si paso de abierto (o nuevo) a terminado."""
    home = _participant(db, competition.sport, provider, data.home_ref, data.home_name)
    away = _participant(db, competition.sport, provider, data.away_ref, data.away_name)
    event = db.execute(
        select(SportsEvent).where(
            SportsEvent.competition_id == competition.id,
            SportsEvent.provider_ref == data.provider_ref,
        )
    ).scalar_one_or_none()
    was_open = event is None or event.status in OPEN_STATUSES
    if event is None:
        event = SportsEvent(competition_id=competition.id, provider_ref=data.provider_ref)
        db.add(event)
    event.starts_at = data.starts_at
    event.status = data.status
    event.home_id = home.id
    event.away_id = away.id
    event.referee_name = data.referee_name
    event.surface = data.surface
    event.best_of = data.best_of
    event.home_score = data.home_score
    event.away_score = data.away_score
    event.periods_json = data.periods_json
    db.flush()

    sides = {"home": home.id, "away": away.id}
    for s in data.stats:
        stat = db.execute(
            select(SportsEventStat).where(
                SportsEventStat.event_id == event.id,
                SportsEventStat.participant_id == sides[s.side],
                SportsEventStat.period == s.period.value,
                SportsEventStat.stat == s.stat,
            )
        ).scalar_one_or_none()
        if stat is None:
            db.add(
                SportsEventStat(
                    event_id=event.id,
                    participant_id=sides[s.side],
                    period=s.period.value,
                    stat=s.stat,
                    value=s.value,
                )
            )
        else:
            stat.value = s.value
    return event, was_open and data.status == "finished"


def _ingest_odds(db: Session, provider: SportsDataProvider, event: SportsEvent) -> int:
    seen = {
        (o.market_key, o.period, o.set_number, o.line, o.selection, o.bookmaker, o.captured_at)
        for o in db.execute(select(SportsOdds).where(SportsOdds.event_id == event.id)).scalars()
    }
    added = 0
    for o in provider.odds(event.provider_ref):
        key = (o.market_key, o.period.value, o.set_number, o.line, o.selection, o.bookmaker, o.captured_at)
        if key in seen:
            continue
        seen.add(key)
        db.add(
            SportsOdds(
                event_id=event.id,
                market_key=o.market_key,
                period=o.period.value,
                set_number=o.set_number,
                line=o.line,
                selection=o.selection,
                bookmaker=o.bookmaker,
                odds=o.odds,
                captured_at=o.captured_at,
            )
        )
        added += 1
    return added


def ingest(db: Session, provider: SportsDataProvider, sport: Sport, now: datetime) -> IngestReport:
    """Una corrida de la ingesta de un deporte. Quien llama tiene el candado."""
    report = IngestReport()
    competitions = (
        db.execute(
            select(SportsCompetition).where(
                SportsCompetition.sport == sport.value,
                SportsCompetition.provider == provider.name,
                SportsCompetition.enabled.is_(True),
            )
        )
        .scalars()
        .all()
    )
    by_id = {c.id: c for c in competitions}
    report.competitions = len(competitions)
    just_finished: set[object] = set()

    # 1. Calendario.
    start, end = now.date(), (now + timedelta(days=FIXTURE_DAYS)).date()
    for competition in competitions:
        try:
            listed = provider.fixtures(competition.provider_ref, competition.season, start, end)
            for data in listed:
                event, finished_now = _upsert_event(db, competition, provider.name, data)
                if finished_now:
                    just_finished.add(event.id)
                report.events += 1
            db.commit()
        except SportsProviderError as exc:
            db.rollback()
            report.errors += 1
            logger.warning("Ingesta %s: liga %s sin calendario: %s", sport.value, competition.provider_ref, exc)

    # 2. Resultados.
    if by_id:
        pending = (
            db.execute(
                select(SportsEvent).where(
                    SportsEvent.competition_id.in_(by_id),
                    SportsEvent.starts_at >= now - RESULTS_WINDOW,
                    SportsEvent.starts_at <= now,
                )
            )
            .scalars()
            .all()
        )
        for event in pending:
            if event.status not in OPEN_STATUSES and event.id not in just_finished:
                continue
            try:
                data = provider.result(event.provider_ref)
                _upsert_event(db, by_id[event.competition_id], provider.name, data)
                db.commit()
                report.results += 1
            except SportsProviderError as exc:
                db.rollback()
                report.errors += 1
                logger.warning("Ingesta %s: partido %s sin resultado: %s", sport.value, event.provider_ref, exc)

    # 3. Cuotas.
    if by_id:
        upcoming = (
            db.execute(
                select(SportsEvent).where(
                    SportsEvent.competition_id.in_(by_id),
                    SportsEvent.status == "scheduled",
                    SportsEvent.starts_at > now,
                    SportsEvent.starts_at <= now + ODDS_WINDOW,
                )
            )
            .scalars()
            .all()
        )
        for event in upcoming:
            try:
                report.odds += _ingest_odds(db, provider, event)
                db.commit()
            except SportsProviderError as exc:
                db.rollback()
                report.errors += 1
                logger.warning("Ingesta %s: partido %s sin cuotas: %s", sport.value, event.provider_ref, exc)
    return report
