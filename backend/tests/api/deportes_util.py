"""Ayudantes de los tests de la API de deportes: una liga propia con su
historial y su version del modelo de corners, y la hora fija de la consulta.
El juego `deportes` se abre con la fixture `deportes_abierto` del conftest."""

from __future__ import annotations

import random
import uuid
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import numpy as np

from app.api.v1 import sports as sports_api
from app.engine.sports.models.counts import CountModel
from app.models import (
    SportsCompetition,
    SportsEvent,
    SportsEventStat,
    SportsMarketSetting,
    SportsModelVersion,
    SportsOdds,
    SportsParticipant,
)

EQUIPOS = ("A", "B", "C", "D", "E", "F")


def _ahora(monkeypatch, dia: int) -> datetime:
    """Las 10:00 de Bogota de un dia propio del test."""
    ahora = datetime(2031, 3, dia, 15, 0, tzinfo=UTC)
    monkeypatch.setattr(sports_api, "current_time", lambda: ahora)
    return ahora


class Liga:
    def __init__(self, db, ahora: datetime, *, min_history: int = 30) -> None:
        self.db = db
        sufijo = uuid.uuid4().hex[:8]
        self.comp = SportsCompetition(
            sport="football", provider=f"fake-{sufijo}", provider_ref="39", name=f"Liga {sufijo}",
            country="CO", season="2031", enabled=True,
        )  # fmt: skip
        db.add(self.comp)
        db.flush()
        self.equipos = {}
        for nombre in EQUIPOS:
            p = SportsParticipant(
                sport="football",
                provider=self.comp.provider,
                provider_ref=f"{nombre}-{sufijo}",
                name=nombre,
                kind="team",
            )
            db.add(p)
            self.equipos[nombre] = p
        db.flush()
        self._historial(ahora)
        self.version = random.randint(1000, 10**9)
        params = {
            "by_period": {"full": {"model": "count_negbin", **asdict(CountModel())}},
            "min_history": min_history,
        }
        db.add(
            SportsModelVersion(
                market_key="football.corners", version=self.version, params_json=params
            )
        )
        self.ajuste = SportsMarketSetting(
            market_key="football.corners",
            competition_id=self.comp.id,
            active_model_version=self.version,
        )
        db.add(self.ajuste)
        db.commit()

    def _historial(self, ahora: datetime) -> None:
        rng = np.random.default_rng(7)
        for semana in range(1, 21):
            orden = [str(e) for e in rng.permutation(EQUIPOS)]
            for k in range(0, 6, 2):
                ev = self._evento(
                    orden[k], orden[k + 1], ahora - timedelta(days=7 * semana), "finished"
                )
                ev.home_score, ev.away_score = int(rng.poisson(1.4)), int(rng.poisson(1.1))
                self.db.flush()
                for lado in (ev.home_id, ev.away_id):
                    self.db.add(
                        SportsEventStat(
                            event_id=ev.id,
                            participant_id=lado,
                            period="full",
                            stat="corners",
                            value=Decimal(int(rng.poisson(5.0))),
                        )  # fmt: skip
                    )

    def _evento(self, local: str, visita: str, cuando: datetime, estado: str) -> SportsEvent:
        ev = SportsEvent(
            competition_id=self.comp.id, provider_ref=uuid.uuid4().hex[:12], starts_at=cuando, status=estado,
            home_id=self.equipos[local].id, away_id=self.equipos[visita].id,
        )  # fmt: skip
        self.db.add(ev)
        return ev

    def partido(self, cuando: datetime, local: str = "A", visita: str = "B") -> SportsEvent:
        ev = self._evento(local, visita, cuando, "scheduled")
        self.db.commit()
        return ev

    def cuotas(
        self,
        ev: SportsEvent,
        precios: dict[str, float],
        *,
        market: str = "football.corners",
        line: str | None = "9.5",
        casa: str = "Casa A",
        cuando: datetime,
    ) -> None:
        for sel, cuota in precios.items():
            self.db.add(
                SportsOdds(
                    event_id=ev.id,
                    market_key=market,
                    period="full",
                    line=None if line is None else Decimal(line),
                    selection=sel,
                    bookmaker=casa,
                    odds=Decimal(str(cuota)),
                    captured_at=cuando,
                )  # fmt: skip
            )
        self.db.commit()
