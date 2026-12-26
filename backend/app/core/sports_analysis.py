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
- **La recomendacion del dia se publica a una hora fija** (`daily_opens_at`), desde
  el job (`core/sports_daily.py`). Si a los `DAILY_FALLBACK` el job no la ha
  revisado, la publica la primera consulta.
- **Se congela al publicarse**: se guarda la fila (`mode='daily'`), con un candado de
  Postgres para que dos consultas a la vez no publiquen dos, y las siguientes
  la leen. Si ninguna opcion llega al umbral, se guarda el "No apostar" con el
  mejor candidato (sin esa fila no se mide cuando callo), y el cliente no ve
  ninguna recomendacion. Si no hubo nada que evaluar con numeros (sin cuotas
  todavia, o sin modelo), no se guarda nada y la siguiente consulta vuelve a
  revisar.
"""

from __future__ import annotations

import json
import logging
import uuid
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from enum import Enum
from typing import Any, Literal, TypeVar
from zoneinfo import ZoneInfo

from sqlalchemy import BigInteger, ColumnElement, func, literal_column, or_, select
from sqlalchemy.orm import Session

from app.core import sports_sync
from app.core.config import get_settings
from app.core.sports_fit_cache import FITS, PLAYER_FITS, LeagueFits
from app.core.sports_players import history_refs, player_games
from app.engine.sports.evaluate import (
    DEFAULT_MAX_ODDS,
    VOID,
    BandThresholds,
    Evaluation,
    best_of,
    closest_of,
    evaluate_selection,
    fair_odds,
    min_odds,
    round_up_odds,
)
from app.engine.sports.events import AWAY
from app.engine.sports.fitting import MISSING_MODEL, FitResult, fit_market, fit_player_market
from app.engine.sports.markets import CATALOG, MarketKind, MarketSpec, Period, market
from app.engine.sports.models.basketball_players import PlayerGame
from app.engine.sports.models.counts import StatRow
from app.engine.sports.models.tennis import RANK
from app.engine.sports.odds import MarginMethod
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

#: Lo que se espera al job despues de la hora de publicacion de la del dia.
DAILY_FALLBACK = timedelta(minutes=30)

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


def daily_opens_at(day: date) -> datetime:
    """La hora de publicacion de la recomendacion de ese dia, en UTC."""
    return datetime.combine(day, time(get_settings().sports_daily_hour), tzinfo=BOGOTA).astimezone(UTC)


#: Los mercados que no entran en la recomendacion del dia y siguen en los otros dos modos.
#: "Ambos marcan" (decidido el 2026-12-24): su prueba lo desaconseja, con el modelo peor que
#: el promedio de la liga en partidos nuevos.
DAILY_EXCLUDED = frozenset({"football.both_score"})


class DataStatus(str, Enum):
    """Con que cuenta un partido por jugar. Se calcula, nunca se guarda."""

    ready = "ready"
    #: Todavia no hay cuotas.
    pending_odds = "pending_odds"
    #: Hay cuotas, y ningun mercado con historial suficiente.
    pending_stats = "pending_stats"
    #: La ultima consulta que trajo cuotas es mas vieja que `ODDS_MAX_AGE`.
    stale_odds = "stale_odds"


def odds_status(db: Session, event_ids: Sequence[uuid.UUID], now: datetime) -> dict[uuid.UUID, DataStatus]:
    """El estado de las cuotas de varios partidos, sin ajustar ningun modelo: por eso
    no distingue `pending_stats`."""
    seen = {
        event_id: last
        for event_id, last in db.execute(
            select(SportsOdds.event_id, func.max(SportsOdds.last_seen_at))
            .where(SportsOdds.event_id.in_(event_ids), SportsOdds.captured_at <= now)
            .group_by(SportsOdds.event_id)
        ).tuples()
    }

    def of(event_id: uuid.UUID) -> DataStatus:
        if event_id not in seen:
            return DataStatus.pending_odds
        last = seen[event_id]
        return DataStatus.stale_odds if last is not None and now - last > ODDS_MAX_AGE else DataStatus.ready

    return {event_id: of(event_id) for event_id in event_ids}


def _row_hash(table: str) -> ColumnElement[int]:
    """Un hash de la fila entera de `table` (un nombre de tabla nuestro, nunca un dato de fuera)."""
    return func.hashtextextended(literal_column(f"{table}::text"), 0, type_=BigInteger)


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


@dataclass(frozen=True)
class Analyzed:
    evaluation: Evaluation
    set_number: int | None
    model_version: int | None
    player_id: uuid.UUID | None = None


@dataclass(frozen=True)
class Preliminary:
    """La estimacion de una opcion sin cuotas, y desde que cuota se recomendaria."""

    market_key: str
    period: Period
    set_number: int | None
    line: float | None
    selection: str
    probability: float
    min_odds: float
    fair_odds: float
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
                    str(ev.home_id), str(ev.away_id), ev.referee_name, data, surface=ev.surface,
                )  # fmt: skip
            )
        return out

    def player_history(self, comp: SportsCompetition, as_of: date) -> list[PlayerGame]:
        """El detalle de los jugadores de la familia de la liga (NBA y copa), en la ventana."""
        league = self._league(comp, as_of, players=True)
        if league.players is None:
            league.players = player_games(self.db, comp, as_of, HISTORY_DAYS)
        return league.players

    def fit(self, comp: SportsCompetition, spec: MarketSpec, period: Period, cfg: MarketConfig, as_of: date) -> FitResult:
        players = spec.kind is MarketKind.player_total
        fits = self._league(comp, as_of, players=players).fits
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
                fits[key] = fit_market(spec, period, cfg.params, self.history(comp, as_of), as_of)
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

        out: list[OddsGroup] = []
        for (key, period, set_number, line, side, player_id), books in groups.items():
            wanted = _group_selections(market(key), side)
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
                    player_id,
                )  # fmt: skip
            )
        out.sort(
            key=lambda g: (g.market_key, g.period.value, g.set_number or 0, str(g.player_id or ""), g.line or 0.0, g.side or "")
        )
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
        as_of = event.starts_at.astimezone(UTC).date()
        try:
            fit = self.fit(comp, spec, period, cfg, as_of)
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
        """Todas las opciones con cuota de un partido, de los mercados encendidos.

        `for_daily`: con los criterios propios de la recomendacion del dia, que son la
        cuota maxima del mercado y los mercados que no entran (`DAILY_EXCLUDED`)."""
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
            cfg = self.config(comp, spec.key)
            if not cfg.enabled or (for_daily and spec.key in DAILY_EXCLUDED):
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
                # Un dato del proveedor que el motor no acepta (una cuota <= 1,
                # una linea de cuarto): ese mercado no se evalua.
                logger.warning("Deportes: %s de %s no se evalua: %s", spec.key, event.id, exc)
                continue
            result.markets += 1
            result.analyzed += [Analyzed(e, group.set_number, cfg.version, group.player_id) for e in evaluations]
            if result.odds_captured_at is None or group.captured_at > result.odds_captured_at:
                result.odds_captured_at = group.captured_at
        return result

    def preliminary(self, event: SportsEvent, comp: SportsCompetition) -> list[Preliminary]:
        """Sin cuotas: la estimacion de cada mercado encendido con historial suficiente,
        y la cuota desde la que se recomendaria.

        Con linea se usa la media linea mas pareja segun el modelo. Los mercados de
        jugador no entran: sin cuotas no se sabe a que jugadores les abren linea. El
        ganador de un set va solo con el primero, que siempre se juega.
        """
        out: list[Preliminary] = []
        for spec in CATALOG.values():
            if spec.sport.value != comp.sport or spec.kind is MarketKind.player_total:
                continue
            cfg = self.config(comp, spec.key)
            if not cfg.enabled:
                continue
            set_number = 1 if spec.kind is MarketKind.set_winner else None
            for period in spec.periods:
                for side in ("home", "away") if spec.kind is MarketKind.team_total else (None,):
                    found = self._even_line(comp, event, spec, period, side, cfg, set_number)
                    if found is None:
                        continue
                    line, probs = found
                    # Solo el empate no valido lo trae: las lineas de aqui son medias.
                    void = probs.get(VOID, 0.0)
                    out += [
                        Preliminary(
                            spec.key, period, set_number, to_home_line(spec, selection, line), selection, probs[selection],
                            round_up_odds(min_odds(probs[selection], cfg.policy.min_edge, void)),
                            fair_odds(probs[selection], void), cfg.version,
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
        return Analyzed(evaluation, set_number, cfg.version, player_id)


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


# ---------- Recomendacion del dia ----------


@dataclass(frozen=True)
class DailyResult:
    day: date
    #: La fila publicada (con "No apostar" incluido); None si no hubo nada que evaluar.
    row: SportsRecommendation | None
    events_reviewed: int
    markets_reviewed: int
    odds_captured_at: datetime | None
    #: `published`; `pending`, si todavia no es la hora o el job no la ha revisado; o
    #: `empty`, si ya se reviso y no habia nada que evaluar.
    status: Literal["pending", "published", "empty"] = "published"


def _daily_lock_key(sport: str, day: date) -> str:
    return f"sports_daily:{sport}:{day.isoformat()}"


def _published(db: Session, sport: str, day: date) -> SportsRecommendation | None:
    return db.scalar(
        select(SportsRecommendation)
        .join(SportsEvent, SportsEvent.id == SportsRecommendation.event_id)
        .join(SportsCompetition, SportsCompetition.id == SportsEvent.competition_id)
        .where(
            SportsRecommendation.mode == "daily",
            SportsCompetition.sport == sport,
            SportsRecommendation.review_json["day"].astext == day.isoformat(),
        )
        .limit(1)
    )


def _from_row(row: SportsRecommendation) -> DailyResult:
    review = row.review_json or {}
    captured = review.get("odds_captured_at")
    return DailyResult(
        day=date.fromisoformat(str(review["day"])),
        row=row,
        events_reviewed=int(review.get("events", 0)),
        markets_reviewed=int(review.get("markets", 0)),
        odds_captured_at=None if captured is None else datetime.fromisoformat(str(captured)),
    )


def daily_published(db: Session, sport: str, day: date) -> bool:
    return _published(db, sport, day) is not None


class DailyInProgress(RuntimeError):
    """Otra consulta esta preparando la recomendacion del dia."""


def daily(db: Session, sport: str, now: datetime) -> DailyResult:
    """La recomendacion del dia de un deporte, para quien la consulta: la publicada o
    su estado. Solo la publica si el job no la reviso a tiempo (`DAILY_FALLBACK`)."""
    day = local_day(now)
    opens = daily_opens_at(day)
    if now < opens + DAILY_FALLBACK:
        published = _published(db, sport, day)
        if published is not None:
            return _from_row(published)
        reviewed = sports_sync.daily_reviewed(db, sport, opens)
        return DailyResult(day, None, 0, 0, None, "empty" if reviewed else "pending")
    return publish_daily(db, sport, now)


def publish_daily(db: Session, sport: str, now: datetime) -> DailyResult:
    """La recomendacion del dia de un deporte: la publicada, o la publica ahora.

    Hace commit (la publicacion y el candado van en la misma transaccion). Si
    otra consulta tiene el candado, no lo espera: lanza `DailyInProgress`, para
    que ninguna peticion quede con una conexion tomada mientras otra ajusta los
    modelos.
    """
    day = local_day(now)
    published = _published(db, sport, day)
    if published is not None:
        db.commit()
        return _from_row(published)
    if not db.scalar(select(func.pg_try_advisory_xact_lock(func.hashtext(_daily_lock_key(sport, day))))):
        db.rollback()
        raise DailyInProgress(sport)
    published = _published(db, sport, day)
    if published is not None:
        db.commit()
        return _from_row(published)

    start, end = day_bounds(day)
    events = db.execute(
        select(SportsEvent, SportsCompetition)
        .join(SportsCompetition, SportsCompetition.id == SportsEvent.competition_id)
        .where(
            SportsCompetition.sport == sport,
            SportsCompetition.enabled.is_(True),
            SportsEvent.status == "scheduled",
            SportsEvent.starts_at > now,
            SportsEvent.starts_at >= start,
            SportsEvent.starts_at < end,
        )
        .order_by(SportsEvent.starts_at, SportsEvent.id)
    ).all()
    analyzer = Analyzer(db, now)
    candidates: list[tuple[Analyzed, uuid.UUID]] = []
    markets = 0
    captured: datetime | None = None
    for event, comp in events:
        result = analyzer.analyze(event, comp, for_daily=True)
        markets += result.markets
        candidates += [(a, event.id) for a in result.analyzed]
        if result.odds_captured_at is not None and (captured is None or result.odds_captured_at > captured):
            captured = result.odds_captured_at

    evaluations = [a.evaluation for a, _ in candidates]
    best = best_of(evaluations) or closest_of(evaluations)
    if best is None:
        db.commit()
        return DailyResult(day, None, len(events), markets, captured, "empty")

    chosen, event_id = next((a, eid) for a, eid in candidates if a.evaluation is best)
    review = {
        "day": day.isoformat(),
        "events": len(events),
        "markets": markets,
        "odds_captured_at": None if captured is None else captured.isoformat(),
        "margin_removed": chosen.evaluation.margin_removed,
        "void_probability": chosen.evaluation.void_probability,
        "max_odds": chosen.evaluation.max_odds,
    }
    row = recommendation_row(chosen, event_id, mode="daily", odds_source="provider", review=review)
    db.add(row)
    db.commit()
    db.refresh(row)
    return _from_row(row)
