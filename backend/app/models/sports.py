"""Modelo de datos de deportes (Fase 6, tarea 1; docs/PLATAFORMA_COMPLETA.md §8.4 y §8.5).

Nomenclatura deliberada: `sports_recommendations` y `recommendation`, nunca
`prediction` ni `forecast`. Una fila dice que opcion recomendo el motor, con que
probabilidad del modelo, contra que cuota y con que margen (`edge`), sobre los
datos ya ocurridos. No afirma que esa opcion vaya a salir.

Reglas que viven en el esquema:

- Las cuotas van en `Numeric(8, 3)` y las lineas en `Numeric(6, 2)`, nunca en
  `float`: con una cuota se calcula dinero.
- Los montos van en centavos (`*_cents`, `BigInteger`: una banca en pesos
  pasa de los 21 millones que caben en un `Integer` de centavos) con la moneda
  explicita.
- Calendario, resultados y estadisticas llegan solo del proveedor. La unica
  cuota que escribe el usuario es la de "Analizar mi apuesta"
  (`odds_source = 'user'`).
- Las cuentas se borran con sus datos: su capital, sus apuestas y sus
  consultas de "Analizar mi apuesta" van en cascada.
"""

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Identity,
    Index,
    Integer,
    LargeBinary,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, created_at_col, enum_col, uuid_pk

SPORTS = ("football", "basketball", "tennis")
#: `full` es el partido; `first_half` y `second_half`, los tiempos del futbol o las
#: mitades del baloncesto; `q1` a `q4`, sus cuartos; `set`, un set del tenis
#: (`engine/sports/markets.Period`).
SPORTS_PERIODS = ("full", "first_half", "second_half", "q1", "q2", "q3", "q4", "set")
PARTICIPANT_KINDS = ("team", "player")
EVENT_STATUSES = (
    "scheduled",
    "live",
    "finished",
    "postponed",
    "suspended",
    "cancelled",
    "abandoned",
    "retired",
)
RECOMMENDATION_MODES = ("daily", "match", "user_bet", "live")
ODDS_SOURCES = ("provider", "user")
#: 'none' es lo que no se recomienda. 'weak' solo en filas de antes del 2026-12-24.
SPORTS_BANDS = ("none", "weak", "medium", "strong")
SPORTS_DECISIONS = ("RECOMMEND", "NO_BET")
#: `half_won` y `half_lost`: solo con una linea de cuarto.
SETTLEMENTS = ("pending", "won", "lost", "void", "half_won", "half_lost")
MOVEMENT_KINDS = ("deposit", "withdrawal")

_ODDS = Numeric(8, 3)
#: La cuota total de una combinada: cada cuota admite hasta 1000 y el producto
#: de seis llega a 1e18 (decision R1 de las combinadas).
_TOTAL_ODDS = Numeric(22, 3)
#: Dos decimales por las lineas de cuarto del handicap asiatico (-0,75).
_LINE = Numeric(6, 2)

#: El set va con el periodo `set` y solo con el: el ganador de un set necesita
#: saber de cual, y sin el no se puede liquidar. El tenis se juega a 3 o 5.
_SET_NUMBER_CHECK = (
    "(period = 'set') = (set_number IS NOT NULL)"
    " AND (set_number IS NULL OR set_number BETWEEN 1 AND 5)"
)


#: Un mercado de jugador (NBA) lleva el jugador, y solo el.
_PLAYER_CHECK = "(left(market_key, 18) = 'basketball.player_') = (player_id IS NOT NULL)"


def _player_col() -> Mapped[uuid.UUID | None]:
    return mapped_column(ForeignKey("sports_participants.id"), index=True)


def _set_number_col() -> Mapped[int | None]:
    return mapped_column(SmallInteger)


