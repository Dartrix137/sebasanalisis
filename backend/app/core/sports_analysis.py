"""Los tres modos de deportes sobre la base (Fase 6, tarea 8; §8.5).

Une lo que ya existe: el calendario, las estadisticas y las cuotas que trae la
ingesta (tarea 7), los modelos por mercado con su version de parametros
(tarea 5, `engine/sports/fitting.py`) y la evaluacion con su banda y la mejor
opcion (tarea 3, `engine/sports/evaluate.py`). El calculo vive en el motor
puro; aqui solo se lee y se guarda.

Reglas que viven aqui:

- **El dia es el de Bogota.** La recomendacion del dia mira los partidos de las
  ligas encendidas del deporte que empiezan ese dia, despues de la consulta.
- **La cuota de un mercado es el promedio de las casas**: la ultima captura de
  cada casa que trae todas las opciones del mercado y la linea, como el
  mercado de cierre del backtest (§8.5). Si ninguna las trae todas, el
  promedio de cada opcion con las casas que la traen, y entonces no se le
  puede quitar el margen. Nunca la mejor cuota: eso inflaria el `edge`.
- **El historial de la liga** son sus partidos terminados de todas las
  temporadas (misma liga del mismo proveedor), anteriores al dia del partido.
  El marcador entra como el dato del partido completo (goles, puntos, sets) y
  el resto sale de `sports_event_stats`. Un dato que falta no entra como cero.
- **Ajustes de un mercado** (`sports_market_settings`): la fila de la liga y la
  general. Un mercado esta apagado si cualquiera de las dos lo apaga. El umbral
  y las bandas son los de la liga, si no los generales, y si no los del motor.
  La version del modelo es la activa de la liga, si no la general, y si no la
  mas alta del mercado.
- **El estado de los datos de un partido** (`DataStatus`) se calcula al consultar:
  sin cuotas, con cuotas vencidas o sin historial, el partido esta "pendiente de
  analisis" y no dice "No apostar". Sin cuotas vigentes, el analisis trae la
  estimacion **preliminar** de cada mercado con su cuota minima: es la unica
  estimacion que va sin la probabilidad de la cuota, porque no hay cuota.
- **La recomendacion del dia** va aparte, en `core/sports_daily.py`.
"""

from __future__ import annotations

import json
import logging
import uuid
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from enum import Enum
from typing import Any, TypeVar
from zoneinfo import ZoneInfo

from sqlalchemy import BigInteger, ColumnElement, func, literal_column, null, or_, select
from sqlalchemy.orm import Session

from app.core.sports_fit_cache import FITS, PLAYER_FITS, LeagueFits
from app.core.sports_players import history_refs, player_games, team_boxes
from app.engine.sports.consensus import outlier_books
from app.engine.sports.evaluate import (
    DEFAULT_MAX_ODDS,
    BandThresholds,
    Evaluation,
    evaluate_selection,
)
from app.engine.sports.events import AWAY
from app.engine.sports.fitting import MISSING_MODEL, FitResult, fit_market, fit_player_market
from app.engine.sports.markets import (
    CATALOG,
    OWN_BET_ONLY,
    TEAM_BOX_MARKETS,
    MarketKind,
    MarketSpec,
    Period,
    market,
)
from app.engine.sports.models.basketball_players import PlayerGame
from app.engine.sports.models.counts import StatRow
from app.engine.sports.models.tennis import RANK
from app.engine.sports.odds import MarginMethod
from app.engine.sports.periods import with_periods
from app.engine.sports.probabilities import EventContext, probabilities
from app.engine.sports.recommendation import Policy
from app.models import (
    SportsCompetition,
    SportsEvent,
    SportsEventStat,
    SportsMarketSetting,
    SportsModelVersion,
    SportsOdds,
    SportsPlayerStat,
    SportsRecommendation,
)

logger = logging.getLogger("app.sports_analysis")

BOGOTA = ZoneInfo("America/Bogota")

#: Umbral y bandas del motor cuando ningun ajuste dice otra cosa.
DEFAULT_THRESHOLDS = BandThresholds()
#: Metodo para quitar el margen de las casas. Proporcional: el mas simple, y
#: el tramo A no eligio ninguno (no tenia cuotas).
MARGIN_METHOD = MarginMethod.proportional

#: Ventana del historial que se lee: la mas larga de los modelos (Dixon-Coles, 3 anios).
HISTORY_DAYS = 3 * 365 + 1

#: El dato del partido completo que es el marcador, por deporte.
SCORE_STAT = {"football": "goals", "basketball": "points", "tennis": "sets"}

