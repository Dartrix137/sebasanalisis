"""Job de ingesta de deportes (Fase 6, tarea 7). Se programa cada 15 minutos.

    python scripts/run_sports_ingest.py [--competitions]

Por cada deporte con proveedor (`SPORTS_PROVIDER`): calendario de hoy a +3
dias, resultados de las ultimas 48 horas y cuotas de lo que empieza en 24 horas,
solo en las ligas encendidas (ver `app/core/sports_ingest.py`). Con
`--competitions` trae ademas las ligas del proveedor, que entran apagadas salvo la
temporada nueva de una liga encendida; basta una vez al dia.

En el baloncesto, ademas, el detalle de los jugadores de los partidos terminados
de la NBA (API-NBA; `app/core/sports_players.py`).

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
from app.core.sports_ingest import ingest, ingest_lock, sync_competitions  # noqa: E402
from app.core.sports_players import ingest_players  # noqa: E402
from app.db.session import SessionLocal, engine  # noqa: E402
from app.engine.sports.markets import Sport  # noqa: E402
from app.sports_data import get_player_stats_provider, get_provider  # noqa: E402
from app.sports_data.base import SportsProviderError, SportsProviderUnavailable  # noqa: E402

logger = logging.getLogger("app.sports_ingest")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--competitions", action="store_true", help="traer tambien las ligas del proveedor")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(name)s - %(message)s")
    # httpx escribiria cada URL; la llave va en la cabecera, pero igual se calla.
    quiet_http_client_logs()
    init_monitoring(get_settings().sentry_dsn)

    errors = 0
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
                    loaded, failed = ingest_players(db, get_player_stats_provider(), datetime.now(UTC))
                    errors += failed
                    logger.info("Ingesta NBA: partidos con detalle de jugadores=%d errores=%d", loaded, failed)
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
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
