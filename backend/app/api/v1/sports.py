"""API de los tres modos de deportes (Fase 6, tarea 8; §8.5).

- `GET /sports/events`: los partidos de un dia, de las ligas encendidas.
- `GET /sports/events/{event_id}/analysis`: modo 2, analizar un partido.
- `GET /sports/daily`: modo 1, la recomendacion del dia, congelada al publicarse.
- `POST /sports/evaluate`: modo 3, analizar mi apuesta.

**Regla de publicacion (2026-12-07):** todo el router pasa por
`require_sports_open`, despues de `RequireAccess`: a un cliente le responde 404
si el juego `deportes` esta oculto y 409 si esta "Proximamente"; un
administrador pasa en los dos, para probarlo. Corre antes de validar los
parametros, asi que ninguna ruta nueva puede olvidarlo.

El calculo vive en `core/sports_analysis.py` y en el motor puro.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import UTC, date, datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select

from app.api.deps import CurrentUser, DbSession, RequireAccess, require_game_access
from app.core.sports_analysis import (
    Analyzed,
    Analyzer,
    DailyInProgress,
    daily,
    day_bounds,
    local_day,
    recommendation_row,
)
from app.engine.recommendation import Decision
from app.engine.sports.evaluate import Evaluation, best_of
from app.engine.sports.markets import CATALOG, MarketKind, Period
from app.models import Game, SportsCompetition, SportsEvent, SportsParticipant, SportsRecommendation
from app.schemas.sports import (
    SportName,
    SportsAnalysisResponse,
    SportsCompetitionItem,
    SportsDailyRecommendation,
    SportsDailyResponse,
    SportsEvaluateRequest,
    SportsEvaluationItem,
    SportsEvaluationResponse,
    SportsEventItem,
    SportsEventListResponse,
)


def current_time() -> datetime:
    """La hora de la consulta. Los tests la fijan."""
    return datetime.now(UTC)


def require_sports_open(user: CurrentUser, db: DbSession) -> None:
    """Deportes solo para el administrador hasta que el usuario lo publique."""
    game = db.scalar(select(Game).where(Game.module == "sports").order_by(Game.created_at).limit(1))
    is_admin = user.role == "admin"
    if game is None or (game.status == "hidden" and not is_admin):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Este juego no está disponible")
    if game.status == "coming_soon" and not is_admin:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Este juego todavía no está disponible"
        )
    require_game_access(db, user, game)


router = APIRouter(
    prefix="/sports", tags=["sports"], dependencies=[RequireAccess, Depends(require_sports_open)]
)


def _invalid(code: str, message: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail={"code": code, "message": message}
    )


def _event_items(
    db: DbSession, rows: Sequence[tuple[SportsEvent, SportsCompetition]]
) -> list[SportsEventItem]:
    ids = {ev.home_id for ev, _ in rows} | {ev.away_id for ev, _ in rows}
    names = (
        dict(db.execute(select(SportsParticipant.id, SportsParticipant.name).where(SportsParticipant.id.in_(ids))).tuples().all())
        if ids
        else {}
    )
    return [
        SportsEventItem(
            id=ev.id,
            sport=comp.sport,  # type: ignore[arg-type]
            competition=SportsCompetitionItem(id=comp.id, name=comp.name, country=comp.country, season=comp.season),
            starts_at=ev.starts_at,
            status=ev.status,
            home=names.get(ev.home_id, ""),
            away=names.get(ev.away_id, ""),
        )
        for ev, comp in rows
    ]


def _visible_event(db: DbSession, event_id: uuid.UUID) -> tuple[SportsEvent, SportsCompetition]:
    """El partido, si es de una liga encendida."""
    row = db.execute(
        select(SportsEvent, SportsCompetition)
        .join(SportsCompetition, SportsCompetition.id == SportsEvent.competition_id)
        .where(SportsEvent.id == event_id, SportsCompetition.enabled.is_(True))
    ).first()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Partido no encontrado")
    return row[0], row[1]


def _item(e: Evaluation, set_number: int | None, model_version: int | None) -> SportsEvaluationItem:
    return SportsEvaluationItem(
        market_key=e.market_key,
        period=e.period.value,
        set_number=set_number,
        line=e.line,
        selection=e.selection,
        model_probability=e.model_probability,
        market_probability=e.market_probability,
        margin_removed=e.margin_removed,
        odds=e.odds,
        min_odds=e.min_odds,
        edge=e.edge,
        void_probability=e.void_probability,
        band=e.band.value,
        decision=e.decision.value,
        missing=list(e.missing),
        model_version=model_version,
    )


def _analyzed_item(a: Analyzed) -> SportsEvaluationItem:
    return _item(a.evaluation, a.set_number, a.model_version)


def _row_item(row: SportsRecommendation) -> SportsEvaluationItem:
    review = row.review_json or {}
    return SportsEvaluationItem(
        market_key=row.market_key,
        period=row.period,  # type: ignore[arg-type]
        set_number=row.set_number,
        line=None if row.line is None else float(row.line),
        selection=row.selection,
        model_probability=row.model_probability,
        market_probability=row.market_probability,
        margin_removed=bool(review.get("margin_removed", False)),
        odds=None if row.odds is None else float(row.odds),
        min_odds=None if row.min_odds is None else float(row.min_odds),
        edge=row.edge,
        void_probability=float(review.get("void_probability", 0.0)),
        band=row.band,  # type: ignore[arg-type]
        decision=row.decision,  # type: ignore[arg-type]
        missing=list(row.missing_json or []),
        model_version=row.model_version,
    )


@router.get("/events", response_model=SportsEventListResponse)
def list_events(
    db: DbSession,
    sport: SportName,
    day: date | None = Query(default=None, alias="date", description="Dia de Bogota; por defecto, hoy"),
    competition: uuid.UUID | None = None,
) -> SportsEventListResponse:
    """Los partidos de un dia (de Bogota), de las ligas encendidas."""
    start, end = day_bounds(day or local_day(current_time()))
    query = (
        select(SportsEvent, SportsCompetition)
        .join(SportsCompetition, SportsCompetition.id == SportsEvent.competition_id)
        .where(
            SportsCompetition.sport == sport,
            SportsCompetition.enabled.is_(True),
            SportsEvent.starts_at >= start,
            SportsEvent.starts_at < end,
        )
        .order_by(SportsEvent.starts_at, SportsEvent.id)
    )
    if competition is not None:
        query = query.where(SportsCompetition.id == competition)
    rows = [(ev, comp) for ev, comp in db.execute(query).tuples().all()]
    return SportsEventListResponse(events=_event_items(db, rows))


@router.get("/events/{event_id}/analysis", response_model=SportsAnalysisResponse)
def analyze_event(event_id: uuid.UUID, db: DbSession) -> SportsAnalysisResponse:
    """Modo 2: cada opcion con cuota del partido, de los mercados encendidos, y la mejor."""
    event, comp = _visible_event(db, event_id)
    result = Analyzer(db, current_time()).analyze(event, comp)
    best = best_of([a.evaluation for a in result.analyzed])
    best_item = next((_analyzed_item(a) for a in result.analyzed if a.evaluation is best), None)
    return SportsAnalysisResponse(
        event=_event_items(db, [(event, comp)])[0],
        evaluations=[_analyzed_item(a) for a in result.analyzed],
        best=best_item,
        decision=Decision.recommend.value if best is not None else Decision.no_bet.value,
        markets_reviewed=result.markets,
        odds_captured_at=result.odds_captured_at,
    )


@router.get("/daily", response_model=SportsDailyResponse)
def daily_recommendation(db: DbSession, sport: SportName) -> SportsDailyResponse:
    """Modo 1: la recomendacion del dia del deporte. La primera consulta del dia
    la publica y la congela; las siguientes la leen."""
    try:
        result = daily(db, sport, current_time())
    except DailyInProgress:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "code": "daily_in_progress",
                "message": "La recomendación del día se está preparando. Intenta de nuevo en unos segundos.",
            },
            headers={"Retry-After": "5"},
        ) from None
    row = result.row
    recommendation = None
    if row is not None and row.decision == Decision.recommend.value:
        event, comp = _visible_event_any(db, row.event_id)
        recommendation = SportsDailyRecommendation(
            id=row.id, event=_event_items(db, [(event, comp)])[0], evaluation=_row_item(row)
        )
    return SportsDailyResponse(
        sport=sport,
        day=result.day,
        decision=Decision.recommend.value if recommendation is not None else Decision.no_bet.value,
        recommendation=recommendation,
        events_reviewed=result.events_reviewed,
        markets_reviewed=result.markets_reviewed,
        odds_captured_at=result.odds_captured_at,
        published_at=None if row is None else row.published_at,
    )


def _visible_event_any(db: DbSession, event_id: uuid.UUID) -> tuple[SportsEvent, SportsCompetition]:
    """El partido de una recomendacion ya publicada, aunque su liga se haya apagado despues."""
    row = db.execute(
        select(SportsEvent, SportsCompetition)
        .join(SportsCompetition, SportsCompetition.id == SportsEvent.competition_id)
        .where(SportsEvent.id == event_id)
    ).one()
    return row[0], row[1]


@router.post("/evaluate", response_model=SportsEvaluationResponse)
def evaluate_bet(payload: SportsEvaluateRequest, db: DbSession, user: CurrentUser) -> SportsEvaluationResponse:
    """Modo 3: evalua la opcion, la linea y la cuota que escribe el usuario, y la guarda."""
    event, comp = _visible_event(db, payload.event_id)
    spec = CATALOG.get(payload.market_key)
    if spec is None:
        raise _invalid("unknown_market", "Ese mercado no existe")
    if spec.sport.value != comp.sport:
        raise _invalid("wrong_sport", "Ese mercado no es del deporte del partido")
    period = Period(payload.period)
    if period not in spec.periods:
        raise _invalid("invalid_period", "Ese mercado no tiene ese tramo del partido")
    if payload.selection not in spec.selections:
        raise _invalid("invalid_selection", "Esa opción no es de ese mercado")
    if spec.needs_line and payload.line is None:
        raise _invalid("line_required", "Ese mercado va con línea")
    if not spec.needs_line and payload.line is not None:
        raise _invalid("line_not_allowed", "Ese mercado no va con línea")
    if payload.line is not None and (payload.line * 2) % 1 != 0:
        raise _invalid("invalid_line", "La línea va de medio en medio (8, 8.5, 9...)")
    if payload.line is not None and payload.line < 0 and spec.kind in (MarketKind.total, MarketKind.team_total):
        raise _invalid("invalid_line", "La línea de un total no puede ser negativa")
    if (period is Period.set) != (payload.set_number is not None):
        raise _invalid("set_number", "El número de set va solo con el tramo de un set")

    now = current_time()
    if event.status != "scheduled" or event.starts_at <= now:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"code": "event_started", "message": "El partido ya empezó"},
        )
    analyzer = Analyzer(db, now)
    if not analyzer.config(comp, spec.key).enabled:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"code": "market_unavailable", "message": "Mercado no disponible"},
        )
    line = None if payload.line is None else float(payload.line)
    try:
        analyzed = analyzer.evaluate_user(event, comp, spec, period, line, payload.selection, float(payload.odds))
    except ValueError as exc:
        raise _invalid("not_evaluable", f"No se puede evaluar esa apuesta: {exc}") from None
    analyzed = Analyzed(analyzed.evaluation, payload.set_number, analyzed.model_version)
    row = recommendation_row(
        analyzed, event.id, mode="user_bet", odds_source="user", user_id=user.id,
        line=None if payload.line is None else Decimal(payload.line),
    )  # fmt: skip
    db.add(row)
    db.commit()
    db.refresh(row)
    return SportsEvaluationResponse(
        id=row.id, event=_event_items(db, [(event, comp)])[0], evaluation=_analyzed_item(analyzed)
    )

