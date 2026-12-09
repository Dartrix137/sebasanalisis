"""Job de liquidacion de deportes (Fase 6, tarea 7). Se programa cada hora.

    python scripts/run_sports_settlement.py

Liquida las recomendaciones y las apuestas pendientes de los partidos cerrados
(ver `app/core/sports_settlement.py`). Lo que no se puede liquidar por datos que
faltan queda pendiente y se anota en el log. Es idempotente: lo liquidado no se
vuelve a tocar.
"""

import logging
import sys
from datetime import UTC, datetime
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import get_settings  # noqa: E402
from app.core.monitoring import init_monitoring  # noqa: E402
from app.core.sports_settlement import settle_pending, settlement_lock  # noqa: E402
from app.db.session import SessionLocal, engine  # noqa: E402

logger = logging.getLogger("app.sports_settlement")


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(name)s - %(message)s")
    init_monitoring(get_settings().sentry_dsn)
    with settlement_lock(engine) as acquired:
        if not acquired:
            logger.info("Liquidacion: ya hay otra corrida en curso; esta no hace nada")
            return 0
        with SessionLocal() as db:
            closed = settle_pending(db, datetime.now(UTC))
    logger.info("Liquidacion: filas liquidadas=%d", closed)
    return 0


if __name__ == "__main__":
    sys.exit(main())
