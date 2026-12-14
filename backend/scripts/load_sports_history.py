"""Carga a mano del historial de un deporte (Fase 6).

    python scripts/load_sports_history.py tennis [--days 89]
    python scripts/load_sports_history.py football [--days 730]
    python scripts/load_sports_history.py basketball [--days 730]

Trae los partidos terminados de los ultimos `--days` dias (hasta ayer, en UTC)
con sus estadisticas, y los guarda como la ingesta (`app/core/sports_history.py`).

- **Tenis (Cito): es la unica forma de cargarlo.** Con el plan Pro mensual, lo de
  los ultimos 90 dias cuesta un credito por consulta de 100 partidos; mas atras,
  Cito cobra con un multiplicador y la carga se detiene sola. Por eso el maximo es
  89 dias.
- **Futbol y baloncesto (api-sports): no hace falta.** La ingesta carga sola el
  historial de una liga que se enciende, por partes. Este comando es para no
  esperar: hace lo mismo de una vez, en las ligas encendidas, sin tope por corrida
  ni por dia. Salta los partidos que ya estan con sus estadisticas (o con el
  detalle de sus jugadores), y se detiene cuando al dia le quedan 2.500 consultas,
  que son de la ingesta. Lo que falte lo sigue la carga automatica.

Se puede repetir sin duplicar nada. Toma el candado de la ingesta: si hay una
corrida en curso, sale sin hacer nada. Mientras corre, la ingesta no corre. Sale
con 0 si cargo, y con 1 si hubo errores (partidos que fallaron o el proveedor).
"""

import argparse
import logging
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import get_settings  # noqa: E402
from app.core.monitoring import init_monitoring, quiet_http_client_logs  # noqa: E402
from app.core.sports_history import (  # noqa: E402
    AUTO_SPORTS,
    HISTORY_DAYS,
    HistoryReport,
    load_history,
    load_leagues,
)
from app.core.sports_ingest import ingest_lock, sync_competitions  # noqa: E402
from app.db.session import SessionLocal, engine  # noqa: E402
from app.engine.sports.markets import Sport  # noqa: E402
from app.sports_data import get_player_stats_provider, get_provider  # noqa: E402
from app.sports_data.base import SportsProviderError, SportsProviderUnavailable  # noqa: E402

logger = logging.getLogger("app.sports_history")

#: Dias hacia atras que se pueden cargar, por deporte.
MAX_DAYS = {Sport.tennis: 89, Sport.basketball: HISTORY_DAYS, Sport.football: HISTORY_DAYS}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("sport", choices=[s.value for s in MAX_DAYS])
    parser.add_argument("--days", type=int, help="dias hacia atras (tenis: 1 a 89; baloncesto y futbol: 1 a 730)")
    args = parser.parse_args(argv)
    maximum = MAX_DAYS[Sport(args.sport)]
    days = maximum if args.days is None else args.days
    if not 1 <= days <= maximum:
        parser.error(f"--days va de 1 a {maximum} para {args.sport}")

    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(name)s - %(message)s")
    quiet_http_client_logs()
    init_monitoring(get_settings().sentry_dsn)

    sport = Sport(args.sport)
    try:
        provider = get_provider(sport)
    except SportsProviderUnavailable as exc:
        logger.error("Historial %s: %s", sport.value, exc)
        return 1
    if not hasattr(provider, "history_listing" if sport in AUTO_SPORTS else "history"):
        logger.error("Historial %s: el proveedor %s no sabe dar historial", sport.value, provider.name)
        return 1

    now = datetime.now(UTC)
    end = now.date() - timedelta(days=1)
    start = end - timedelta(days=days - 1)
    with ingest_lock(engine) as acquired:
        if not acquired:
            logger.info("Historial: hay una corrida de la ingesta en curso; intenta de nuevo en unos minutos")
            return 0
        with SessionLocal() as db:
            try:
                report: HistoryReport
                if sport in AUTO_SPORTS:
                    created = sync_competitions(db, provider, sport)
                    players = get_player_stats_provider() if sport is Sport.basketball else None
                    report = load_leagues(db, provider, sport, days, now, players=players)  # type: ignore[arg-type]
                    report.competitions = created
                else:
                    report = load_history(db, provider, sport, start, end, now)  # type: ignore[arg-type]
            except SportsProviderError as exc:
                logger.error("Historial %s: el proveedor fallo; lo ya guardado queda: %s", sport.value, exc)
                return 1
    logger.info(
        "Historial %s del %s al %s: partidos=%d con jugadores=%d ligas nuevas=%d errores=%d",
        sport.value,
        start.isoformat(),
        end.isoformat(),
        report.events,
        report.players,
        report.competitions,
        report.errors,
    )
    if report.stopped:
        logger.info(
            "Historial %s: se detuvo para dejarle a la ingesta las consultas del dia; la carga sigue sola manana",
            sport.value,
        )  # fmt: skip
    return 1 if report.errors else 0


if __name__ == "__main__":
    sys.exit(main())
