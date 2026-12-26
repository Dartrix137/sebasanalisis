"""Schemas de los tres modos de deportes (Fase 6, tarea 8).

Lenguaje: `recommendation`, nunca `prediction` ni `forecast`. Las dos
probabilidades viajan siempre juntas, o ninguna: la estimada
(`model_probability`) y la de la cuota (`market_probability`).
"""

from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import Field, model_validator

from app.engine.sports.parlay import MAX_LEGS, MIN_LEGS
from app.schemas.base import ApiModel

SportName = Literal["football", "basketball", "tennis"]
PeriodName = Literal["full", "first_half", "set"]
#: "none" es el nivel bajo, el que no se recomienda.
BandName = Literal["none", "medium", "strong"]
#: Cuánto le falta a la cuota de lo que no se recomienda (`engine/sports/evaluate.Shortfall`).
ShortfallName = Literal["slight", "low", "severe", "weak_legs"]
DecisionName = Literal["RECOMMEND", "NO_BET"]


class SportsCompetitionItem(ApiModel):
    id: UUID
    name: str
    country: str | None
    season: str
    #: La ruta de su logo en esta API; null si no hay.
    image: str | None = None


class SportsEventItem(ApiModel):
    id: UUID
    sport: SportName
    competition: SportsCompetitionItem
    starts_at: datetime
    status: str
    home: str
    away: str
    #: La ruta en esta API del escudo de cada equipo, o de la foto del tenista; null si
    #: no hay (van las iniciales).
    home_image: str | None = None
    away_image: str | None = None
    #: El marcador final, si ya llego: en el futbol, el de los 90 minutos; en el tenis, los sets.
    home_score: int | None
    away_score: int | None


#: Con que cuenta un partido por jugar: `ready` se puede evaluar; `pending_odds`,
#: todavia sin cuotas; `pending_stats`, sin historial suficiente; `stale_odds`, con
#: cuotas vencidas.
DataStatusName = Literal["ready", "pending_odds", "pending_stats", "stale_odds"]


class SportsEventListItem(SportsEventItem):
    """Un partido de la lista. `data_status` mira solo las cuotas (nunca dice
    `pending_stats`: saberlo pide ajustar los modelos). Null si ya no esta por jugar."""

    data_status: DataStatusName | None
    #: La ultima vez que se le pidieron las cuotas al proveedor; null si todavia no.
    odds_checked_at: datetime | None


class SportsEventListResponse(ApiModel):
    """`last_day` es el ultimo dia (de Bogota) del que ya se carga el calendario:
    despues, que no haya partidos no quiere decir que no se jueguen."""

    events: list[SportsEventListItem]
    last_day: date


class SportsPlayerItem(ApiModel):
    """Un jugador de un partido de la NBA: el de su ultimo partido registrado."""

    id: UUID
    name: str
    side: Literal["home", "away"]


class SportsEventPlayersResponse(ApiModel):
    """Los jugadores de un partido, para los mercados de jugador. Vacia fuera de la NBA."""

    players: list[SportsPlayerItem]


class SportsEvaluationItem(ApiModel):
    """Una opcion evaluada. Sin informacion suficiente, `missing` dice que falto
    y no van ni probabilidades, ni `edge`, ni cuota minima."""

    market_key: str
    period: PeriodName
    set_number: int | None
    line: float | None
    selection: str
    #: Mercados de jugador: el jugador; null en los demas.
    player_id: UUID | None
    player_name: str | None
    model_probability: float | None
    market_probability: float | None
    #: True si a `market_probability` se le quito el margen de las casas.
    margin_removed: bool
    #: La cuota evaluada: el promedio de las casas, o la del usuario en "Analizar mi apuesta".
    odds: float | None
    #: La cuota desde la que se recomienda.
    min_odds: float | None
    #: La cuota justa estimada: la que deja el valor esperado en cero, sin
    #: margen ni umbral (`engine/sports/evaluate.fair_odds`). Null sin estimacion.
    fair_odds: float | None
    edge: float | None
    #: Probabilidad estimada de devolucion (linea entera).
    void_probability: float
    band: BandName
    decision: DecisionName
    #: Null si se recomienda o si falta información.
    shortfall: ShortfallName | None
    missing: list[str]
    model_version: int | None