#: Una cuota que el proveedor no confirmo en este tiempo esta vencida: antes del
#: partido no se evalua (requerimientos del cliente, "bloquear cuotas
#: vencidas"; 2026-12-18). La ingesta pide las cuotas cada 3 horas por partido
#: (`sports_ingest.ODDS_REFRESH`) y corre cada 15 minutos: 6 horas son dos
#: consultas perdidas seguidas. Se mide con la ultima consulta del partido
#: (`last_seen_at`), no con la hora de la casa: una cuota que no cambio sigue
#: vigente aunque la casa la haya puesto hace dias.
ODDS_MAX_AGE = timedelta(hours=6)

#: Cuanto se puede mover una cuota sin volver a evaluar (N5): al registrar una apuesta y
#: en la vigente del dia.
ODDS_TOLERANCE = Decimal("0.05")

#: Medias lineas entre las que se busca la mas pareja de un analisis preliminar.
_MAX_HALF_LINE = 400
_MAX_HALF_HANDICAP = 60

#: Decimales de una cuota en la base (`Numeric(8, 3)`).
_ODDS_QUANTUM = Decimal("0.001")


def local_day(now: datetime) -> date:
    return now.astimezone(BOGOTA).date()


def day_bounds(day: date) -> tuple[datetime, datetime]:
    """El comienzo y el fin (exclusivo) de un dia de Bogota, en UTC."""
    start = datetime.combine(day, time.min, tzinfo=BOGOTA)
    return start.astimezone(UTC), (start + timedelta(days=1)).astimezone(UTC)


#: Lo que no entra en la recomendacion del dia y sigue en los otros dos modos, por
#: (mercado, tramo, lado): las series del tramo A en que el modelo describio peor que el
#: promedio de la liga. "Ambos marcan", decidido el 2026-12-24; las otras cuatro, el
#: 2026-12-26 (PLATAFORMA_COMPLETA.md 8.5). Los tiros salen por otra razon, decidida ese
#: mismo dia: sus cuotas son de una sola casa, sin otra que descubra una linea equivocada, y
#: el modelo exagera cuando se aparta del promedio.
DAILY_EXCLUDED: frozenset[tuple[str, Period, str | None]] = frozenset({
    ("football.both_score", Period.full, None),
    ("football.goals", Period.first_half, None),
    ("football.goals", Period.second_half, None),
    ("football.team_goals", Period.first_half, "away"),
    ("football.corners", Period.full, None),
    ("football.shots", Period.full, None),
    ("football.shots_on_target", Period.full, None),
})  # fmt: skip


class DataStatus(str, Enum):
    """Con que cuenta un partido por jugar. Se calcula, nunca se guarda."""

    ready = "ready"
    #: Todavia no hay cuotas.
    pending_odds = "pending_odds"
    #: Hay cuotas, y ningun mercado con historial suficiente.
    pending_stats = "pending_stats"
    #: La ultima consulta que trajo cuotas es mas vieja que `ODDS_MAX_AGE`.
    stale_odds = "stale_odds"


class OddsState(str, Enum):
    """Por que un partido no tiene cuotas vigentes (revision final del cliente, p. 16)."""

    #: Todavia no se piden: el partido esta lejos.
    pending = "pending"
    #: Vencieron, y la ingesta las esta renovando.
    updating = "updating"
    #: Se pidieron y no llegaron, o el proveedor no responde.
    unavailable = "unavailable"


def odds_state(
    status: DataStatus, checked_at: datetime | None, last_seen: datetime | None, *, running: bool
) -> OddsState | None:
    """`running`: si la ingesta esta trayendo cuotas de ese deporte (`sports_sync.odds_running`).

    "Actualizando" solo si es cierto: una cuota vencida que se volvio a pedir y no llego
    ya no la dan las casas."""
    if status is DataStatus.pending_odds:
        return OddsState.pending if checked_at is None else OddsState.unavailable
    if status is not DataStatus.stale_odds:
        return None
    asked_again = checked_at is not None and last_seen is not None and checked_at > last_seen
    return OddsState.updating if running and not asked_again else OddsState.unavailable


def last_odds(db: Session, event_ids: Sequence[uuid.UUID], now: datetime) -> dict[uuid.UUID, datetime | None]:
    """La ultima consulta que trajo cuotas de cada partido. Sin cuotas, no esta."""
    return {
        event_id: last
        for event_id, last in db.execute(
            select(SportsOdds.event_id, func.max(SportsOdds.last_seen_at))
            .where(SportsOdds.event_id.in_(event_ids), SportsOdds.captured_at <= now)
            .group_by(SportsOdds.event_id)
        ).tuples()
    }


