"""Admin de deportes (Fase 6, tarea 10): ajustes de los mercados, versiones del
modelo con sus informes, ligas encendidas y desempeno de lo emitido.

Todo cambio pide motivo y deja su fila en la bitacora en la misma transaccion
(`core/audit.record`). El analisis lee estos ajustes en cada consulta
(`core/sports_analysis.Analyzer.config`): suspender un mercado o una liga la saca
de los modos 1 y 2 desde la consulta siguiente. Lo ya publicado del dia no
cambia: se congelo al publicarse.

Un informe de backtest se devuelve tal cual, con su veredicto: un mercado que
no paso nunca se presenta aqui como validado.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy import func, select

from app.api.deps import AdminUser, DbSession
from app.api.presenters import modalities_response
from app.api.v1.legal import client_ip
from app.core import audit, sports_modalities, sports_performance, sports_status
from app.core.config import get_settings
from app.core.sports_analysis import DEFAULT_THRESHOLDS, day_bounds, local_day
from app.core.sports_daily import first_per_event
from app.core.sports_history import AUTO_SPORTS, history_state, reset_history
from app.core.sports_performance import Line, graded
from app.core.sports_settlement import event_results
from app.core.sports_workbook import XLSX, workbook
from app.engine.sports.evaluate import DEFAULT_MAX_ODDS
from app.engine.sports.markets import CATALOG, MarketKind, MarketSpec, Period
from app.engine.sports.performance import Summary, calibration, compare, summarize
from app.engine.sports.settlement import AWAY, HOME, SCORE_STATS, EventResult, side_value
from app.models import (
    SportsCompetition,
    SportsEvent,
    SportsHistoryLoad,
    SportsMarketSetting,
    SportsModality,
    SportsModelVersion,
    SportsParticipant,
    SportsRecommendation,
)
from app.schemas.admin_sports import (
    AdminSportsApiUsageItem,
    AdminSportsCalibrationBin,
    AdminSportsComparison,
    AdminSportsCompetition,
    AdminSportsCompetitionListResponse,
    AdminSportsCompetitionRef,
    AdminSportsHistory,
    AdminSportsLeagueRef,
    AdminSportsLiveFetchItem,
    AdminSportsMarketPerformance,
    AdminSportsMarketSetting,
    AdminSportsMarketsResponse,
    AdminSportsModelVersion,
    AdminSportsPerformanceResponse,
    AdminSportsPerformanceTotal,
    AdminSportsRecommendationListResponse,
    AdminSportsRecommendationRow,
    AdminSportsReportsResponse,
    AdminSportsStaleOddsItem,
    AdminSportsStatusResponse,
    AdminSportsSyncStep,
    AdminSportsThresholds,
    SportsPerformanceSource,
    UpdateSportsCompetitionRequest,
    UpdateSportsMarketSettingRequest,
    UpdateSportsModalityRequest,
)
from app.schemas.sports import PeriodName, SportName, SportsModalitiesResponse

router = APIRouter(prefix="/admin/sports", tags=["admin"])

_THRESHOLD_FIELDS = ("min_edge", "band_strong")
_QUANTUM = Decimal("0.001")
_COMPETITION_ROWS = 200
#: Dias que trae la lista de recomendaciones si no se pide un rango, y el maximo.
_LIST_DEFAULT_DAYS = 14
_LIST_MAX_DAYS = 62


def _invalid(code: str, message: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail={"code": code, "message": message}
    )


def verdict_of(report: dict[str, Any] | None) -> str | None:
    """El veredicto de un informe, tal cual: el suyo, o el de sus partes (tramos
    y lados) si todas dicen lo mismo; si no coinciden, todos, separados."""
    if not report:
        return None
    own = report.get("market_verdict")
    if isinstance(own, str):
        return own
    parts = report.get("reports")
    found = sorted(
        {
            p["market_verdict"]
            for p in parts or ()
            if isinstance(p, dict) and isinstance(p.get("market_verdict"), str)
        }
    )
    return " / ".join(found) or None


def _float(value: Decimal | None) -> float | None:
    return None if value is None else float(value)


def _versions(db: DbSession) -> dict[str, list[SportsModelVersion]]:
    rows = db.execute(select(SportsModelVersion).order_by(SportsModelVersion.version)).scalars()
    by_market: dict[str, list[SportsModelVersion]] = defaultdict(list)
    for row in rows:
        by_market[row.market_key].append(row)
    return by_market


def _general_settings(db: DbSession) -> dict[str, SportsMarketSetting]:
    rows = db.execute(
        select(SportsMarketSetting).where(SportsMarketSetting.competition_id.is_(None))
    ).scalars()
    return {r.market_key: r for r in rows}


def _item(
    setting: SportsMarketSetting,
    competition: SportsCompetition | None,
    general: SportsMarketSetting | None,
    versions: list[SportsModelVersion],
) -> AdminSportsMarketSetting:
    numbers = [v.version for v in versions]
    # El mismo orden que el analisis: la liga, el general y, si ninguno, la ultima.
    effective = setting.active_model_version
    if effective is None and general is not None:
        effective = general.active_model_version
    if effective is None and numbers:
        effective = numbers[-1]
    reported = [v for v in versions if v.report_json]
    last_report = reported[-1] if reported else None
    return AdminSportsMarketSetting(
        id=setting.id,
        market_key=setting.market_key,
        sport=CATALOG[setting.market_key].sport.value,
        competition=None
        if competition is None
        else AdminSportsCompetitionRef(
            id=competition.id, name=competition.name, season=competition.season
        ),
        enabled=setting.enabled,
        min_edge=_float(setting.min_edge),
        band_strong=_float(setting.band_strong),
        max_odds=_float(setting.max_odds),
        active_model_version=setting.active_model_version,
        effective_version=effective,
        versions=numbers,
        report_version=None if last_report is None else last_report.version,
        verdict=None if last_report is None else verdict_of(last_report.report_json),
    )


@router.get("/markets", response_model=AdminSportsMarketsResponse)
def list_markets(db: DbSession, _admin: AdminUser) -> AdminSportsMarketsResponse:
    """Los ajustes de cada mercado del catalogo: el general y los de cada liga,
    con la version que usa el analisis y el veredicto de su ultimo informe."""
    rows = db.execute(
        select(SportsMarketSetting, SportsCompetition).outerjoin(
            SportsCompetition, SportsCompetition.id == SportsMarketSetting.competition_id
        )
    ).all()
    versions = _versions(db)
    general = _general_settings(db)
    order = {key: i for i, key in enumerate(CATALOG)}
    rows = sorted(
        (r for r in rows if r[0].market_key in CATALOG),
        key=lambda r: (order[r[0].market_key], r[1] is not None, r[1].name if r[1] else ""),
    )
    return AdminSportsMarketsResponse(
        defaults=AdminSportsThresholds(
            min_edge=DEFAULT_THRESHOLDS.medium,
            band_strong=DEFAULT_THRESHOLDS.strong,
            max_odds=DEFAULT_MAX_ODDS,
        ),
        markets=[
            _item(s, c, general.get(s.market_key), versions.get(s.market_key, [])) for s, c in rows
        ],
    )


def _effective_thresholds(
    setting: SportsMarketSetting, general: SportsMarketSetting | None
) -> tuple[Decimal, Decimal]:
    defaults = (DEFAULT_THRESHOLDS.medium, DEFAULT_THRESHOLDS.strong)
    values = []
    for field, default in zip(_THRESHOLD_FIELDS, defaults, strict=True):
        value = getattr(setting, field)
        if value is None and general is not None and general is not setting:
            value = getattr(general, field)
        values.append(Decimal(str(default)) if value is None else Decimal(value))
    return values[0], values[1]


def _snapshot(value: object) -> object:
    return str(value) if isinstance(value, Decimal) else value


@router.patch("/markets/{setting_id}", response_model=AdminSportsMarketSetting)
def update_market(
    setting_id: UUID,
    payload: UpdateSportsMarketSettingRequest,
    db: DbSession,
    admin: AdminUser,
    request: Request,
) -> AdminSportsMarketSetting:
    """Enciende o suspende un mercado, cambia sus umbrales, su cuota maxima o su version del
    modelo (tambien para volver a una anterior). Pide motivo y deja fila en la
    bitacora (`sports.market.update`) con lo que cambio."""
    setting = db.get(SportsMarketSetting, setting_id)
    if setting is None or setting.market_key not in CATALOG:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Ajuste no encontrado")
    changes = payload.model_dump(exclude_unset=True, exclude={"reason"})
    if "enabled" in changes and changes["enabled"] is None:
        raise _invalid("enabled_required", "Indica si el mercado queda encendido o suspendido")
    for field in (*_THRESHOLD_FIELDS, "max_odds"):
        if changes.get(field) is not None:
            changes[field] = changes[field].quantize(_QUANTUM)
    version = changes.get("active_model_version")
    if version is not None and not db.scalar(
        select(func.count())
        .select_from(SportsModelVersion)
        .where(
            SportsModelVersion.market_key == setting.market_key,
            SportsModelVersion.version == version,
        )
    ):
        raise _invalid("unknown_version", f"El mercado no tiene la versión {version} del modelo")

    before = {field: _snapshot(getattr(setting, field)) for field in changes}
    after = {field: _snapshot(value) for field, value in changes.items()}
    if before == after:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="No hay nada que cambiar")
    for field, value in changes.items():
        setattr(setting, field, value)

    general = None
    if setting.competition_id is not None:
        general = _general_settings(db).get(setting.market_key)
    minimum, strong = _effective_thresholds(setting, general)
    if not minimum < strong:
        db.rollback()
        raise _invalid(
            "invalid_bands",
            f"El valor mínimo ({minimum}) tiene que ser menor que el del nivel fuerte ({strong})",
        )

    audit.record(
        db,
        admin,
        action="sports.market.update",
        target_type="sports_market_setting",
        target_id=setting.id,
        before=before,
        after=after,
        reason=payload.reason,
        ip=client_ip(request),
    )
    db.commit()
    db.refresh(setting)
    competition = (
        None
        if setting.competition_id is None
        else db.get(SportsCompetition, setting.competition_id)
    )
    if setting.competition_id is None:
        general = setting
    elif general is not None:
        db.refresh(general)
    return _item(setting, competition, general, _versions(db).get(setting.market_key, []))


@router.get("/reports/{market_key}", response_model=AdminSportsReportsResponse)
def market_reports(market_key: str, db: DbSession, _admin: AdminUser) -> AdminSportsReportsResponse:
    """Las versiones del modelo de un mercado con su informe tal cual, de la mas
    nueva a la mas vieja."""
    if market_key not in CATALOG:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Mercado no encontrado")
    rows = db.execute(
        select(SportsModelVersion)
        .where(SportsModelVersion.market_key == market_key)
        .order_by(SportsModelVersion.version.desc())
    ).scalars()
    return AdminSportsReportsResponse(
        market_key=market_key,
        versions=[
            AdminSportsModelVersion(
                version=v.version,
                created_at=v.created_at,
                params=v.params_json,
                report=v.report_json,
                verdict=verdict_of(v.report_json),
            )
            for v in rows
        ],
    )


def _loads(db: DbSession, comps: list[SportsCompetition]) -> dict[tuple[str, str, str], SportsHistoryLoad]:
    """La carga del historial de esas ligas, por (deporte, proveedor, liga)."""
    rows = db.execute(
        select(SportsHistoryLoad).where(SportsHistoryLoad.provider_ref.in_({c.provider_ref for c in comps}))
    ).scalars()
    return {(r.sport, r.provider, r.provider_ref): r for r in rows}


def _history(c: SportsCompetition, loads: dict[tuple[str, str, str], SportsHistoryLoad]) -> AdminSportsHistory | None:
    if not c.enabled or c.sport not in {s.value for s in AUTO_SPORTS}:
        return None
    load = loads.get((c.sport, c.provider, c.provider_ref))
    status = history_state(load, datetime.now(UTC))
    off = status != "complete" and get_settings().sports_history_daily_requests <= 0
    return AdminSportsHistory(
        status="off" if off else status,
        loaded=load.loaded if load else 0,
        total=load.total if load else None,
        retry_at=load.retry_after if load and status == "waiting" and not off else None,
    )


def _competition(
    c: SportsCompetition, loads: dict[tuple[str, str, str], SportsHistoryLoad]
) -> AdminSportsCompetition:
    return AdminSportsCompetition(
        id=c.id,
        sport=c.sport,
        provider=c.provider,
        name=c.name,
        country=c.country,
        season=c.season,
        enabled=c.enabled,
        history=_history(c, loads),
    )


@router.get("/competitions", response_model=AdminSportsCompetitionListResponse)
def list_competitions(
    db: DbSession,
    _admin: AdminUser,
    sport: SportName | None = None,
    enabled: bool | None = None,
    q: str | None = Query(default=None, max_length=100),
) -> AdminSportsCompetitionListResponse:
    """Las ligas del proveedor, las encendidas primero, con el estado de su
    historial. Trae como mucho 200."""
    filters = []
    if sport is not None:
        filters.append(SportsCompetition.sport == sport)
    if enabled is not None:
        filters.append(SportsCompetition.enabled.is_(enabled))
    if q and q.strip():
        # Los comodines que escriba el admin se buscan literales.
        texto = q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        filters.append(SportsCompetition.name.ilike(f"%{texto}%", escape="\\"))
    total = db.scalar(select(func.count()).select_from(SportsCompetition).where(*filters)) or 0
    rows = list(
        db.execute(
            select(SportsCompetition)
            .where(*filters)
            .order_by(SportsCompetition.enabled.desc(), SportsCompetition.sport, SportsCompetition.name)
            .limit(_COMPETITION_ROWS)
        ).scalars()
    )
    loads = _loads(db, rows)
    return AdminSportsCompetitionListResponse(
        competitions=[_competition(c, loads) for c in rows], total=total
    )


@router.patch("/competitions/{competition_id}", response_model=AdminSportsCompetition)
def update_competition(
    competition_id: UUID,
    payload: UpdateSportsCompetitionRequest,
    db: DbSession,
    admin: AdminUser,
    request: Request,
) -> AdminSportsCompetition:
    """Enciende o suspende una liga. Suspendida, sale de los modos 1 y 2 y la
    ingesta deja de traer sus partidos, salvo el resultado de lo que quedo
    pendiente (recomendaciones y apuestas). Al encenderla, la ingesta carga su
    historial por partes (futbol y baloncesto). Pide motivo y deja fila en la
    bitacora (`sports.competition.update`)."""
    comp = db.get(SportsCompetition, competition_id)
    if comp is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Liga no encontrada")
    if comp.enabled == payload.enabled:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="No hay nada que cambiar")
    audit.record(
        db,
        admin,
        action="sports.competition.update",
        target_type="sports_competition",
        target_id=comp.id,
        before={"enabled": comp.enabled},
        after={"enabled": payload.enabled},
        reason=payload.reason,
        ip=client_ip(request),
    )
    comp.enabled = payload.enabled
    if payload.enabled:
        reset_history(db, comp)
    db.commit()
    db.refresh(comp)
    return _competition(comp, _loads(db, [comp]))


@router.get("/modalities", response_model=SportsModalitiesResponse)
def list_modalities(db: DbSession, _admin: AdminUser) -> SportsModalitiesResponse:
    """Que esta encendido de cada deporte. Lo mismo que `GET /sports/modalities`, pero sin
    pedir acceso a los juegos: con un documento legal por aceptar, esa ruta responde 403
    tambien al administrador, y el panel tiene que seguir abriendo."""
    return modalities_response(db)


@router.patch("/modalities", response_model=SportsModalitiesResponse)
def update_modality(
    payload: UpdateSportsModalityRequest, db: DbSession, admin: AdminUser, request: Request
) -> SportsModalitiesResponse:
    """Enciende o apaga un deporte antes del partido o en vivo. Apagado, salen sus
    listados, sus analisis y su recomendacion; la ingesta, la liquidacion y la medicion
    siguen. Pide motivo y deja fila en la bitacora (`sports.modality.update`). Lo que no
    tiene cobertura no se enciende (409)."""
    if (payload.sport, payload.modality) not in sports_modalities.COVERED:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Ese deporte no tiene cobertura en vivo")
    key = (payload.sport, payload.modality)
    row = db.get(SportsModality, key, with_for_update=True)
    before = row is None or row.enabled
    if before == payload.enabled:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="No hay nada que cambiar")
    audit.record(
        db,
        admin,
        action="sports.modality.update",
        target_type="sports_modality",
        target_id=f"{payload.sport}:{payload.modality}",
        before={"enabled": before},
        after={"enabled": payload.enabled},
        reason=payload.reason,
        ip=client_ip(request),
    )
    if row is None:
        db.add(SportsModality(sport=payload.sport, modality=payload.modality, enabled=payload.enabled))
    else:
        row.enabled = payload.enabled
    db.commit()
    return modalities_response(db)


def _filters(
    source: SportsPerformanceSource = "daily",
    sport: SportName | None = None,
    competition_id: UUID | None = Query(default=None, description="Una liga; entran todas sus temporadas"),
    market_key: str | None = None,
    period: PeriodName | None = None,
    date_from: date | None = Query(default=None, description="Dia del partido en Bogota"),
    date_to: date | None = Query(default=None, description="Dia del partido en Bogota"),
    odds_min: Decimal | None = Query(default=None, gt=1, le=1000),
    odds_max: Decimal | None = Query(default=None, gt=1, le=1000),
    version: int | None = Query(default=None, ge=1),
) -> sports_performance.Filters:
    if market_key is not None and market_key not in CATALOG:
        raise _invalid("unknown_market", "Ese mercado no existe")
    if source == "snapshot":
        if market_key is None:
            raise _invalid("market_required", "Elige un mercado: la foto se mide de uno en uno")
        try:
            date_from, date_to = sports_performance.snapshot_range(date_from, date_to, local_day(datetime.now(UTC)))
        except ValueError as exc:
            raise _invalid("range_too_long", str(exc)) from exc
    if date_from is not None and date_to is not None and date_from > date_to:
        raise _invalid("invalid_range", "La fecha inicial va antes de la final")
    if odds_min is not None and odds_max is not None and odds_min > odds_max:
        raise _invalid("invalid_odds_range", "La cuota mínima va antes de la máxima")
    return sports_performance.Filters(
        source, sport, competition_id, market_key, period, date_from, date_to, odds_min, odds_max, version
    )


PerformanceFilters = Annotated[sports_performance.Filters, Depends(_filters)]


def _totals(lines: Sequence[Line], summary: Summary) -> dict[str, Any]:
    return {
        "recommended": summary.total,
        "won": summary.won,
        "lost": summary.lost,
        "void": summary.void,
        "pending": summary.pending,
        "no_bet": sum(1 for x in lines if not x.recommended),
        "mean_odds": _rounded(summary.mean_odds),
        "expected_won": _rounded(summary.expected_won),
        "compared": summary.compared,
        "profit_units": round(summary.profit_units, 4),
        "roi": _rounded(summary.roi),
        "max_drawdown": round(summary.max_drawdown, 4),
    }


def _rounded(value: float | None) -> float | None:
    return None if value is None else round(value, 4)


def _performance(db: DbSession, f: sports_performance.Filters, lines: list[Line]) -> AdminSportsPerformanceResponse:
    chosen = [x for x in lines if x.recommended]
    total = summarize(graded(chosen), interval=True)
    # La foto mide el modelo en todas sus opciones; lo emitido, en lo que recomendo.
    measured = graded(lines if f.source == "snapshot" else chosen)
    by_market: dict[str, list[Line]] = defaultdict(list)
    for x in lines:
        by_market[x.market_key].append(x)
    comparison = compare(measured)
    ci = comparison.diff_ci if comparison else None
    return AdminSportsPerformanceResponse(
        total=AdminSportsPerformanceTotal(**_totals(lines, total)),
        roi_low=_rounded(total.roi_ci.low) if total.roi_ci else None,
        roi_high=_rounded(total.roi_ci.high) if total.roi_ci else None,
        markets=[
            AdminSportsMarketPerformance(
                market_key=key,
                sport=spec.sport.value,
                **_totals(by_market[key], summarize(graded([x for x in by_market[key] if x.recommended]))),
            )
            for key, spec in CATALOG.items()
            if key in by_market
        ],
        calibration=[
            AdminSportsCalibrationBin(
                low=b.low, high=b.high, count=b.count, model=b.model, market=b.market, observed=b.observed,
                observed_low=b.interval.low, observed_high=b.interval.high,
            )
            for b in calibration(measured)
        ],
        comparison=None if comparison is None else AdminSportsComparison(
            events=comparison.groups, options=comparison.options,
            model_log_loss=comparison.model_log_loss, market_log_loss=comparison.market_log_loss,
            diff=comparison.diff, diff_low=ci.low if ci else None, diff_high=ci.high if ci else None,
        ),
        date_from=f.date_from.isoformat() if f.date_from else None,
        date_to=f.date_to.isoformat() if f.date_to else None,
        min_edge=sports_performance.snapshot_min_edge(db, f.market_key)
        if f.source == "snapshot" and f.market_key
        else None,
        competitions=[
            AdminSportsLeagueRef(id=c.id, name=c.name, country=c.country, sport=c.sport)  # type: ignore[arg-type]
            for c in sports_performance.leagues(db, f.source, f.sport)
        ],
        versions=sports_performance.versions(db, f.source, f.market_key) if f.market_key else [],
    )  # fmt: skip


@router.get("/performance", response_model=AdminSportsPerformanceResponse)
def performance(db: DbSession, _admin: AdminUser, filters: PerformanceFilters) -> AdminSportsPerformanceResponse:
    """Como le fue a la recomendacion del dia (`daily`), a la mejor en vivo (`live_best`), a
    todo lo recomendado en vivo (`live`, que incluye la anterior) o a la foto de antes del
    partido (`snapshot`, de un mercado): resultados, ROI a una unidad con la cuota publicada,
    caida maxima, calibracion y comparacion con la cuota. En las dos primeras cada partido
    cuenta una vez, con su primera recomendacion; los filtros se aplican despues de elegirla.
    El modo 2 no se guarda, y las evaluaciones del modo 3 son de las cuentas."""
    return _performance(db, filters, sports_performance.load(db, filters))


@router.get(
    "/performance/export",
    response_class=Response,
    responses={200: {"content": {XLSX: {"schema": {"type": "string", "format": "binary"}}}}},
)
def export_performance(db: DbSession, _admin: AdminUser, filters: PerformanceFilters) -> Response:
    """Lo mismo que `/performance`, con los mismos filtros, en Excel: el resumen, los
    mercados, la calibracion, cada opcion con su partido y su cierre, y los informes de
    backtest tal cual."""
    lines = sports_performance.load(db, filters)
    content = workbook(db, filters, _performance(db, filters, lines), lines, datetime.now(UTC))
    name = f"deportes-{filters.source}-{local_day(datetime.now(UTC)).isoformat()}.xlsx"
    return Response(content, media_type=XLSX, headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.get("/status", response_model=AdminSportsStatusResponse)
def api_status(db: DbSession, _admin: AdminUser) -> AdminSportsStatusResponse:
    """El estado de las APIs de deportes: lo que la ingesta anoto de cada paso, las
    consultas de hoy y lo que falta del historial. No consulta a ningun proveedor."""
    now = datetime.now(UTC)
    settings = get_settings()
    return AdminSportsStatusResponse(
        checked_at=now,
        provider_on=settings.sports_provider != "none",
        steps=[
            AdminSportsSyncStep(
                provider=s.row.provider, sport=s.row.sport, kind=s.row.kind, state=s.state,  # type: ignore[arg-type]
                last_success_at=s.row.last_success_at, last_error_at=s.row.last_error_at,
                last_error=s.row.last_error, failing_since=s.row.failing_since, requests_today=s.requests_today,
            )
            for s in sports_status.steps(db, now)
        ],
        history=[
            AdminSportsApiUsageItem(api=api, requests_today=n)
            for api, n in sorted(sports_status.history_usage(db, now.date()).items())
        ],
        history_daily_limit=settings.sports_history_daily_requests,
        to_reload=sports_status.to_reload(db, now),
        odds_today=[
            AdminSportsStaleOddsItem(sport=sport, stale=stale, with_odds=total)  # type: ignore[arg-type]
            for sport, (stale, total) in sorted(sports_status.stale_today(db, now).items())
        ],
        live=[
            AdminSportsLiveFetchItem(
                provider=f.provider, requested_at=f.requested_at, succeeded_at=f.succeeded_at,
                day_remaining=f.day_remaining if f.requested_at.astimezone(UTC).date() == now.date() else None,
            )
            for f in sports_status.live_fetches(db)
        ],
    )  # fmt: skip


def _stat_total(spec: MarketSpec, period: Period, selection: str, result: EventResult) -> float | None:
    """Lo que hubo en el tramo: de los dos lados en un total, y del equipo en uno por equipo.

    Los goles, puntos y sets del partido completo no van: ya los dice el marcador."""
    if spec.kind not in (MarketKind.total, MarketKind.team_total):
        return None
    if period is Period.full and spec.stat in SCORE_STATS:
        return None
    sides = (HOME, AWAY) if spec.kind is MarketKind.total else (selection.split("_")[0],)
    values = [side_value(spec, period, side, result) for side in sides]
    return None if None in values else float(sum(v for v in values if v is not None))


@router.get("/recommendations", response_model=AdminSportsRecommendationListResponse)
def list_recommendations(
    db: DbSession,
    _admin: AdminUser,
    sport: SportName | None = None,
    mode: Literal["daily", "live"] = "daily",
    date_from: date | None = Query(default=None, description="Dia de Bogota; por defecto, hace 13 dias"),
    date_to: date | None = Query(default=None, description="Dia de Bogota; por defecto, hoy"),
) -> AdminSportsRecommendationListResponse:
    """Lo que emitio la recomendacion del dia (o en vivo), una por una y de la
    mas reciente a la mas vieja, con el marcador y el cierre de cada una: para
    revisarlas partido por partido contra el resultado real. Incluye el "No
    apostar" del dia. Como mucho 62 dias por consulta."""
    to_day = date_to or local_day(datetime.now(UTC))
    from_day = date_from or to_day - timedelta(days=_LIST_DEFAULT_DAYS - 1)
    if from_day > to_day:
        raise _invalid("invalid_range", "La fecha inicial va antes de la final")
    if (to_day - from_day).days + 1 > _LIST_MAX_DAYS:
        raise _invalid("range_too_long", f"Como mucho {_LIST_MAX_DAYS} días por consulta")
    rec = SportsRecommendation
    query = (
        select(rec, SportsEvent, SportsCompetition)
        .join(SportsEvent, SportsEvent.id == rec.event_id)
        .join(SportsCompetition, SportsCompetition.id == SportsEvent.competition_id)
        .where(rec.mode == mode)
    )
    if mode == "daily":
        # El dia de la recomendacion del dia es el que se congelo con ella.
        day = rec.review_json["day"].astext
        query = query.where(day >= from_day.isoformat(), day <= to_day.isoformat()).order_by(
            day.desc(), rec.published_at.desc(), rec.id
        )
    else:
        start, _ = day_bounds(from_day)
        _, end = day_bounds(to_day)
        query = query.where(rec.published_at >= start, rec.published_at < end).order_by(
            rec.published_at.desc(), rec.id
        )
    if sport is not None:
        query = query.where(SportsCompetition.sport == sport)
    found = db.execute(query).tuples().all()

    ids = {ev.home_id for _, ev, _ in found} | {ev.away_id for _, ev, _ in found}
    ids |= {r.player_id for r, _, _ in found if r.player_id is not None}
    names = (
        dict(db.execute(select(SportsParticipant.id, SportsParticipant.name).where(SportsParticipant.id.in_(ids))).tuples().all())
        if ids
        else {}
    )  # fmt: skip
    results = event_results(db, list({ev.id: ev for _, ev, _ in found if ev.status == "finished"}.values()))
    first = set(db.scalars(first_per_event().where(rec.event_id.in_({ev.id for _, ev, _ in found}))))

    rows = []
    for r, ev, comp in found:
        spec = CATALOG.get(r.market_key)
        result = results.get(ev.id)
        stat_total = (
            None if spec is None or result is None else _stat_total(spec, Period(r.period), r.selection, result)
        )
        review = r.review_json or {}
        rows.append(
            AdminSportsRecommendationRow(
                id=r.id,
                mode=r.mode,  # type: ignore[arg-type]
                day=review.get("day") if r.mode == "daily" else None,
                published_at=r.published_at,
                sport=comp.sport,  # type: ignore[arg-type]
                competition=comp.name,
                event_id=ev.id,
                starts_at=ev.starts_at,
                event_status=ev.status,
                home=names.get(ev.home_id, ""),
                away=names.get(ev.away_id, ""),
                home_score=ev.home_score,
                away_score=ev.away_score,
                market_key=r.market_key,
                period=r.period,  # type: ignore[arg-type]
                set_number=r.set_number,
                line=None if r.line is None else float(r.line),
                selection=r.selection,
                player_name=None if r.player_id is None else names.get(r.player_id),
                odds=None if r.odds is None else float(r.odds),
                model_probability=r.model_probability,
                market_probability=r.market_probability,
                edge=r.edge,
                band=r.band,  # type: ignore[arg-type]
                decision=r.decision,  # type: ignore[arg-type]
                settlement=r.settlement,  # type: ignore[arg-type]
                counted=r.mode != "daily" or r.id in first,
                stat_total=stat_total,
            )
        )
    return AdminSportsRecommendationListResponse(
        date_from=from_day.isoformat(), date_to=to_day.isoformat(), rows=rows
    )