def _updated_at_col() -> Mapped[datetime]:
    return mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class SportsCompetition(Base):
    """Una liga o un torneo de una temporada, como lo identifica el proveedor."""

    __tablename__ = "sports_competitions"
    # El deporte va en la clave: un mismo proveedor numera aparte cada deporte
    # (api-sports tiene una API por deporte) y los ids se repiten entre ellos.
    __table_args__ = (
        UniqueConstraint(
            "sport", "provider", "provider_ref", "season", name="uq_sports_competition_ref"
        ),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    sport: Mapped[str] = mapped_column(enum_col(*SPORTS, name="sport", length=20), nullable=False)
    provider: Mapped[str] = mapped_column(String(40), nullable=False)
    provider_ref: Mapped[str] = mapped_column(String(80), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    country: Mapped[str | None] = mapped_column(String(80))
    season: Mapped[str] = mapped_column(String(20), nullable=False)
    #: Si entra en los modos. Apagada por defecto: las ligas del lanzamiento las
    #: elige el cliente.
    enabled: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false", nullable=False
    )
    #: Si el proveedor trae estadisticas de sus partidos (corners, faltas,
    #: tarjetas). Sin ellas esos mercados no se pueden liquidar. Null = el
    #: proveedor no lo dice.
    has_statistics: Mapped[bool | None] = mapped_column(Boolean)
    #: La direccion de su logo en el proveedor; la copia esta en `SportsImage`.
    image_url: Mapped[str | None] = mapped_column(String(300))
    created_at: Mapped[datetime] = created_at_col()


class SportsHistoryLoad(Base):
    """El historial de una liga: cuanto va cargado y que sigue (`core/sports_history.py`).

    Por liga y no por temporada: el historial cubre varias. Que partidos faltan no
    se guarda aqui; lo dicen los partidos que ya estan en la base.
    """

    __tablename__ = "sports_history_loads"
    __table_args__ = (
        UniqueConstraint("sport", "provider", "provider_ref", name="uq_sports_history_load_ref"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    sport: Mapped[str] = mapped_column(enum_col(*SPORTS, name="sport", length=20), nullable=False)
    provider: Mapped[str] = mapped_column(String(40), nullable=False)
    provider_ref: Mapped[str] = mapped_column(String(80), nullable=False)
    #: Partidos ya guardados, de `total`. Null = todavia no se pidio la lista.
    loaded: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    total: Mapped[int | None] = mapped_column(Integer)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    #: Cuando la freno el tope de consultas. Vale para ese dia (UTC).
    paused_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    #: Tras un fallo, no se vuelve a intentar antes de esta hora.
    retry_after: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    #: Los partidos que faltan por un fallo: cuantas veces fallo cada uno, por su `provider_ref`.
    failed_games: Mapped[dict[str, int]] = mapped_column(JSONB, default=dict, server_default="{}", nullable=False)
    created_at: Mapped[datetime] = created_at_col()
    updated_at: Mapped[datetime] = _updated_at_col()


class SportsApiUsage(Base):
    """Las consultas que gasto la carga automatica del historial, por API y dia (UTC)."""

    __tablename__ = "sports_api_usage"

    api: Mapped[str] = mapped_column(String(20), primary_key=True)
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    requests: Mapped[int] = mapped_column(Integer, nullable=False)


class SportsSyncStatus(Base):
    """Que trajo cada proveedor y cuando, por paso de la ingesta (`core/sports_sync.py`)."""

    __tablename__ = "sports_sync_status"

    provider: Mapped[str] = mapped_column(String(40), primary_key=True)
    sport: Mapped[str] = mapped_column(String(20), primary_key=True)
    kind: Mapped[str] = mapped_column(String(20), primary_key=True)
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(String(200))
    #: El primer fallo desde la ultima vez que salio bien. Null = no esta fallando.
    failing_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    #: Las consultas de ese dia (UTC). Null si el proveedor no las cuenta.
    day: Mapped[date] = mapped_column(Date, nullable=False)
    requests: Mapped[int | None] = mapped_column(Integer)


class SportsLiveFetch(Base):
    """La ultima consulta de partidos en vivo a un proveedor, y el reclamo de quien la hace."""

    __tablename__ = "sports_live_fetches"

    provider: Mapped[str] = mapped_column(String(40), primary_key=True)
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    #: La ultima que respondio, con o sin partidos en juego.
    succeeded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    #: Las que quedan del dia (UTC), segun el proveedor.
    day_remaining: Mapped[int | None] = mapped_column(Integer)


class SportsModality(Base):
    """Lo que el administrador encendio o apago de un deporte: antes del partido o en
    vivo (`core/sports_modalities.py`). Sin fila, encendido."""

    __tablename__ = "sports_modalities"

    sport: Mapped[str] = mapped_column(enum_col(*SPORTS, name="sport", length=20), primary_key=True)
    modality: Mapped[str] = mapped_column(
        enum_col("prematch", "live", name="sports_modality", length=10), primary_key=True
    )
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False)
    updated_at: Mapped[datetime] = _updated_at_col()


class SportsLiveState(Base):
    """La ultima foto de un partido de futbol en juego (`core/sports_live.py`)."""

    __tablename__ = "sports_live_states"
    __table_args__ = (
        CheckConstraint(
            "phase IS NULL OR phase IN ('first_half', 'halftime', 'second_half')", name="ck_sports_live_phase"
        ),
    )

    event_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("sports_events.id", ondelete="CASCADE"), primary_key=True
    )
    #: Null fuera del tiempo de juego (prorroga, terminado).
    phase: Mapped[str | None] = mapped_column(String(20))
    minute: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    home_goals: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    away_goals: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    suspended: Mapped[bool] = mapped_column(Boolean, nullable=False)
    #: Las lineas de goles abiertas: `{period, line, over, under}`.
    odds_json: Mapped[list] = mapped_column(JSONB, nullable=False)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class SportsParticipant(Base):
    """Un equipo (futbol, baloncesto) o un jugador (tenis)."""

    __tablename__ = "sports_participants"
    __table_args__ = (
        UniqueConstraint("sport", "provider", "provider_ref", name="uq_sports_participant_ref"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    sport: Mapped[str] = mapped_column(enum_col(*SPORTS, name="sport", length=20), nullable=False)
    provider: Mapped[str] = mapped_column(String(40), nullable=False)
    provider_ref: Mapped[str] = mapped_column(String(80), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    kind: Mapped[str] = mapped_column(
        enum_col(*PARTICIPANT_KINDS, name="sports_participant_kind", length=10), nullable=False
    )
    #: La direccion de su escudo o de su foto en el proveedor; la copia esta en `SportsImage`.
    image_url: Mapped[str | None] = mapped_column(String(300))
    #: Tenis: cuando se pregunto por su foto, que no viene en el calendario.
    image_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created_at_col()


class SportsImage(Base):
    """La copia de un escudo o de una foto, que sirve nuestra API (`core/sports_images.py`)."""

    __tablename__ = "sports_images"

    #: Va en la direccion publica: al azar, no se puede recorrer.
    id: Mapped[uuid.UUID] = uuid_pk()
    source_url: Mapped[str] = mapped_column(String(300), unique=True, nullable=False)
    #: WebP. Null = el proveedor no la tiene, o manda un aviso generico.
    content: Mapped[bytes | None] = mapped_column(LargeBinary)
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = created_at_col()


class SportsEvent(Base):
    """Un partido. "Local" y "visitante" son solo los dos lados: en el tenis no
    hay localia."""

    __tablename__ = "sports_events"
    __table_args__ = (
        UniqueConstraint("competition_id", "provider_ref", name="uq_sports_event_ref"),
        CheckConstraint("home_id <> away_id", name="ck_sports_events_two_sides"),
        CheckConstraint("best_of IS NULL OR best_of IN (3, 5)", name="ck_sports_events_best_of"),
        CheckConstraint(
            "(home_rank IS NULL OR home_rank > 0) AND (away_rank IS NULL OR away_rank > 0)",
            name="ck_sports_events_rank",
        ),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    competition_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("sports_competitions.id"), index=True, nullable=False
    )
    provider_ref: Mapped[str] = mapped_column(String(80), nullable=False)
    starts_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), index=True, nullable=False
    )
    status: Mapped[str] = mapped_column(
        enum_col(*EVENT_STATUSES, name="sports_event_status", length=20), nullable=False
    )
    home_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("sports_participants.id"), index=True, nullable=False
    )
    away_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("sports_participants.id"), index=True, nullable=False
    )
    referee_name: Mapped[str | None] = mapped_column(String(120))
    #: Superficie del tenis (polvo de ladrillo, cesped, dura).
    surface: Mapped[str | None] = mapped_column(String(40))
    #: Tenis: el nombre del torneo. Null en los partidos anteriores al 2026-12-30.
    tournament: Mapped[str | None] = mapped_column(String(120))
    #: Sets a jugar en el tenis: 3 o 5.
    best_of: Mapped[int | None] = mapped_column(Integer)
    #: Tenis: el ranking ATP o WTA de cada jugador la semana del partido, si el
    #: proveedor lo dio (lo usa la version 2 del modelo). Un dato que no llega no lo borra.
    home_rank: Mapped[int | None] = mapped_column(Integer)
    away_rank: Mapped[int | None] = mapped_column(Integer)
    home_score: Mapped[int | None] = mapped_column(Integer)
    away_score: Mapped[int | None] = mapped_column(Integer)
    #: El marcador por periodo, [local, visitante]: en el tenis, los juegos de cada set
    #: (`sets`) y el set del retiro; en el baloncesto, los puntos de cada cuarto, de cada
    #: mitad y de la prorroga (`quarters`, `halves`, `over_time`).
    periods_json: Mapped[dict | None] = mapped_column(JSONB)
    #: Ultima vez que la ingesta pidio el resultado y las cuotas (core/sports_ingest.py).
    result_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    odds_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    #: Con que lista de datos se guardo su resultado (`sports_ingest.STATS_VERSION`). Uno
    #: de una version anterior lo vuelve a pedir la carga del historial, una vez.
    stats_version: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    #: La consulta que trajo su primera cuota: con cuanta anticipacion publica cada
    #: liga. Null si no ha llegado ninguna, o si ya las tenia antes de medirse.
    first_odds_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    #: NBA: cuando se pidio por ultima vez el detalle de los jugadores, y cuando llego.
    players_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    players_loaded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created_at_col()
    updated_at: Mapped[datetime] = _updated_at_col()


