"""Partidos de futbol en vivo: pedir, guardar, evaluar y emitir (2026-12-14).

Diseno y mediciones: `docs/superpowers/specs/2026-12-14-deportes-en-vivo-design.md`.
El calculo es de `engine/sports/live.py`.

**Cuando se consulta al proveedor** (`_refresh`): solo si alguien mira un partido
en juego y la ultima consulta tiene `SPORTS_LIVE_SECONDS` o mas. Una consulta trae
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
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from decimal import Decimal
from typing import Literal

from sqlalchemy import ColumnElement, and_, func, or_, select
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
from app.engine.sports.evaluate import BandThresholds, best_of, evaluate_selection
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


#: Hasta cuando se lista un partido empezado: el minuto 75 del segundo tiempo llega con unos
#: 95 minutos de reloj (45, el descanso de 15 y los descuentos del primero).
LISTED_FOR = timedelta(minutes=100)


def started_recently(now: datetime) -> ColumnElement[bool]:
    """Los partidos de futbol empezados que todavia pueden estar en vivo."""
    return and_(
        SportsCompetition.sport == "football",
        SportsEvent.status.in_(("scheduled", "live")),
        SportsEvent.starts_at <= now,
        SportsEvent.starts_at > now - LISTED_FOR,
    )


def listable(
    db: Session, analyzer: Analyzer, started: Sequence[tuple[SportsEvent, SportsCompetition]]
) -> set[uuid.UUID]:
    """De esos, los que se pueden analizar en vivo: con las cuotas de goles de antes del
    inicio, sin pasar del minuto limite en la ultima lectura, y con de donde leer como van.

    No consulta al proveedor: quien abra el partido lo hace (`live_view`).
    """
    ids = [ev.id for ev, comp in started if analyzer.config(comp, MARKET).enabled]
    if not ids:
        return set()
    priced = set(
        db.scalars(
            select(SportsOdds.event_id)
            .where(SportsOdds.event_id.in_(ids), SportsOdds.market_key == MARKET, SportsOdds.period == Period.full.value)
            .distinct()
        )
    )
    states = {s.event_id: s for s in db.scalars(select(SportsLiveState).where(SportsLiveState.event_id.in_(ids)))}
    readable = bool(get_settings().sports_live_seconds) and get_live_provider() is not None

    def ok(event_id: uuid.UUID) -> bool:
        s = states.get(event_id)
        fresh = s is not None and analyzer.now - s.fetched_at <= MAX_AGE
        if s is not None and s.phase is None and fresh:
            return False
        if s is not None and s.phase is not None:
            if not tradable(LiveState(Phase(s.phase), s.minute, s.home_goals, s.away_goals), Period.full):
                return False
        return fresh or readable

    return {i for i in ids if i in priced and ok(i)}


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
    refresh = get_settings().sports_live_seconds or int(MAX_AGE.total_seconds())
    if not analyzer.config(comp, MARKET).enabled:
        return LiveView("unavailable", refresh)
    _refresh(db, now)
    row = db.get(SportsLiveState, event.id, populate_existing=True)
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
                out.append(_evaluate(cfg, mean, view.state, row.period, row.line, row.odds, selection))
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
    """La mejor, guardada una vez por opcion y marcador. Hace commit."""
    best = best_of([a.evaluation for a in analyzed])
    if best is None or view.state is None:
        return None
    chosen = next(a for a in analyzed if a.evaluation is best)
    db.execute(select(func.pg_advisory_xact_lock(func.hashtext(f"sports_live:{event.id}"))))
    rec = SportsRecommendation
    found = db.scalar(
        select(rec.id).where(
            rec.event_id == event.id,
            rec.mode == "live",
            rec.period == best.period.value,
            rec.line == Decimal(str(best.line)),
            rec.selection == best.selection,
            rec.review_json["score"].astext == score(view.state),
        )
    )
    if found is None:
        review = {"score": score(view.state), "minute": view.state.minute, "phase": view.state.phase.value}
        row = recommendation_row(chosen, event.id, mode="live", odds_source="provider", review=review)
        db.add(row)
        db.flush()
        found = row.id
    db.commit()
    return chosen, found
