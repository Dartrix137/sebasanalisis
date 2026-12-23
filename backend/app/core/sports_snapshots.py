"""La foto de cada partido antes de empezar, para medir los modelos (2026-12-23).

Las recomendaciones solo dicen que paso con lo que el motor eligio. La foto guarda,
en todos los partidos, la estimacion y la cuota de cada mercado encendido, se haya
recomendado o no: es lo que permite medir un mercado sin cuotas historicas. No la ve
el cliente y no cambia el criterio de §8.5.

- **Cuando**: en cada corrida de la ingesta de los ultimos `CAPTURE_WINDOW` antes del
  inicio, y la nueva reemplaza a la anterior: queda la ultima. Sin una corrida en ese
  rato no hay foto, y no se reconstruye despues.
- **Que linea**: la de cuotas mas parejas, nunca la que mas le gusta al modelo: elegirla
  por eso inflaria el resultado.
- Solo entran los mercados con estimacion y con las cuotas de todas sus opciones: sin
  una de las dos no hay nada que comparar.
"""

from __future__ import annotations

import logging
import uuid
from collections import defaultdict
from collections.abc import Sequence
from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.sports_analysis import Analyzed, Analyzer, market_side, to_home_line
from app.engine.sports.markets import Sport, market
from app.models import SportsCompetition, SportsEvent, SportsMarketSnapshot

logger = logging.getLogger("app.sports_ingest")

#: La ingesta corre cada 15 minutos: caben al menos dos corridas aunque una se salte.
CAPTURE_WINDOW = timedelta(minutes=45)

_Market = tuple[str, str, int | None, str | None, uuid.UUID | None]


def main_lines(analyzed: Sequence[Analyzed]) -> list[Analyzed]:
    """Las opciones de la linea de cuotas mas parejas de cada mercado, tramo, set, lado
    y jugador. Con dos igual de parejas, la menor."""
    lines: dict[_Market, dict[float | None, list[Analyzed]]] = defaultdict(lambda: defaultdict(list))
    for a in analyzed:
        e = a.evaluation
        if e.missing or not e.margin_removed:
            continue
        spec = market(e.market_key)
        key = (e.market_key, e.period.value, a.set_number, market_side(spec, e.selection), a.player_id)
        lines[key][to_home_line(spec, e.selection, e.line)].append(a)

    def gap(options: list[Analyzed]) -> float:
        # Repartidas a 1: `market_probability` lleva la devolucion que estima el
        # modelo, y el modelo no puede pesar en la eleccion de la linea.
        probs = [a.evaluation.market_probability or 0.0 for a in options]
        return round((max(probs) - min(probs)) / sum(probs), 9)

    chosen: list[Analyzed] = []
    for by_line in lines.values():
        chosen += min(by_line.items(), key=lambda pair: (gap(pair[1]), pair[0] or 0.0))[1]
    return chosen


def capture(db: Session, sport: Sport, provider: str, now: datetime) -> tuple[int, int]:
    """Guarda la foto de los partidos por empezar. Devuelve cuantos guardo y cuantos fallaron."""
    rows = db.execute(
        select(SportsEvent.id)
        .join(SportsCompetition, SportsCompetition.id == SportsEvent.competition_id)
        .where(
            SportsCompetition.sport == sport.value,
            SportsCompetition.provider == provider,
            SportsCompetition.enabled.is_(True),
            SportsEvent.status == "scheduled",
            SportsEvent.starts_at > now,
            SportsEvent.starts_at <= now + CAPTURE_WINDOW,
        )
        .order_by(SportsEvent.starts_at, SportsEvent.id)
    ).scalars()
    analyzer = Analyzer(db, now)
    saved = failed = 0
    for event_id in rows.all():
        try:
            saved += _capture_event(db, analyzer, event_id, now)
            db.commit()
        except Exception as exc:  # noqa: BLE001 - un partido con un dato raro no deja sin foto a los demas
            db.rollback()
            failed += 1
            logger.error("Foto %s: partido %s sin foto: %s", sport.value, event_id, type(exc).__name__)
    return saved, failed


def _capture_event(db: Session, analyzer: Analyzer, event_id: uuid.UUID, now: datetime) -> bool:
    event = db.get_one(SportsEvent, event_id)
    result = analyzer.analyze(event, db.get_one(SportsCompetition, event.competition_id))
    options = main_lines(result.analyzed)
    if not options:
        # Cuotas vencidas o sin historial: si habia una foto de hace un rato, sigue.
        return False
    db.execute(delete(SportsMarketSnapshot).where(SportsMarketSnapshot.event_id == event_id))
    for a in options:
        e = a.evaluation
        db.add(
            SportsMarketSnapshot(
                event_id=event_id,
                market_key=e.market_key,
                period=e.period.value,
                set_number=a.set_number,
                line=None if e.line is None else Decimal(str(e.line)),
                selection=e.selection,
                player_id=a.player_id,
                model_probability=e.model_probability,
                void_probability=e.void_probability,
                market_probability=e.market_probability,
                odds=Decimal(str(e.odds)),
                model_version=a.model_version,
                captured_at=now,
            )
        )
    return True
