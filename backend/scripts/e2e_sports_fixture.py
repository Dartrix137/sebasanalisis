"""Siembra un partido de deportes para los tests de punta a punta (Playwright).

Solo para la base de e2e: se niega a tocar una base cuyo nombre no termine en
`_e2e`, como `prepare_e2e_db.py`. Lo llama `frontend/e2e/helpers.ts`.

Crea una liga de futbol propia (encendida), seis equipos con 60 partidos
terminados y sus corners, la version del modelo de corners para esa liga, y un
partido de hoy (en tres horas, o antes si el dia de Bogota se acaba) con cuotas de dos casas para mas o menos de
9,5 corners. Imprime en JSON el partido, su liga y su dia (de Bogota).

    python scripts/e2e_sports_fixture.py favorable   # la cuota de "mas" paga mucho mas que la estimacion
    python scripts/e2e_sports_fixture.py sin_valor   # las dos cuotas pagan menos que la estimacion

Los corners de la liga salen de una Poisson de media 5 por equipo, asi que "mas
de 9,5" queda entre el 40 y el 70 %: a 3,00 la cuota pasa de largo la cuota minima, y a
1,25 ninguna de las dos opciones llega (pediria una estimacion de mas del 84 %).
"""

import argparse
import json
import random
import sys
import uuid
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

import numpy as np  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.core.sports_analysis import day_bounds, local_day  # noqa: E402
from app.db.session import SessionLocal  # noqa: E402
from app.engine.sports.models.counts import CountModel  # noqa: E402
from app.models import (  # noqa: E402
    SportsCompetition,
    SportsEvent,
    SportsEventStat,
    SportsMarketSetting,
    SportsModelVersion,
    SportsOdds,
    SportsParticipant,
)

EQUIPOS = ("Norte", "Sur", "Este", "Oeste", "Centro", "Puerto")
PRECIOS = {
    "favorable": {"over": "3.00", "under": "1.30"},
    "sin_valor": {"over": "1.25", "under": "1.25"},
    # Las cuotas de "favorable", pero el partido quedo aplazado.
    "aplazado": {"over": "3.00", "under": "1.30"},
}


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("escenario", choices=sorted(PRECIOS))
    args = parser.parse_args(argv)

    name = get_settings().database_url.rsplit("/", 1)[1]
    if not name.endswith("_e2e"):
        sys.exit(f"Me niego a sembrar en '{name}': el nombre de la base debe terminar en _e2e.")

    sufijo = uuid.uuid4().hex[:8]
    ahora = datetime.now(UTC)
    # La misma semilla en cada liga: el mismo historial y la misma estimacion.
    rng = np.random.default_rng(7)
    with SessionLocal() as db:
        comp = SportsCompetition(
            sport="football", provider=f"e2e-{sufijo}", provider_ref="1", name=f"Liga e2e {sufijo}",
            country="Colombia", season=str(ahora.year), enabled=True, has_statistics=True,
        )  # fmt: skip
        db.add(comp)
        db.flush()
        equipos = {}
        for nombre in EQUIPOS:
            equipo = SportsParticipant(
                sport="football", provider=comp.provider, provider_ref=f"{nombre}-{sufijo}",
                name=f"{nombre} {sufijo[:4]}", kind="team",
            )  # fmt: skip
            db.add(equipo)
            equipos[nombre] = equipo
        db.flush()

        def partido(local: str, visita: str, cuando: datetime, estado: str) -> SportsEvent:
            ev = SportsEvent(
                competition_id=comp.id, provider_ref=uuid.uuid4().hex[:12], starts_at=cuando, status=estado,
                home_id=equipos[local].id, away_id=equipos[visita].id,
            )  # fmt: skip
            db.add(ev)
            db.flush()
            return ev

        for semana in range(1, 21):
            orden = [str(e) for e in rng.permutation(EQUIPOS)]
            for k in range(0, 6, 2):
                ev = partido(orden[k], orden[k + 1], ahora - timedelta(days=7 * semana), "finished")
                ev.home_score, ev.away_score = int(rng.poisson(1.4)), int(rng.poisson(1.1))
                for lado in (ev.home_id, ev.away_id):
                    db.add(
                        SportsEventStat(
                            event_id=ev.id,
                            participant_id=lado,
                            period="full",
                            stat="corners",
                            value=Decimal(int(rng.poisson(5.0))),
                        )  # fmt: skip
                    )

        version = random.randint(10**6, 10**9)
        params = {
            "by_period": {"full": {"model": "count_negbin", **asdict(CountModel())}},
            "min_history": 30,
        }
        db.add(
            SportsModelVersion(market_key="football.corners", version=version, params_json=params)
        )
        db.add(
            SportsMarketSetting(
                market_key="football.corners", competition_id=comp.id, active_model_version=version
            )
        )

        # Hoy en Bogota, para que entre en la recomendacion del dia: en tres horas, o
        # antes si el dia se acaba (en los ultimos 10 minutos del dia ya no cabe).
        fin_del_dia = day_bounds(local_day(ahora))[1]
        inicio = max(
            min(ahora + timedelta(hours=3), fin_del_dia - timedelta(minutes=5)),
            ahora + timedelta(minutes=5),
        )
        evento = partido("Norte", "Sur", inicio, "postponed" if args.escenario == "aplazado" else "scheduled")
        for casa in ("Casa Uno", "Casa Dos"):
            for seleccion, cuota in PRECIOS[args.escenario].items():
                db.add(
                    SportsOdds(
                        event_id=evento.id,
                        market_key="football.corners",
                        period="full",
                        line=Decimal("9.5"),
                        selection=seleccion,
                        bookmaker=casa,
                        odds=Decimal(cuota),
                        captured_at=ahora - timedelta(minutes=10),
                    )  # fmt: skip
                )
        db.commit()
        print(
            json.dumps(
                {
                    "event_id": str(evento.id),
                    "competition_id": str(comp.id),
                    "competition": comp.name,
                    "day": local_day(evento.starts_at).isoformat(),
                    "home": equipos["Norte"].name,
                    "away": equipos["Sur"].name,
                }
            )
        )


if __name__ == "__main__":
    main()