class SportsLiveStatus(ApiModel):
    """Un partido de futbol en juego, como iba en la ultima lectura."""

    #: `open`: se recomienda; `suspended`: la casa no toma apuestas; `closed`: ya
    #: no se recomienda a esta altura; `unavailable`: no hay datos recientes.
    status: Literal["open", "suspended", "closed", "unavailable"]
    phase: Literal["first_half", "halftime", "second_half"] | None
    minute: int | None
    home_goals: int | None
    away_goals: int | None
    #: Hace cuantos segundos se leyo.
    age_seconds: int | None
    #: Cada cuantos segundos conviene volver a consultar.
    refresh_seconds: int


class SportsPreliminaryItem(ApiModel):
    """La estimacion de una opcion de un partido sin cuotas vigentes, y desde que cuota
    se recomendaria. No es una recomendacion: no lleva nivel ni decision."""

    market_key: str
    period: PeriodName
    set_number: int | None
    #: En los mercados con linea, la media linea mas pareja segun el modelo.
    line: float | None
    selection: str
    model_probability: float
    min_odds: float
    fair_odds: float
    model_version: int | None


class SportsAnalysisResponse(ApiModel):
    """Modo 2: todas las opciones con cuota del partido y la mejor, o "No apostar"."""

    event: SportsEventItem
    evaluations: list[SportsEvaluationItem]
    best: SportsEvaluationItem | None
    #: Si ninguna llega a su umbral, la que mas se acerca: se muestra como "Opcion
    #: evaluada", nunca como recomendacion. Null con `best`, sin numeros o en vivo.
    closest: SportsEvaluationItem | None = None
    decision: DecisionName
    markets_reviewed: int
    odds_captured_at: datetime | None
    #: La ultima consulta de cuotas, si esta vencida (`sports_analysis.ODDS_MAX_AGE`):
    #: entonces no se evaluo nada. Null con las cuotas vigentes.
    odds_stale_since: datetime | None = None
    #: Null si el partido ya no esta por jugar.
    data_status: DataStatusName | None = None
    #: La ultima vez que se le pidieron las cuotas al proveedor.
    odds_checked_at: datetime | None = None
    #: Solo sin cuotas vigentes (`pending_odds`, `stale_odds`).
    preliminary: list[SportsPreliminaryItem] = []
    #: Solo con un partido de futbol en juego.
    live: SportsLiveStatus | None
    #: La recomendacion en vivo, ya guardada; null antes del partido.
    recommendation_id: UUID | None


class SportsDailyRecommendation(ApiModel):
    id: UUID
    event: SportsEventItem
    evaluation: SportsEvaluationItem


DailyStatusName = Literal["pending", "published", "empty"]


class SportsDailyResponse(ApiModel):
    """Modo 1: una sola recomendacion del dia, o ninguna, con lo que se reviso.

    Se publica a la hora fija `publish_at`. `status`: `pending`, todavia no es la hora
    o se esta revisando; `published`, congelada en `published_at` (con o sin
    recomendacion); `empty`, revisada sin nada que evaluar (se vuelve a intentar).
    """

    sport: SportName
    day: date
    status: DailyStatusName
    publish_at: datetime
    decision: DecisionName
    recommendation: SportsDailyRecommendation | None
    #: Sin recomendacion, la mejor opcion revisada (el "No apostar" publicado).
    evaluated: SportsDailyRecommendation | None = None
    events_reviewed: int
    markets_reviewed: int
    odds_captured_at: datetime | None
    published_at: datetime | None


class SportsDailyOverallResponse(ApiModel):
    """Modo 1, general: una sola recomendacion del dia entre todos los deportes.

    Sale de las recomendaciones del dia ya publicadas de cada deporte (`sports`,
    las mismas de `GET /sports/daily`): entre las que dicen "Apostar" se elige
    con la misma regla que dentro de un deporte. No se publica nada aparte, asi
    que queda tan congelada como ellas y se mide con ellas.
    """

    day: date
    #: `pending` mientras falte revisar algun deporte.
    status: DailyStatusName
    publish_at: datetime
    decision: DecisionName
    #: El deporte de la elegida; null si ningun deporte tiene recomendacion.
    sport: SportName | None
    recommendation: SportsDailyRecommendation | None
    #: Sin recomendacion en ningun deporte, la mejor opcion revisada entre todos.
    evaluated: SportsDailyRecommendation | None = None
    sports: list[SportsDailyResponse]


class SportsEvaluateRequest(ApiModel):
    """Modo 3: la apuesta que escribe el usuario. La linea es la suya y no se cambia."""

    event_id: UUID
    market_key: str = Field(max_length=60)
    period: PeriodName = "full"
    set_number: int | None = Field(default=None, ge=1, le=5)
    line: Decimal | None = Field(default=None, ge=-999, le=999, decimal_places=1)
    selection: str = Field(max_length=20)
    odds: Decimal = Field(gt=1, le=1000, decimal_places=3)
    #: Obligatorio en los mercados de jugador y prohibido en los demas.
    player_id: UUID | None = None


