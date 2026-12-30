"""Los datos de los dos equipos (o del jugador) que acompanian a una opcion en la tarjeta.

Lee de la base los ultimos partidos terminados de cada uno en la liga, antes del
dia del partido, y los cuenta con `engine/sports/facts.py`. No pasa por los
modelos ni por su historial en memoria: son dos lecturas cortas.

- La NBA y la NBA Cup cuentan juntas (`sports_players.history_refs`).
- En los totales (de sets y de juegos) y el handicap del tenis solo entran partidos al
  mismo numero de sets que este: uno a cinco sets tiene muchos mas juegos.
- En faltas y amarillas va tambien el arbitro, con su promedio en la liga.
- Van los dos equipos o ninguno: comparar con uno solo confunde.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta

from sqlalchemy import Select, exists, or_, select
from sqlalchemy.orm import Session

from app.core.sports_players import history_refs
from app.core.sports_settlement import event_results
from app.engine.sports.facts import (
    REFEREE_STATS,
    PastGame,
    PlayerFacts,
    RefereeFacts,
    TeamFacts,
    player_facts,
    referee_facts,
    team_facts,
)
from app.engine.sports.markets import MarketKind, MarketSpec, Period
from app.engine.sports.settlement import AWAY, HOME, EventResult
from app.models import SportsCompetition, SportsEvent, SportsPlayerStat

#: Partidos que se leen por equipo: mas de los que se cuentan, porque a alguno le falta el dato.
READ_GAMES = 30
#: Un partido de hace mas de un anio ya no describe al equipo.
MAX_AGE = timedelta(days=365)

_BY_SETS = ("tennis.sets", "tennis.games", "tennis.games_handicap", "tennis.player_games")


@dataclass(frozen=True)
class OptionFacts:
    home: TeamFacts | None = None
    away: TeamFacts | None = None
    player: PlayerFacts | None = None
    referee: RefereeFacts | None = None


def option_facts(
    db: Session,
    event: SportsEvent,
    comp: SportsCompetition,
    spec: MarketSpec,
    period: Period,
    selection: str,
    line: float | None,
    set_number: int | None = None,
    player_id: uuid.UUID | None = None,
) -> OptionFacts:
    until = datetime.combine(event.starts_at.astimezone(UTC).date(), time.min, tzinfo=UTC)
    past = (
        select(SportsEvent)
        .join(SportsCompetition, SportsCompetition.id == SportsEvent.competition_id)
        .where(
            SportsCompetition.sport == comp.sport,
            SportsCompetition.provider == comp.provider,
            SportsCompetition.provider_ref.in_(history_refs(comp)),
            SportsEvent.status == "finished",
            SportsEvent.starts_at < until,
            SportsEvent.starts_at >= until - MAX_AGE,
        )
        .order_by(SportsEvent.starts_at.desc(), SportsEvent.id)
        .limit(READ_GAMES)
    )
    if spec.kind is MarketKind.player_total:
        if player_id is None or line is None:
            return OptionFacts()
        played = exists().where(
            SportsPlayerStat.event_id == SportsEvent.id,
            SportsPlayerStat.player_id == player_id,
            SportsPlayerStat.minutes > 0,
        )
        events = db.execute(past.where(played)).scalars().all()
        results = event_results(db, events, players=True)
        return OptionFacts(player=player_facts(spec, selection, line, str(player_id), [results[e.id] for e in events]))

    referee = _referee(db, past, event, spec, period)
    if spec.key in _BY_SETS and event.best_of is not None:
        past = past.where(SportsEvent.best_of == event.best_of)
    by_side = {
        side: db.execute(past.where(or_(SportsEvent.home_id == team, SportsEvent.away_id == team))).scalars().all()
        for side, team in ((HOME, event.home_id), (AWAY, event.away_id))
    }
    results = event_results(db, list({e.id: e for games in by_side.values() for e in games}.values()))
    facts = {
        side: team_facts(
            spec, period, selection, line, set_number, side,
            [PastGame(results[e.id], HOME if e.home_id == team else AWAY) for e in by_side[side]],
        )
        for side, team in ((HOME, event.home_id), (AWAY, event.away_id))
    }  # fmt: skip
    if facts[HOME] is None or facts[AWAY] is None:
        return OptionFacts(referee=referee)
    return OptionFacts(home=facts[HOME], away=facts[AWAY], referee=referee)


def _referee(
    db: Session, past: Select[tuple[SportsEvent]], event: SportsEvent, spec: MarketSpec, period: Period
) -> RefereeFacts | None:
    """El arbitro del partido y su promedio en la liga, solo en faltas y amarillas."""
    if spec.stat not in REFEREE_STATS:
        return None
    results: list[EventResult] = []
    if event.referee_name is not None:
        events = db.execute(past.where(SportsEvent.referee_name == event.referee_name)).scalars().all()
        by_id = event_results(db, events)
        results = [by_id[e.id] for e in events]
    return referee_facts(spec, period, event.referee_name, results)
