"""Proveedor de datos deportivos simulado: solo desarrollo, tests y Playwright.

Guarda en memoria lo que le carguen y lo devuelve tal cual. No inventa partidos
ni cuotas por su cuenta: un test que necesita un partido lo carga.
"""

from __future__ import annotations

from datetime import date

from app.engine.sports.markets import Sport
from app.sports_data.base import CompetitionData, EventData, OddsData, SportsProviderError


class FakeSportsProvider:
    def __init__(self, name: str = "fake") -> None:
        self.name = name
        self.competitions_data: dict[Sport, list[CompetitionData]] = {}
        self.events: dict[str, EventData] = {}
        self.odds_data: dict[str, list[OddsData]] = {}

    def competitions(self, sport: Sport) -> list[CompetitionData]:
        return list(self.competitions_data.get(sport, []))

    def fixtures(self, competition_ref: str, season: str, start: date, end: date) -> list[EventData]:
        return [
            e
            for e in self.events.values()
            if e.competition_ref == competition_ref
            and e.season == season
            and start <= e.starts_at.date() <= end
        ]

    def result(self, event_ref: str) -> EventData:
        try:
            return self.events[event_ref]
        except KeyError:
            raise SportsProviderError(f"partido desconocido: {event_ref}") from None

    def odds(self, event_ref: str) -> list[OddsData]:
        return list(self.odds_data.get(event_ref, []))
