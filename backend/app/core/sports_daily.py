"""La recomendacion del dia, publicada por el job a la hora fija (2026-12-23).

Antes la congelaba la primera consulta del dia, y si alguien entraba temprano el
baloncesto quedaba fijado sin las cuotas de la NBA. Ahora el job de la ingesta, en la
primera corrida desde `sports_analysis.daily_opens_at`, pide uno por uno las cuotas de
los partidos que quedan del dia (las que llegan en bloque pueden venir con retraso) y
la publica. Si no habia nada que evaluar, las corridas siguientes lo intentan otra vez
con lo que ya este guardado, sin volver a pedir todo.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime

from sqlalchemy.orm import Session

from app.core import sports_sync
from app.core.sports_analysis import (
    daily_opens_at,
    daily_published,
    day_bounds,
    local_day,
    publish_daily,
)
from app.core.sports_ingest import refresh_odds
from app.engine.sports.markets import Sport
from app.sports_data.base import SportsDataProvider

logger = logging.getLogger("app.sports_ingest")


def run_daily(db: Session, provider: SportsDataProvider, sport: Sport, clock: Callable[[], datetime]) -> bool:
    """Publica la del dia si ya es la hora y falta. Devuelve si la publico."""
    now = clock()
    day = local_day(now)
    opens = daily_opens_at(day)
    if now < opens or daily_published(db, sport.value, day):
        return False
    if not sports_sync.daily_reviewed(db, sport.value, opens):
        report = refresh_odds(db, provider, sport, now, day_bounds(day)[1])
        if report.errors:
            logger.warning("Dia %s: %d partidos sin refrescar sus cuotas", sport.value, report.errors)
    # La hora de despues de refrescar: el baloncesto fecha sus cuotas al pedirlas.
    result = publish_daily(db, sport.value, clock())
    sports_sync.record(
        db, sports_sync.OWN, sport.value, sports_sync.DAILY, clock(), ok=1, error=None, requests=None
    )
    return result.row is not None