class SportsEventStat(Base):
    """Un dato de un lado en un periodo del partido (faltas del primer tiempo
    del local, por ejemplo). Si el proveedor no lo da, no hay fila: un dato que
    falta nunca se guarda como cero."""

    __tablename__ = "sports_event_stats"
    __table_args__ = (
        UniqueConstraint(
            "event_id", "participant_id", "period", "stat", name="uq_sports_event_stat"
        ),
        CheckConstraint("value >= 0", name="ck_sports_event_stats_value"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    event_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("sports_events.id", ondelete="CASCADE"), index=True, nullable=False
    )
    participant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("sports_participants.id"), nullable=False
    )
    period: Mapped[str] = mapped_column(
        enum_col(*SPORTS_PERIODS, name="sports_period", length=20), nullable=False
    )
    stat: Mapped[str] = mapped_column(String(40), nullable=False)
    value: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    created_at: Mapped[datetime] = created_at_col()


class SportsPlayerStat(Base):
    """Un jugador en un partido de la NBA (API-NBA). Un jugador que no jugo no
    tiene fila; un dato que el proveedor no dio va en null, nunca en cero."""

    __tablename__ = "sports_player_stats"
    __table_args__ = (
        UniqueConstraint("event_id", "player_id", name="uq_sports_player_stat"),
        CheckConstraint("side IN ('home', 'away')", name="ck_sports_player_stats_side"),
        CheckConstraint(
            "(minutes IS NULL OR minutes >= 0) AND (points IS NULL OR points >= 0)"
            " AND (rebounds IS NULL OR rebounds >= 0) AND (assists IS NULL OR assists >= 0)",
            name="ck_sports_player_stats_values",
        ),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    event_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("sports_events.id", ondelete="CASCADE"), index=True, nullable=False
    )
    player_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sports_participants.id"), index=True, nullable=False)
    side: Mapped[str] = mapped_column(String(4), nullable=False)
    minutes: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    points: Mapped[int | None] = mapped_column(SmallInteger)
    rebounds: Mapped[int | None] = mapped_column(SmallInteger)
    assists: Mapped[int | None] = mapped_column(SmallInteger)
    created_at: Mapped[datetime] = created_at_col()