class SportsAverages(ApiModel):
    """El promedio por partido del equipo y de sus rivales, y con cuantos partidos."""

    games: int
    own: float
    rival: float


class SportsTeamFacts(ApiModel):
    """Los ultimos partidos de un equipo (o un tenista) y en cuantos se cumplio la opcion."""

    side: Literal["home", "away"]
    games: int
    hits: int
    voids: int
    #: La opcion se conto desde sus rivales: para "gana el local", cuantas veces perdio el visitante.
    as_rival: bool
    averages: SportsAverages | None
    #: Solo los que jugo de local, o de visitante, como en este. Null con pocos, y en el tenis.
    venue: SportsAverages | None


class SportsPlayerFacts(ApiModel):
    games: int
    hits: int
    voids: int
    average: float
    minutes: float


class SportsFactsResponse(ApiModel):
    """Lo que respalda una opcion con partidos ya jugados. Sin datos suficientes va vacia:
    `teams` sin filas y `player` null. No es una estimacion ni cambia la recomendacion."""

    teams: list[SportsTeamFacts]
    player: SportsPlayerFacts | None


class SportsEvaluationResponse(ApiModel):
    id: UUID
    event: SportsEventItem
    evaluation: SportsEvaluationItem
    #: Como iba el partido al evaluarla, si estaba en juego.
    live: SportsLiveStatus | None


class SportsParlayEvaluateRequest(ApiModel):
    """Una combinada: de 2 a 6 selecciones, cada una como una apuesta de "Analizar mi apuesta"."""

    legs: list[SportsEvaluateRequest] = Field(min_length=MIN_LEGS, max_length=MAX_LEGS)


class SportsParlayLegEvaluation(ApiModel):
    recommendation_id: UUID
    event: SportsEventItem
    evaluation: SportsEvaluationItem


class SportsParlayEvaluationResponse(ApiModel):
    """El análisis de una combinada. Las tres cifras conjuntas son null si alguna selección
    no tiene estimación."""

    id: UUID
    decision: DecisionName
    total_odds: float
    model_probability: float | None
    market_probability: float | None
    edge: float | None
    #: El nivel del conjunto: nunca por encima del de su mejor selección.
    band: BandName
    shortfall: ShortfallName | None
    legs: list[SportsParlayLegEvaluation]


# ---------- Gestion de capital y registro de apuestas (tarea 9) ----------

StakeModeName = Literal["fixed", "proportional"]
MovementKindName = Literal["deposit", "withdrawal"]
SettlementName = Literal["pending", "won", "lost", "void"]
StopReasonName = Literal["bankroll_exhausted", "loss_limit", "max_exposure"]


class SportsBankrollSettings(ApiModel):
    """La configuracion del capital de deportes. `stake_value`: en `fixed`, el monto en centavos;
    en `proportional`, el porcentaje del saldo (2.5 = 2,5 %). Sin martingala,
    dos sectores ni Kelly."""

    currency: str = Field(pattern=r"^[A-Z]{3}$")
    stake_mode: StakeModeName
    stake_value: Decimal = Field(gt=0, le=10**12, decimal_places=4)
    loss_limit_cents: int | None = Field(default=None, gt=0, le=10**13)
    max_exposure_cents: int | None = Field(default=None, gt=0, le=10**13)

    @model_validator(mode="after")
    def _stake_value(self) -> "SportsBankrollSettings":
        if self.stake_mode == "fixed" and self.stake_value != self.stake_value.to_integral_value():
            raise ValueError("La apuesta fija va en centavos enteros")
        if self.stake_mode == "proportional" and self.stake_value > 100:
            raise ValueError("La apuesta proporcional es un porcentaje de 0 a 100")
        return self


class SportsBankrollUpdate(SportsBankrollSettings):
    """Lo que se guarda. `initial_cents` es obligatorio solo la primera vez, y
    abre la etapa 1 de las dos cuentas; despues, el capital se maneja con
    recargas, retiros y etapas."""

    initial_cents: int | None = Field(default=None, gt=0, le=10**13)


class SportsMovementCreate(ApiModel):
    simulated: bool
    kind: MovementKindName
    amount_cents: int = Field(gt=0, le=10**13)


