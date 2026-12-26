"""Ayudantes de los tests de la API de deportes: una liga propia con su
historial y su version del modelo de faltas, y la hora fija de la consulta.
El juego `deportes` se abre con la fixture `deportes_abierto` del conftest."""

from __future__ import annotations

import random
import uuid
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import numpy as np
from sqlalchemy import select

from app.api.v1 import sports as sports_api
from app.engine.sports.models.counts import CountModel
from app.models import (
    SportsBankrollStage,
    SportsCompetition,
    SportsEvent,
    SportsEventStat,
    SportsMarketSetting,
    SportsModelVersion,
    SportsOdds,
    SportsParticipant,
)

EQUIPOS = ("A", "B", "C", "D", "E", "F")


def partido_nuevo(db) -> SportsEvent:
    """Un partido suelto, con su liga y sus dos equipos propios (sin cuotas ni historial)."""
    sufijo = uuid.uuid4().hex[:8]
    liga = SportsCompetition(
        sport="football", provider="fake", provider_ref=f"liga-{sufijo}", name="Liga", season="2026"
    )
    equipos = [
        SportsParticipant(
            sport="football", provider="fake", provider_ref=f"{lado}-{sufijo}", name=lado, kind="team"
        )
        for lado in ("local", "visitante")
    ]
    db.add_all([liga, *equipos])
    db.flush()
    evento = SportsEvent(
        competition_id=liga.id,
        provider_ref=f"partido-{sufijo}",
        starts_at=datetime.now(UTC),
        status="scheduled",
        home_id=equipos[0].id,
        away_id=equipos[1].id,
    )
    db.add(evento)
    db.commit()
    return evento


def etapa(db, user_id: str | uuid.UUID, simulated: bool = False) -> uuid.UUID:
    """La etapa abierta de la cuenta, o una nueva: para las apuestas que un test escribe a mano."""
    uid = uuid.UUID(str(user_id))
    abierta = db.scalar(
        select(SportsBankrollStage).where(
            SportsBankrollStage.user_id == uid,
            SportsBankrollStage.simulated.is_(simulated),
            SportsBankrollStage.closed_at.is_(None),
        )
    )
    if abierta is None:
        abierta = SportsBankrollStage(user_id=uid, simulated=simulated, number=1, initial_cents=100_000)
        db.add(abierta)
        db.flush()
    return abierta.id


def _ahora(monkeypatch, dia: int) -> datetime:
    """Las 12:00 de Bogota de un dia propio del test."""
    ahora = datetime(2031, 3, dia, 17, 0, tzinfo=UTC)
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
                market_key="football.fouls", version=self.version, params_json=params
            )
        )
        self.ajuste = SportsMarketSetting(
            market_key="football.fouls",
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
                    # Los mismos numeros en los dos: las faltas entran en la recomendacion
                    # del dia y los corners del partido no.
                    valor = Decimal(int(rng.poisson(5.0)))
                    for dato in ("fouls", "corners"):
                        self.db.add(
                            SportsEventStat(event_id=ev.id, participant_id=lado, period="full", stat=dato, value=valor)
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
        market: str = "football.fouls",
        line: str | None = "9.5",
        casa: str = "Casa A",
        cuando: datetime,
        visto: datetime | None = None,
        period: str = "full",
    ) -> None:
        for sel, cuota in precios.items():
            self.db.add(
                SportsOdds(
                    event_id=ev.id,
                    market_key=market,
                    period=period,
                    line=None if line is None else Decimal(line),
                    selection=sel,
                    bookmaker=casa,
                    odds=Decimal(str(cuota)),
                    captured_at=cuando,
                    last_seen_at=visto,
                )  # fmt: skip
            )
        self.db.commit()


class LigaNba:
    """Una NBA propia (liga 12 de un proveedor propio) con el detalle de dos
    jugadores en 30 partidos y su version del modelo de jugador."""

    MERCADOS = ("basketball.player_points", "basketball.player_pra")

    def __init__(self, db, ahora: datetime) -> None:
        from app.models import SportsPlayerStat

        self.db = db
        sufijo = uuid.uuid4().hex[:8]
        self.comp = SportsCompetition(
            sport="basketball", provider=f"fake-{sufijo}", provider_ref="12", name=f"NBA {sufijo}",
            country="USA", season="2030-2031", enabled=True,
        )  # fmt: skip
        db.add(self.comp)
        db.flush()
        self.equipos = {}
        for nombre in ("Boston Celtics", "San Antonio Spurs", "Miami Heat"):
            p = SportsParticipant(sport="basketball", provider=self.comp.provider,
                                  provider_ref=f"{nombre}-{sufijo}", name=nombre, kind="team")  # fmt: skip
            db.add(p)
            self.equipos[nombre] = p
        self.jugadores = {}
        for nombre in ("Jaylen Brown", "Victor Wembanyama"):
            p = SportsParticipant(sport="basketball", provider="apisports-nba",
                                  provider_ref=f"{nombre}-{sufijo}", name=nombre, kind="player")  # fmt: skip
            db.add(p)
            self.jugadores[nombre] = p
        db.flush()
        rng = np.random.default_rng(11)
        boston, spurs = self.equipos["Boston Celtics"], self.equipos["San Antonio Spurs"]
        for i in range(30):
            local, visita = (boston, spurs) if i % 2 == 0 else (spurs, boston)
            ev = SportsEvent(
                competition_id=self.comp.id, provider_ref=uuid.uuid4().hex[:12],
                starts_at=ahora - timedelta(days=2 * (30 - i)), status="finished",
                home_id=local.id, away_id=visita.id, home_score=110, away_score=100,
                players_loaded_at=ahora,
            )  # fmt: skip
            db.add(ev)
            db.flush()
            for jugador, equipo in (("Jaylen Brown", boston), ("Victor Wembanyama", spurs)):
                db.add(SportsPlayerStat(
                    event_id=ev.id, player_id=self.jugadores[jugador].id,
                    side="home" if equipo.id == local.id else "away", minutes=Decimal(34),
                    points=int(rng.poisson(25)), rebounds=int(rng.poisson(8)), assists=int(rng.poisson(4)),
                ))  # fmt: skip
        self.version = random.randint(1000, 10**9)
        for mercado in self.MERCADOS:
            db.add(SportsModelVersion(market_key=mercado, version=self.version,
                                      params_json={"by_period": {"full": {"model": "player_props"}}, "min_history": 20}))  # fmt: skip
            db.add(SportsMarketSetting(market_key=mercado, competition_id=self.comp.id, active_model_version=self.version))
        db.commit()

    def partido(self, cuando: datetime, estado: str = "scheduled") -> SportsEvent:
        ev = SportsEvent(
            competition_id=self.comp.id, provider_ref=uuid.uuid4().hex[:12], starts_at=cuando, status=estado,
            home_id=self.equipos["Boston Celtics"].id, away_id=self.equipos["San Antonio Spurs"].id,
        )  # fmt: skip
        self.db.add(ev)
        self.db.commit()
        return ev

    def cuotas(self, ev: SportsEvent, jugador: str, precios: dict[str, float], *, cuando: datetime,
               market: str = "basketball.player_points", line: str = "24.5") -> None:  # fmt: skip
        for sel, cuota in precios.items():
            self.db.add(SportsOdds(
                event_id=ev.id, market_key=market, period="full", line=Decimal(line), selection=sel,
                bookmaker="Betano", odds=Decimal(str(cuota)), captured_at=cuando, player_id=self.jugadores[jugador].id,
            ))  # fmt: skip
        self.db.commit()