class SportsOdds(Base):
    """Una cuota capturada del proveedor, con la hora en que se capturo."""

    __tablename__ = "sports_odds"
    __table_args__ = (
        CheckConstraint("odds > 1", name="ck_sports_odds_odds"),
        CheckConstraint(_SET_NUMBER_CHECK, name="ck_sports_odds_set_number"),
        CheckConstraint(_PLAYER_CHECK, name="ck_sports_odds_player"),
        Index("ix_sports_odds_event_market", "event_id", "market_key"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    event_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("sports_events.id", ondelete="CASCADE"), nullable=False
    )
    market_key: Mapped[str] = mapped_column(String(60), nullable=False)
    period: Mapped[str] = mapped_column(
        enum_col(*SPORTS_PERIODS, name="sports_period", length=20), nullable=False
    )
    set_number: Mapped[int | None] = _set_number_col()
    line: Mapped[Decimal | None] = mapped_column(_LINE)
    selection: Mapped[str] = mapped_column(String(20), nullable=False)
    bookmaker: Mapped[str] = mapped_column(String(80), nullable=False)
    odds: Mapped[Decimal] = mapped_column(_ODDS, nullable=False)
    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    #: La ultima consulta del partido en la que llego esta cuota (la ingesta no
    #: repite una que no cambio). Null = fila de antes de la columna.
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    player_id: Mapped[uuid.UUID | None] = _player_col()


class SportsMarketSnapshot(Base):
    """La estimacion y la cuota de una opcion justo antes del partido, se haya recomendado
    o no (`core/sports_snapshots.py`). Solo para medir: no la ve el cliente."""

    __tablename__ = "sports_market_snapshots"

    id: Mapped[uuid.UUID] = uuid_pk()
    event_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("sports_events.id", ondelete="CASCADE"), index=True, nullable=False
    )
    market_key: Mapped[str] = mapped_column(String(60), nullable=False)
    period: Mapped[str] = mapped_column(
        enum_col(*SPORTS_PERIODS, name="sports_period", length=20), nullable=False
    )
    set_number: Mapped[int | None] = _set_number_col()
    #: La de la opcion: en un handicap, la del visitante lleva el signo contrario.
    line: Mapped[Decimal | None] = mapped_column(_LINE)
    selection: Mapped[str] = mapped_column(String(20), nullable=False)
    player_id: Mapped[uuid.UUID | None] = _player_col()
    model_probability: Mapped[float] = mapped_column(Float, nullable=False)
    #: La de devolucion, con una linea entera.
    void_probability: Mapped[float] = mapped_column(Float, nullable=False)
    #: Sin el margen de las casas, en la misma base que `model_probability`.
    market_probability: Mapped[float] = mapped_column(Float, nullable=False)
    odds: Mapped[Decimal] = mapped_column(_ODDS, nullable=False)
    model_version: Mapped[int | None] = mapped_column(Integer)
    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class SportsMarketSetting(Base):
    """Los ajustes de un mercado, en todas las ligas (`competition_id` null) o
    en una. Un umbral null es el del motor: asi el valor por defecto vive en un
    solo sitio (`engine/sports/`) y cambiarlo no pide una migracion."""

    __tablename__ = "sports_market_settings"
    __table_args__ = (
        UniqueConstraint(
            "market_key",
            "competition_id",
            name="uq_sports_market_setting",
            postgresql_nulls_not_distinct=True,
        ),
        CheckConstraint("min_edge IS NULL OR min_edge > 0", name="ck_sports_market_min_edge"),
        CheckConstraint("max_odds IS NULL OR max_odds > 1", name="ck_sports_market_max_odds"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    market_key: Mapped[str] = mapped_column(String(60), nullable=False)
    competition_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("sports_competitions.id", ondelete="CASCADE")
    )
    enabled: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default="true", nullable=False
    )
    min_edge: Mapped[Decimal | None] = mapped_column(Numeric(5, 3))
    band_strong: Mapped[Decimal | None] = mapped_column(Numeric(5, 3))
    #: La cuota maxima que se recomienda, inclusiva.
    max_odds: Mapped[Decimal | None] = mapped_column(_ODDS)
    active_model_version: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = created_at_col()
    updated_at: Mapped[datetime] = _updated_at_col()


