"""Registro de la sincronizacion con los proveedores de deportes (`sports_sync_status`).

Una fila por proveedor, deporte y paso de la ingesta: la ultima vez que salio bien,
el ultimo error, desde cuando falla y las consultas del dia (UTC). Un paso falla si
hubo errores y nada salio bien: un solo partido que el proveedor rechaza no es un
proveedor caido. Si no habia nada que pedir, la fila no se toca.

Si el job entero deja de correr, nada de esto avisa: se ve en `last_success_at`.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import SportsSyncStatus

#: Los pasos. `fixtures_far` son los dias del calendario que se piden cada 6 horas.
FIXTURES = "fixtures"
FIXTURES_FAR = "fixtures_far"
RESULTS = "results"
ODDS = "odds"
#: La revision de la recomendacion del dia (`core/sports_daily.py`), que no es de un proveedor.
DAILY = "daily"
OWN = "app"

#: Cuanto puede fallar un paso antes de avisar.
ALERT_AFTER = {FIXTURES: timedelta(hours=1), ODDS: timedelta(hours=6)}

_ERROR_LENGTH = 200


def get(db: Session, provider: str, sport: str, kind: str) -> SportsSyncStatus | None:
    return db.get(SportsSyncStatus, (provider, sport, kind))


def record(
    db: Session,
    provider: str,
    sport: str,
    kind: str,
    now: datetime,
    *,
    ok: int,
    error: str | None,
    requests: int | None,
) -> None:
    """Anota una corrida de un paso: `ok` cosas que salieron bien y el ultimo `error`.

    `requests` es None si el proveedor no cuenta sus consultas. `error` es un mensaje
    nuestro: nunca lleva la llave ni la URL. Hace commit.
    """
    if not ok and error is None:
        return
    row = get(db, provider, sport, kind)
    if row is None:
        row = SportsSyncStatus(provider=provider, sport=sport, kind=kind)
        db.add(row)
    if error is not None:
        row.last_error = error[:_ERROR_LENGTH]
        row.last_error_at = now
    if ok:
        row.last_success_at = now
        row.failing_since = None
    elif row.failing_since is None:
        row.failing_since = now
    today = now.astimezone(UTC).date()
    if row.day != today:
        row.day = today
        row.requests = None
    if requests is not None:
        row.requests = (row.requests or 0) + requests
    db.commit()


def odds_running(db: Session, provider: str, sport: str, now: datetime, within: timedelta) -> bool:
    """Si las cuotas de ese deporte estan llegando: el paso no falla y trajo algo hace
    menos de `within`. Un job detenido no deja error, pero deja de traer."""
    row = get(db, provider, sport, ODDS)
    return (
        row is not None
        and row.failing_since is None
        and row.last_success_at is not None
        and row.last_success_at > now - within
    )


def overdue(db: Session, now: datetime) -> list[SportsSyncStatus]:
    """Los pasos que llevan fallando mas de su plazo."""
    rows = db.execute(
        select(SportsSyncStatus)
        .where(SportsSyncStatus.failing_since.is_not(None))
        .order_by(SportsSyncStatus.provider, SportsSyncStatus.sport, SportsSyncStatus.kind)
    ).scalars()
    return [
        r
        for r in rows
        if r.kind in ALERT_AFTER and r.failing_since is not None and r.failing_since <= now - ALERT_AFTER[r.kind]
    ]
