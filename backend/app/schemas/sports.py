"""Schemas de los tres modos de deportes (Fase 6, tarea 8).

Lenguaje: `recommendation`, nunca `prediction` ni `forecast`. Las dos
probabilidades viajan siempre juntas, o ninguna: la estimada
(`model_probability`) y la de la cuota (`market_probability`).
"""

from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import Field

from app.schemas.base import ApiModel

SportName = Literal["football", "basketball", "tennis"]
PeriodName = Literal["full", "first_half", "set"]
BandName = Literal["none", "weak", "medium", "strong"]
DecisionName = Literal["RECOMMEND", "NO_BET"]


class SportsCompetitionItem(ApiModel):
    id: UUID
    name: str
    country: str | None
    season: str


class SportsEventItem(ApiModel):
    id: UUID
    sport: SportName
    competition: SportsCompetitionItem
    starts_at: datetime
    status: str
    home: str
    away: str


class SportsEventListResponse(ApiModel):
    events: list[SportsEventItem]


class SportsEvaluationItem(ApiModel):
    """Una opcion evaluada. Sin informacion suficiente, `missing` dice que falto
    y no van ni probabilidades, ni `edge`, ni cuota minima."""

    market_key: str
    period: PeriodName
    set_number: int | None
    line: float | None
    selection: str
    model_probability: float | None
    market_probability: float | None
    #: True si a `market_probability` se le quito el margen de las casas.
    margin_removed: bool
    #: La cuota evaluada: el promedio de las casas, o la del usuario en "Analizar mi apuesta".
    odds: float | None
    #: La cuota desde la que se recomienda.
    min_odds: float | None
    edge: float | None
    #: Probabilidad estimada de devolucion (linea entera).
    void_probability: float
    band: BandName
    decision: DecisionName
    missing: list[str]
    model_version: int | None


class SportsAnalysisResponse(ApiModel):
    """Modo 2: todas las opciones con cuota del partido y la mejor, o "No apostar"."""

    event: SportsEventItem
    evaluations: list[SportsEvaluationItem]
    best: SportsEvaluationItem | None
    decision: DecisionName
    markets_reviewed: int
    odds_captured_at: datetime | None


class SportsDailyRecommendation(ApiModel):
    id: UUID
    event: SportsEventItem
    evaluation: SportsEvaluationItem


class SportsDailyResponse(ApiModel):
    """Modo 1: una sola recomendacion del dia, o ninguna, con lo que se reviso.

    `published_at` es cuando se congelo; null si todavia no hubo nada que
    evaluar (la siguiente consulta vuelve a revisar).
    """

    sport: SportName
    day: date
    decision: DecisionName
    recommendation: SportsDailyRecommendation | None
    events_reviewed: int
    markets_reviewed: int
    odds_captured_at: datetime | None
    published_at: datetime | None


class SportsEvaluateRequest(ApiModel):
    """Modo 3: la apuesta que escribe el usuario. La linea es la suya y no se cambia."""

    event_id: UUID
    market_key: str = Field(max_length=60)
    period: PeriodName = "full"
    set_number: int | None = Field(default=None, ge=1, le=5)
    line: Decimal | None = Field(default=None, ge=-999, le=999, decimal_places=1)
    selection: str = Field(max_length=20)
    odds: Decimal = Field(gt=1, le=1000, decimal_places=3)


class SportsEvaluationResponse(ApiModel):
    id: UUID
    event: SportsEventItem
    evaluation: SportsEvaluationItem
