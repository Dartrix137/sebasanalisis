"""API de los tres modos de deportes (Fase 6, tarea 8; §8.5).

- `GET /sports/events`: los partidos de un dia, de las ligas encendidas.
- `GET /sports/events/{event_id}/analysis`: modo 2, analizar un partido.
- `GET /sports/events/{event_id}/players`: los jugadores del partido, para los
  mercados de jugador de la NBA (`core/sports_players.py`).
- `GET /sports/events/{event_id}/facts`: los ultimos partidos de los dos equipos (o
  del jugador) para una opcion (`core/sports_facts.py`).
- `GET /sports/daily`: modo 1, la recomendacion vigente del dia.
- `POST /sports/evaluate`: modo 3, analizar mi apuesta.
- `GET`/`PUT /sports/bankroll`, `POST`/`GET /sports/bets`,
  `PATCH /sports/bets/{bet_id}` y `GET /sports/stats`: gestion de capital,
  registro de apuestas y "Mis estadisticas" (tarea 9, `core/sports_bets.py`).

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
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import ColumnElement, Select, and_, func, select
from sqlalchemy.orm import aliased

from app.api.deps import CurrentUser, DbSession, RequireAccess, require_game_access
from app.api.presenters import modalities_response
from app.core import sports_catalog, sports_live, sports_modalities, sports_sync
from app.core.config import get_settings
from app.core.sports_analysis import (
    ODDS_MAX_AGE,
    ODDS_TOLERANCE,
    Analyzed,
    Analyzer,
    DataStatus,
    day_bounds,
    last_odds,
    local_day,
    odds_state,
    recommendation_row,
    status_of,
)
from app.core.sports_bets import (
    Account,
    account_state,
    balances_after,
    bet_profit,
    check_stake,
    get_bankroll,
    load_account,
    lock_account,
    open_stage,
    used_currency,
)
from app.core.sports_daily import daily
from app.core.sports_facts import option_facts
from app.core.sports_images import image_paths
from app.core.sports_players import event_players
from app.core.sports_stages import (
    StageError,
    add_movement,
    stage_unused,
    start_stage,
    void_movement,
)
from app.engine.recommendation import Decision
from app.engine.sports import parlay
from app.engine.sports.bankroll import BetTotals, MovementKind, StopReason
from app.engine.sports.evaluate import (
    Band,
    RankKey,
    best_of,
    closest_of,
    fair_odds,
    rank_key,
    ranked,
    shortfall_of,
)
from app.engine.sports.facts import Averages, TeamFacts
from app.engine.sports.markets import (
    CATALOG,
    MEASURED_AGAINST_ODDS,
    MarketKind,
    MarketSpec,
    Period,
    Sport,
    is_player_market,
)
from app.engine.sports.settlement import Settlement
from app.models import (
    Game,
    SportsBankroll,
    SportsBankrollMovement,
    SportsBankrollStage,
    SportsBet,
    SportsCompetition,
    SportsEvent,
    SportsParlay,
    SportsParlayAnalysis,
    SportsParlayAnalysisLeg,
    SportsParlayLeg,
    SportsParticipant,
    SportsRecommendation,
)
from app.models import (
    SportsBetCorrection as SportsBetCorrectionRow,
)
from app.models import (
    SportsParlayCorrection as SportsParlayCorrectionRow,
)
from app.schemas.sports import (
    LiveBestStatusName,
    ModalityName,
    PeriodName,
    ShortfallName,
    SportName,
    SportsAnalysisResponse,
    SportsAverages,
    SportsBalancePoint,
    SportsBankrollResponse,
    SportsBankrollSettings,
    SportsBankrollState,
    SportsBankrollUpdate,
    SportsBetCorrection,
    SportsBetCorrectionEntry,
    SportsBetCreate,
    SportsBetItem,
    SportsBetListResponse,
    SportsBetTotals,
    SportsCatalogCompetition,
    SportsCatalogResponse,
    SportsCatalogTournament,
    SportsCompetitionItem,
    SportsDailyOverallResponse,
    SportsDailyRecommendation,
    SportsDailyResponse,
    SportsEvaluateRequest,
    SportsEvaluationItem,
    SportsEvaluationResponse,
    SportsEventItem,
    SportsEventListItem,
    SportsEventListResponse,
    SportsEventPlayersResponse,
    SportsExport,
    SportsExportEvaluation,
    SportsExportParlayAnalysis,
    SportsExportStage,
    SportsFactsResponse,
    SportsLiveBestResponse,
    SportsLiveStatus,
    SportsMarketTotals,
    SportsModalitiesResponse,
    SportsMovementCreate,
    SportsMovementItem,
    SportsParlayCorrection,
    SportsParlayCreate,
    SportsParlayEvaluateRequest,
    SportsParlayEvaluationResponse,
    SportsParlayItem,
    SportsParlayLegEvaluation,
    SportsParlayLegItem,
    SportsPlayerFacts,
    SportsPlayerItem,
    SportsPreliminaryItem,
    SportsRefereeFacts,
    SportsStageCreate,
    SportsStageItem,
    SportsStatsResponse,
    SportsTeamFacts,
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
    sides = (
        {
            side_id: (name, image_url)
            for side_id, name, image_url in db.execute(
                select(SportsParticipant.id, SportsParticipant.name, SportsParticipant.image_url).where(
                    SportsParticipant.id.in_(ids)
                )
            ).tuples()
        }
        if ids
        else {}
    )
    paths = image_paths(db, [url for _, url in sides.values()] + [comp.image_url for _, comp in rows])

    def path(url: str | None) -> str | None:
        return paths.get(url) if url else None

    return [
        SportsEventItem(
            id=ev.id,
            sport=comp.sport,  # type: ignore[arg-type]
            competition=SportsCompetitionItem(
                id=comp.id, name=comp.name, country=comp.country, season=comp.season, image=path(comp.image_url)
            ),
            tournament=ev.tournament,
            starts_at=ev.starts_at,
            status=ev.status,
            home=sides.get(ev.home_id, ("", None))[0],
            away=sides.get(ev.away_id, ("", None))[0],
            home_image=path(sides.get(ev.home_id, ("", None))[1]),
            away_image=path(sides.get(ev.away_id, ("", None))[1]),
            home_score=ev.home_score,
            away_score=ev.away_score,
        )
        for ev, comp in rows
    ]


def _check_option(
    comp: SportsCompetition,
    market_key: str,
    period_name: str,
    selection: str,
    line: Decimal | None,
    set_number: int | None,
) -> tuple[MarketSpec, Period]:
    """Que la opcion exista en el catalogo para el deporte del partido (422 con
    el motivo si no). La linea es la del usuario y no se cambia."""
    spec = CATALOG.get(market_key)
    if spec is None:
        raise _invalid("unknown_market", "Ese mercado no existe")
    if spec.sport.value != comp.sport:
        raise _invalid("wrong_sport", "Ese mercado no es del deporte del partido")
    period = Period(period_name)
    if period not in spec.periods:
        raise _invalid("invalid_period", "Ese mercado no tiene ese tramo del partido")
    if selection not in spec.selections:
        raise _invalid("invalid_selection", "Esa opción no es de ese mercado")
    if spec.needs_line and line is None:
        raise _invalid("line_required", "Ese mercado va con línea")
    if not spec.needs_line and line is not None:
        raise _invalid("line_not_allowed", "Ese mercado no va con línea")
    if line is not None and (line * (4 if spec.quarter_lines else 2)) % 1 != 0:
        steps = "de cuarto en cuarto (-0.5, -0.75, -1...)" if spec.quarter_lines else "de medio en medio (8, 8.5, 9...)"
        raise _invalid("invalid_line", f"La línea va {steps}")
    if line is not None and line < 0 and spec.kind in (MarketKind.total, MarketKind.team_total):
        raise _invalid("invalid_line", "La línea de un total no puede ser negativa")
    if (period is Period.set) != (set_number is not None):
        raise _invalid("set_number", "El número de set va solo con el tramo de un set")
    return spec, period


def _check_not_started(event: SportsEvent, now: datetime) -> None:
    if event.status != "scheduled" or event.starts_at <= now:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"code": "event_started", "message": "El partido ya empezó"},
        )


def _check_player(db: DbSession, event: SportsEvent, spec: MarketSpec, player_id: uuid.UUID | None) -> None:
    """Un mercado de jugador va con un jugador del partido; los demas, sin jugador."""
    if not is_player_market(spec.key):
        if player_id is not None:
            raise _invalid("player_not_allowed", "Ese mercado no va con jugador")
        return
    if player_id is None:
        raise _invalid("player_required", "Ese mercado va con un jugador")
    if all(p.id != player_id for p in event_players(db, event)):
        raise _invalid("unknown_player", "Ese jugador no es de ninguno de los dos equipos")


def _player_names(db: DbSession, ids: set[uuid.UUID | None]) -> dict[uuid.UUID, str]:
    found = {i for i in ids if i is not None}
    if not found:
        return {}
    return dict(
        db.execute(select(SportsParticipant.id, SportsParticipant.name).where(SportsParticipant.id.in_(found)))
        .tuples()
        .all()
    )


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


def _fair(p: float | None, p_void: float) -> float | None:
    """La cuota justa de una opcion; null sin estimacion o con una que no la admite."""
    if p is None or p <= 0.0:
        return None
    try:
        return fair_odds(p, p_void)
    except ValueError:
        return None


def _analyzed_item(a: Analyzed, names: dict[uuid.UUID, str]) -> SportsEvaluationItem:
    e = a.evaluation
    return SportsEvaluationItem(
        market_key=e.market_key,
        period=e.period.value,
        set_number=a.set_number,
        line=e.line,
        selection=e.selection,
        player_id=a.player_id,
        player_name=None if a.player_id is None else names.get(a.player_id),
        model_probability=e.model_probability,
        market_probability=e.market_probability,
        margin_removed=e.margin_removed,
        odds=e.odds,
        min_odds=e.min_odds,
        fair_odds=_fair(e.model_probability, e.void_probability),
        edge=e.edge,
        void_probability=e.void_probability,
        band=e.band.value,
        decision=e.decision.value,
        shortfall=_shortfall(e.band, e.edge),
        missing=list(e.missing),
        model_version=a.model_version,
        bookmakers=a.bookmakers,
        history_matches=a.history_matches,
        measured=e.market_key in MEASURED_AGAINST_ODDS,
    )


def _shortfall(level: Band, edge: float | None) -> ShortfallName | None:
    found = shortfall_of(level, edge)
    return None if found is None else found.value


def _in_order(analyzed: Sequence[Analyzed]) -> list[Analyzed]:
    """De la mejor a la peor, con el orden del motor (`ranked`)."""
    by_id = {id(a.evaluation): a for a in analyzed}
    return [by_id[id(e)] for e in ranked([a.evaluation for a in analyzed])]


def _row_item(row: SportsRecommendation, names: dict[uuid.UUID, str]) -> SportsEvaluationItem:
    review = row.review_json or {}
    # Hasta el 2026-12-24 habia una banda debil que se recomendaba: hoy es la media.
    level = Band.medium if row.band == "weak" else Band(row.band)
    return SportsEvaluationItem(
        market_key=row.market_key,
        period=row.period,  # type: ignore[arg-type]
        set_number=row.set_number,
        line=None if row.line is None else float(row.line),
        selection=row.selection,
        player_id=row.player_id,
        player_name=None if row.player_id is None else names.get(row.player_id),
        model_probability=row.model_probability,
        market_probability=row.market_probability,
        margin_removed=bool(review.get("margin_removed", False)),
        odds=None if row.odds is None else float(row.odds),
        min_odds=None if row.min_odds is None else float(row.min_odds),
        fair_odds=_fair(row.model_probability, float(review.get("void_probability", 0.0))),
        edge=row.edge,
        void_probability=float(review.get("void_probability", 0.0)),
        band=level.value,
        decision=row.decision,  # type: ignore[arg-type]
        shortfall=_shortfall(level, row.edge),
        missing=list(row.missing_json or []),
        model_version=row.model_version,
        bookmakers=review.get("bookmakers"),
        history_matches=review.get("history_matches"),
        measured=row.market_key in MEASURED_AGAINST_ODDS,
    )


#: Los partidos que trae como mucho una busqueda por equipo.
MAX_TEAM_EVENTS = 60
#: Quien busca "Atletico" espera encontrar "Atlético".
_ACCENTS = ("áàâäãåéèêëíìîïóòôöõøúùûüñçşğıćčšž", "aaaaaaeeeeiiiioooooouuuuncsgiccsz")


def _plain(name: str) -> str:
    return name.strip().lower().translate(str.maketrans(*_ACCENTS))


#: Tope de partidos de una busqueda en todo el calendario.
MAX_CALENDAR_EVENTS = 200


def _upcoming(now: datetime) -> tuple[ColumnElement[bool], ...]:
    """Los partidos por jugar del calendario que se carga."""
    end = day_bounds(local_day(now) + timedelta(days=get_settings().sports_fixture_days))[1]
    return (SportsEvent.status == "scheduled", SportsEvent.starts_at > now, SportsEvent.starts_at < end)


@router.get("/competitions", response_model=SportsCatalogResponse)
def list_competitions(db: DbSession, sport: SportName) -> SportsCatalogResponse:
    """Las ligas encendidas de un deporte y, en el tenis, sus torneos. Una liga con varias
    temporadas sale una vez. No depende del dia: con cuantos partidos quedan y cuando es
    el proximo, se puede decir por que un dia no tiene ninguno."""
    now = current_time()
    counted = (
        select(
            SportsEvent.competition_id,
            func.count().label("upcoming"),
            func.min(SportsEvent.starts_at).label("next_at"),
        )
        .where(*_upcoming(now))
        .group_by(SportsEvent.competition_id)
        .subquery()
    )
    rows = db.execute(
        select(SportsCompetition, func.coalesce(counted.c.upcoming, 0), counted.c.next_at)
        .outerjoin(counted, counted.c.competition_id == SportsCompetition.id)
        .where(SportsCompetition.sport == sport, SportsCompetition.enabled.is_(True))
        .order_by(SportsCompetition.season.desc())
    ).tuples()
    leagues: dict[tuple[str, str], list[tuple[SportsCompetition, int, datetime | None]]] = {}
    for comp, upcoming, next_at in rows:
        leagues.setdefault((comp.provider, comp.provider_ref), []).append((comp, upcoming, next_at))
    images = image_paths(db, [seasons[0][0].image_url for seasons in leagues.values()])

    def position(ref: str) -> tuple[bool, int]:
        # Las del catalogo, en su orden; las demas, despues.
        order = sports_catalog.load_order(sport, ref)
        return order < 0, order

    competitions = [
        SportsCatalogCompetition(
            id=seasons[0][0].id,
            name=seasons[0][0].name,
            country=seasons[0][0].country,
            image=images.get(seasons[0][0].image_url or ""),
            upcoming=sum(n for _, n, _ in seasons),
            next_at=min((at for _, _, at in seasons if at is not None), default=None),
        )
        for _, seasons in sorted(leagues.items(), key=lambda kv: (position(kv[0][1]), kv[1][0][0].name))
    ]
    tournaments = db.execute(
        select(SportsEvent.tournament, func.count(), func.min(SportsEvent.starts_at))
        .join(SportsCompetition, SportsCompetition.id == SportsEvent.competition_id)
        .where(
            SportsCompetition.sport == sport,
            SportsCompetition.enabled.is_(True),
            SportsEvent.tournament.is_not(None),
            *_upcoming(now),
        )
        .group_by(SportsEvent.tournament)
        .order_by(SportsEvent.tournament)
    ).tuples()
    return SportsCatalogResponse(
        competitions=competitions,
        tournaments=[
            SportsCatalogTournament(name=name, upcoming=n, next_at=at) for name, n, at in tournaments if name
        ],
    )


def _seasons_of(competition: uuid.UUID) -> Select[tuple[uuid.UUID]]:
    """Todas las temporadas de esa liga."""
    chosen = aliased(SportsCompetition)
    return select(SportsCompetition.id).join(
        chosen,
        and_(
            chosen.id == competition,
            chosen.sport == SportsCompetition.sport,
            chosen.provider == SportsCompetition.provider,
            chosen.provider_ref == SportsCompetition.provider_ref,
        ),
    )


@router.get("/events", response_model=SportsEventListResponse)
def list_events(
    db: DbSession,
    sport: SportName,
    day: date | None = Query(default=None, alias="date", description="Dia de Bogota; por defecto, hoy"),
    competition: uuid.UUID | None = None,
    team: str | None = Query(default=None, min_length=2, max_length=60, description="Parte del nombre de un equipo"),
    all_days: bool = Query(default=False, description="Todo el calendario cargado, sin mirar el dia"),
    tournament: str | None = Query(default=None, max_length=120, description="Tenis: el nombre del torneo"),
    modality: ModalityName = "prematch",
) -> SportsEventListResponse:
    """Antes del partido (`prematch`): los que faltan por jugar en un dia (de Bogota), de
    las ligas encendidas. Con `team`, los de ese equipo o jugador en todo el calendario
    cargado, sin mirar el dia; con `all_days`, los primeros 200 de ese calendario. En vivo (`live`): los que van en juego ahora y se pueden
    analizar, con su marcador, sin mirar el dia. Los terminados, aplazados y cancelados no
    salen en ninguna."""
    now = current_time()
    if modality == "live":
        return _live_events(db, sport, competition, team, now)
    today = local_day(now)
    last_day = today + timedelta(days=get_settings().sports_fixture_days)
    start, end = day_bounds(day or today)
    if team is not None or all_days:
        start, end = day_bounds(today)[0], day_bounds(last_day)[1]
    query = (
        select(SportsEvent, SportsCompetition)
        .join(SportsCompetition, SportsCompetition.id == SportsEvent.competition_id)
        .where(
            SportsCompetition.sport == sport,
            SportsCompetition.enabled.is_(True),
            SportsEvent.starts_at >= start,
            SportsEvent.starts_at < end,
            SportsEvent.status == "scheduled",
            SportsEvent.starts_at > now,
        )
        .order_by(SportsEvent.starts_at, SportsEvent.id)
    )
    if competition is not None:
        query = query.where(SportsCompetition.id.in_(_seasons_of(competition)))
    if tournament is not None:
        query = query.where(SportsEvent.tournament == tournament)
    if all_days:
        query = query.limit(MAX_CALENDAR_EVENTS)
    if team is not None:
        named = _named(sport, team)
        query = query.where(SportsEvent.home_id.in_(named) | SportsEvent.away_id.in_(named)).limit(MAX_TEAM_EVENTS)
    on = sports_modalities.is_on(db, sport, "prematch")
    rows = db.execute(query).tuples().all() if on else []
    seen = last_odds(db, [ev.id for ev, _ in rows], now)
    running = {c.provider: _odds_running(db, c, now) for _, c in rows}
    events = []
    for item, (ev, comp) in zip(_event_items(db, rows), rows, strict=True):
        data_status = status_of(seen, ev.id, now)
        state = odds_state(data_status, ev.odds_checked_at, seen.get(ev.id), running=running[comp.provider])
        events.append(
            SportsEventListItem(
                **item.model_dump(),
                data_status=data_status.value,
                odds_state=None if state is None else state.value,
                odds_checked_at=ev.odds_checked_at,
                live=None,
            )
        )
    return SportsEventListResponse(events=events, last_day=last_day, live_read_at=None)


def _odds_running(db: DbSession, comp: SportsCompetition, now: datetime) -> bool:
    return sports_sync.odds_running(db, comp.provider, comp.sport, now, ODDS_MAX_AGE)


def _named(sport: str, team: str) -> Select[tuple[uuid.UUID]]:
    """Los equipos o jugadores con ese texto en el nombre, sin mirar las tildes."""
    return select(SportsParticipant.id).where(
        SportsParticipant.sport == sport,
        func.translate(func.lower(SportsParticipant.name), *_ACCENTS).contains(_plain(team), autoescape=True),
    )


def _live_events(
    db: DbSession, sport: str, competition: uuid.UUID | None, team: str | None, now: datetime
) -> SportsEventListResponse:
    last_day = local_day(now) + timedelta(days=get_settings().sports_fixture_days)
    if sport != Sport.football.value:
        return SportsEventListResponse(events=[], last_day=last_day, live_read_at=None)
    playing = sports_live.live_now(db, Analyzer(db, now))
    seasons = None if competition is None else set(db.scalars(_seasons_of(competition)))
    matches = [m for m in playing.matches if seasons is None or m[1].id in seasons]
    if team is not None:
        named = set(db.scalars(_named(sport, team)))
        matches = [m for m in matches if m[0].home_id in named or m[0].away_id in named]
    events = [
        SportsEventListItem(
            **item.model_dump(), data_status=None, odds_state=None, odds_checked_at=ev.odds_checked_at, live=_live_item(view)
        )
        for item, (ev, _, view) in zip(_event_items(db, [(e, c) for e, c, _ in matches]), matches, strict=True)
    ]
    return SportsEventListResponse(events=events, last_day=last_day, live_read_at=playing.read_at)


@router.get("/modalities", response_model=SportsModalitiesResponse)
def list_modalities(db: DbSession) -> SportsModalitiesResponse:
    """Que se puede analizar de cada deporte antes del partido y en vivo."""
    return modalities_response(db)


def _check_prematch(db: DbSession, comp: SportsCompetition) -> None:
    if not sports_modalities.is_on(db, comp.sport, "prematch"):
        raise _conflict("modality_off", "El análisis antes del partido no está disponible por ahora en este deporte")


@router.get("/events/{event_id}", response_model=SportsEventItem)
def read_event(event_id: uuid.UUID, db: DbSession) -> SportsEventItem:
    """Un partido de una liga encendida: con el se abre "Analizar mi apuesta" desde el
    analisis de ese partido."""
    return _event_items(db, [_visible_event(db, event_id)])[0]


@router.get("/events/{event_id}/analysis", response_model=SportsAnalysisResponse)
def analyze_event(event_id: uuid.UUID, db: DbSession) -> SportsAnalysisResponse:
    """Modo 2: cada opcion con cuota del partido, de los mercados encendidos y ordenadas de
    la mejor a la peor (primero el nivel), y la mejor.
    Sin cuotas vigentes, la estimacion preliminar de cada mercado, sin recomendacion."""
    event, comp = _visible_event(db, event_id)
    now = current_time()
    analyzer = Analyzer(db, now)
    view = sports_live.live_view(db, analyzer, event, comp)
    if view is not None:
        return _live_analysis(db, analyzer, event, comp, view)
    _check_prematch(db, comp)
    result = analyzer.analyze(event, comp)
    evaluations = [a.evaluation for a in result.analyzed]
    best = best_of(evaluations)
    closest = closest_of(evaluations) if best is None else None
    names = _player_names(db, {a.player_id for a in result.analyzed})
    data_status = result.status if event.status == "scheduled" and event.starts_at > now else None
    preliminary = (
        analyzer.preliminary(event, comp) if data_status in (DataStatus.pending_odds, DataStatus.stale_odds) else []
    )
    state = None
    if data_status is not None:
        state = odds_state(
            data_status, event.odds_checked_at, result.odds_stale_since, running=_odds_running(db, comp, now)
        )
    best_item = next((_analyzed_item(a, names) for a in result.analyzed if a.evaluation is best), None)
    closest_item = next((_analyzed_item(a, names) for a in result.analyzed if a.evaluation is closest), None)
    return SportsAnalysisResponse(
        event=_event_items(db, [(event, comp)])[0],
        evaluations=[_analyzed_item(a, names) for a in _in_order(result.analyzed)],
        best=best_item,
        closest=closest_item,
        decision=Decision.recommend.value if best is not None else Decision.no_bet.value,
        markets_reviewed=result.markets,
        odds_captured_at=result.odds_captured_at,
        odds_stale_since=result.odds_stale_since,
        data_status=None if data_status is None else data_status.value,
        odds_state=None if state is None else state.value,
        odds_checked_at=event.odds_checked_at,
        preliminary=[
            SportsPreliminaryItem(
                market_key=p.market_key,
                period=p.period.value,
                set_number=p.set_number,
                line=p.line,
                selection=p.selection,
                model_probability=p.probability,
                model_version=p.model_version,
            )
            for p in preliminary
        ],
        live=None,
        recommendation_id=None,
    )


def _live_item(view: sports_live.LiveView) -> SportsLiveStatus:
    state = view.state
    return SportsLiveStatus(
        status=view.status,
        phase=None if state is None else state.phase.value,
        minute=None if state is None else int(state.minute),
        home_goals=None if state is None else state.home_goals,
        away_goals=None if state is None else state.away_goals,
        age_seconds=view.age_seconds,
        refresh_seconds=view.refresh_seconds,
    )


def _live_analysis(
    db: DbSession, analyzer: Analyzer, event: SportsEvent, comp: SportsCompetition, view: sports_live.LiveView
) -> SportsAnalysisResponse:
    """El partido en juego: solo sus lineas de goles abiertas, como va en ese momento."""
    analyzed = sports_live.analyze(analyzer, event, comp, view)
    emitted = sports_live.emit(db, event, view, analyzed)
    return SportsAnalysisResponse(
        event=_event_items(db, [(event, comp)])[0],
        evaluations=[_analyzed_item(a, {}) for a in _in_order(analyzed)],
        best=None if emitted is None else _analyzed_item(emitted[0], {}),
        decision=Decision.no_bet.value if emitted is None else Decision.recommend.value,
        markets_reviewed=len({(a.evaluation.period, a.evaluation.line) for a in analyzed}),
        odds_captured_at=view.captured_at,
        live=_live_item(view),
        recommendation_id=None if emitted is None else emitted[1],
    )


@router.get("/events/{event_id}/players", response_model=SportsEventPlayersResponse)
def list_event_players(event_id: uuid.UUID, db: DbSession) -> SportsEventPlayersResponse:
    """Los jugadores del partido para los mercados de jugador: los de su ultimo
    partido registrado con alguno de los dos equipos. Vacia fuera de la NBA."""
    event, _ = _visible_event(db, event_id)
    return SportsEventPlayersResponse(
        players=[SportsPlayerItem(id=p.id, name=p.name, side=p.side) for p in event_players(db, event)]  # type: ignore[arg-type]
    )


def _team_facts(side: Literal["home", "away"], facts: TeamFacts, *, venue: bool) -> SportsTeamFacts:
    def averages(a: Averages | None) -> SportsAverages | None:
        return None if a is None else SportsAverages(games=a.games, own=a.own, rival=a.rival)

    return SportsTeamFacts(
        side=side, games=facts.games, hits=facts.hits, voids=facts.voids, as_rival=facts.as_rival,
        averages=averages(facts.averages), venue=averages(facts.venue) if venue else None,
    )  # fmt: skip


@router.get("/events/{event_id}/facts", response_model=SportsFactsResponse)
def option_background(
    event_id: uuid.UUID,
    db: DbSession,
    market_key: Annotated[str, Query(max_length=60)],
    selection: Annotated[str, Query(max_length=20)],
    period: PeriodName = "full",
    line: Annotated[Decimal | None, Query(ge=-999, le=999, decimal_places=2)] = None,
    set_number: Annotated[int | None, Query(ge=1, le=5)] = None,
    player_id: uuid.UUID | None = None,
) -> SportsFactsResponse:
    """Los ultimos partidos de los dos equipos, o del jugador, y en cuantos se cumplio
    la opcion. Vacia si no hay datos suficientes. No cambia la recomendacion."""
    # Una recomendacion ya publicada se sigue mostrando aunque su liga se apague.
    event, comp = _visible_event_any(db, event_id)
    spec, tramo = _check_option(comp, market_key, period, selection, line, set_number)
    if is_player_market(spec.key) != (player_id is not None):
        raise _invalid("player_required", "Un mercado de jugador va con su jugador, y los demás sin él")
    facts = option_facts(
        db, event, comp, spec, tramo, selection, None if line is None else float(line), set_number, player_id
    )
    # El tenis no tiene local: el "local" es solo el orden en que los da el proveedor.
    venue = comp.sport != "tennis"
    teams = []
    if facts.home is not None and facts.away is not None:
        teams = [_team_facts("home", facts.home, venue=venue), _team_facts("away", facts.away, venue=venue)]
    p, r = facts.player, facts.referee
    return SportsFactsResponse(
        teams=teams,
        player=None
        if p is None
        else SportsPlayerFacts(games=p.games, hits=p.hits, voids=p.voids, average=p.average, minutes=p.minutes),
        referee=None if r is None else SportsRefereeFacts(name=r.name, games=r.games, average=r.average),
    )


def _daily_response(db: DbSession, sport: SportName) -> SportsDailyResponse:
    state = daily(db, sport, current_time())
    row, shown, captured = state.row, None, None
    if row is not None:
        event, comp = _visible_event_any(db, row.event_id)
        shown = SportsDailyRecommendation(
            id=row.id,
            event=_event_items(db, [(event, comp)])[0],
            evaluation=_row_item(row, _player_names(db, {row.player_id})),
        )
        captured = (row.review_json or {}).get("odds_captured_at")
    return SportsDailyResponse(
        sport=sport,
        day=state.day,
        status=state.status,
        decision=Decision.no_bet.value if shown is None else Decision.recommend.value,
        recommendation=shown,
        odds_captured_at=None if captured is None else datetime.fromisoformat(captured),
        updated_at=state.updated_at,
    )


@router.get("/daily", response_model=SportsDailyResponse)
def daily_recommendation(db: DbSession, sport: SportName) -> SportsDailyResponse:
    """Modo 1: la recomendacion vigente del deporte. La revisa el job en cada corrida;
    si lleva media hora sin hacerlo, la revisa esta consulta."""
    return _daily_response(db, sport)


def _overall_key(shown: SportsDailyRecommendation) -> RankKey:
    """El mismo orden que dentro de un deporte."""
    e = shown.evaluation
    assert e.model_probability is not None and e.market_probability is not None
    return rank_key(
        Band(e.band), e.model_probability, e.market_probability, e.market_key, e.period, e.line, e.selection
    )


@router.get("/daily/overall", response_model=SportsDailyOverallResponse)
def daily_overall(db: DbSession) -> SportsDailyOverallResponse:
    """Modo 1, general: la mejor de las vigentes de todos los deportes, con la misma regla
    que dentro de un deporte (primero el nivel, y despues la mayor diferencia entre la
    estimacion y la probabilidad de la cuota). No guarda nada aparte."""
    per_sport = [_daily_response(db, s.value) for s in Sport]
    candidates = [d for d in per_sport if d.recommendation is not None]
    best = min(candidates, key=lambda d: _overall_key(d.recommendation)) if candidates else None  # type: ignore[arg-type]
    pending = any(d.status == "pending" for d in per_sport)
    reviews = [d.updated_at for d in per_sport if d.updated_at is not None]
    return SportsDailyOverallResponse(
        day=per_sport[0].day,
        status="published" if best is not None else "pending" if pending else "empty",
        decision=Decision.no_bet.value if best is None else Decision.recommend.value,
        sport=None if best is None else best.sport,
        recommendation=None if best is None else best.recommendation,
        updated_at=best.updated_at if best is not None else max(reviews, default=None),
        sports=per_sport,
    )


@router.get("/live/best", response_model=SportsLiveBestResponse)
def best_live(db: DbSession) -> SportsLiveBestResponse:
    """La mejor recomendacion en vivo: una sola entre los partidos de futbol en juego, solo
    de goles, o ninguna. Se mide aparte de la del dia."""
    analyzer = Analyzer(db, current_time())
    playing = sports_live.live_now(db, analyzer)
    best = sports_live.best_live(db, analyzer, playing)
    if best is not None:
        state: LiveBestStatusName = "published"
    elif playing.read_at is None:
        state = "unavailable"
    else:
        state = "empty" if playing.matches else "no_matches"
    return SportsLiveBestResponse(
        status=state,
        matches=len(playing.matches),
        recommendation=None
        if best is None
        else SportsDailyRecommendation(
            id=best.recommendation_id,
            event=_event_items(db, [(best.event, best.comp)])[0],
            evaluation=_analyzed_item(best.chosen, {}),
        ),
        live=None if best is None else _live_item(best.view),
        read_at=playing.read_at,
        refresh_seconds=playing.refresh_seconds,
    )


def _visible_event_any(db: DbSession, event_id: uuid.UUID) -> tuple[SportsEvent, SportsCompetition]:
    """El partido de una recomendacion ya publicada, aunque su liga se haya apagado despues."""
    row = db.execute(
        select(SportsEvent, SportsCompetition)
        .join(SportsCompetition, SportsCompetition.id == SportsEvent.competition_id)
        .where(SportsEvent.id == event_id)
    ).first()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Partido no encontrado")
    return row[0], row[1]


def _user_evaluation(
    analyzer: Analyzer,
    event: SportsEvent,
    comp: SportsCompetition,
    spec: MarketSpec,
    period: Period,
    line: Decimal | None,
    selection: str,
    odds: Decimal,
    set_number: int | None,
    player_id: uuid.UUID | None = None,
) -> Analyzed:
    """La evaluacion de una opcion con la cuota del usuario (modo 3)."""
    if not analyzer.config(comp, spec.key).enabled:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"code": "market_unavailable", "message": "Mercado no disponible"},
        )
    try:
        return analyzer.evaluate_user(
            event, comp, spec, period, None if line is None else float(line), selection, float(odds), set_number,
            player_id,
        )  # fmt: skip
    except ValueError as exc:
        raise _invalid("not_evaluable", f"No se puede evaluar esa apuesta: {exc}") from None


def _user_bet_row(
    analyzed: Analyzed, event: SportsEvent, user_id: uuid.UUID, line: Decimal | None
) -> SportsRecommendation:
    return recommendation_row(
        analyzed, event.id, mode="user_bet", odds_source="user", user_id=user_id,
        line=None if line is None else Decimal(line),
    )  # fmt: skip


@router.post("/evaluate", response_model=SportsEvaluationResponse)
def evaluate_bet(payload: SportsEvaluateRequest, db: DbSession, user: CurrentUser) -> SportsEvaluationResponse:
    """Modo 3: evalua la opcion, la linea y la cuota que escribe el usuario, y la guarda."""
    event, comp = _visible_event(db, payload.event_id)
    spec, period = _check_option(
        comp, payload.market_key, payload.period, payload.selection, payload.line, payload.set_number
    )
    _check_player(db, event, spec, payload.player_id)
    now = current_time()
    analyzer = Analyzer(db, now)
    view = sports_live.live_view(db, analyzer, event, comp)
    if view is None:
        _check_not_started(event, now)
        _check_prematch(db, comp)
        analyzed = _user_evaluation(
            analyzer, event, comp, spec, period, payload.line, payload.selection, payload.odds,
            payload.set_number, payload.player_id,
        )  # fmt: skip
    else:
        analyzed = _live_user_evaluation(analyzer, event, comp, view, spec, period, payload)
    row = _user_bet_row(analyzed, event, user.id, payload.line)
    db.add(row)
    db.commit()
    db.refresh(row)
    return SportsEvaluationResponse(
        id=row.id,
        event=_event_items(db, [(event, comp)])[0],
        evaluation=_analyzed_item(analyzed, _player_names(db, {analyzed.player_id})),
        live=None if view is None else _live_item(view),
    )


def _live_user_evaluation(
    analyzer: Analyzer, event: SportsEvent, comp: SportsCompetition, view: sports_live.LiveView, spec: MarketSpec,
    period: Period, payload: SportsEvaluateRequest,
) -> Analyzed:  # fmt: skip
    if spec.key != sports_live.MARKET:
        raise _conflict("live_market_unavailable", "Con el partido en juego solo se analizan los goles")
    if period is Period.second_half:
        raise _conflict(
            "live_market_unavailable", "Con el partido en juego se analizan los goles del partido y del primer tiempo"
        )
    analyzed = sports_live.evaluate_user(
        analyzer, event, comp, view, spec.key, period, payload.line, payload.selection, payload.odds
    )
    if analyzed is None:
        raise _conflict("live_unavailable", "Ahora mismo no se puede analizar este partido en vivo")
    return analyzed


# ---------- Combinadas ----------


def _with_leg(exc: HTTPException, leg: int) -> HTTPException:
    """El mismo error de la seleccion, con su indice en `detail.leg`."""
    detail = exc.detail
    if isinstance(detail, dict):
        detail = {**detail, "leg": leg}
    else:
        detail = {"code": "event_not_found", "message": str(detail), "leg": leg}
    return HTTPException(status_code=exc.status_code, detail=detail)


@router.post("/parlays/evaluate", response_model=SportsParlayEvaluationResponse)
def evaluate_parlay(
    payload: SportsParlayEvaluateRequest, db: DbSession, user: CurrentUser
) -> SportsParlayEvaluationResponse:
    """Analiza una combinada de 2 a 6 selecciones de partidos distintos que no han empezado.

    Cada selección se evalúa como en "Analizar mi apuesta", y la combinada, como un
    conjunto: su nivel sale de sus cifras y nunca pasa del de su mejor selección. Si una
    selección no se puede analizar, se rechaza todo y el error trae su posición en
    `detail.leg`.
    """
    seen: set[uuid.UUID] = set()
    for i, leg in enumerate(payload.legs):
        if leg.event_id in seen:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail={"code": "same_event", "message": "Dos selecciones son del mismo partido", "leg": i},
            )
        seen.add(leg.event_id)
    now = current_time()
    analyzer = Analyzer(db, now)
    found: list[tuple[SportsEvent, SportsCompetition, Analyzed, SportsEvaluateRequest]] = []
    for i, leg in enumerate(payload.legs):
        try:
            event, comp = _visible_event(db, leg.event_id)
            spec, period = _check_option(
                comp, leg.market_key, leg.period, leg.selection, leg.line, leg.set_number
            )
            if leg.line is not None and (leg.line * 2) % 1 != 0:
                raise _invalid("quarter_line_in_parlay", "Una línea de cuarto va solo en una apuesta sencilla")
            _check_player(db, event, spec, leg.player_id)
            _check_not_started(event, now)
            _check_prematch(db, comp)
            analyzed = _user_evaluation(
                analyzer, event, comp, spec, period, leg.line, leg.selection, leg.odds, leg.set_number,
                leg.player_id,
            )  # fmt: skip
        except HTTPException as exc:
            raise _with_leg(exc, i) from None
        found.append((event, comp, analyzed, leg))
    combined = parlay.combine(
        [a.evaluation for _, _, a, _ in found],
        [analyzer.config(comp, a.evaluation.market_key).thresholds for _, comp, a, _ in found],
    )
    total = parlay.total_odds([leg.odds for leg in payload.legs])
    rows = [_user_bet_row(a, event, user.id, leg.line) for event, _, a, leg in found]
    db.add_all(rows)
    db.flush()
    analysis = SportsParlayAnalysis(
        user_id=user.id, decision=combined.decision.value, total_odds=total,
        model_probability=combined.model_probability, market_probability=combined.market_probability,
        edge=combined.edge,
    )  # fmt: skip
    db.add(analysis)
    db.flush()
    db.add_all(
        SportsParlayAnalysisLeg(analysis_id=analysis.id, position=i, recommendation_id=row.id)
        for i, row in enumerate(rows)
    )
    db.commit()
    names = _player_names(db, {a.player_id for _, _, a, _ in found})
    items = _event_items(db, [(event, comp) for event, comp, _, _ in found])
    return SportsParlayEvaluationResponse(
        id=analysis.id,
        decision=combined.decision.value,
        total_odds=float(total),
        model_probability=combined.model_probability,
        market_probability=combined.market_probability,
        edge=combined.edge,
        band=combined.band.value,
        shortfall=None if combined.shortfall is None else combined.shortfall.value,
        legs=[
            SportsParlayLegEvaluation(
                recommendation_id=row.id, event=item, evaluation=_analyzed_item(a, names)
            )
            for row, item, (_, _, a, _) in zip(rows, items, found, strict=True)
        ],
    )


# ---------- Gestion de capital y registro de apuestas (tarea 9) ----------

_STOP_MESSAGES = {
    StopReason.bankroll_exhausted: "El capital disponible no cubre esa apuesta",
    StopReason.loss_limit: "Esa apuesta podría pasar tu límite de pérdida",
    StopReason.max_exposure: "Esa apuesta pasa tu exposición máxima",
}


def _conflict(code: str, message: str, **extra: object) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_409_CONFLICT, detail={"code": code, "message": message, **extra}
    )


def _currency_locked(currency: str) -> HTTPException:
    return _conflict(
        "currency_locked", f"Tus montos ya van en {currency}: la moneda no se puede cambiar", currency=currency
    )


def _stake_currency(
    db: DbSession, user_id: uuid.UUID, bankroll: SportsBankroll | None, sent: str | None
) -> str:
    """La moneda de un monto nuevo: la de la cuenta; la que manda el usuario solo
    vale si es esa misma o si todavia no hay ninguna."""
    current = used_currency(db, user_id) if bankroll is None else bankroll.currency
    if current is None:
        if sent is None:
            raise _invalid("currency_required", "Indica la moneda del monto")
        return sent
    if sent is not None and sent != current:
        raise _currency_locked(current)
    return current


def _check_limits(
    db: DbSession, bankroll: SportsBankroll, simulated: bool, stake_cents: int, *, exclude: uuid.UUID | None = None
) -> None:
    """409 si los limites del capital no dejan ese monto; `exclude`, la que se corrige."""
    state = account_state(bankroll, load_account(db, bankroll.user_id, simulated), exclude=exclude)
    reason = check_stake(state, bankroll, stake_cents)
    if reason is not None:
        raise _conflict(reason.value, _STOP_MESSAGES[reason], max_stake_cents=state.max_stake_cents)


def _state(db: DbSession, bankroll: SportsBankroll, simulated: bool) -> SportsBankrollState:
    account = load_account(db, bankroll.user_id, simulated)
    s = account_state(bankroll, account)
    current = account.current
    summaries = [(ledger.stage, account.summary(ledger)) for ledger in account.ledgers]
    return SportsBankrollState(
        balance_cents=s.balance_cents,
        open_exposure_cents=s.open_exposure_cents,
        max_stake_cents=s.max_stake_cents,
        stop_reason=None if s.stop_reason is None else s.stop_reason.value,
        stop_by_open_bets=s.stop_by_open_bets,
        near_loss_limit=s.near_loss_limit,
        stage_number=current.stage.number,
        stage_started_at=current.stage.started_at,
        initial_cents=current.stage.initial_cents,
        profit_cents=s.profit_cents,
        movements_cents=summaries[-1][1].movements_cents,
        stage_unused=stage_unused(account),
        movements=[
            SportsMovementItem(
                id=m.id,
                kind=m.kind,  # type: ignore[arg-type]
                amount_cents=m.amount_cents,
                created_at=m.created_at,
                voided_at=m.voided_at,
            )
            for m in reversed(current.movements)
        ],
        previous_stages=[
            SportsStageItem(
                number=stage.number,
                started_at=stage.started_at,
                closed_at=stage.closed_at,
                initial_cents=stage.initial_cents,
                final_cents=x.balance_cents,
                profit_cents=x.total.profit_cents,
                movements_cents=x.movements_cents,
            )
            for stage, x in reversed(summaries)
            if stage.closed_at is not None
        ],
        all_stages_profit_cents=sum(x.total.profit_cents for _, x in summaries),
    )


def _bankroll_response(
    db: DbSession, bankroll: SportsBankroll | None, user_id: uuid.UUID
) -> SportsBankrollResponse:
    if bankroll is None:
        return SportsBankrollResponse(settings=None, real=None, simulated=None, currency=used_currency(db, user_id))
    return SportsBankrollResponse(
        settings=SportsBankrollSettings(
            currency=bankroll.currency,
            loss_limit_cents=bankroll.loss_limit_cents,
            max_exposure_cents=bankroll.max_exposure_cents,
        ),
        real=_state(db, bankroll, False),
        simulated=_state(db, bankroll, True),
        currency=bankroll.currency,
    )


@router.get("/bankroll", response_model=SportsBankrollResponse)
def read_bankroll(db: DbSession, user: CurrentUser) -> SportsBankrollResponse:
    """El capital configurado y el estado de las cuentas real y simulada."""
    return _bankroll_response(db, get_bankroll(db, user.id), user.id)


@router.put("/bankroll", response_model=SportsBankrollResponse)
def save_bankroll(payload: SportsBankrollUpdate, db: DbSession, user: CurrentUser) -> SportsBankrollResponse:
    """Configura el capital, que es opcional. La primera vez, con el capital
    inicial, abre la etapa 1 de la cuenta real y de la simulada; las apuestas de
    antes quedan fuera de el. Despues el capital inicial no se cambia por aqui.
    La moneda no cambia si ya hay apuestas con monto o movimientos."""
    bankroll = lock_account(db, user.id)
    used = used_currency(db, user.id)
    if used is not None and used != payload.currency:
        raise _currency_locked(used)
    if bankroll is None:
        if payload.initial_cents is None:
            raise _invalid("initial_required", "Escribe tu capital inicial")
        now = current_time()
        db.add_all(
            SportsBankrollStage(
                user_id=user.id, simulated=simulated, number=1, initial_cents=payload.initial_cents, started_at=now
            )
            for simulated in (False, True)
        )
        bankroll = SportsBankroll(user_id=user.id)
        db.add(bankroll)
    elif bankroll.currency != payload.currency and db.scalar(
        select(SportsBankrollMovement.id)
        .join(SportsBankrollStage, SportsBankrollStage.id == SportsBankrollMovement.stage_id)
        .where(SportsBankrollStage.user_id == user.id)
        .limit(1)
    ):
        raise _currency_locked(bankroll.currency)
    elif payload.initial_cents is not None and any(
        open_stage(db, user.id, simulated).initial_cents != payload.initial_cents for simulated in (False, True)
    ):
        raise _conflict(
            "initial_locked", "El capital inicial ya está fijado: recarga, retira o empieza una etapa nueva"
        )
    bankroll.currency = payload.currency
    bankroll.loss_limit_cents = payload.loss_limit_cents
    bankroll.max_exposure_cents = payload.max_exposure_cents
    db.commit()
    db.refresh(bankroll)
    return _bankroll_response(db, bankroll, user.id)


def _locked_bankroll(db: DbSession, user_id: uuid.UUID) -> SportsBankroll:
    bankroll = get_bankroll(db, user_id, lock=True)
    if bankroll is None:
        raise _conflict("bankroll_not_configured", "Primero configura tu capital")
    return bankroll


@router.post(
    "/bankroll/movements", response_model=SportsBankrollResponse, status_code=status.HTTP_201_CREATED
)
def register_movement(payload: SportsMovementCreate, db: DbSession, user: CurrentUser) -> SportsBankrollResponse:
    """Anota una recarga o un retiro en la etapa abierta. Cambia el saldo, nunca
    el resultado ni el limite de perdida. Un retiro no pasa de lo disponible."""
    bankroll = _locked_bankroll(db, user.id)
    try:
        add_movement(
            db, bankroll, payload.simulated, MovementKind(payload.kind), payload.amount_cents, current_time()
        )
    except StageError as exc:
        raise _conflict(exc.code, exc.message, **exc.extra) from None
    db.commit()
    return _bankroll_response(db, bankroll, user.id)


@router.post("/bankroll/movements/{movement_id}/void", response_model=SportsBankrollResponse)
def cancel_movement(movement_id: uuid.UUID, db: DbSession, user: CurrentUser) -> SportsBankrollResponse:
    """Anula un movimiento mal anotado de la etapa abierta: queda a la vista y no cuenta."""
    bankroll = get_bankroll(db, user.id, lock=True)
    try:
        found = bankroll is not None and void_movement(db, bankroll, movement_id, current_time())
    except StageError as exc:
        raise _conflict(exc.code, exc.message, **exc.extra) from None
    if not found:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Movimiento no encontrado")
    db.commit()
    return _bankroll_response(db, bankroll, user.id)


@router.post("/bankroll/stages", response_model=SportsBankrollResponse, status_code=status.HTTP_201_CREATED)
def open_new_stage(payload: SportsStageCreate, db: DbSession, user: CurrentUser) -> SportsBankrollResponse:
    """Cierra la etapa abierta y empieza otra, de inmediato y con el resultado en
    cero; las pendientes pasan a la nueva. Una etapa sin usar solo cambia su
    capital inicial."""
    bankroll = _locked_bankroll(db, user.id)
    try:
        start_stage(
            db,
            bankroll,
            payload.simulated,
            payload.stage_number,
            payload.stage_unused,
            payload.initial_cents,
            current_time(),
        )
    except StageError as exc:
        raise _conflict(exc.code, exc.message, **exc.extra) from None
    db.commit()
    return _bankroll_response(db, bankroll, user.id)


def _bet_items(
    db: DbSession, bets: Sequence[SportsBet], account: Account
) -> list[SportsBetItem]:
    balances = balances_after(account)
    ids = {b.event_id for b in bets}
    rows = (
        db.execute(
            select(SportsEvent, SportsCompetition)
            .join(SportsCompetition, SportsCompetition.id == SportsEvent.competition_id)
            .where(SportsEvent.id.in_(ids))
        )
        .tuples()
        .all()
        if ids
        else []
    )
    events = {item.id: item for item in _event_items(db, [(ev, comp) for ev, comp in rows])}
    corrections = _corrections(db, {b.id for b in bets})
    names = _player_names(db, {b.player_id for b in bets})
    return [
        SportsBetItem(
            id=b.id,
            event=events[b.event_id],
            recommendation_id=b.recommendation_id,
            market_key=b.market_key,
            period=b.period,  # type: ignore[arg-type]
            set_number=b.set_number,
            line=None if b.line is None else float(b.line),
            selection=b.selection,
            player_id=b.player_id,
            player_name=None if b.player_id is None else names.get(b.player_id),
            odds=float(b.odds),
            stake_cents=b.stake_cents,
            currency=b.currency,
            simulated=b.simulated,
            status=b.status,  # type: ignore[arg-type]
            profit_cents=b.profit_cents,
            balance_after_cents=balances.get(b.id),
            stage_number=account.number_of(b),
            created_at=b.created_at,
            settled_at=b.settled_at,
            corrected_at=b.corrected_at,
            correction_reason=b.correction_reason,
            corrections=corrections.get(b.id, []),
        )
        for b in bets
    ]


def _correction_entry(c: SportsBetCorrectionRow | SportsParlayCorrectionRow) -> SportsBetCorrectionEntry:
    return SportsBetCorrectionEntry(
        at=c.corrected_at,
        reason=c.reason,
        odds_before=None if c.odds_before is None else float(c.odds_before),
        odds_after=None if c.odds_after is None else float(c.odds_after),
        stake_before_cents=c.stake_before_cents,
        stake_after_cents=c.stake_after_cents,
        status_before=c.status_before,  # type: ignore[arg-type]
        status_after=c.status_after,  # type: ignore[arg-type]
    )


def _corrections(db: DbSession, bet_ids: set[uuid.UUID]) -> dict[uuid.UUID, list[SportsBetCorrectionEntry]]:
    """Las correcciones de las apuestas, en una sola consulta, de la mas vieja a la mas nueva."""
    if not bet_ids:
        return {}
    rows = db.execute(
        select(SportsBetCorrectionRow)
        .where(SportsBetCorrectionRow.bet_id.in_(bet_ids))
        .order_by(SportsBetCorrectionRow.seq)
    ).scalars()
    found: dict[uuid.UUID, list[SportsBetCorrectionEntry]] = {}
    for c in rows:
        found.setdefault(c.bet_id, []).append(
            _correction_entry(c)
        )
    return found


def _parlay_corrections(
    db: DbSession, parlay_ids: set[uuid.UUID]
) -> dict[uuid.UUID, list[SportsBetCorrectionEntry]]:
    """Las correcciones de las combinadas, en una sola consulta, de la mas vieja a la mas nueva."""
    if not parlay_ids:
        return {}
    rows = db.execute(
        select(SportsParlayCorrectionRow)
        .where(SportsParlayCorrectionRow.parlay_id.in_(parlay_ids))
        .order_by(SportsParlayCorrectionRow.seq)
    ).scalars()
    found: dict[uuid.UUID, list[SportsBetCorrectionEntry]] = {}
    for c in rows:
        found.setdefault(c.parlay_id, []).append(
            _correction_entry(c)
        )
    return found


def _bet_item(db: DbSession, bet: SportsBet) -> SportsBetItem:
    return _bet_items(db, [bet], load_account(db, bet.user_id, bet.simulated))[0]


def _analyzed_recommendation(
    db: DbSession, user_id: uuid.UUID, recommendation_id: uuid.UUID
) -> SportsRecommendation:
    """La recomendacion del dia, una en vivo o un "Analizar mi apuesta" propio; si no, 404."""
    rec = db.get(SportsRecommendation, recommendation_id)
    if rec is None or not (rec.mode in ("daily", "live") or rec.user_id == user_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Recomendación no encontrada")
    return rec


def _still_live(rec: SportsRecommendation | None, view: sports_live.LiveView) -> bool:
    """La recomendacion en vivo sigue en pantalla: se toman apuestas y no hubo otro gol."""
    if rec is None or rec.mode != "live" or view.status != "open" or view.state is None:
        return False
    return (rec.review_json or {}).get("score") == sports_live.score(view.state)


@router.post("/bets", response_model=SportsBetItem, status_code=status.HTTP_201_CREATED)
def register_bet(payload: SportsBetCreate, db: DbSession, user: CurrentUser) -> SportsBetItem:
    """Registra una apuesta hecha en la casa del usuario, real o simulada.

    El capital y el monto son opcionales. Con capital, un monto pasa por los
    limites (409 `loss_limit`, `bankroll_exhausted` o `max_exposure`: se puede
    registrar sin el); el primer monto de una cuenta sin capital pide `currency`,
    y despues la cuenta sigue en esa moneda. Una real se anota
    aunque el partido ya haya empezado (se hizo en la casa antes); una
    simulada, solo antes, o en vivo con la recomendacion en vivo y el mismo
    marcador. Si viene de un analisis y la cuota cambio en mas de 0,05, 409
    `odds_changed` con la evaluacion a la cuota nueva (en vivo, como va el
    partido); con `confirm_new_odds` se registra con esa evaluacion.
    """
    event, comp = _visible_event(db, payload.event_id)
    spec, period = _check_option(
        comp, payload.market_key, payload.period, payload.selection, payload.line, payload.set_number
    )
    _check_player(db, event, spec, payload.player_id)
    now = current_time()
    started = event.status != "scheduled" or event.starts_at <= now
    analyzer = Analyzer(db, now)
    # Puede consultar al proveedor y hace commit: va antes del candado del capital.
    view = sports_live.live_view(db, analyzer, event, comp) if started and payload.recommendation_id else None
    if payload.simulated and view is None:
        # Anotar tarde una simulada la inflaria con lo que ya se ve del partido.
        _check_not_started(event, now)
    bankroll = lock_account(db, user.id)

    rec: SportsRecommendation | None = None
    if payload.recommendation_id is not None:
        rec = _analyzed_recommendation(db, user.id, payload.recommendation_id)
        same = (
            rec.event_id == event.id
            and rec.market_key == spec.key
            and rec.period == period.value
            and rec.set_number == payload.set_number
            and rec.line == payload.line
            and rec.selection == payload.selection
            and rec.player_id == payload.player_id
        )
        if not same:
            raise _invalid("recommendation_mismatch", "La apuesta no es la opción analizada")
    if payload.simulated and view is not None and not _still_live(rec, view):
        _check_not_started(event, now)

    currency: str | None = None
    if payload.stake_cents is not None:
        currency = _stake_currency(db, user.id, bankroll, payload.currency)
        if bankroll is not None:
            _check_limits(db, bankroll, payload.simulated, payload.stake_cents)

    reevaluate = rec is not None and rec.odds is not None and abs(payload.odds - rec.odds) > ODDS_TOLERANCE
    analyzed: Analyzed | None = None
    if reevaluate and view is not None:
        analyzed = sports_live.evaluate_user(
            analyzer, event, comp, view, spec.key, period, payload.line, payload.selection, payload.odds
        )
    elif reevaluate and not started:
        analyzed = _user_evaluation(
            analyzer, event, comp, spec, period, payload.line, payload.selection, payload.odds,
            payload.set_number, payload.player_id,
        )  # fmt: skip
    if analyzed is not None:
        if not payload.confirm_new_odds:
            raise _conflict(
                "odds_changed",
                "La cuota cambió: revisa la evaluación con la cuota nueva antes de registrar",
                evaluation=_analyzed_item(analyzed, _player_names(db, {analyzed.player_id})).model_dump(mode="json"),
            )
        rec = _user_bet_row(analyzed, event, user.id, payload.line)
        db.add(rec)
        db.flush()

    bet = SportsBet(
        stage_id=None if bankroll is None else open_stage(db, user.id, payload.simulated).id,
        user_id=user.id,
        recommendation_id=None if rec is None else rec.id,
        event_id=event.id,
        market_key=spec.key,
        period=period.value,
        set_number=payload.set_number,
        line=payload.line,
        selection=payload.selection,
        player_id=payload.player_id,
        odds=payload.odds,
        stake_cents=payload.stake_cents,
        currency=currency,
        simulated=payload.simulated,
    )
    db.add(bet)
    db.commit()
    db.refresh(bet)
    return _bet_item(db, bet)


def _parlay_items(
    db: DbSession, parlays: Sequence[SportsParlay], account: Account
) -> list[SportsParlayItem]:
    balances = balances_after(account)
    ids = {p.id for p in parlays}
    legs = (
        db.scalars(
            select(SportsParlayLeg).where(SportsParlayLeg.parlay_id.in_(ids)).order_by(SportsParlayLeg.position)
        ).all()
        if ids
        else []
    )
    event_ids = {leg.event_id for leg in legs}
    rows = (
        db.execute(
            select(SportsEvent, SportsCompetition)
            .join(SportsCompetition, SportsCompetition.id == SportsEvent.competition_id)
            .where(SportsEvent.id.in_(event_ids))
        )
        .tuples()
        .all()
        if event_ids
        else []
    )
    events = {item.id: item for item in _event_items(db, [(ev, comp) for ev, comp in rows])}
    names = _player_names(db, {leg.player_id for leg in legs})
    by_parlay: dict[uuid.UUID, list[SportsParlayLegItem]] = {}
    for leg in legs:
        by_parlay.setdefault(leg.parlay_id, []).append(
            SportsParlayLegItem(
                event=events[leg.event_id],
                market_key=leg.market_key,
                period=leg.period,  # type: ignore[arg-type]
                set_number=leg.set_number,
                line=None if leg.line is None else float(leg.line),
                selection=leg.selection,
                player_id=leg.player_id,
                player_name=None if leg.player_id is None else names.get(leg.player_id),
                odds=float(leg.odds),
                status=leg.status,  # type: ignore[arg-type]
            )
        )
    corrections = _parlay_corrections(db, ids)
    return [
        SportsParlayItem(
            id=p.id,
            total_odds=float(p.total_odds),
            effective_odds=None if p.effective_odds is None else float(p.effective_odds),
            stake_cents=p.stake_cents,
            currency=p.currency,
            simulated=p.simulated,
            status=p.status,  # type: ignore[arg-type]
            profit_cents=p.profit_cents,
            balance_after_cents=balances.get(p.id),
            stage_number=account.number_of(p),
            created_at=p.created_at,
            settled_at=p.settled_at,
            corrected_at=p.corrected_at,
            correction_reason=p.correction_reason,
            corrections=corrections.get(p.id, []),
            legs=by_parlay.get(p.id, []),
        )
        for p in parlays
    ]


#: Lo mas que cabe en un BigInteger de Postgres: la ganancia posible no puede pasarlo.
_MAX_BIGINT = 9_223_372_036_854_775_807


def _check_payout(stake_cents: int, total_odds: Decimal) -> None:
    if Decimal(stake_cents) * (total_odds - 1) > _MAX_BIGINT:
        raise _invalid("payout_too_large", "La ganancia posible de esa combinada es demasiado grande")


@router.post("/parlays", response_model=SportsParlayItem, status_code=status.HTTP_201_CREATED)
def register_parlay(payload: SportsParlayCreate, db: DbSession, user: CurrentUser) -> SportsParlayItem:
    """Registra una combinada analizada que el usuario hizo en su casa, real o simulada.

    Las selecciones y la cuota total salen del análisis, que tiene que ser de la
    cuenta. El capital y el monto son opcionales, con las mismas reglas que una
    apuesta sencilla: el monto cuenta una vez en lo que está en juego. Una real se
    anota aunque algún partido ya haya empezado; una simulada, solo si ninguno
    empezó. El mismo análisis se puede registrar más de una vez.
    """
    analysis = db.scalar(
        select(SportsParlayAnalysis).where(
            SportsParlayAnalysis.id == payload.analysis_id, SportsParlayAnalysis.user_id == user.id
        )
    )
    if analysis is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Análisis no encontrado")
    found = db.execute(
        select(SportsRecommendation, SportsEvent)
        .join(SportsParlayAnalysisLeg, SportsParlayAnalysisLeg.recommendation_id == SportsRecommendation.id)
        .join(SportsEvent, SportsEvent.id == SportsRecommendation.event_id)
        .where(SportsParlayAnalysisLeg.analysis_id == analysis.id)
        .order_by(SportsParlayAnalysisLeg.position)
    ).tuples().all()  # fmt: skip
    # La cuota total guardada es el ancla: borrar una seleccion del analisis o su
    # recomendacion lo hace en cascada, asi que un conteo del propio analisis no lo ve.
    odds_found = [rec.odds for rec, _ in found if rec.odds is not None]
    missing_odds = len(odds_found) != len(found)
    if missing_odds or not odds_found or parlay.total_odds(odds_found) != analysis.total_odds:
        raise _conflict("analysis_changed", "El análisis cambió: analiza la combinada de nuevo")
    if payload.simulated:
        # Anotar tarde una simulada la inflaria con lo que ya se ve del partido.
        now = current_time()
        for i, (_, event) in enumerate(found):
            try:
                _check_not_started(event, now)
            except HTTPException as exc:
                raise _with_leg(exc, i) from None
    bankroll = lock_account(db, user.id)
    currency: str | None = None
    if payload.stake_cents is not None:
        _check_payout(payload.stake_cents, analysis.total_odds)
        currency = _stake_currency(db, user.id, bankroll, payload.currency)
        if bankroll is not None:
            _check_limits(db, bankroll, payload.simulated, payload.stake_cents)

    created = SportsParlay(
        stage_id=None if bankroll is None else open_stage(db, user.id, payload.simulated).id,
        user_id=user.id,
        analysis_id=analysis.id,
        total_odds=analysis.total_odds,
        stake_cents=payload.stake_cents,
        currency=currency,
        simulated=payload.simulated,
    )
    db.add(created)
    db.flush()
    for i, (rec, _) in enumerate(found):
        if rec.odds is None:  # ya descartado arriba; solo estrecha el tipo
            raise _conflict("analysis_changed", "El análisis cambió: analiza la combinada de nuevo")
        db.add(
            SportsParlayLeg(
                parlay_id=created.id,
                position=i,
                event_id=rec.event_id,
                recommendation_id=rec.id,
                market_key=rec.market_key,
                period=rec.period,
                set_number=rec.set_number,
                line=rec.line,
                selection=rec.selection,
                player_id=rec.player_id,
                odds=rec.odds,
            )
        )
    db.commit()
    db.refresh(created)
    return _parlay_items(db, [created], load_account(db, user.id, payload.simulated))[0]


StageNumber = Annotated[int | None, Query(ge=1)]


def _of_stage(account: Account, stage: int | None) -> Account:
    """La cuenta entera, o solo una de sus etapas; una que no existe da 404."""
    if stage is None:
        return account
    only = account.only(stage)
    if only is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Etapa no encontrada")
    return only


@router.get("/bets", response_model=SportsBetListResponse)
def list_bets(
    db: DbSession, user: CurrentUser, simulated: bool = False, stage: StageNumber = None
) -> SportsBetListResponse:
    """El historial de apuestas, reales o simuladas (nunca mezcladas), la mas
    reciente primero: de una etapa del capital o, sin `stage`, de todas."""
    account = _of_stage(load_account(db, user.id, simulated), stage)
    bets = [b for b, _ in reversed(account.bets)]
    return SportsBetListResponse(
        bets=_bet_items(db, bets, account), parlays=_parlay_items(db, list(reversed(account.parlays)), account)
    )


def _check_corrected_stake(
    db: DbSession, bankroll: SportsBankroll | None, row: SportsBet | SportsParlay, stake_cents: int | None
) -> None:
    """Los limites, si la correccion sube (o agrega) el monto de una pendiente que
    cuenta en el capital."""
    if stake_cents is None or row.status != "pending" or stake_cents <= (row.stake_cents or 0):
        return
    if bankroll is not None and row.stage_id is not None:
        _check_limits(db, bankroll, row.simulated, stake_cents, exclude=row.id)


@router.patch("/bets/{bet_id}", response_model=SportsBetItem)
def correct_bet(bet_id: uuid.UUID, payload: SportsBetCorrection, db: DbSession, user: CurrentUser) -> SportsBetItem:
    """Corrige la cuota, el monto o el resultado de una apuesta, con motivo.

    Un resultado corregido deja la apuesta liquidada: la liquidacion programada
    ya no la toca. Subir el monto de una pendiente, o agregarlo, pasa por los
    limites del capital si cuenta en el.
    """
    # El candado del capital va siempre antes que el de la fila (`core/sports_bets.py`).
    bankroll = lock_account(db, user.id)
    bet = db.scalar(
        select(SportsBet).where(SportsBet.id == bet_id, SportsBet.user_id == user.id).with_for_update()
    )
    if bet is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Apuesta no encontrada")
    if payload.odds is None and payload.stake_cents is None and payload.status is None:
        raise _invalid("nothing_to_correct", "Indica qué corregir")
    _check_corrected_stake(db, bankroll, bet, payload.stake_cents)
    now = current_time()
    # Solo cuenta lo que cambia: corregir con el mismo valor no es una correccion.
    entry = SportsBetCorrectionRow(bet_id=bet.id, reason=payload.reason, corrected_at=now)
    if payload.odds is not None and payload.odds != bet.odds:
        entry.odds_before, entry.odds_after = bet.odds, payload.odds
        bet.odds = payload.odds
    if payload.stake_cents is not None and payload.stake_cents != bet.stake_cents:
        entry.stake_before_cents, entry.stake_after_cents = bet.stake_cents, payload.stake_cents
        bet.currency = _stake_currency(db, user.id, bankroll, payload.currency)
        bet.stake_cents = payload.stake_cents
    if payload.status in ("half_won", "half_lost") and (bet.line is None or (bet.line * 2) % 1 == 0):
        raise _invalid("half_needs_quarter_line", "Una media ganada o media perdida solo ocurre con una línea de cuarto")
    if payload.status is not None and payload.status != bet.status:
        entry.status_before, entry.status_after = bet.status, payload.status
        bet.status = payload.status
        bet.settled_at = bet.settled_at or now
    if entry.odds_before is None and entry.stake_after_cents is None and entry.status_before is None:
        db.rollback()
        raise _invalid("nothing_to_correct", "La apuesta ya tiene esos valores")
    if bet.status != "pending":
        bet.profit_cents = bet_profit(bet.stake_cents, bet.odds, Settlement(bet.status))
    bet.corrected_at = now
    bet.correction_reason = payload.reason
    db.add(entry)
    db.commit()
    db.refresh(bet)
    return _bet_item(db, bet)


@router.patch("/parlays/{parlay_id}", response_model=SportsParlayItem)
def correct_parlay(
    parlay_id: uuid.UUID, payload: SportsParlayCorrection, db: DbSession, user: CurrentUser
) -> SportsParlayItem:
    """Corrige la cuota total, el monto o el resultado de una combinada, con motivo.

    Un resultado corregido deja la combinada liquidada: la liquidacion programada
    ya no la toca. La cuota corregida reemplaza la total; si hay selecciones
    devueltas, la ganancia sale de ella entre las cuotas de las devueltas. Subir
    el monto de una pendiente, o agregarlo, pasa por los limites del capital si
    cuenta en el. La cuota vigente se calcula con
    las selecciones que ya estan devueltas al momento de corregir.
    """
    # El candado del capital va siempre antes que el de la fila (`core/sports_bets.py`).
    bankroll = lock_account(db, user.id)
    row = db.scalar(
        select(SportsParlay).where(SportsParlay.id == parlay_id, SportsParlay.user_id == user.id).with_for_update()
    )
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Combinada no encontrada")
    if payload.odds is None and payload.stake_cents is None and payload.status is None:
        raise _invalid("nothing_to_correct", "Indica qué corregir")
    _check_corrected_stake(db, bankroll, row, payload.stake_cents)
    now = current_time()
    # Solo cuenta lo que cambia: corregir con el mismo valor no es una correccion.
    entry = SportsParlayCorrectionRow(parlay_id=row.id, reason=payload.reason, corrected_at=now)
    if payload.odds is not None and payload.odds != row.total_odds:
        entry.odds_before, entry.odds_after = row.total_odds, payload.odds
        row.total_odds = payload.odds
    if payload.stake_cents is not None and payload.stake_cents != row.stake_cents:
        entry.stake_before_cents, entry.stake_after_cents = row.stake_cents, payload.stake_cents
        row.currency = _stake_currency(db, user.id, bankroll, payload.currency)
        row.stake_cents = payload.stake_cents
    if payload.status is not None and payload.status != row.status:
        entry.status_before, entry.status_after = row.status, payload.status
        row.status = payload.status
        row.settled_at = row.settled_at or now
    if entry.odds_before is None and entry.stake_after_cents is None and entry.status_before is None:
        db.rollback()
        raise _invalid("nothing_to_correct", "La combinada ya tiene esos valores")
    try:
        if row.stake_cents is not None:
            _check_payout(row.stake_cents, row.total_odds)
    except HTTPException:
        db.rollback()
        raise
    if row.status != "pending":
        leg_status = db.execute(
            select(SportsParlayLeg.odds, SportsParlayLeg.status).where(SportsParlayLeg.parlay_id == row.id)
        ).all()
        void_odds = [odds for odds, st in leg_status if st == "void"]
        # Todas devueltas: la combinada se devuelve entera, cuota 1,000 con cualquier total.
        row.effective_odds = (
            Decimal("1.000")
            if void_odds and len(void_odds) == len(leg_status)
            else parlay.current_odds(row.total_odds, void_odds)
        )
        row.profit_cents = bet_profit(row.stake_cents, row.effective_odds, Settlement(row.status))
    row.corrected_at = now
    row.correction_reason = payload.reason
    db.add(entry)
    db.commit()
    db.refresh(row)
    return _parlay_items(db, [row], load_account(db, user.id, row.simulated))[0]


def _totals(t: BetTotals) -> SportsBetTotals:
    return SportsBetTotals(
        bets=t.bets, won=t.won, lost=t.lost, void=t.void, pending=t.pending, hit_rate=t.hit_rate,
        staked_bets=t.staked_bets, staked_cents=t.staked_cents, profit_cents=t.profit_cents, roi=t.roi,
        won_expected_by_odds=t.won_expected_by_odds,
    )  # fmt: skip


@router.get("/stats", response_model=SportsStatsResponse)
def my_stats(
    db: DbSession, user: CurrentUser, simulated: bool = False, stage: StageNumber = None
) -> SportsStatsResponse:
    """"Mis estadisticas": por deporte y mercado, con la evolucion del saldo. La
    efectividad sale de todas las ganadas y perdidas; el ROI, solo de las que tienen monto.
    Las simuladas y las reales nunca se mezclan. De una etapa del capital o, sin
    `stage`, los totales de todas, sin saldo ni evolucion."""
    bankroll = get_bankroll(db, user.id)
    account = load_account(db, user.id, simulated)
    chosen = _of_stage(account, stage)
    ledger = None if stage is None else chosen.current
    s = chosen.all_stages_summary() if ledger is None else chosen.summary(ledger)
    return SportsStatsResponse(
        simulated=simulated,
        stage=stage,
        stages=[x.stage.number for x in account.ledgers],
        has_unstaged=account.has_unstaged,
        currency=used_currency(db, user.id) if bankroll is None else bankroll.currency,
        initial_cents=None if ledger is None else ledger.stage.initial_cents,
        balance_cents=None if ledger is None else s.balance_cents,
        movements_cents=None if ledger is None else s.movements_cents,
        total=_totals(s.total),
        by_market=[
            SportsMarketTotals(**_totals(m).model_dump(), sport=m.sport, market_key=m.market_key)  # type: ignore[arg-type]
            for m in s.by_market
        ],
        evolution=[]
        if ledger is None
        else [SportsBalancePoint(at=p.at, balance_cents=p.balance_cents, kind=p.kind) for p in s.evolution],
    )


def account_export(db: DbSession, user_id: uuid.UUID) -> SportsExport:
    """Lo que deportes guarda de una cuenta, para `GET /auth/me/export`. No es una ruta: la
    descarga no pide acceso al juego, igual que la de las mesas."""
    bankroll = get_bankroll(db, user_id)
    accounts = [load_account(db, user_id, simulated) for simulated in (False, True)]
    movements: dict[uuid.UUID, list[SportsMovementItem]] = {}
    for m in db.scalars(
        select(SportsBankrollMovement)
        .join(SportsBankrollStage, SportsBankrollStage.id == SportsBankrollMovement.stage_id)
        .where(SportsBankrollStage.user_id == user_id)
        .order_by(SportsBankrollMovement.created_at, SportsBankrollMovement.id)
    ):
        movements.setdefault(m.stage_id, []).append(
            SportsMovementItem(
                id=m.id,
                kind=m.kind,  # type: ignore[arg-type]
                amount_cents=m.amount_cents,
                created_at=m.created_at,
                voided_at=m.voided_at,
            )
        )
    rows = (
        db.execute(
            select(SportsRecommendation, SportsEvent, SportsCompetition)
            .join(SportsEvent, SportsEvent.id == SportsRecommendation.event_id)
            .join(SportsCompetition, SportsCompetition.id == SportsEvent.competition_id)
            .where(SportsRecommendation.user_id == user_id)
            .order_by(SportsRecommendation.published_at, SportsRecommendation.id)
        )
        .tuples()
        .all()
    )
    names = _player_names(db, {rec.player_id for rec, _, _ in rows})
    events = _event_items(db, [(event, comp) for _, event, comp in rows])
    legs: dict[uuid.UUID, list[uuid.UUID]] = {}
    for leg in db.scalars(
        select(SportsParlayAnalysisLeg)
        .join(SportsParlayAnalysis, SportsParlayAnalysis.id == SportsParlayAnalysisLeg.analysis_id)
        .where(SportsParlayAnalysis.user_id == user_id)
        .order_by(SportsParlayAnalysisLeg.position)
    ):
        legs.setdefault(leg.analysis_id, []).append(leg.recommendation_id)
    return SportsExport(
        bankroll=None
        if bankroll is None
        else SportsBankrollSettings(
            currency=bankroll.currency,
            loss_limit_cents=bankroll.loss_limit_cents,
            max_exposure_cents=bankroll.max_exposure_cents,
        ),
        stages=[
            SportsExportStage(
                simulated=s.simulated,
                number=s.number,
                initial_cents=s.initial_cents,
                started_at=s.started_at,
                closed_at=s.closed_at,
                movements=movements.get(s.id, []),
            )
            for s in db.scalars(
                select(SportsBankrollStage)
                .where(SportsBankrollStage.user_id == user_id)
                .order_by(SportsBankrollStage.simulated, SportsBankrollStage.number)
            )
        ],
        bets=[item for a in accounts for item in _bet_items(db, [b for b, _ in a.bets], a)],
        parlays=[item for a in accounts for item in _parlay_items(db, list(a.parlays), a)],
        evaluations=[
            SportsExportEvaluation(
                id=rec.id, created_at=rec.published_at, event=event, evaluation=_row_item(rec, names)
            )
            for (rec, _, _), event in zip(rows, events, strict=True)
        ],
        parlay_analyses=[
            SportsExportParlayAnalysis(
                id=p.id,
                created_at=p.created_at,
                decision=p.decision,  # type: ignore[arg-type]
                total_odds=float(p.total_odds),
                model_probability=p.model_probability,
                evaluation_ids=legs.get(p.id, []),
            )
            for p in db.scalars(
                select(SportsParlayAnalysis)
                .where(SportsParlayAnalysis.user_id == user_id)
                .order_by(SportsParlayAnalysis.created_at, SportsParlayAnalysis.id)
            )
        ],
    )
