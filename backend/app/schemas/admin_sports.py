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
from app.schemas.sports import ModalityName, PeriodName, SettlementName, SportName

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


class AdminSportsPerformanceTotal(ApiModel):
    """Lo recomendado y como cerro, a una unidad por recomendacion."""

    #: Recomendaciones ("Apostar: ..."). En la foto, las que llegaban al valor minimo.
    recommended: int
    won: int
    lost: int
    void: int
    pending: int
    #: Veces que el mejor candidato del dia fue de este mercado y se dijo "No apostar".
    #: En la foto, las opciones que no llegaban al valor minimo.
    no_bet: int
    mean_odds: float | None
    #: Las que se esperaba ganar segun el modelo, entre las `compared` (ganadas y
    #: perdidas con su estimacion guardada).
    expected_won: float | None
    compared: int
    #: Ganancia a una unidad por recomendacion cerrada, con la cuota publicada.
    profit_units: float
    #: `profit_units` entre las cerradas (ganadas, perdidas y devueltas); null sin cerradas.
    roi: float | None
    #: La peor caida desde un pico previo, en unidades y en el orden de los partidos.
    max_drawdown: float


class AdminSportsMarketPerformance(AdminSportsPerformanceTotal):
    market_key: str
    sport: SportName


class AdminSportsCalibrationBin(ApiModel):
    """De lo que el modelo estimo entre `low` y `high`, cuanto se cumplio."""

    low: float
    high: float
    count: int
    #: Medias de lo que dijo el modelo y de lo que decia la cuota sin el margen.
    model: float
    market: float
    observed: float
    #: Wilson al 95 %.
    observed_low: float
    observed_high: float


class AdminSportsComparison(ApiModel):
    """El error (log-loss por opcion) del modelo y el de la cuota. Menor es mejor."""

    events: int
    options: int
    model_log_loss: float
    market_log_loss: float
    #: Modelo menos cuota: negativa = el modelo describio mejor.
    diff: float
    #: Al 95 %, remuestreando partidos; null con menos de 30.
    diff_low: float | None
    diff_high: float | None


class AdminSportsLeagueRef(ApiModel):
    id: UUID
    name: str
    country: str | None
    sport: SportName


SportsPerformanceSource = Literal["daily", "live_best", "live", "snapshot"]


class AdminSportsPerformanceResponse(ApiModel):
    total: AdminSportsPerformanceTotal
    #: El intervalo del ROI al 95 %, remuestreando partidos; null con menos de 30 cerrados.
    roi_low: float | None
    roi_high: float | None
    markets: list[AdminSportsMarketPerformance]
    #: Sobre lo recomendado; en la foto, sobre todas las opciones.
    calibration: list[AdminSportsCalibrationBin]
    comparison: AdminSportsComparison | None
    #: Las fechas que se aplicaron. Null = sin limite.
    date_from: str | None
    date_to: str | None
    #: El valor minimo con el que la foto cuenta una opcion como recomendada.
    min_edge: float | None
    #: Las ligas y las versiones con algo en esta fuente, para los filtros. Las
    #: versiones, solo con un mercado elegido.
    competitions: list[AdminSportsLeagueRef]
    versions: list[int]


class AdminSportsSyncStep(ApiModel):
    """Un paso de la ingesta con un proveedor."""

    provider: str
    sport: SportName
    kind: Literal["fixtures", "fixtures_far", "results", "odds", "daily"]
    #: `alert`: lleva fallando mas de su plazo. `late`: no falla, pero hace rato que no corre.
    state: Literal["ok", "failing", "alert", "late"]
    last_success_at: datetime | None
    last_error_at: datetime | None
    last_error: str | None
    failing_since: datetime | None
    #: Consultas de hoy (UTC); null si no se cuentan.
    requests_today: int | None


class AdminSportsApiUsageItem(ApiModel):
    api: str
    requests_today: int


class AdminSportsLiveFetchItem(ApiModel):
    provider: str
    requested_at: datetime
    succeeded_at: datetime | None
    #: Las que quedaban del dia (UTC) en esa consulta; null si fue otro dia.
    day_remaining: int | None


class AdminSportsStaleOddsItem(ApiModel):
    """Los partidos que faltan por jugar hoy (de Bogota) con cuotas, y cuantos las tienen vencidas."""

    sport: SportName
    stale: int
    with_odds: int


class AdminSportsStatusResponse(ApiModel):
    checked_at: datetime
    #: Si hay un proveedor configurado (`SPORTS_PROVIDER`).
    provider_on: bool
    steps: list[AdminSportsSyncStep]
    history: list[AdminSportsApiUsageItem]
    history_daily_limit: int
    #: Partidos ya jugados que la carga del historial todavia tiene que volver a pedir.
    to_reload: int
    odds_today: list[AdminSportsStaleOddsItem]
    live: list[AdminSportsLiveFetchItem]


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
    settlement: SettlementName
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