class SportsStageCreate(ApiModel):
    """`stage_number` y `stage_unused` son los que el usuario ve: si ya no son los
    de la etapa abierta, 409 `stage_changed`."""

    simulated: bool
    stage_number: int = Field(ge=1)
    stage_unused: bool
    initial_cents: int = Field(gt=0, le=10**13)


class SportsMovementItem(ApiModel):
    """Una recarga o un retiro que anoto el usuario. Anulado, no cuenta."""

    id: UUID
    kind: MovementKindName
    amount_cents: int
    created_at: datetime
    voided_at: datetime | None


class SportsStageItem(ApiModel):
    """Una etapa cerrada del capital."""

    number: int
    started_at: datetime
    closed_at: datetime
    initial_cents: int
    final_cents: int
    #: El resultado de sus apuestas, sin los movimientos.
    profit_cents: int
    #: Recargas menos retiros.
    movements_cents: int


class SportsBankrollState(ApiModel):
    """El estado de una cuenta de apuestas, la real o la simulada, nunca
    mezcladas, en su etapa abierta. `max_stake_cents` es lo mas que dejan los limites; con
    `stop_reason` no se acepta ninguna apuesta nueva."""

    balance_cents: int
    open_exposure_cents: int
    next_stake_cents: int
    max_stake_cents: int
    #: Ya no cabe ninguna apuesta (`max_stake_cents` es 0).
    stop_reason: StopReasonName | None
    #: La apuesta configurada (`next_stake_cents`) cabe en los limites.
    next_stake_fits: bool
    #: La perdida llego al 80 % del limite.
    near_loss_limit: bool
    stage_number: int
    stage_started_at: datetime
    #: El capital con el que empezo la etapa.
    initial_cents: int
    #: El resultado de las apuestas de la etapa. Los movimientos no cuentan aqui.
    profit_cents: int
    #: Recargas menos retiros.
    movements_cents: int
    #: Sin apuestas ni movimientos: su capital inicial todavia se puede cambiar.
    stage_unused: bool
    #: Los de la etapa abierta, tambien los anulados, el mas reciente primero.
    movements: list[SportsMovementItem]
    #: Las cerradas, la mas reciente primero.
    previous_stages: list[SportsStageItem]
    #: El resultado de las apuestas de todas las etapas, tambien la abierta.
    all_stages_profit_cents: int


class SportsBankrollResponse(ApiModel):
    """Sin capital configurado, todo va en null."""

    settings: SportsBankrollSettings | None
    real: SportsBankrollState | None
    simulated: SportsBankrollState | None


class SportsBetCreate(ApiModel):
    """Una apuesta que el usuario hizo en su casa, con la cuota y el monto reales.

    Con `recommendation_id` (la recomendacion del dia, o un "Analizar mi
    apuesta" propio) la apuesta tiene que ser esa misma opcion; si la cuota
    difiere de la analizada en mas de 0,05 se responde 409 con la evaluacion
    nueva, y se registra con `confirm_new_odds`.
    """

    event_id: UUID
    market_key: str = Field(max_length=60)
    period: PeriodName = "full"
    set_number: int | None = Field(default=None, ge=1, le=5)
    line: Decimal | None = Field(default=None, ge=-999, le=999, decimal_places=1)
    selection: str = Field(max_length=20)
    odds: Decimal = Field(gt=1, le=1000, decimal_places=3)
    stake_cents: int = Field(gt=0, le=10**13)
    simulated: bool = False
    #: Obligatorio en los mercados de jugador y prohibido en los demas.
    player_id: UUID | None = None
    recommendation_id: UUID | None = None
    confirm_new_odds: bool = False


class SportsBetCorrection(ApiModel):
    """Correccion de una apuesta registrada: el motivo es obligatorio."""

    reason: str = Field(min_length=3, max_length=500)
    odds: Decimal | None = Field(default=None, gt=1, le=1000, decimal_places=3)
    stake_cents: int | None = Field(default=None, gt=0, le=10**13)
    status: Literal["won", "lost", "void"] | None = None


class SportsParlayCorrection(ApiModel):
    """Correccion de una combinada registrada: el motivo es obligatorio. La cuota
    es la total, y admite el producto de seis cuotas de 1000."""

    reason: str = Field(min_length=3, max_length=500)
    odds: Decimal | None = Field(default=None, gt=1, le=10**18, decimal_places=3)
    stake_cents: int | None = Field(default=None, gt=0, le=10**13)
    status: Literal["won", "lost", "void"] | None = None