def status_of(seen: Mapping[uuid.UUID, datetime | None], event_id: uuid.UUID, now: datetime) -> DataStatus:
    """El estado de las cuotas de un partido con lo que dio `last_odds`, sin ajustar ningun
    modelo: por eso no distingue `pending_stats`."""
    if event_id not in seen:
        return DataStatus.pending_odds
    last = seen[event_id]
    return DataStatus.stale_odds if last is not None and now - last > ODDS_MAX_AGE else DataStatus.ready


def odds_status(db: Session, event_ids: Sequence[uuid.UUID], now: datetime) -> dict[uuid.UUID, DataStatus]:
    seen = last_odds(db, event_ids, now)
    return {event_id: status_of(seen, event_id, now) for event_id in event_ids}


def _row_hash(table: str) -> ColumnElement[int]:
    """Un hash de la fila entera de `table` (un nombre de tabla nuestro, nunca un dato de fuera)."""
    return func.hashtextextended(literal_column(f"{table}::text"), 0, type_=BigInteger)


def _day(event: SportsEvent) -> date:
    """El dia (UTC) hasta el que se mira el historial de un partido."""
    return event.starts_at.astimezone(UTC).date()


def _float(value: int | None) -> float | None:
    return None if value is None else float(value)


def _decimal(value: float | None) -> Decimal | None:
    return None if value is None else Decimal(str(value)).quantize(_ODDS_QUANTUM)


@dataclass(frozen=True)
class MarketConfig:
    enabled: bool
    #: Con la cuota maxima del mercado, que solo aplica la recomendacion del dia.
    policy: Policy
    thresholds: BandThresholds
    version: int | None
    params: dict[str, Any] | None


@dataclass(frozen=True)
class OddsGroup:
    """Las cuotas de las opciones de un mercado, tramo y linea (y lado, en los
    mercados por lado), promediadas entre casas. En un handicap, `line` es la
    del local, y cada opcion se evalua con la suya (`to_home_line`)."""

    market_key: str
    period: Period
    set_number: int | None
    line: float | None
    side: str | None
    odds: dict[str, float]
    captured_at: datetime
    #: Mercados de jugador: el jugador (`sports_participants.id`).
    player_id: uuid.UUID | None = None
    #: Cuantas casas entran en el promedio de cada opcion.
    bookmakers: dict[str, int] = field(default_factory=dict)


@dataclass(frozen=True)
class Analyzed:
    evaluation: Evaluation
    set_number: int | None
    model_version: int | None
    player_id: uuid.UUID | None = None
    #: Las casas promediadas; null con la cuota del usuario.
    bookmakers: int | None = None
    #: Con cuantos partidos anteriores se ajusto el modelo; null si no se ajusto.
    history_matches: int | None = None


@dataclass(frozen=True)
class Preliminary:
    """La estimacion de una opcion sin cuotas."""

    market_key: str
    period: Period
    set_number: int | None
    line: float | None
    selection: str
    probability: float
    model_version: int | None


@dataclass
class EventAnalysis:
    analyzed: list[Analyzed] = field(default_factory=list)
    #: Mercados (con su tramo, linea y lado) que se revisaron.
    markets: int = 0
    odds_captured_at: datetime | None = None
    #: La ultima consulta de cuotas del partido, si es mas vieja que
    #: `ODDS_MAX_AGE`: entonces no se evaluo ninguna. Null si estan vigentes.
    odds_stale_since: datetime | None = None
    #: Si el partido tiene cuotas guardadas, vigentes o no.
    has_odds: bool = False

    @property
    def status(self) -> DataStatus:
        if not self.has_odds:
            return DataStatus.pending_odds
        if self.odds_stale_since is not None:
            return DataStatus.stale_odds
        if self.analyzed and all(a.evaluation.missing for a in self.analyzed):
            return DataStatus.pending_stats
        return DataStatus.ready


_Line = TypeVar("_Line", float | None, Decimal | None)


def market_side(spec: MarketSpec, selection: str) -> str | None:
    if spec.kind is MarketKind.team_total:
        return selection.split("_", 1)[0]
    return None


def to_home_line(spec: MarketSpec, selection: str, line: _Line) -> _Line:
    """La linea con el signo del local. En un handicap cada opcion llega con la
    suya ("visitante +2,5" es "local -2,5"); el modelo la recibe del local. Es
    su propia inversa: de la linea del local saca la de la opcion."""
    if spec.kind is MarketKind.handicap and selection == AWAY and line is not None:
        return -line
    return line


def _group_selections(spec: MarketSpec, side: str | None) -> tuple[str, ...]:
    if side is None:
        return spec.selections
    return tuple(s for s in spec.selections if s.startswith(f"{side}_"))


