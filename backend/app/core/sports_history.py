"""Carga del historial de un deporte (Fase 6). La corre `scripts/load_sports_history.py`.

Los modelos se ajustan con el historial de la liga en la base
(`core/sports_analysis.Analyzer.history`), y la ingesta solo junta partidos
desde que se enciende. Esta carga trae de una vez los partidos terminados de un
rango de fechas, con sus estadisticas, del proveedor que sepa darlos
(`HistoryProvider`): Cito para el tenis (decidido por el usuario el
2026-12-10, los ultimos 90 dias, que Cito cobra como datos recientes), y
api-sports para el baloncesto, por liga y temporada, solo de las ligas
elegidas (alguna temporada encendida).

- Guarda cada partido con el mismo `_upsert_event` de la ingesta: es
  idempotente, y un partido que la ingesta ya tenia se alinea con sus lados
  (el resultado de Cito trae al ganador como jugador 1).
- Las temporadas en curso las trae antes `sync_competitions`. Las que solo
  aparecen en el historial son pasadas y se crean apagadas: no hay nada que
  ingestar en ellas, y el historial de una liga sirve aunque este apagada (el
  modelo lo lee por liga, de todas sus temporadas).
- Cada partido queda con `result_checked_at` en la hora de la carga: la
  ingesta no vuelve a pedir su resultado (no tiene apuestas ni cuotas).
- Un partido que la base rechaza, o que no cuadra con uno guardado, se anota y
  la carga sigue. Un error del proveedor la detiene, con lo ya guardado.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime
from typing import Protocol

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.sports_ingest import _RECOVERABLE, _upsert_event, sync_competitions
from app.engine.sports.markets import Sport
from app.models import SportsCompetition
from app.sports_data.base import EventData, SportsDataProvider

logger = logging.getLogger("app.sports_history")

#: Partidos por commit.
BATCH = 200


class HistoryProvider(SportsDataProvider, Protocol):
    def history(self, start: date, end: date, leagues: frozenset[str] | None = None) -> Iterable[EventData]:
        """`leagues`: las ligas elegidas. El baloncesto pide solo esas; Cito trae sus circuitos."""
        ...


@dataclass
class HistoryReport:
    events: int = 0
    competitions: int = 0
    errors: int = 0


def _competition(
    db: Session, provider: HistoryProvider, sport: Sport, ref: str, season: str
) -> SportsCompetition:
    same_league = (
        SportsCompetition.sport == sport.value,
        SportsCompetition.provider == provider.name,
        SportsCompetition.provider_ref == ref,
    )
    found = db.execute(select(SportsCompetition).where(*same_league, SportsCompetition.season == season)).scalar()
    if found is not None:
        return found
    # Apagada siempre: la temporada en curso ya la trajo `sync_competitions`, y
    # una que solo aparece en el historial es pasada (no hay que ingestarla).
    comp = SportsCompetition(
        sport=sport.value, provider=provider.name, provider_ref=ref, name=f"{ref} {season}", country=None,
        season=season, enabled=False, has_statistics=True,
    )  # fmt: skip
    db.add(comp)
    db.flush()
    return comp


def load_history(
    db: Session, provider: HistoryProvider, sport: Sport, start: date, end: date, now: datetime
) -> HistoryReport:
    """Guarda los partidos terminados de `start` a `end`. Quien llama tiene el candado de la ingesta."""
    report = HistoryReport()
    report.competitions = sync_competitions(db, provider, sport)
    db.commit()
    chosen = frozenset(
        db.execute(
            select(SportsCompetition.provider_ref).where(
                SportsCompetition.sport == sport.value,
                SportsCompetition.provider == provider.name,
                SportsCompetition.enabled.is_(True),
            )
        ).scalars()
    )
    leagues: dict[tuple[str, str], SportsCompetition] = {}
    pending = 0
    for data in provider.history(start, end, leagues=chosen):
        key = (data.competition_ref, data.season)
        try:
            if key not in leagues:
                leagues[key] = _competition(db, provider, sport, *key)
            # Un savepoint por partido: un rechazo no se lleva los anteriores del lote.
            with db.begin_nested():
                event = _upsert_event(db, leagues[key], provider.name, data)
                event.result_checked_at = now
        except _RECOVERABLE as exc:
            report.errors += 1
            logger.warning(
                "Historial %s: partido %s rechazado (la base o un dato que no cuadra): %s",
                sport.value,
                data.provider_ref,
                type(exc).__name__,
            )
            continue
        report.events += 1
        pending += 1
        if pending >= BATCH:
            db.commit()
            pending = 0
    db.commit()
    return report
