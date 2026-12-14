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
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request, status
from sqlalchemy import case, func, select

from app.api.deps import AdminUser, DbSession
from app.api.v1.legal import client_ip
from app.core import audit
from app.core.config import get_settings
from app.core.sports_analysis import DEFAULT_THRESHOLDS
from app.core.sports_history import AUTO_SPORTS, history_state, reset_history
from app.engine.sports.evaluate import DEFAULT_MAX_ODDS
from app.engine.sports.markets import CATALOG
from app.models import (
    SportsCompetition,
    SportsHistoryLoad,
    SportsMarketSetting,
    SportsModelVersion,
    SportsRecommendation,
)
from app.schemas.admin_sports import (
    AdminSportsCompetition,
    AdminSportsCompetitionListResponse,
    AdminSportsCompetitionRef,
    AdminSportsHistory,
    AdminSportsMarketPerformance,
    AdminSportsMarketSetting,
    AdminSportsMarketsResponse,
    AdminSportsModelVersion,
    AdminSportsPerformanceResponse,
    AdminSportsReportsResponse,
    AdminSportsThresholds,
    UpdateSportsCompetitionRequest,
    UpdateSportsMarketSettingRequest,
)
from app.schemas.sports import SportName

router = APIRouter(prefix="/admin/sports", tags=["admin"])

_THRESHOLD_FIELDS = ("min_edge", "band_medium", "band_strong")
_QUANTUM = Decimal("0.001")
_COMPETITION_ROWS = 200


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
        band_medium=_float(setting.band_medium),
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
            min_edge=DEFAULT_THRESHOLDS.weak,
            band_medium=DEFAULT_THRESHOLDS.medium,
            band_strong=DEFAULT_THRESHOLDS.strong,
            max_odds=DEFAULT_MAX_ODDS,
        ),
        markets=[
            _item(s, c, general.get(s.market_key), versions.get(s.market_key, [])) for s, c in rows
        ],
    )


def _effective_thresholds(
    setting: SportsMarketSetting, general: SportsMarketSetting | None
) -> tuple[Decimal, Decimal, Decimal]:
    defaults = (DEFAULT_THRESHOLDS.weak, DEFAULT_THRESHOLDS.medium, DEFAULT_THRESHOLDS.strong)
    values = []
    for field, default in zip(_THRESHOLD_FIELDS, defaults, strict=True):
        value = getattr(setting, field)
        if value is None and general is not None and general is not setting:
            value = getattr(general, field)
        values.append(Decimal(str(default)) if value is None else Decimal(value))
    return values[0], values[1], values[2]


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
    weak, medium, strong = _effective_thresholds(setting, general)
    if not (weak <= medium < strong):
        db.rollback()
        raise _invalid(
            "invalid_bands",
            f"Los umbrales tienen que ir en orden: mínimo {weak} ≤ medio {medium} < fuerte {strong}",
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


@router.get("/performance", response_model=AdminSportsPerformanceResponse)
def performance(
    db: DbSession, _admin: AdminUser, sport: SportName | None = None, mode: Literal["daily", "live"] = "daily"
) -> AdminSportsPerformanceResponse:
    """Lo que emitio la recomendacion del dia (`daily`) o los partidos en vivo
    (`live`), por mercado: cuantas, ganadas, perdidas, devueltas y pendientes, y el
    ROI a una unidad con la cuota publicada. En vivo no se guarda el "No apostar". El modo 2 no se guarda, y las evaluaciones del
    modo 3 son de las cuentas y se repiten."""
    rec = SportsRecommendation
    recommended = rec.decision == "RECOMMEND"
    profit = case(
        (rec.settlement == "won", rec.odds - 1),
        (rec.settlement == "lost", Decimal(-1)),
        else_=Decimal(0),
    )
    keys = [k for k, spec in CATALOG.items() if sport is None or spec.sport.value == sport]
    rows = db.execute(
        select(
            rec.market_key,
            func.count().filter(recommended),
            func.count().filter(recommended, rec.settlement == "won"),
            func.count().filter(recommended, rec.settlement == "lost"),
            func.count().filter(recommended, rec.settlement == "void"),
            func.count().filter(recommended, rec.settlement == "pending"),
            func.count().filter(~recommended),
            func.coalesce(func.sum(profit).filter(recommended), 0),
        )
        .where(rec.mode == mode, rec.market_key.in_(keys))
        .group_by(rec.market_key)
    ).all()
    by_key = {r[0]: r for r in rows}
    markets = []
    for key in keys:
        if key not in by_key:
            continue
        _, total, won, lost, void, pending, no_bet, units = by_key[key]
        closed = won + lost + void
        units = round(float(units), 4)
        markets.append(
            AdminSportsMarketPerformance(
                market_key=key,
                sport=CATALOG[key].sport.value,
                recommended=total,
                won=won,
                lost=lost,
                void=void,
                pending=pending,
                no_bet=no_bet,
                profit_units=units,
                roi=round(units / closed, 4) if closed else None,
            )
        )
    return AdminSportsPerformanceResponse(markets=markets)
