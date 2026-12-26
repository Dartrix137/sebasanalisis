"""Job de ingesta de deportes (Fase 6, tarea 7). Se programa cada 15 minutos.

    python scripts/run_sports_ingest.py [--competitions]

Por cada deporte con proveedor (`SPORTS_PROVIDER`): calendario de hoy a +7
dias, resultados de las ultimas 48 horas y cuotas de lo que empieza en 72 horas,
solo en las ligas encendidas (ver `app/core/sports_ingest.py`). Con
`--competitions` trae ademas las ligas del proveedor, que entran apagadas salvo la
temporada nueva de una liga encendida; basta una vez al dia.

En el baloncesto, ademas, el detalle de los jugadores de los partidos terminados
de la NBA (API-NBA; `app/core/sports_players.py`).

Con las cuotas al dia, revisa la recomendacion vigente de cada deporte
(`app/core/sports_daily.py`).

Despues, los escudos y las fotos que falten (`app/core/sports_images.py`).

Al final, cuando todos los deportes ya tienen lo suyo, una parte del historial de
las ligas encendidas de futbol y de baloncesto que no lo tengan completo, con su
propio tope de consultas (`app/core/sports_history.py`,
`SPORTS_HISTORY_DAILY_REQUESTS`).

Sale con 0 si corrio (o si otra corrida tenia el candado, o si no hay
proveedor) y con 1 si hubo errores del proveedor, para que Dokploy lo marque.
"""

import argparse
import logging
import sys
from datetime import UTC, datetime
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import get_settings  # noqa: E402
from app.core.monitoring import init_monitoring, quiet_http_client_logs  # noqa: E402
from app.core.sports_daily import run_daily  # noqa: E402
from app.core.sports_history import AUTO_SPORTS, load_pending_history  # noqa: E402
from app.core.sports_images import look_up_photos, refresh_images  # noqa: E402
from app.core.sports_ingest import ingest, ingest_lock, sync_competitions  # noqa: E402
from app.core.sports_players import ingest_players  # noqa: E402
from app.core.sports_snapshots import capture  # noqa: E402
from app.core.sports_sync import overdue  # noqa: E402
from app.db.session import SessionLocal, engine  # noqa: E402
from app.engine.sports.markets import Sport  # noqa: E402
from app.sports_data import get_player_stats_provider, get_provider  # noqa: E402
from app.sports_data.base import (  # noqa: E402
    PlayerStatsProvider,
    SportsDataProvider,
    SportsProviderError,
    SportsProviderUnavailable,
)
from app.sports_data.images import ImageDownloader  # noqa: E402

logger = logging.getLogger("app.sports_ingest")


def _load_history(providers: dict[Sport, SportsDataProvider], players: PlayerStatsProvider | None) -> int:
    """Una parte del historial de cada deporte. Devuelve los errores."""
    errors = 0
    daily_limit = get_settings().sports_history_daily_requests
    for sport in AUTO_SPORTS:
        if sport not in providers:
            continue
        with SessionLocal() as db:
            try:
                report = load_pending_history(
                    db, providers[sport], sport, datetime.now(UTC), daily_limit,
                    players=players if sport is Sport.basketball else None,
                )  # fmt: skip
            except Exception as exc:  # noqa: BLE001 - la ingesta ya termino; se avisa y se sigue
                errors += 1
                logger.error("Historial %s: no se pudo cargar: %s", sport.value, type(exc).__name__)
                continue
        errors += report.errors
        logger.info(
            "Historial %s: partidos=%d con jugadores=%d ligas completas=%d errores=%d tope=%s",
            sport.value, report.events, report.players, report.completed, report.errors, report.stopped or "no",
        )  # fmt: skip
    return errors


def _load_images(providers: dict[Sport, SportsDataProvider]) -> None:
    """Los escudos y las fotos que falten. Son un adorno: si falla, se avisa y la corrida sigue."""
    with SessionLocal() as db:
        try:
            now = datetime.now(UTC)
            photos = sum(look_up_photos(db, provider, now) for provider in providers.values())
            done, failed = refresh_images(db, ImageDownloader(), now)
        except Exception as exc:  # noqa: BLE001
            logger.error("Imagenes: no se pudieron cargar: %s", type(exc).__name__)
            return
        logger.info("Imagenes: revisadas=%d fotos nuevas=%d errores=%d", done, photos, failed)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--competitions", action="store_true", help="traer tambien las ligas del proveedor")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(name)s - %(message)s")
    # httpx escribiria cada URL; la llave va en la cabecera, pero igual se calla.
    quiet_http_client_logs()
    init_monitoring(get_settings().sentry_dsn)

    errors = 0
    providers: dict[Sport, SportsDataProvider] = {}
    players: PlayerStatsProvider | None = None
    with ingest_lock(engine) as acquired:
        if not acquired:
            logger.info("Ingesta: ya hay otra corrida en curso; esta no hace nada")
            return 0
        for sport in Sport:
            try:
                provider = get_provider(sport)
            except SportsProviderUnavailable as exc:
                logger.info("Ingesta %s: %s", sport.value, exc)
                continue
            providers[sport] = provider
            with SessionLocal() as db:
                if args.competitions:
                    try:
                        created = sync_competitions(db, provider, sport)
                        logger.info("Ingesta %s: ligas nuevas=%d", sport.value, created)
                    except SportsProviderError as exc:
                        errors += 1
                        logger.warning("Ingesta %s: sin ligas: %s", sport.value, exc)
                report = ingest(db, provider, sport, datetime.now(UTC), get_settings().sports_fixture_days)
                if sport is Sport.basketball:
                    players = get_player_stats_provider()
                    loaded, failed = ingest_players(db, players, datetime.now(UTC))
                    errors += failed
                    logger.info("Ingesta NBA: partidos con detalle de jugadores=%d errores=%d", loaded, failed)
                # Con lo suyo al dia: la revision de la recomendacion del dia.
                try:
                    run_daily(db, provider, sport, lambda: datetime.now(UTC))
                except Exception as exc:  # noqa: BLE001 - la ingesta sigue; a los 30 minutos revisa una consulta
                    db.rollback()
                    errors += 1
                    logger.error("Dia %s: no se pudo revisar: %s", sport.value, type(exc).__name__)
                # La foto de los partidos por empezar, para medir los modelos.
                saved, failed = capture(db, sport, provider.name, datetime.now(UTC))
                errors += failed
                logger.info("Foto %s: partidos=%d errores=%d", sport.value, saved, failed)
            errors += report.errors
            logger.info(
                "Ingesta %s: ligas=%d partidos=%d resultados=%d cuotas=%d errores=%d",
                sport.value,
                report.competitions,
                report.events,
                report.results,
                report.odds,
                report.errors,
            )
        # Un proveedor que lleva horas fallando: a GlitchTip, que agrupa los repetidos.
        with SessionLocal() as db:
            for late in overdue(db, datetime.now(UTC)):
                logger.error(
                    "Ingesta %s: %s de %s falla desde %s: %s",
                    late.sport, late.kind, late.provider, late.failing_since, late.last_error,
                )  # fmt: skip
        if providers:
            _load_images(providers)
        errors += _load_history(providers, players)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
