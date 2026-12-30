"""Proveedor de datos deportivos simulado: solo desarrollo, tests y Playwright.

Guarda en memoria lo que le carguen y lo devuelve tal cual. No inventa partidos
ni cuotas por su cuenta: un test que necesita un partido lo carga.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from datetime import UTC, date, datetime

from app.engine.sports.markets import Sport
from app.sports_data.base import (
    BoxScore,
    CompetitionData,
    EventData,
    LiveData,
    OddsData,
    SportsProviderError,
    StatData,
)


class FakeSportsProvider:
    def __init__(self, name: str = "fake") -> None:
        self.name = name
        self.competitions_data: dict[Sport, list[CompetitionData]] = {}
        self.events: dict[str, EventData] = {}
        self.odds_data: dict[str, list[OddsData]] = {}
        self.live_data: list[LiveData] = []
        self.first_half_data: dict[str, tuple[StatData, ...]] = {}
        self.day_remaining: int | None = None

    def competitions(self, sport: Sport) -> list[CompetitionData]:
        return list(self.competitions_data.get(sport, []))

    def fixtures(self, day: date) -> list[EventData]:
        return [e for e in self.events.values() if e.starts_at.date() == day]

    def result(self, event_ref: str) -> EventData:
        try:
            return self.events[event_ref]
        except KeyError:
            raise SportsProviderError(f"partido desconocido: {event_ref}") from None

    def odds(self, event_ref: str) -> list[OddsData]:
        return list(self.odds_data.get(event_ref, []))

    def first_half_fouls(self, event_ref: str, home_ref: str, away_ref: str) -> tuple[StatData, ...]:
        return self.first_half_data.get(event_ref, ())

    def live(self) -> list[LiveData]:
        return list(self.live_data)


class FakePlayerStats:
    """El detalle de jugadores simulado: lo que se le cargue, por (dia UTC, local, visitante)."""

    name = "fake-nba"

    def __init__(self) -> None:
        self.box_scores: dict[tuple[date, str, str], BoxScore] = {}
        self.seasons: dict[int, list[BoxScore]] = {}

    def box_score(self, starts_at: datetime, home_name: str, away_name: str) -> BoxScore | None:
        return self.box_scores.get((starts_at.astimezone(UTC).date(), home_name, away_name))

    def season_box_scores(
        self, season: int, games: Sequence[tuple[datetime, str, str]] | None = None
    ) -> Iterator[BoxScore]:
        yield from self.seasons.get(season, [])
