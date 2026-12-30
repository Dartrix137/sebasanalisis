"""Partidos de futbol en vivo: pedir, guardar, evaluar y emitir (2026-12-14).

Diseno y mediciones: `docs/superpowers/specs/2026-12-14-deportes-en-vivo-design.md`.
El calculo es de `engine/sports/live.py`.

**Cuando se consulta al proveedor** (`_refresh`): solo si alguien mira un partido
en juego, la lista de "En vivo" o la mejor en vivo, y la ultima consulta tiene `SPORTS_LIVE_SECONDS` o mas. Una consulta trae
todos los partidos y sirve a todos. El reclamo en `sports_live_fetches` (un UPDATE
con su condicion) impide dos a la vez y se confirma **antes** de llamar, para no
esperar la red con una transaccion abierta; si la llamada falla, el reclamo hace de
espera. Nunca baja de la reserva de la ingesta (`DAY_RESERVE`).

**Que se usa**: la foto del partido de los ultimos `MAX_AGE`. Con mas, o si el
partido no vino en la ultima respuesta, no hay datos: nunca se recomienda sobre
una cuota vieja.

**Que se guarda de lo emitido**: una fila `live` por opcion y marcador, la primera
vez. El historial de cuotas en vivo no existe, y sin esas filas no habria forma de
saber como le va a esto.

**La mejor en vivo** (`best_live`, bloque E, 2026-12-26): una sola entre todos los
partidos en juego, con el orden de siempre. Dos reglas son las de la recomendacion del
dia, porque tambien elige una entre muchas: no pasa la cuota maxima del mercado, que es
un criterio interno, y otra del mismo nivel no la reemplaza, para que no cambie en cada
lectura. Su fila es la misma `live` de esa opcion, con `featured_at` (la ultima vez que
paso a ser la mejor) en `review_json`: asi se mide aparte.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime, time, timedelta
from decimal import Decimal
from typing import Literal

from sqlalchemy import Select, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.sports_analysis import (
    MARGIN_METHOD,
    Analyzed,
    Analyzer,
    MarketConfig,
    recommendation_row,
)
from app.core.sports_history import DAY_RESERVE
from app.core.sports_modalities import is_on
from app.engine.sports.evaluate import BandThresholds, Decision, best_of, evaluate_selection
from app.engine.sports.live import (
    LIVE_MIN_EDGE,
    LiveState,
    Phase,
    live_goals,
    market_mean,
    tradable,
)
from app.engine.sports.markets import Period
from app.engine.sports.odds import remove_margin
from app.engine.sports.recommendation import Policy
from app.models import (
    SportsCompetition,
    SportsEvent,
    SportsLiveFetch,
    SportsLiveState,
    SportsOdds,
    SportsRecommendation,
)
from app.sports_data import get_live_provider
from app.sports_data.base import LiveData, SportsProviderError

logger = logging.getLogger("app.sports_live")

MARKET = "football.goals"
#: Cuanto puede durar un partido desde su hora, con el descanso y los descuentos.
WINDOW = timedelta(hours=3)
#: Un dato mas viejo no se usa.
MAX_AGE = timedelta(seconds=90)
#: Si otra peticion esta consultando y todavia no hay datos, cada cuanto volver.
RETRY_SECONDS = 5
#: No hay cuotas de antes del inicio para saber cuantos goles se esperan.
MISSING_PREMATCH = "cuotas_previas"

Status = Literal["open", "suspended", "closed", "unavailable"]


@dataclass(frozen=True)
class LiveLineRow:
    period: Period
    line: float
    odds: dict[str, float]


@dataclass(frozen=True)
class LiveView:
    """Como va el partido, y si se puede recomendar algo (`open`)."""

    status: Status
    refresh_seconds: int
    state: LiveState | None = None
    age_seconds: int | None = None
    captured_at: datetime | None = None
    lines: tuple[LiveLineRow, ...] = ()


def may_be_live(event: SportsEvent, comp: SportsCompetition, now: datetime) -> bool:
    return (
        comp.sport == "football"
        and event.status in ("scheduled", "live")
        and event.starts_at <= now < event.starts_at + WINDOW
    )


# ---------- Consulta al proveedor ----------


def _claim(db: Session, provider: str, now: datetime, seconds: int) -> bool:
    """Si esta peticion es la que consulta. Se confirma enseguida."""
    today = datetime.combine(now.astimezone(UTC).date(), time.min, tzinfo=UTC)
    row = SportsLiveFetch
    claimed = db.execute(
        insert(row)
        .values(provider=provider, requested_at=now)
        .on_conflict_do_update(
            index_elements=[row.provider],
            set_={"requested_at": now},
            where=(row.requested_at <= now - timedelta(seconds=seconds))
            & or_(row.day_remaining.is_(None), row.day_remaining > DAY_RESERVE, row.requested_at < today),
        )
        .returning(row.provider)
    ).first()
    db.commit()
    return claimed is not None


def _store(db: Session, provider: str, data: Sequence[LiveData], now: datetime) -> None:
    by_ref = {d.event_ref: d for d in data}
    if not by_ref:
        return
    events = db.execute(
        select(SportsEvent.id, SportsEvent.provider_ref)
        .join(SportsCompetition, SportsCompetition.id == SportsEvent.competition_id)
        .where(
            SportsCompetition.sport == "football",
            SportsCompetition.provider == provider,
            SportsCompetition.enabled.is_(True),
            SportsEvent.provider_ref.in_(by_ref),
        )
        .order_by(SportsEvent.id)
    ).all()
    for event_id, ref in events:
        d = by_ref[ref]
        values = {
            "phase": d.phase,
            "minute": d.minute,
            "home_goals": d.home_goals,
            "away_goals": d.away_goals,
            "suspended": d.suspended,
            "odds_json": [
                {"period": o.period.value, "line": str(o.line), "over": str(o.over), "under": str(o.under)}
                for o in d.goals
            ],
            "fetched_at": now,
        }
        db.execute(
            insert(SportsLiveState)
            .values(event_id=event_id, **values)
            .on_conflict_do_update(index_elements=[SportsLiveState.event_id], set_=values)
        )


def _refresh(db: Session, now: datetime) -> None:
    seconds = get_settings().sports_live_seconds
    provider = get_live_provider() if seconds else None
    if provider is None or not _claim(db, provider.name, now, seconds):
        return
    try:
        data = provider.live()
    except SportsProviderError as exc:
        logger.warning("Deportes en vivo: la consulta fallo: %s", exc)
        return
    _store(db, provider.name, data, now)
    row = db.get(SportsLiveFetch, provider.name)
    if row is not None:
        row.succeeded_at = now
        row.day_remaining = provider.day_remaining
    db.commit()


# ---------- Como va el partido ----------


def live_view(db: Session, analyzer: Analyzer, event: SportsEvent, comp: SportsCompetition) -> LiveView | None:
    """Como va un partido en juego; None si no es de futbol o no esta en su horario.

    Puede consultar al proveedor y hace commit: se llama antes de tomar ningun
    candado.
    """
    now = analyzer.now
    if not may_be_live(event, comp, now):
        return None
    if not is_on(db, comp.sport, "live") or not analyzer.config(comp, MARKET).enabled:
        return LiveView("unavailable", _refresh_seconds())
    _refresh(db, now)
    return _view(now, db.get(SportsLiveState, event.id, populate_existing=True))


def _refresh_seconds() -> int:
    return get_settings().sports_live_seconds or int(MAX_AGE.total_seconds())


def _view(now: datetime, row: SportsLiveState | None) -> LiveView:
    """Lo que se puede hacer con la ultima foto de un partido."""
    refresh = _refresh_seconds()
    if row is None or now - row.fetched_at > MAX_AGE:
        return LiveView("unavailable", RETRY_SECONDS if row is None else refresh)
    age = max(int((now - row.fetched_at).total_seconds()), 0)
    if row.phase is None:
        return LiveView("closed", refresh, None, age, row.fetched_at)
    state = LiveState(Phase(row.phase), row.minute, row.home_goals, row.away_goals)
    if not tradable(state, Period.full):
        return LiveView("closed", refresh, state, age, row.fetched_at)
    lines = tuple(
        LiveLineRow(Period(o["period"]), float(o["line"]), {"over": float(o["over"]), "under": float(o["under"])})
        for o in row.odds_json
        if tradable(state, Period(o["period"]))
    )
    status: Status = "suspended" if row.suspended or not lines else "open"
    return LiveView(status, refresh, state, age, row.fetched_at, lines)


# ---------- Evaluar ----------


def _live_config(cfg: MarketConfig) -> tuple[Policy, BandThresholds]:
    """Los ajustes del mercado con el umbral de en vivo; el nivel fuerte sube lo mismo.
    Sin cuota maxima: es solo de la recomendacion del dia."""
    t = cfg.thresholds
    min_edge = max(cfg.policy.min_edge, LIVE_MIN_EDGE)
    up = min_edge - cfg.policy.min_edge
    return Policy(min_edge, cfg.policy.margin_method), BandThresholds(min_edge, t.strong + up)


def match_mean(analyzer: Analyzer, event: SportsEvent) -> float | None:
    """Los goles que esperaban las cuotas de antes del inicio, de la linea mas pareja."""
    best: tuple[float, float, float] | None = None
    for group in analyzer.odds_groups(event, "football"):
        if group.market_key != MARKET or group.period is not Period.full or group.line is None:
            continue
        if group.line % 1 != 0.5 or len(group.odds) != 2 or group.captured_at > event.starts_at:
            continue
        p_over = remove_margin([group.odds["over"], group.odds["under"]], MARGIN_METHOD)[0]
        if best is None or abs(p_over - 0.5) < best[0]:
            best = (abs(p_over - 0.5), p_over, group.line)
    return None if best is None else market_mean(best[1], best[2])


def _evaluate(
    cfg: MarketConfig, mean: float | None, state: LiveState, period: Period, line: float, odds: dict[str, float],
    selection: str,
) -> Analyzed:  # fmt: skip
    policy, thresholds = _live_config(cfg)
    probs = None if mean is None else live_goals(mean, state, period, line)
    evaluation = evaluate_selection(
        probs, odds, selection, policy, thresholds, () if mean is not None else (MISSING_PREMATCH,),
        market_key=MARKET, period=period, line=line,
    )  # fmt: skip
    return Analyzed(evaluation, None, None)


def analyze(analyzer: Analyzer, event: SportsEvent, comp: SportsCompetition, view: LiveView) -> list[Analyzed]:
    """Todas las lineas de goles abiertas del partido."""
    if view.status != "open" or view.state is None:
        return []
    cfg, mean = analyzer.config(comp, MARKET), match_mean(analyzer, event)
    out: list[Analyzed] = []
    for row in view.lines:
        for selection in ("over", "under"):
            try:
                found = _evaluate(cfg, mean, view.state, row.period, row.line, row.odds, selection)
                out.append(replace(found, bookmakers=1))
            except ValueError as exc:
                logger.warning("Deportes en vivo: %s de %s no se evalua: %s", row.line, event.id, exc)
    return out


def evaluate_user(
    analyzer: Analyzer, event: SportsEvent, comp: SportsCompetition, view: LiveView, market_key: str, period: Period,
    line: Decimal | None, selection: str, odds: Decimal,
) -> Analyzed | None:  # fmt: skip
    """La opcion y la cuota del usuario, como va el partido; None si no se puede en vivo."""
    if view.status != "open" or view.state is None or market_key != MARKET or line is None:
        return None
    if not tradable(view.state, period):
        return None
    cfg, mean = analyzer.config(comp, MARKET), match_mean(analyzer, event)
    return _evaluate(cfg, mean, view.state, period, float(line), {selection: float(odds)}, selection)


def score(state: LiveState) -> str:
    return f"{state.home_goals}-{state.away_goals}"


def emit(db: Session, event: SportsEvent, view: LiveView, analyzed: Sequence[Analyzed]) -> tuple[Analyzed, uuid.UUID] | None:
    """La mejor del partido, guardada una vez por opcion y marcador. Hace commit."""
    best = best_of([a.evaluation for a in analyzed])
    if best is None or view.state is None:
        return None
    chosen = next(a for a in analyzed if a.evaluation is best)
    found = _saved(db, event, view.state, chosen).id
    db.commit()
    return chosen, found


def _saved(db: Session, event: SportsEvent, state: LiveState, chosen: Analyzed) -> SportsRecommendation:
    """La fila de esa opcion con ese marcador; si no esta, la agrega. No hace commit."""
    db.execute(select(func.pg_advisory_xact_lock(func.hashtext(f"sports_live:{event.id}"))))
    rec, best = SportsRecommendation, chosen.evaluation
    row = db.scalar(
        select(rec).where(
            rec.event_id == event.id,
            rec.mode == "live",
            rec.period == best.period.value,
            rec.line == Decimal(str(best.line)),
            rec.selection == best.selection,
            rec.review_json["score"].astext == score(state),
        )
    )
    if row is None:
        review = {"score": score(state), "minute": state.minute, "phase": state.phase.value}
        row = recommendation_row(chosen, event.id, mode="live", odds_source="provider", review=review)
        db.add(row)
        db.flush()
    return row


# ---------- Todos los partidos en juego ----------

_Listed = tuple[SportsEvent, SportsCompetition, LiveView]


@dataclass(frozen=True)
class LiveNow:
    """Los partidos en juego que se pueden analizar, y de cuando es la lectura."""

    matches: tuple[_Listed, ...]
    #: Null sin una lectura de los ultimos `MAX_AGE`: entonces no se sabe que hay en juego.
    read_at: datetime | None
    refresh_seconds: int


def live_now(db: Session, analyzer: Analyzer) -> LiveNow:
    """Los partidos de futbol en juego con cuotas de goles de antes del inicio y sin pasar
    del minuto limite. Una sola consulta al proveedor sirve para todos. Hace commit."""
    now = analyzer.now
    refresh = _refresh_seconds()
    if not is_on(db, "football", "live"):
        return LiveNow((), None, refresh)
    _refresh(db, now)
    fresh = now - MAX_AGE
    rows = (
        db.execute(
            select(SportsEvent, SportsCompetition, SportsLiveState)
            .join(SportsCompetition, SportsCompetition.id == SportsEvent.competition_id)
            .join(SportsLiveState, SportsLiveState.event_id == SportsEvent.id)
            .where(SportsCompetition.enabled.is_(True), SportsLiveState.fetched_at >= fresh)
            .order_by(SportsEvent.starts_at, SportsEvent.id)
            .execution_options(populate_existing=True)
        )
        .tuples()
        .all()
    )
    priced = set(
        db.scalars(
            select(SportsOdds.event_id)
            .where(
                SportsOdds.event_id.in_([e.id for e, _, _ in rows]),
                SportsOdds.market_key == MARKET,
                SportsOdds.period == Period.full.value,
            )
            .distinct()
        )
    )
    matches = []
    for event, comp, state in rows:
        if event.id not in priced or not may_be_live(event, comp, now) or not analyzer.config(comp, MARKET).enabled:
            continue
        view = _view(now, state)
        if view.status in ("open", "suspended"):
            matches.append((event, comp, view))
    reads = [s.fetched_at for _, _, s in rows]
    reads += db.scalars(select(SportsLiveFetch.succeeded_at).where(SportsLiveFetch.succeeded_at >= fresh))
    read_at = max(reads, default=None)
    return LiveNow(tuple(matches), read_at, RETRY_SECONDS if read_at is None else refresh)


@dataclass(frozen=True)
class LiveBest:
    event: SportsEvent
    comp: SportsCompetition
    view: LiveView
    chosen: Analyzed
    recommendation_id: uuid.UUID


def first_featured() -> Select[tuple[uuid.UUID]]:
    """Las que cuentan al medir la mejor en vivo: la primera de cada partido, elegida sin
    mirar el resultado, como en la del dia. Las de un mismo partido no son independientes."""
    rec = SportsRecommendation
    return (
        select(rec.id)
        .where(rec.mode == "live", rec.review_json["featured_at"].astext.is_not(None))
        .distinct(rec.event_id)
        .order_by(rec.event_id, rec.published_at, rec.id)
    )


def _last_featured(db: Session, now: datetime) -> SportsRecommendation | None:
    rec = SportsRecommendation
    at = rec.review_json["featured_at"].astext
    return db.scalars(
        select(rec)
        .join(SportsEvent, SportsEvent.id == rec.event_id)
        .where(SportsEvent.starts_at > now - WINDOW, SportsEvent.starts_at <= now, rec.mode == "live", at.is_not(None))
        .order_by(at.desc(), rec.id)
        .limit(1)
    ).first()


def best_live(db: Session, analyzer: Analyzer, now_playing: LiveNow) -> LiveBest | None:
    """La mejor entre los partidos en juego, guardada. Hace commit si algo cambia."""
    found: list[tuple[_Listed, Analyzed]] = []
    for listed in now_playing.matches:
        event, comp, view = listed
        cap = analyzer.config(comp, MARKET).policy.max_odds
        for a in analyze(analyzer, event, comp, view):
            e = a.evaluation
            if e.decision is Decision.recommend and (cap is None or (e.odds is not None and e.odds <= cap)):
                found.append((listed, a))
    best = best_of([a.evaluation for _, a in found])
    if best is None:
        return None
    first = next(x for x in found if x[1].evaluation is best)

    def same(row: SportsRecommendation, item: tuple[_Listed, Analyzed]) -> bool:
        (event, _, view), a = item
        e = a.evaluation
        return (
            view.state is not None
            and row.line is not None
            and (row.event_id, row.period, float(row.line), row.selection) == (event.id, e.period.value, e.line, e.selection)
            and (row.review_json or {}).get("score") == score(view.state)
        )

    def pick(last: SportsRecommendation | None) -> tuple[tuple[_Listed, Analyzed], bool]:
        """La que va, y si es la misma que ya estaba."""
        kept = None if last is None else next((x for x in found if same(last, x)), None)
        if kept is not None and kept[1].evaluation.band is best.band:
            return kept, True
        return first, False

    last = _last_featured(db, analyzer.now)
    item, kept = pick(last)
    if not kept:
        # Uno a la vez, y se vuelve a mirar: otra consulta pudo elegir entre tanto.
        db.execute(select(func.pg_advisory_xact_lock(func.hashtext("sports_live:best"))))
        last = _last_featured(db, analyzer.now)
        item, kept = pick(last)
    (event, comp, view), chosen = item
    if kept and last is not None:
        row = last
    else:
        assert view.state is not None
        row = _saved(db, event, view.state, chosen)
        row.review_json = {**(row.review_json or {}), "featured_at": analyzer.now.isoformat()}
    row_id = row.id
    db.commit()
    return LiveBest(event, comp, view, chosen, row_id)