class Analyzer:
    """Analiza partidos con lo que hay en la base a la hora `now`.

    El historial y los modelos ajustados de cada liga se reutilizan entre
    partidos y entre peticiones mientras el historial no cambie
    (`core/sports_fit_cache.py`): ajustar la NBA entera tarda segundos.
    """

    def __init__(self, db: Session, now: datetime) -> None:
        self.db = db
        self.now = now
        self._leagues: dict[tuple[str, str, str, date, bool], LeagueFits] = {}
        self._configs: dict[tuple[uuid.UUID, str], MarketConfig] = {}
        #: La ultima consulta de cuotas de cada partido que paso por `odds_groups`.
        self._odds_fetched: dict[uuid.UUID, datetime] = {}

    # ---------- Ajustes y version del modelo ----------

    def config(self, comp: SportsCompetition, market_key: str) -> MarketConfig:
        key = (comp.id, market_key)
        if key in self._configs:
            return self._configs[key]
        rows = self.db.execute(
            select(SportsMarketSetting).where(
                SportsMarketSetting.market_key == market_key,
                or_(SportsMarketSetting.competition_id == comp.id, SportsMarketSetting.competition_id.is_(None)),
            )
        ).scalars()
        league = general = None
        for row in rows:
            if row.competition_id is None:
                general = row
            else:
                league = row
        ordered = [r for r in (league, general) if r is not None]

        def pick(attr: str) -> Any:
            for r in ordered:
                value = getattr(r, attr)
                if value is not None:
                    return value
            return None

        min_edge = float(pick("min_edge") or DEFAULT_THRESHOLDS.medium)
        strong = max(float(pick("band_strong") or DEFAULT_THRESHOLDS.strong), min_edge)
        version = pick("active_model_version")
        if version is None:
            version = self.db.scalar(
                select(func.max(SportsModelVersion.version)).where(SportsModelVersion.market_key == market_key)
            )
        params = None
        if version is not None:
            params = self.db.scalar(
                select(SportsModelVersion.params_json).where(
                    SportsModelVersion.market_key == market_key, SportsModelVersion.version == version
                )
            )
            if params is None:
                logger.error("Deportes: %s no tiene la version %s del modelo", market_key, version)
                version = None
        cfg = MarketConfig(
            enabled=all(r.enabled for r in ordered),
            policy=Policy(min_edge, MARGIN_METHOD, float(pick("max_odds") or DEFAULT_MAX_ODDS)),
            thresholds=BandThresholds(min_edge, strong),
            version=version,
            params=params,
        )
        self._configs[key] = cfg
        return cfg

    # ---------- Historial de la liga ----------

    def _history_filter(self, comp: SportsCompetition, as_of: date) -> tuple[ColumnElement[bool], ...]:
        """Los partidos terminados de la liga anteriores a `as_of`, en la ventana."""
        until = datetime.combine(as_of, time.min, tzinfo=UTC)
        return (
            SportsCompetition.sport == comp.sport,
            SportsCompetition.provider == comp.provider,
            # La NBA y la NBA Cup comparten historial (`sports_players.history_refs`).
            SportsCompetition.provider_ref.in_(history_refs(comp)),
            SportsEvent.status == "finished",
            SportsEvent.starts_at < until,
            SportsEvent.starts_at >= until - timedelta(days=HISTORY_DAYS),
        )

    def _league(self, comp: SportsCompetition, as_of: date, *, players: bool) -> LeagueFits:
        """Lo guardado en memoria del historial de la liga tal como esta ahora en la base.

        La clave lleva la huella del contenido (la suma de un hash de cada fila), que
        se calcula una vez por peticion: un partido nuevo o un dato corregido la cambia.
        """
        table = SportsPlayerStat if players else SportsEventStat
        key = (comp.sport, comp.provider, ",".join(history_refs(comp)), as_of, players)
        if key not in self._leagues:
            where = self._history_filter(comp, as_of)
            events = self.db.execute(
                select(func.count(), func.sum(_row_hash("sports_events")))
                .select_from(SportsEvent)
                .join(SportsCompetition, SportsCompetition.id == SportsEvent.competition_id)
                .where(*where)
            ).one()
            stats = self.db.execute(
                select(func.count(), func.sum(_row_hash(table.__tablename__)))
                .select_from(table)
                .join(SportsEvent, SportsEvent.id == table.event_id)
                .join(SportsCompetition, SportsCompetition.id == SportsEvent.competition_id)
                .where(*where)
            ).one()
            self._leagues[key] = (PLAYER_FITS if players else FITS).get((*key, *events, *stats))
        return self._leagues[key]

    def history(self, comp: SportsCompetition, as_of: date) -> list[StatRow]:
        league = self._league(comp, as_of, players=False)
        if league.rows is None:
            league.rows = self._read_history(comp, as_of)
        return league.rows

    def _read_history(self, comp: SportsCompetition, as_of: date) -> list[StatRow]:
        where = self._history_filter(comp, as_of)
        # Columnas y no objetos del ORM: son decenas de miles de filas.
        events = self.db.execute(
            select(
                SportsEvent.id, SportsEvent.starts_at, SportsEvent.home_id, SportsEvent.away_id,
                SportsEvent.referee_name, SportsEvent.surface, SportsEvent.home_score, SportsEvent.away_score,
                SportsEvent.home_rank, SportsEvent.away_rank, SportsCompetition.season,
                # Las mitades y los cuartos. En el tenis son los sets, y sus modelos no los leen.
                (SportsEvent.periods_json if comp.sport == "basketball" else null()).label("periods"),
            )
            .join(SportsCompetition, SportsCompetition.id == SportsEvent.competition_id)
            .where(*where)
        ).all()  # fmt: skip
        sides = {ev.id: (ev.home_id, ev.away_id) for ev in events}
        stats: dict[uuid.UUID, dict[tuple[Period, str], list[float | None]]] = defaultdict(dict)
        rows = self.db.execute(
            select(
                SportsEventStat.event_id, SportsEventStat.participant_id, SportsEventStat.period,
                SportsEventStat.stat, SportsEventStat.value,
            )
            .join(SportsEvent, SportsEvent.id == SportsEventStat.event_id)
            .join(SportsCompetition, SportsCompetition.id == SportsEvent.competition_id)
            .where(*where)
        )  # fmt: skip
        for event_id, participant_id, period, stat, value in rows:
            # Un partido que llego entre las dos lecturas: entra en la proxima consulta.
            pair_ids = sides.get(event_id)
            if pair_ids is None or participant_id not in pair_ids:
                continue
            pair = stats[event_id].setdefault((Period(period), stat), [None, None])
            pair[pair_ids.index(participant_id)] = float(value)
        score_stat = SCORE_STAT[comp.sport]
        out: list[StatRow] = []
        for ev in events:
            data: dict[tuple[Period, str], tuple[float | None, float | None]] = {
                k: (v[0], v[1]) for k, v in stats[ev.id].items()
            }
            if ev.home_score is not None and ev.away_score is not None:
                data[(Period.full, score_stat)] = (float(ev.home_score), float(ev.away_score))
            if ev.home_rank is not None or ev.away_rank is not None:
                data[(Period.full, RANK)] = (_float(ev.home_rank), _float(ev.away_rank))
            out.append(
                StatRow(
                    str(ev.id), comp.provider_ref, ev.season, ev.starts_at.astimezone(UTC).date(),
                    str(ev.home_id), str(ev.away_id), ev.referee_name, with_periods(data, ev.periods),
                    surface=ev.surface,
                )  # fmt: skip
            )
        return out

    def player_history(self, comp: SportsCompetition, as_of: date) -> list[PlayerGame]:
        """El detalle de los jugadores de la familia de la liga (NBA y copa), en la ventana."""
        league = self._league(comp, as_of, players=True)
        if league.players is None:
            league.players = player_games(self.db, comp, as_of, HISTORY_DAYS)
        return league.players

    def team_box_history(self, comp: SportsCompetition, as_of: date) -> list[StatRow]:
        """Los rebotes y las asistencias de cada equipo, de los partidos con el detalle de sus
        jugadores. Va con la huella del detalle, no con la de las estadisticas."""
        league = self._league(comp, as_of, players=True)
        if league.rows is None:
            boxes = team_boxes(self.db, *self._history_filter(comp, as_of))
            league.rows = [
                replace(row, stats={(Period.full, stat): pair for stat, pair in boxes[uuid.UUID(row.event_id)].items()})
                for row in self.history(comp, as_of)
                if uuid.UUID(row.event_id) in boxes
            ]
        return league.rows

    def fit(self, comp: SportsCompetition, spec: MarketSpec, period: Period, cfg: MarketConfig, as_of: date) -> FitResult:
        players = spec.kind is MarketKind.player_total
        team_box = spec.key in TEAM_BOX_MARKETS
        fits = self._league(comp, as_of, players=players or team_box).fits
        # Lo que decide el ajuste es el dato, el tramo y los parametros de ese tramo, no
        # el mercado ni el numero de version: los cinco mercados de goles del futbol
        # comparten uno solo.
        params = cfg.params or {}
        used = [cfg.params is None, (params.get("by_period") or {}).get(period.value), params.get("min_history")]
        key = (comp.provider_ref, spec.stat, period.value, json.dumps(used, sort_keys=True))
        if key not in fits:
            if players:
                fits[key] = fit_player_market(spec, cfg.params, self.player_history(comp, as_of), as_of)
            else:
                history = self.team_box_history(comp, as_of) if team_box else self.history(comp, as_of)
                fits[key] = fit_market(spec, period, cfg.params, history, as_of)
        return fits[key]

    # ---------- Cuotas ----------

    def odds_groups(self, event: SportsEvent, sport: str) -> list[OddsGroup]:
        rows = self.db.execute(
            select(SportsOdds)
            .where(SportsOdds.event_id == event.id, SportsOdds.captured_at <= self.now)
            .order_by(SportsOdds.captured_at)
        ).scalars()
        # La ultima captura de cada casa, por (mercado, tramo, set, linea, opcion).
        latest: dict[tuple[str, str, int | None, Decimal | None, str, str, uuid.UUID | None], SportsOdds] = {}
        for o in rows:
            latest[(o.market_key, o.period, o.set_number, o.line, o.selection, o.bookmaker, o.player_id)] = o
        # Solo lo que llego en la ultima consulta del partido: una cuota que la
        # casa retiro conserva su fila, pero ya no se marca vista
        # (`sports_ingest._ingest_odds`). Las filas de antes de la columna
        # (`last_seen_at` null) se usan como antes.
        seen = [o.last_seen_at for o in latest.values() if o.last_seen_at is not None]
        if seen:
            last_fetch = max(seen)
            self._odds_fetched[event.id] = last_fetch
            latest = {k: o for k, o in latest.items() if o.last_seen_at == last_fetch}

        groups: dict[
            tuple[str, str, int | None, Decimal | None, str | None, uuid.UUID | None], dict[str, dict[str, SportsOdds]]
        ] = defaultdict(lambda: defaultdict(dict))
        for (key, period, set_number, line, selection, book, player_id), o in latest.items():
            spec = CATALOG.get(key)
            if spec is None or spec.sport.value != sport or selection not in spec.selections:
                continue
            if Period(period) not in spec.periods:
                continue
            home_line = to_home_line(spec, selection, line)
            groups[(key, period, set_number, home_line, market_side(spec, selection), player_id)][book][selection] = o

        outliers = self._outliers(groups)
        out: list[OddsGroup] = []
        for (key, period, set_number, line, side, player_id), books in groups.items():
            wanted = _group_selections(market(key), side)
            for book in outliers.get((key, period, side, player_id), ()):
                books.pop(book, None)
            if not books:
                continue
            complete = [b for b in books.values() if all(s in b for s in wanted)]
            used: dict[str, list[SportsOdds]] = defaultdict(list)
            for b in complete or list(books.values()):
                for s, o in b.items():
                    used[s].append(o)
            odds = {s: round(sum(float(o.odds) for o in os) / len(os), 3) for s, os in used.items()}
            captured = max(o.captured_at for os in used.values() for o in os)
            out.append(
                OddsGroup(
                    key, Period(period), set_number, None if line is None else float(line), side, odds, captured,
                    player_id, {s: len(os) for s, os in used.items()},
                )  # fmt: skip
            )
        out.sort(
            key=lambda g: (g.market_key, g.period.value, g.set_number or 0, str(g.player_id or ""), g.line or 0.0, g.side or "")
        )
        return out

    @staticmethod
    def _outliers(
        groups: Mapping[
            tuple[str, str, int | None, Decimal | None, str | None, uuid.UUID | None], Mapping[str, Mapping[str, SportsOdds]]
        ],
    ) -> dict[tuple[str, str, str | None, uuid.UUID | None], frozenset[str]]:
        """Las casas cuya linea de un total, o del handicap asiatico, no concuerda con las
        demas, por mercado, tramo y lado. En el handicap descubre sobre todo un signo al reves.

        Sin esto, una linea mal publicada forma su propio grupo y sale primera
        (`engine/sports/consensus.py`)."""
        quotes: dict[tuple[str, str, str | None, uuid.UUID | None], dict[str, dict[float, tuple[float, float]]]] = {}
        for (key, period, _set, line, side, player_id), books in groups.items():
            wanted = _group_selections(market(key), side)
            if line is None or not (wanted[0].endswith("over") or key == "football.handicap"):
                continue
            by_book = quotes.setdefault((key, period, side, player_id), {})
            for book, options in books.items():
                if all(s in options for s in wanted):
                    over, under = (float(options[s].odds) for s in wanted)
                    by_book.setdefault(book, {})[float(line)] = (over, under)
        out = {k: outlier_books(v) for k, v in quotes.items()}
        for (key, period, *_), bad in out.items():
            if bad:
                logger.info("Deportes: %s (%s), casas que no concuerdan con las demas: %s", key, period, sorted(bad))
        return out

    # ---------- Modos ----------

    def _probabilities(
        self,
        comp: SportsCompetition,
        event: SportsEvent,
        spec: MarketSpec,
        period: Period,
        line: float | None,
        side: str | None,
        cfg: MarketConfig,
        set_number: int | None = None,
        player_id: uuid.UUID | None = None,
    ) -> tuple[dict[str, float] | None, tuple[str, ...]]:
        try:
            fit = self.fit(comp, spec, period, cfg, _day(event))
        except (ValueError, TypeError) as exc:
            # Parametros guardados que no arman un modelo: un error de datos
            # del admin, no del partido. El mercado dice que falta el modelo.
            logger.error("Deportes: version %s de %s no sirve: %s", cfg.version, spec.key, exc)
            return None, (MISSING_MODEL,)
        if fit.fitted is None:
            assert fit.missing is not None
            return None, (fit.missing,)
        ctx = EventContext(
            str(event.home_id), str(event.away_id), event.referee_name, {(spec.key, period): fit.fitted},
            surface=event.surface, best_of=event.best_of, player=None if player_id is None else str(player_id),
            ranks=(_float(event.home_rank), _float(event.away_rank)),
        )  # fmt: skip
        try:
            probs = probabilities(spec, period, line, ctx, side=side, set_number=set_number)
        except TypeError as exc:
            # El modelo de la version no es del tipo de ese mercado.
            logger.error("Deportes: version %s de %s no sirve: %s", cfg.version, spec.key, exc)
            return None, (MISSING_MODEL,)
        return probs, tuple(ctx.missing)

    def analyze(self, event: SportsEvent, comp: SportsCompetition, *, for_daily: bool = False) -> EventAnalysis:
        """Todas las opciones con cuota de un partido, de los mercados encendidos. Los
        tramos sin medir (`OWN_BET_ONLY`) no van: esperan la cuota del usuario.

        `for_daily`: con los criterios propios de la recomendacion del dia, que son la
        cuota maxima del mercado y las series que no entran (`DAILY_EXCLUDED`)."""
        result = EventAnalysis()
        groups = self.odds_groups(event, comp.sport)
        result.has_odds = bool(groups)
        # Antes del partido no se evalua una cuota vencida (`ODDS_MAX_AGE`). Las
        # filas de antes de `last_seen_at` no tienen consulta y no se miden. El
        # modo en vivo no pasa por aqui: parte a proposito de las cuotas de
        # antes del partido (`sports_live`).
        fetched = self._odds_fetched.get(event.id)
        if groups and fetched is not None and self.now - fetched > ODDS_MAX_AGE:
            result.odds_stale_since = fetched
            return result
        for group in groups:
            spec = market(group.market_key)
            if (spec.key, group.period) in OWN_BET_ONLY:
                continue
            cfg = self.config(comp, spec.key)
            if not cfg.enabled or (for_daily and (spec.key, group.period, group.side) in DAILY_EXCLUDED):
                continue
            policy = cfg.policy if for_daily else replace(cfg.policy, max_odds=None)
            try:
                probs, missing = self._probabilities(
                    comp, event, spec, group.period, group.line, group.side, cfg, group.set_number, group.player_id
                )
                evaluations = [
                    evaluate_selection(
                        probs, group.odds, selection, policy, cfg.thresholds, missing,
                        market_key=spec.key, period=group.period, line=to_home_line(spec, selection, group.line),
                        winners=spec.winners,
                    )  # fmt: skip
                    for selection in _group_selections(spec, group.side)
                    if selection in group.odds
                ]
            except ValueError as exc:
                # Un dato del proveedor que el motor no acepta (una cuota <= 1, una
                # linea de cuarto en un mercado que no las tiene): ese mercado no se evalua.
                logger.warning("Deportes: %s de %s no se evalua: %s", spec.key, event.id, exc)
                continue
            result.markets += 1
            matches = None if probs is None else self.fit(comp, spec, group.period, cfg, _day(event)).matches
            result.analyzed += [
                Analyzed(e, group.set_number, cfg.version, group.player_id, group.bookmakers[e.selection], matches)
                for e in evaluations
            ]
            if result.odds_captured_at is None or group.captured_at > result.odds_captured_at:
                result.odds_captured_at = group.captured_at
        return result

    def preliminary(self, event: SportsEvent, comp: SportsCompetition) -> list[Preliminary]:
        """Sin cuotas: la estimacion de cada mercado encendido con historial suficiente.

        Con linea se usa la media linea mas pareja segun el modelo. Los mercados de
        jugador no entran: sin cuotas no se sabe a que jugadores les abren linea. Lo de
        un set va solo con el primero, que siempre se juega.
        """
        out: list[Preliminary] = []
        for spec in CATALOG.values():
            if spec.sport.value != comp.sport or spec.kind is MarketKind.player_total:
                continue
            cfg = self.config(comp, spec.key)
            if not cfg.enabled:
                continue
            for period in spec.periods:
                if (spec.key, period) in OWN_BET_ONLY:
                    continue
                set_number = 1 if period is Period.set else None
                for side in ("home", "away") if spec.kind is MarketKind.team_total else (None,):
                    found = self._even_line(comp, event, spec, period, side, cfg, set_number)
                    if found is None:
                        continue
                    line, probs = found
                    out += [
                        Preliminary(
                            spec.key, period, set_number, to_home_line(spec, selection, line), selection, probs[selection],
                            cfg.version,
                        )  # fmt: skip
                        for selection in _group_selections(spec, side)
                        if 0.0 < probs.get(selection, 0.0) <= 1.0
                    ]
        return out

    def _even_line(
        self,
        comp: SportsCompetition,
        event: SportsEvent,
        spec: MarketSpec,
        period: Period,
        side: str | None,
        cfg: MarketConfig,
        set_number: int | None,
    ) -> tuple[float | None, dict[str, float]] | None:
        """La media linea donde la primera opcion queda mas cerca del 50 %, con sus
        probabilidades; sin linea, las del mercado. None si no se puede estimar."""
        first = _group_selections(spec, side)[0]

        def estimate(line: float | None) -> dict[str, float] | None:
            try:
                return self._probabilities(comp, event, spec, period, line, side, cfg, set_number)[0]
            except ValueError:
                return None

        if not spec.needs_line:
            probs = estimate(None)
            return None if probs is None else (None, probs)
        # La probabilidad baja con la linea en un total ("mas de") y sube en un
        # handicap (la linea se le suma al local): se busca por mitades el cruce.
        handicap = spec.kind is MarketKind.handicap
        low, high = (-_MAX_HALF_HANDICAP, _MAX_HALF_HANDICAP) if handicap else (0, _MAX_HALF_LINE)
        found: dict[float, dict[str, float]] = {}
        while low <= high:
            middle = (low + high) // 2
            line = middle + 0.5
            probs = estimate(line)
            if probs is None:
                return None
            found[line] = probs
            if (probs[first] > 0.5) != handicap:
                low = middle + 1
            else:
                high = middle - 1
        return min(found.items(), key=lambda pair: (abs(pair[1][first] - 0.5), pair[0]))

    def evaluate_user(
        self,
        event: SportsEvent,
        comp: SportsCompetition,
        spec: MarketSpec,
        period: Period,
        line: float | None,
        selection: str,
        odds: float,
        set_number: int | None = None,
        player_id: uuid.UUID | None = None,
    ) -> Analyzed:
        """"Analizar mi apuesta": la opcion y la cuota del usuario, con su linea."""
        cfg = self.config(comp, spec.key)
        probs, missing = self._probabilities(
            comp, event, spec, period, to_home_line(spec, selection, line), market_side(spec, selection), cfg, set_number,
            player_id,
        )  # fmt: skip
        evaluation = evaluate_selection(
            probs, {selection: odds}, selection, replace(cfg.policy, max_odds=None), cfg.thresholds, missing,
            market_key=spec.key, period=period, line=line, winners=spec.winners,
        )  # fmt: skip
        matches = None if probs is None else self.fit(comp, spec, period, cfg, _day(event)).matches
        return Analyzed(evaluation, set_number, cfg.version, player_id, None, matches)


# ---------- Filas de sports_recommendations ----------


def recommendation_row(
    analyzed: Analyzed,
    event_id: uuid.UUID,
    *,
    mode: str,
    odds_source: str,
    user_id: uuid.UUID | None = None,
    review: dict[str, Any] | None = None,
    line: Decimal | None = None,
) -> SportsRecommendation:
    e = analyzed.evaluation
    if review is not None:
        review = {**review, "bookmakers": analyzed.bookmakers, "history_matches": analyzed.history_matches}
    return SportsRecommendation(
        mode=mode,
        user_id=user_id,
        event_id=event_id,
        market_key=e.market_key,
        period=e.period.value,
        set_number=analyzed.set_number,
        line=line if line is not None else (None if e.line is None else Decimal(str(e.line))),
        selection=e.selection,
        player_id=analyzed.player_id,
        model_probability=e.model_probability,
        market_probability=e.market_probability,
        odds=_decimal(e.odds),
        odds_source=odds_source if e.odds is not None else None,
        min_odds=_decimal(e.min_odds),
        edge=e.edge,
        band=e.band.value,
        decision=e.decision.value,
        missing_json=list(e.missing) or None,
        model_version=analyzed.model_version,
        review_json=review,
    )
