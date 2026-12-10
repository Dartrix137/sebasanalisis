"""Carga del historial de un deporte (Fase 6). Se corre a mano, una vez.

    python scripts/load_sports_history.py tennis [--days 89]

Trae los partidos terminados de los ultimos `--days` dias (hasta ayer, en UTC)
con sus estadisticas, y los guarda como la ingesta (`app/core/sports_history.py`).
Hoy solo el tenis sabe darlos (Cito). Con el plan Pro mensual de Cito, lo de
los ultimos 90 dias cuesta un credito por consulta de 100 partidos; mas atras,
Cito cobra con un multiplicador y la carga se detiene sola. Por eso el maximo
es 89 dias.

Se puede repetir sin duplicar nada. Toma el candado de la ingesta: si hay una
corrida en curso, sale sin hacer nada. Sale con 0 si cargo, y con 1 si hubo
errores (partidos rechazados o el proveedor fallo).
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
from app.core.sports_history import load_history  # noqa: E402
from app.core.sports_ingest import ingest_lock  # noqa: E402
from app.db.session import SessionLocal, engine  # noqa: E402
from app.engine.sports.markets import Sport  # noqa: E402
from app.sports_data import get_provider  # noqa: E402
from app.sports_data.base import SportsProviderError, SportsProviderUnavailable  # noqa: E402

logger = logging.getLogger("app.sports_history")

MAX_DAYS = 89


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("sport", choices=[Sport.tennis.value])
    parser.add_argument("--days", type=int, default=MAX_DAYS, help=f"dias hacia atras (1 a {MAX_DAYS})")
    args = parser.parse_args(argv)
    if not 1 <= args.days <= MAX_DAYS:
        parser.error(f"--days va de 1 a {MAX_DAYS}")

    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(name)s - %(message)s")
    quiet_http_client_logs()
    init_monitoring(get_settings().sentry_dsn)

    sport = Sport(args.sport)
    try:
        provider = get_provider(sport)
    except SportsProviderUnavailable as exc:
        logger.error("Historial %s: %s", sport.value, exc)
        return 1
    if not hasattr(provider, "history"):
        logger.error("Historial %s: el proveedor %s no sabe dar historial", sport.value, provider.name)
        return 1

    now = datetime.now(UTC)
    end = now.date() - timedelta(days=1)
    start = end - timedelta(days=args.days - 1)
    with ingest_lock(engine) as acquired:
        if not acquired:
            logger.info("Historial: hay una corrida de la ingesta en curso; intenta de nuevo en unos minutos")
            return 0
        with SessionLocal() as db:
            try:
                report = load_history(db, provider, sport, start, end, now)  # type: ignore[arg-type]
            except SportsProviderError as exc:
                logger.error("Historial %s: el proveedor fallo; lo ya guardado queda: %s", sport.value, exc)
                return 1
    logger.info(
        "Historial %s del %s al %s: partidos=%d ligas nuevas=%d rechazados=%d",
        sport.value,
        start.isoformat(),
        end.isoformat(),
        report.events,
        report.competitions,
        report.errors,
    )
    return 1 if report.errors else 0


if __name__ == "__main__":
    sys.exit(main())
