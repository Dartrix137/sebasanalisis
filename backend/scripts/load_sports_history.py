"""Carga del historial de un deporte (Fase 6). Se corre a mano, una vez.

    python scripts/load_sports_history.py tennis [--days 89]
    python scripts/load_sports_history.py basketball [--days 730]
    python scripts/load_sports_history.py football [--days 730]

Trae los partidos terminados de los ultimos `--days` dias (hasta ayer, en UTC)
con sus estadisticas, y los guarda como la ingesta (`app/core/sports_history.py`).

- Tenis (Cito): con el plan Pro mensual, lo de los ultimos 90 dias cuesta un
  credito por consulta de 100 partidos; mas atras, Cito cobra con un
  multiplicador y la carga se detiene sola. Por eso el maximo es 89 dias.
- Baloncesto (api-sports): solo de las ligas elegidas (con alguna temporada
  encendida), una consulta por liga y una por temporada. El maximo, 730 dias,
  es la ventana de los modelos del baloncesto (`window_days`). Despues trae de
  la API-NBA el detalle de los jugadores de esas temporadas (una consulta por
  equipo y temporada, unas 30 por temporada) y lo une a los partidos de la NBA
  ya guardados (`app/core/sports_players.py`).

- Futbol (api-sports, API-Football): solo de las ligas elegidas, una consulta
  por liga, una por temporada que toque el rango y una por partido terminado (sus
  estadisticas del partido y del primer tiempo). La Premier son unos 760
  partidos en 730 dias: unas 760 consultas, de las 7.500 diarias. El maximo, 730
  dias, es la ventana de los modelos de conteo del futbol.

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
from app.core.sports_players import load_player_history, nba_seasons  # noqa: E402
from app.db.session import SessionLocal, engine  # noqa: E402
from app.engine.sports.markets import Sport  # noqa: E402
from app.sports_data import get_player_stats_provider, get_provider  # noqa: E402
from app.sports_data.base import SportsProviderError, SportsProviderUnavailable  # noqa: E402

logger = logging.getLogger("app.sports_history")

#: Dias hacia atras que se pueden cargar, por deporte.
MAX_DAYS = {Sport.tennis: 89, Sport.basketball: 730, Sport.football: 730}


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
    if not hasattr(provider, "history"):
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
                report = load_history(db, provider, sport, start, end, now)  # type: ignore[arg-type]
            except SportsProviderError as exc:
                logger.error("Historial %s: el proveedor fallo; lo ya guardado queda: %s", sport.value, exc)
                return 1
            if sport is Sport.basketball:
                seasons = nba_seasons(start, end)
                try:
                    joined, loose = load_player_history(db, get_player_stats_provider(), seasons, now)
                except SportsProviderError as exc:
                    logger.error("Historial NBA: la API-NBA fallo; lo ya guardado queda: %s", exc)
                    return 1
                logger.info(
                    "Historial NBA (temporadas %s): partidos con detalle de jugadores=%d sin partido en la base=%d",
                    seasons, joined, loose,
                )  # fmt: skip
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