class SportsModelVersion(Base):
    """Una version de los parametros del modelo de un mercado, con su informe de
    backtest tal cual salio."""

    __tablename__ = "sports_model_versions"
    __table_args__ = (
        UniqueConstraint("market_key", "version", name="uq_sports_model_version"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    market_key: Mapped[str] = mapped_column(String(60), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    params_json: Mapped[dict] = mapped_column(JSONB, nullable=False)
    report_json: Mapped[dict | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = created_at_col()


class SportsRecommendation(Base):
    """Lo que emitio el motor, incluido el "No apostar": sin esas filas no se
    puede medir cuando hablo y cuando callo. Se congela al publicarse."""

    __tablename__ = "sports_recommendations"
    __table_args__ = (
        # Solo "Analizar mi apuesta" es de una cuenta; los otros dos modos son
        # de todos.
        CheckConstraint(
            "(mode = 'user_bet') = (user_id IS NOT NULL)", name="ck_sports_rec_user_bet"
        ),
        CheckConstraint("odds IS NULL OR odds > 1", name="ck_sports_rec_odds"),
        CheckConstraint("min_odds IS NULL OR min_odds > 1", name="ck_sports_rec_min_odds"),
        CheckConstraint(_SET_NUMBER_CHECK, name="ck_sports_rec_set_number"),
        CheckConstraint(_PLAYER_CHECK, name="ck_sports_rec_player"),
        CheckConstraint("(mode IN ('daily', 'live')) = (review_json IS NOT NULL)", name="ck_sports_rec_review_daily"),
        Index("ix_sports_rec_mode_published", "mode", "published_at"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    mode: Mapped[str] = mapped_column(
        enum_col(*RECOMMENDATION_MODES, name="sports_recommendation_mode", length=10),
        nullable=False,
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    event_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("sports_events.id"), index=True, nullable=False
    )
    market_key: Mapped[str] = mapped_column(String(60), nullable=False)
    period: Mapped[str] = mapped_column(
        enum_col(*SPORTS_PERIODS, name="sports_period", length=20), nullable=False
    )
    set_number: Mapped[int | None] = _set_number_col()
    line: Mapped[Decimal | None] = mapped_column(_LINE)
    selection: Mapped[str] = mapped_column(String(20), nullable=False)
    player_id: Mapped[uuid.UUID | None] = _player_col()
    #: Null cuando falta informacion para calcularla (`missing_json` dice que).
    model_probability: Mapped[float | None] = mapped_column(Float)
    market_probability: Mapped[float | None] = mapped_column(Float)
    odds: Mapped[Decimal | None] = mapped_column(_ODDS)
    odds_source: Mapped[str | None] = mapped_column(
        enum_col(*ODDS_SOURCES, name="sports_odds_source", length=10)
    )
    #: La cuota minima que justifica la recomendacion: (1 + min_edge) / p.
    min_odds: Mapped[Decimal | None] = mapped_column(_ODDS)
    edge: Mapped[float | None] = mapped_column(Float)
    band: Mapped[str] = mapped_column(
        enum_col(*SPORTS_BANDS, name="sports_signal_band", length=10), nullable=False
    )
    decision: Mapped[str] = mapped_column(
        enum_col(*SPORTS_DECISIONS, name="sports_recommendation_decision", length=10),
        nullable=False,
    )
    #: Lo que falto para analizar (sin faltas del primer tiempo, sin arbitro...).
    #: Nunca se reemplaza por un numero inventado ni por un cero.
    missing_json: Mapped[list | None] = mapped_column(JSONB(none_as_null=True))
    model_version: Mapped[int | None] = mapped_column(Integer)
    #: En la recomendacion del dia: el dia (`day`, de Bogota), los partidos
    #: y mercados revisados (`events`, `markets`) y la hora de la ultima cuota
    #: usada (`odds_captured_at`). En una en vivo, el marcador, el minuto y la fase
    #: en que se emitio. Se congela con la fila.
    review_json: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    settlement: Mapped[str] = mapped_column(
        enum_col(*SETTLEMENTS, name="sports_settlement", length=10),
        default="pending",
        server_default="pending",
        nullable=False,
    )
    published_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class SportsBankroll(Base):
    """La configuracion del capital de deportes de una cuenta, comun a la real y
    la simulada: la moneda y los limites. Es opcional, y no lleva ningun monto
    sugerido (2026-12-26). El capital inicial vive en cada etapa
    (`SportsBankrollStage`)."""

    __tablename__ = "sports_bankrolls"
    __table_args__ = (
        CheckConstraint(
            "loss_limit_cents IS NULL OR loss_limit_cents > 0",
            name="ck_sports_bankrolls_loss_limit",
        ),
        CheckConstraint(
            "max_exposure_cents IS NULL OR max_exposure_cents > 0",
            name="ck_sports_bankrolls_exposure",
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    loss_limit_cents: Mapped[int | None] = mapped_column(BigInteger)
    max_exposure_cents: Mapped[int | None] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = created_at_col()
    updated_at: Mapped[datetime] = _updated_at_col()


class SportsBankrollStage(Base):
    """Una etapa del capital: su capital inicial, sus apuestas y sus movimientos
    (2026-12-22). La real y la simulada llevan las suyas, con una sola abierta
    cada una. El saldo no se guarda: se deriva (`engine/sports/bankroll.py`)."""

    __tablename__ = "sports_bankroll_stages"
    __table_args__ = (
        UniqueConstraint("user_id", "simulated", "number", name="uq_sports_bankroll_stage_number"),
        Index(
            "uq_sports_bankroll_stage_open",
            "user_id",
            "simulated",
            unique=True,
            postgresql_where=text("closed_at IS NULL"),
        ),
        CheckConstraint("initial_cents > 0", name="ck_sports_bankroll_stages_initial"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    simulated: Mapped[bool] = mapped_column(Boolean, nullable=False)
    number: Mapped[int] = mapped_column(Integer, nullable=False)
    initial_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SportsBankrollMovement(Base):
    """Una recarga o un retiro que anota el usuario. No se edita ni se borra: se
    anula, y deja de contar."""

    __tablename__ = "sports_bankroll_movements"
    __table_args__ = (CheckConstraint("amount_cents > 0", name="ck_sports_bankroll_movements_amount"),)

    id: Mapped[uuid.UUID] = uuid_pk()
    stage_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("sports_bankroll_stages.id", ondelete="CASCADE"), index=True, nullable=False
    )
    kind: Mapped[str] = mapped_column(
        enum_col(*MOVEMENT_KINDS, name="sports_movement_kind", length=20), nullable=False
    )
    amount_cents: Mapped[int] = mapped_column(BigInteger, nullable=False)
    created_at: Mapped[datetime] = created_at_col()
    voided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SportsBet(Base):
    """Una apuesta que el usuario registra, real o simulada, con la cuota que
    el escribe."""

    __tablename__ = "sports_bets"
    __table_args__ = (
        CheckConstraint("odds > 1", name="ck_sports_bets_odds"),
        CheckConstraint("stake_cents > 0", name="ck_sports_bets_stake"),
        CheckConstraint("(stake_cents IS NULL) = (currency IS NULL)", name="ck_sports_bets_currency"),
        CheckConstraint(_SET_NUMBER_CHECK, name="ck_sports_bets_set_number"),
        CheckConstraint(_PLAYER_CHECK, name="ck_sports_bets_player"),
        CheckConstraint(
            "(status = 'pending') = (settled_at IS NULL)", name="ck_sports_bets_settled"
        ),
        CheckConstraint(
            "(corrected_at IS NULL) = (correction_reason IS NULL)",
            name="ck_sports_bets_correction",
        ),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    #: La etapa del capital en la que cuenta. Una pendiente pasa a la etapa nueva
    #: cuando se abre; una liquidada se queda en la suya. Null si se registro sin
    #: capital configurado: no cuenta en ninguna.
    stage_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("sports_bankroll_stages.id", ondelete="CASCADE"), index=True
    )
    recommendation_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("sports_recommendations.id", ondelete="SET NULL"), index=True
    )
    event_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("sports_events.id"), index=True, nullable=False
    )
    market_key: Mapped[str] = mapped_column(String(60), nullable=False)
    period: Mapped[str] = mapped_column(
        enum_col(*SPORTS_PERIODS, name="sports_period", length=20), nullable=False
    )
    set_number: Mapped[int | None] = _set_number_col()
    line: Mapped[Decimal | None] = mapped_column(_LINE)
    selection: Mapped[str] = mapped_column(String(20), nullable=False)
    player_id: Mapped[uuid.UUID | None] = _player_col()
    odds: Mapped[Decimal] = mapped_column(_ODDS, nullable=False)
    #: Opcional: sin monto cuenta para la efectividad y no para el dinero. La
    #: moneda va siempre con el.
    stake_cents: Mapped[int | None] = mapped_column(BigInteger)
    currency: Mapped[str | None] = mapped_column(String(3))
    simulated: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false", nullable=False
    )
    status: Mapped[str] = mapped_column(
        enum_col(*SETTLEMENTS, name="sports_settlement", length=10),
        default="pending",
        server_default="pending",
        nullable=False,
    )
    #: Ganancia neta de la apuesta: negativa si se perdio, 0 si se devolvio, null sin monto.
    profit_cents: Mapped[int | None] = mapped_column(BigInteger)
    settled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    corrected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    correction_reason: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at_col()


class SportsBetCorrection(Base):
    """Cada correccion de una apuesta: lo que cambio, de que valor a cual, el
    motivo y la hora (decidido por el usuario el 2026-12-11: correcciones
    auditadas). Un campo que no cambio queda en null en los dos lados; un monto
    agregado despues lleva null solo en el de antes. La
    apuesta guarda ademas la ultima (`corrected_at`, `correction_reason`)."""

    __tablename__ = "sports_bet_corrections"
    __table_args__ = (
        CheckConstraint(
            "(odds_before IS NULL) = (odds_after IS NULL)"
            " AND (stake_before_cents IS NULL OR stake_after_cents IS NOT NULL)"
            " AND (status_before IS NULL) = (status_after IS NULL)",
            name="ck_sports_bet_corrections_pairs",
        ),
        CheckConstraint(
            "odds_before IS NOT NULL OR stake_after_cents IS NOT NULL OR status_before IS NOT NULL",
            name="ck_sports_bet_corrections_something",
        ),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    #: El orden en que se hicieron: dos correcciones pueden caer en el mismo instante.
    seq: Mapped[int] = mapped_column(BigInteger, Identity(always=True), unique=True, nullable=False)
    bet_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("sports_bets.id", ondelete="CASCADE"), index=True, nullable=False
    )
    odds_before: Mapped[Decimal | None] = mapped_column(_ODDS)
    odds_after: Mapped[Decimal | None] = mapped_column(_ODDS)
    stake_before_cents: Mapped[int | None] = mapped_column(BigInteger)
    stake_after_cents: Mapped[int | None] = mapped_column(BigInteger)
    status_before: Mapped[str | None] = mapped_column(String(10))
    status_after: Mapped[str | None] = mapped_column(String(10))
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    corrected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class SportsParlayAnalysis(Base):
    """El analisis de una combinada de "Analizar mi apuesta": el veredicto y las
    cifras de la combinada entera. Las selecciones van en sus filas."""

    __tablename__ = "sports_parlay_analyses"

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    decision: Mapped[str] = mapped_column(String(10), nullable=False)
    total_odds: Mapped[Decimal] = mapped_column(_TOTAL_ODDS, nullable=False)
    #: Null si alguna seleccion no tiene estimacion.
    model_probability: Mapped[float | None] = mapped_column(Float)
    market_probability: Mapped[float | None] = mapped_column(Float)
    edge: Mapped[float | None] = mapped_column(Float)
    created_at: Mapped[datetime] = created_at_col()


class SportsParlayAnalysisLeg(Base):
    """Una seleccion de un analisis: la recomendacion `user_bet` que la evaluo."""

    __tablename__ = "sports_parlay_analysis_legs"
    __table_args__ = (
        UniqueConstraint("analysis_id", "position", name="uq_sports_parlay_analysis_leg_position"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    analysis_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("sports_parlay_analyses.id", ondelete="CASCADE"), index=True, nullable=False
    )
    position: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    recommendation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("sports_recommendations.id", ondelete="CASCADE"), index=True, nullable=False
    )


class SportsParlay(Base):
    """Una combinada que el usuario registra, real o simulada, con la cuota
    total que el escribe."""

    __tablename__ = "sports_parlays"
    __table_args__ = (
        CheckConstraint("total_odds > 1", name="ck_sports_parlays_odds"),
        CheckConstraint("stake_cents > 0", name="ck_sports_parlays_stake"),
        CheckConstraint("(stake_cents IS NULL) = (currency IS NULL)", name="ck_sports_parlays_currency"),
        CheckConstraint(
            "(status = 'pending') = (settled_at IS NULL)", name="ck_sports_parlays_settled"
        ),
        CheckConstraint(
            "(corrected_at IS NULL) = (correction_reason IS NULL)",
            name="ck_sports_parlays_correction",
        ),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    #: La etapa del capital en la que cuenta. Una pendiente pasa a la etapa nueva
    #: cuando se abre; una liquidada se queda en la suya. Null si se registro sin
    #: capital configurado: no cuenta en ninguna.
    stage_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("sports_bankroll_stages.id", ondelete="CASCADE"), index=True
    )
    analysis_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("sports_parlay_analyses.id", ondelete="SET NULL"), index=True
    )
    total_odds: Mapped[Decimal] = mapped_column(_TOTAL_ODDS, nullable=False)
    #: La cuota con la que se pago: la total entre las de las selecciones
    #: devueltas. Null hasta liquidar.
    effective_odds: Mapped[Decimal | None] = mapped_column(_TOTAL_ODDS)
    #: Opcional: sin monto cuenta para la efectividad y no para el dinero. La
    #: moneda va siempre con el.
    stake_cents: Mapped[int | None] = mapped_column(BigInteger)
    currency: Mapped[str | None] = mapped_column(String(3))
    simulated: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false", nullable=False
    )
    status: Mapped[str] = mapped_column(
        enum_col(*SETTLEMENTS, name="sports_settlement", length=10),
        default="pending",
        server_default="pending",
        nullable=False,
    )
    #: Ganancia neta: negativa si se perdio, 0 si se devolvio, null sin monto.
    profit_cents: Mapped[int | None] = mapped_column(BigInteger)
    settled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    corrected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    correction_reason: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at_col()


class SportsParlayLeg(Base):
    """Una seleccion de una combinada registrada. Copia lo que se apuesta (como
    `SportsBet`), porque la recomendacion puede borrarse."""

    __tablename__ = "sports_parlay_legs"
    __table_args__ = (
        UniqueConstraint("parlay_id", "position", name="uq_sports_parlay_leg_position"),
        UniqueConstraint("parlay_id", "event_id", name="uq_sports_parlay_leg_event"),
        CheckConstraint("odds > 1", name="ck_sports_parlay_legs_odds"),
        CheckConstraint(_SET_NUMBER_CHECK, name="ck_sports_parlay_legs_set_number"),
        CheckConstraint(_PLAYER_CHECK, name="ck_sports_parlay_legs_player"),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    parlay_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("sports_parlays.id", ondelete="CASCADE"), index=True, nullable=False
    )
    position: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    event_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("sports_events.id"), index=True, nullable=False
    )
    recommendation_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("sports_recommendations.id", ondelete="SET NULL"), index=True
    )
    market_key: Mapped[str] = mapped_column(String(60), nullable=False)
    period: Mapped[str] = mapped_column(
        enum_col(*SPORTS_PERIODS, name="sports_period", length=20), nullable=False
    )
    set_number: Mapped[int | None] = _set_number_col()
    line: Mapped[Decimal | None] = mapped_column(_LINE)
    selection: Mapped[str] = mapped_column(String(20), nullable=False)
    player_id: Mapped[uuid.UUID | None] = _player_col()
    odds: Mapped[Decimal] = mapped_column(_ODDS, nullable=False)
    status: Mapped[str] = mapped_column(
        enum_col(*SETTLEMENTS, name="sports_settlement", length=10),
        default="pending",
        server_default="pending",
        nullable=False,
    )


class SportsParlayCorrection(Base):
    """Cada correccion de una combinada, como `SportsBetCorrection`: la cuota
    total, el monto o el resultado, de que valor a cual, con motivo y hora."""

    __tablename__ = "sports_parlay_corrections"
    __table_args__ = (
        CheckConstraint(
            "(odds_before IS NULL) = (odds_after IS NULL)"
            " AND (stake_before_cents IS NULL OR stake_after_cents IS NOT NULL)"
            " AND (status_before IS NULL) = (status_after IS NULL)",
            name="ck_sports_parlay_corrections_pairs",
        ),
        CheckConstraint(
            "odds_before IS NOT NULL OR stake_after_cents IS NOT NULL OR status_before IS NOT NULL",
            name="ck_sports_parlay_corrections_something",
        ),
    )

    id: Mapped[uuid.UUID] = uuid_pk()
    #: El orden en que se hicieron: dos correcciones pueden caer en el mismo instante.
    seq: Mapped[int] = mapped_column(BigInteger, Identity(always=True), unique=True, nullable=False)
    parlay_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("sports_parlays.id", ondelete="CASCADE"), index=True, nullable=False
    )
    odds_before: Mapped[Decimal | None] = mapped_column(_TOTAL_ODDS)
    odds_after: Mapped[Decimal | None] = mapped_column(_TOTAL_ODDS)
    stake_before_cents: Mapped[int | None] = mapped_column(BigInteger)
    stake_after_cents: Mapped[int | None] = mapped_column(BigInteger)
    status_before: Mapped[str | None] = mapped_column(String(10))
    status_after: Mapped[str | None] = mapped_column(String(10))
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    corrected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
