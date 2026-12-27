"""Las opciones cerradas que mide el administrador, con sus filtros (bloque F, 2026-12-26).

Cuatro fuentes, que nunca se suman entre si:

- `daily`: la recomendacion del dia. Cada partido cuenta una vez, con la primera.
- `live_best`: la mejor en vivo. Cada partido cuenta una vez, con la primera.
- `live`: todo lo que se recomendo en vivo (incluye la anterior).
- `snapshot`: la foto de antes del partido (`core/sports_snapshots.py`), con todas las
  opciones de un mercado, se hayan recomendado o no.

**Los filtros van despues de elegir la que cuenta**: si la primera de un partido queda
fuera de un filtro, el partido sale; no entra una posterior en su lugar.

**La foto** es de un mercado y como mucho `SNAPSHOT_MAX_DAYS` dias por consulta: son
decenas de opciones por partido. No guarda su cierre; se calcula aqui con `settle`, la
funcion que liquida. "Recomendada" quiere decir ahi que su valor llegaba al minimo
general de hoy, aunque nadie la viera.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any, Literal

from sqlalchemy import ColumnElement, Select, select
from sqlalchemy.orm import Session

from app.core.sports_analysis import DEFAULT_THRESHOLDS, day_bounds
from app.core.sports_daily import first_per_event
from app.core.sports_live import first_featured
from app.core.sports_settlement import (
    OPEN_STATUSES,
    RESUMES_AFTER_SUSPENSION,
    event_results,
    settle_option,
)
from app.engine.sports.evaluate import EDGE_TOLERANCE
from app.engine.sports.performance import Graded, void_from_edge
from app.engine.sports.settlement import Settlement
from app.models import (
    SportsCompetition,
    SportsEvent,
    SportsMarketSetting,
    SportsMarketSnapshot,
    SportsRecommendation,
)

Source = Literal["daily", "live_best", "live", "snapshot"]

#: Lo que trae la foto si no se piden fechas, y su maximo.
SNAPSHOT_DEFAULT_DAYS = 30
SNAPSHOT_MAX_DAYS = 92


@dataclass(frozen=True)
class Filters:
    source: Source
    sport: str | None = None
    #: Cualquier temporada de la liga: entran todas.
    competition_id: uuid.UUID | None = None
    market_key: str | None = None
    period: str | None = None
    #: El dia del partido, en Colombia.
    date_from: date | None = None
    date_to: date | None = None
    odds_min: Decimal | None = None
    odds_max: Decimal | None = None
    version: int | None = None


@dataclass(frozen=True)
class Line:
    """Una opcion, recomendada o no, con su partido y su cierre."""

    event: SportsEvent
    competition: SportsCompetition
    market_key: str
    period: str
    set_number: int | None
    line: float | None
    selection: str
    player_id: uuid.UUID | None
    odds: float | None
    model_probability: float | None
    market_probability: float | None
    edge: float | None
    #: Null en la foto, que no la guarda.
    band: str | None
    recommended: bool
    version: int | None
    at: datetime
    settlement: Settlement | None
    void_probability: float

    @property
    def graded(self) -> Graded | None:
        """Lo que se mide; None sin cuota."""
        if self.odds is None:
            return None
        return Graded(
            self.event.id, self.settlement, self.odds, self.model_probability, self.market_probability,
            self.void_probability, split=self.line is not None and not float(self.line * 2).is_integer(),
        )  # fmt: skip


def graded(lines: Sequence[Line]) -> list[Graded]:
    return [g for g in (line.graded for line in lines) if g is not None]


def _origin(source: Source) -> tuple[Any, list[ColumnElement[bool]]]:
    """La tabla de una fuente y las filas que cuentan en ella."""
    if source == "snapshot":
        return SportsMarketSnapshot, []
    rec = SportsRecommendation
    if source == "daily":
        return rec, [rec.mode == "daily", rec.id.in_(first_per_event())]
    if source == "live_best":
        return rec, [rec.mode == "live", rec.id.in_(first_featured())]
    return rec, [rec.mode == "live"]


def _filtered(query: Select[Any], table: Any, f: Filters) -> Select[Any]:
    if f.sport is not None:
        query = query.where(SportsCompetition.sport == f.sport)
    if f.competition_id is not None:
        same = select(SportsCompetition).where(SportsCompetition.id == f.competition_id).subquery()
        query = query.where(
            SportsCompetition.sport == select(same.c.sport).scalar_subquery(),
            SportsCompetition.provider == select(same.c.provider).scalar_subquery(),
            SportsCompetition.provider_ref == select(same.c.provider_ref).scalar_subquery(),
        )
    if f.market_key is not None:
        query = query.where(table.market_key == f.market_key)
    if f.period is not None:
        query = query.where(table.period == f.period)
    if f.date_from is not None:
        query = query.where(SportsEvent.starts_at >= day_bounds(f.date_from)[0])
    if f.date_to is not None:
        query = query.where(SportsEvent.starts_at < day_bounds(f.date_to)[1])
    if f.odds_min is not None:
        query = query.where(table.odds >= f.odds_min)
    if f.odds_max is not None:
        query = query.where(table.odds <= f.odds_max)
    if f.version is not None:
        query = query.where(table.model_version == f.version)
    return query


def _joined(query: Select[Any], table: Any) -> Select[Any]:
    return query.join(SportsEvent, SportsEvent.id == table.event_id).join(
        SportsCompetition, SportsCompetition.id == SportsEvent.competition_id
    )


def snapshot_min_edge(db: Session, market_key: str) -> float:
    """El valor minimo general del mercado, hoy."""
    value = db.scalar(
        select(SportsMarketSetting.min_edge).where(
            SportsMarketSetting.market_key == market_key, SportsMarketSetting.competition_id.is_(None)
        )
    )
    return DEFAULT_THRESHOLDS.medium if value is None else float(value)


def load(db: Session, f: Filters) -> list[Line]:
    """Las opciones de una fuente, en el orden en que se jugaron."""
    table, counted = _origin(f.source)
    at = table.captured_at if f.source == "snapshot" else table.published_at
    query = _joined(select(table, SportsEvent, SportsCompetition), table).where(*counted)
    query = _filtered(query, table, f).order_by(SportsEvent.starts_at, SportsEvent.id, at, table.id)
    rows = db.execute(query).tuples().all()
    if f.source != "snapshot":
        return [_emitted(r, ev, comp) for r, ev, comp in rows]
    if f.market_key is None:
        raise ValueError("la foto se mide de un mercado a la vez")
    minimum = snapshot_min_edge(db, f.market_key)
    closed = {ev.id: ev for _, ev, comp in rows if _is_closed(ev, comp)}
    results = event_results(db, list(closed.values()), players=".player_" in f.market_key)
    out = []
    for s, ev, comp in rows:
        result = results.get(ev.id)
        odds = float(s.odds)
        edge = s.model_probability * odds + s.void_probability - 1.0
        line = None if s.line is None else float(s.line)
        out.append(
            Line(
                event=ev, competition=comp, market_key=s.market_key, period=s.period, set_number=s.set_number,
                line=line, selection=s.selection, player_id=s.player_id, odds=odds,
                model_probability=s.model_probability, market_probability=s.market_probability, edge=edge,
                band=None, recommended=edge >= minimum - EDGE_TOLERANCE, version=s.model_version, at=s.captured_at,
                settlement=None if result is None else settle_option(
                    s.market_key, s.period, s.selection, s.line, s.set_number, result, s.player_id
                ),
                void_probability=s.void_probability,
            )  # fmt: skip
        )
    return out


def _is_closed(event: SportsEvent, comp: SportsCompetition) -> bool:
    if event.status == "suspended" and comp.sport in RESUMES_AFTER_SUSPENSION:
        return False
    return event.status not in OPEN_STATUSES


def _emitted(r: SportsRecommendation, event: SportsEvent, comp: SportsCompetition) -> Line:
    odds = None if r.odds is None else float(r.odds)
    void = 0.0
    if r.model_probability is not None and odds is not None and r.edge is not None:
        void = void_from_edge(r.model_probability, odds, r.edge)
    return Line(
        event=event, competition=comp, market_key=r.market_key, period=r.period, set_number=r.set_number,
        line=None if r.line is None else float(r.line), selection=r.selection, player_id=r.player_id, odds=odds,
        model_probability=r.model_probability, market_probability=r.market_probability, edge=r.edge, band=r.band,
        recommended=r.decision == "RECOMMEND", version=r.model_version, at=r.published_at,
        settlement=None if r.settlement == "pending" else Settlement(r.settlement), void_probability=void,
    )  # fmt: skip


def leagues(db: Session, source: Source, sport: str | None) -> list[SportsCompetition]:
    """Las ligas que tienen algo en una fuente, una por liga (la temporada mas nueva), por nombre."""
    table, _ = _origin(source)
    events = select(table.event_id)
    if source != "snapshot":
        events = events.where(table.mode == ("daily" if source == "daily" else "live"))
    comp = SportsCompetition
    query = (
        select(comp)
        .where(comp.id.in_(select(SportsEvent.competition_id).where(SportsEvent.id.in_(events))))
        .distinct(comp.sport, comp.provider, comp.provider_ref)
        .order_by(comp.sport, comp.provider, comp.provider_ref, comp.season.desc())
    )
    if sport is not None:
        query = query.where(comp.sport == sport)
    return sorted(db.scalars(query), key=lambda c: (c.name, c.country or "", str(c.id)))


def versions(db: Session, source: Source, market_key: str) -> list[int]:
    """Las versiones del modelo con las que se calculo algo de un mercado en una fuente."""
    table, _ = _origin(source)
    query = select(table.model_version).where(table.market_key == market_key, table.model_version.is_not(None))
    if source != "snapshot":
        query = query.where(table.mode == ("daily" if source == "daily" else "live"))
    return sorted(db.scalars(query.distinct()))


def snapshot_range(date_from: date | None, date_to: date | None, today: date) -> tuple[date, date]:
    """Las fechas de la foto, con su valor por defecto. `ValueError` si pasan el maximo."""
    last = date_to or today
    first = date_from or last - timedelta(days=SNAPSHOT_DEFAULT_DAYS - 1)
    if (last - first).days + 1 > SNAPSHOT_MAX_DAYS:
        raise ValueError(f"Como mucho {SNAPSHOT_MAX_DAYS} días por consulta")
    return first, last