class SportsBetCorrectionEntry(ApiModel):
    """Una correccion de una apuesta: un campo que no cambio va en null en los dos lados."""

    at: datetime
    reason: str
    odds_before: float | None
    odds_after: float | None
    stake_before_cents: int | None
    stake_after_cents: int | None
    status_before: SettlementName | None
    status_after: SettlementName | None


class SportsBetItem(ApiModel):
    id: UUID
    event: SportsEventItem
    recommendation_id: UUID | None
    market_key: str
    period: PeriodName
    set_number: int | None
    line: float | None
    selection: str
    player_id: UUID | None
    player_name: str | None
    odds: float
    stake_cents: int
    currency: str
    simulated: bool
    status: SettlementName
    #: Ganancia neta: negativa si se perdio, 0 si se devolvio, null pendiente.
    profit_cents: int | None
    #: El saldo despues de liquidarla (en orden de liquidacion); null pendiente.
    balance_after_cents: int | None
    #: La etapa del capital en la que cuenta.
    stage_number: int
    created_at: datetime
    settled_at: datetime | None
    corrected_at: datetime | None
    correction_reason: str | None
    #: Todas las correcciones, de la mas vieja a la mas nueva.
    corrections: list[SportsBetCorrectionEntry]


class SportsParlayCreate(ApiModel):
    """Registra una combinada analizada, con el monto que el usuario puso en su casa.
    Las selecciones y la cuota total salen del análisis."""

    analysis_id: UUID
    stake_cents: int = Field(gt=0, le=10**13)
    simulated: bool = False


class SportsParlayLegItem(ApiModel):
    event: SportsEventItem
    market_key: str
    period: PeriodName
    set_number: int | None
    line: float | None
    selection: str
    player_id: UUID | None
    player_name: str | None
    odds: float
    status: SettlementName


class SportsParlayItem(ApiModel):
    id: UUID
    #: Producto de las cuotas de las selecciones, o la que el usuario corrigió.
    total_odds: float
    #: La cuota con la que se pagó (con selecciones devueltas); null hasta liquidar.
    effective_odds: float | None
    stake_cents: int
    currency: str
    simulated: bool
    status: SettlementName
    #: Ganancia neta: negativa si se perdió, 0 si se devolvió, null pendiente.
    profit_cents: int | None
    #: El saldo después de liquidarla (en orden de liquidación); null pendiente.
    balance_after_cents: int | None
    #: La etapa del capital en la que cuenta.
    stage_number: int
    created_at: datetime
    settled_at: datetime | None
    corrected_at: datetime | None
    correction_reason: str | None
    #: Todas las correcciones, de la más vieja a la más nueva.
    corrections: list[SportsBetCorrectionEntry]
    legs: list[SportsParlayLegItem]


class SportsBetListResponse(ApiModel):
    bets: list[SportsBetItem]
    #: Las combinadas, de la más reciente a la más vieja.
    parlays: list[SportsParlayItem]


class SportsBetTotals(ApiModel):
    bets: int
    won: int
    lost: int
    void: int
    pending: int
    #: Lo apostado en las ganadas y las perdidas.
    staked_cents: int
    profit_cents: int
    #: Ganancia neta sobre lo apostado; null sin ganadas ni perdidas.
    roi: float | None
    #: Las ganadas que se esperarian por las cuotas (suma de 1/cuota).
    won_expected_by_odds: float


class SportsMarketTotals(SportsBetTotals):
    #: "parlay" para las combinadas (`engine.sports.parlay.PARLAY`).
    sport: SportName | Literal["parlay"]
    market_key: str


class SportsBalancePoint(ApiModel):
    at: datetime
    balance_cents: int
    #: Que movio el saldo: una apuesta liquidada, una recarga o un retiro.
    kind: Literal["bet", "deposit", "withdrawal"]


class SportsStatsResponse(ApiModel):
    """"Mis estadisticas": las reales o las simuladas, nunca mezcladas, de una
    etapa del capital o de todas. Con todas no hay saldo ni evolucion: sumar los
    saldos de etapas distintas no significa nada."""

    simulated: bool
    #: Null: todas las etapas.
    stage: int | None
    #: Las que tiene la cuenta; la ultima es la abierta.
    stages: list[int]
    currency: str | None
    initial_cents: int | None
    balance_cents: int | None
    #: Recargas menos retiros de la etapa.
    movements_cents: int | None
    total: SportsBetTotals
    by_market: list[SportsMarketTotals]
    evolution: list[SportsBalancePoint]
