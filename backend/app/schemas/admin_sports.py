"""Schemas del admin de deportes (Fase 6, tarea 10).

Son metricas internas: aqui "ganadas" y "perdidas" van tal cual. Un informe de
backtest se devuelve como salio, con su veredicto, y nunca se presenta como
validado si no lo dice.
"""

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import Field

from app.schemas.base import ApiModel, Reason
from app.schemas.sports import ModalityName, PeriodName, SportName

#: Un umbral de `edge`: mayor que 0 y como mucho 1 (100 %), con tres decimales.
Threshold = Annotated[Decimal, Field(gt=0, le=1, decimal_places=3)]
#: Una cuota maxima: mayor que 1, con tres decimales.
MaxOdds = Annotated[Decimal, Field(gt=1, le=1000, decimal_places=3)]


class AdminSportsCompetitionRef(ApiModel):
    id: UUID
    name: str
    season: str


class AdminSportsThresholds(ApiModel):
    """Los umbrales del motor, los que valen cuando un ajuste los deja en null."""

    min_edge: float
    band_strong: float
    max_odds: float


class UpdateSportsModalityRequest(ApiModel):
    """Enciende o apaga un deporte antes del partido o en vivo."""

    sport: SportName
    modality: ModalityName
    enabled: bool
    reason: Reason


class AdminSportsMarketSetting(ApiModel):
    """El ajuste de un mercado, en todas las ligas (`competition` null) o en una."""

    id: UUID
    market_key: str
    sport: SportName
    competition: AdminSportsCompetitionRef | None
    enabled: bool
    #: Null = el valor del ajuste general del mercado, y si tampoco, el del motor.
    min_edge: float | None
    band_strong: float | None
    #: La cuota máxima de la recomendación del día, con la misma herencia.
    max_odds: float | None
    #: Null = la del ajuste general, y si tampoco, la ultima version del mercado.
    active_model_version: int | None
    #: La version que usa el analisis con este ajuste.
    effective_version: int | None
    #: Las versiones del mercado, de la mas vieja a la mas nueva.
    versions: list[int]
    #: La ultima version con informe de backtest, y su veredicto tal cual.
    report_version: int | None
    verdict: str | None


class AdminSportsMarketsResponse(ApiModel):
    defaults: AdminSportsThresholds
    markets: list[AdminSportsMarketSetting]


class UpdateSportsMarketSettingRequest(ApiModel):
    """PATCH /admin/sports/markets/:id. Un campo en null vuelve al valor
    heredado; un campo que no viene no cambia. El motivo es obligatorio."""

    enabled: bool | None = None
    min_edge: Threshold | None = None
    band_strong: Threshold | None = None
    max_odds: MaxOdds | None = None
    active_model_version: int | None = Field(default=None, ge=1)
    reason: Reason


class AdminSportsModelVersion(ApiModel):
    version: int
    created_at: datetime
    params: dict[str, Any]
    #: El informe tal cual salio del backtest (null si la version no tiene).
    report: dict[str, Any] | None
    verdict: str | None


class AdminSportsReportsResponse(ApiModel):
    market_key: str
    versions: list[AdminSportsModelVersion]


class AdminSportsHistory(ApiModel):
    """El historial de una liga, que la ingesta carga sola por partes."""

    #: `paused`: la freno el tope de consultas del dia; sigue a las 00:00 UTC.
    #: `waiting`: algo fallo; se reintenta desde `retry_at`. `off`: el tope del dia
    #: esta en 0 (`SPORTS_HISTORY_DAILY_REQUESTS`).
    status: Literal["loading", "complete", "paused", "waiting", "off"]
    loaded: int
    #: Null mientras no se haya pedido la lista de sus partidos.
    total: int | None
    #: Solo con `waiting`.
    retry_at: datetime | None


class AdminSportsCompetition(ApiModel):
    id: UUID
    sport: SportName
    provider: str
    name: str
    country: str | None
    season: str
    enabled: bool
    #: Null en una liga suspendida y en el tenis, que se carga a mano.
    history: AdminSportsHistory | None


class AdminSportsCompetitionListResponse(ApiModel):
    competitions: list[AdminSportsCompetition]
    #: Cuantas cumplen el filtro (la lista trae como mucho 200).
    total: int


class UpdateSportsCompetitionRequest(ApiModel):
    enabled: bool
    reason: Reason


class AdminSportsMarketPerformance(ApiModel):
    """Lo que emitio la recomendacion del dia de un mercado, con su cierre."""

    market_key: str
    sport: SportName
    #: Recomendaciones emitidas ("Apostar: ...").
    recommended: int
    won: int
    lost: int
    void: int
    pending: int
    #: Veces que el mejor candidato del dia fue de este mercado y se dijo "No apostar".
    no_bet: int
    #: Ganancia a una unidad por recomendacion cerrada, con la cuota publicada.
    profit_units: float
    #: `profit_units` entre las cerradas (ganadas, perdidas y devueltas); null sin cerradas.
    roi: float | None


class AdminSportsPerformanceResponse(ApiModel):
    markets: list[AdminSportsMarketPerformance]


class AdminSportsRecommendationRow(ApiModel):
    """Una recomendacion emitida, con su partido y su cierre, para revisarla
    partido por partido contra el resultado real."""

    id: UUID
    mode: Literal["daily", "live"]
    #: El dia de Bogota de la recomendacion del dia; null en las de en vivo.
    day: str | None
    published_at: datetime
    sport: SportName
    competition: str
    event_id: UUID
    starts_at: datetime
    event_status: str
    home: str
    away: str
    home_score: int | None
    away_score: int | None
    market_key: str
    period: PeriodName
    set_number: int | None
    line: float | None
    selection: str
    player_name: str | None
    odds: float | None
    model_probability: float | None
    market_probability: float | None
    edge: float | None
    band: Literal["none", "weak", "medium", "strong"]
    decision: Literal["RECOMMEND", "NO_BET"]
    settlement: Literal["pending", "won", "lost", "void"]
    #: Si entra en el desempeno. En la del dia, un partido cuenta una vez, con su
    #: primera recomendacion; las que la actualizaron, no.
    counted: bool
    #: El dato que decide el mercado en ese tramo (corners, faltas, goles...): la suma
    #: de los dos lados o, en un total por equipo, el del equipo. Null en los demas
    #: mercados, en el marcador del partido completo y si el proveedor no lo dio.
    stat_total: float | None


class AdminSportsRecommendationListResponse(ApiModel):
    date_from: str
    date_to: str
    rows: list[AdminSportsRecommendationRow]
