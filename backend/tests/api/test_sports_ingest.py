"""Tests de la ingesta y la liquidacion programadas de deportes (Fase 6, tarea 7).

Con un proveedor simulado propio por test (`FakeSportsProvider(name=...)`): la
ingesta solo toca las ligas de ese proveedor, asi que lo que dejan otros tests
en la base no se mezcla.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, func, select

from app.core.sports_ingest import ingest, ingest_lock, sync_competitions
from app.core.sports_settlement import settle_pending
from app.engine.sports.markets import Period, Sport
from app.models import (
    SportsBet,
    SportsCompetition,
    SportsEvent,
    SportsEventStat,
    SportsOdds,
    SportsParticipant,
    SportsRecommendation,
)
from app.sports_data.base import CompetitionData, EventData, OddsData, SportsProviderError, StatData
from app.sports_data.fake import FakeSportsProvider

AHORA = datetime(2026, 12, 12, 12, 0, tzinfo=UTC)


class ProveedorQueFalla(FakeSportsProvider):
    """Falla en el resultado de un partido concreto."""

    def __init__(self, name: str, roto: str) -> None:
        super().__init__(name=name)
        self.roto = roto
        self.llamadas: list[str] = []

    def result(self, event_ref: str) -> EventData:
        self.llamadas.append(event_ref)
        if event_ref == self.roto:
            raise SportsProviderError("caido")
        return super().result(event_ref)


def _proveedor(cls: type[FakeSportsProvider] = FakeSportsProvider, **kw: str) -> FakeSportsProvider:
    return cls(name=f"fake-{uuid.uuid4().hex[:8]}", **kw)


def _liga(db, proveedor: FakeSportsProvider, enabled: bool = True) -> SportsCompetition:
    liga = SportsCompetition(
        sport="football", provider=proveedor.name, provider_ref="39", name="Liga", country="CO",
        season="2026", enabled=enabled,
    )  # fmt: skip
    db.add(liga)
    db.commit()
    return liga


def _partido(
    ref: str,
    empieza: datetime,
    status: str = "scheduled",
    marcador: tuple[int | None, int | None] = (None, None),
    stats: tuple[StatData, ...] = (),
) -> EventData:
    return EventData(
        provider_ref=ref, competition_ref="39", season="2026", starts_at=empieza, status=status,
        home_ref="L", home_name="Local", away_ref="V", away_name="Visitante", referee_name="Arbitro",
        home_score=marcador[0], away_score=marcador[1], stats=stats,
    )  # fmt: skip


def _cuota(ref: str, sel: str, odd: str, captured: datetime = AHORA) -> OddsData:
    return OddsData(
        event_ref=ref, market_key="football.corners", period=Period.full, selection=sel,
        line=Decimal("9.5"), bookmaker="Casa", odds=Decimal(odd), captured_at=captured,
    )  # fmt: skip


def _evento(db, liga: SportsCompetition, ref: str) -> SportsEvent:
    return db.execute(
        select(SportsEvent).where(SportsEvent.competition_id == liga.id, SportsEvent.provider_ref == ref)
    ).scalar_one()


def _contar(db, model, liga: SportsCompetition) -> int:
    if model is SportsEvent:
        q = select(func.count()).select_from(SportsEvent).where(SportsEvent.competition_id == liga.id)
    else:
        q = (
            select(func.count())
            .select_from(model)
            .join(SportsEvent, SportsEvent.id == model.event_id)
            .where(SportsEvent.competition_id == liga.id)
        )
    return int(db.execute(q).scalar_one())


# --------------------------------------------------------------------------
# Ingesta
# --------------------------------------------------------------------------


def test_dos_corridas_no_duplican(db) -> None:
    p = _proveedor()
    liga = _liga(db, p)
    p.events["1"] = _partido("1", AHORA + timedelta(hours=5))
    p.events["2"] = _partido("2", AHORA + timedelta(days=2))
    p.odds_data["1"] = [_cuota("1", "over", "1.90"), _cuota("1", "under", "1.90")]

    primero = ingest(db, p, Sport.football, AHORA)
    segundo = ingest(db, p, Sport.football, AHORA)

    assert primero.events == 2 and primero.odds == 2 and primero.errors == 0
    assert segundo.odds == 0
    assert _contar(db, SportsEvent, liga) == 2
    assert _contar(db, SportsOdds, liga) == 2
    equipos = db.execute(
        select(func.count()).select_from(SportsParticipant).where(SportsParticipant.provider == p.name)
    ).scalar_one()
    assert equipos == 2


def test_cuotas_solo_de_partidos_que_empiezan_en_24_horas(db) -> None:
    p = _proveedor()
    liga = _liga(db, p)
    p.events["1"] = _partido("1", AHORA + timedelta(hours=30))
    p.odds_data["1"] = [_cuota("1", "over", "1.90")]
    ingest(db, p, Sport.football, AHORA)
    assert _contar(db, SportsOdds, liga) == 0


def test_cuota_actualizada_se_agrega_con_su_hora(db) -> None:
    p = _proveedor()
    liga = _liga(db, p)
    p.events["1"] = _partido("1", AHORA + timedelta(hours=5))
    p.odds_data["1"] = [_cuota("1", "over", "1.90")]
    ingest(db, p, Sport.football, AHORA)
    p.odds_data["1"] = [_cuota("1", "over", "1.85", captured=AHORA + timedelta(hours=3))]
    ingest(db, p, Sport.football, AHORA + timedelta(hours=3))
    cuotas = db.execute(
        select(SportsOdds.odds).join(SportsEvent).where(SportsEvent.competition_id == liga.id).order_by(SportsOdds.captured_at)
    ).scalars().all()
    assert cuotas == [Decimal("1.900"), Decimal("1.850")]


def test_liga_apagada_no_se_ingesta(db) -> None:
    p = _proveedor()
    liga = _liga(db, p, enabled=False)
    p.events["1"] = _partido("1", AHORA + timedelta(hours=5))
    assert ingest(db, p, Sport.football, AHORA).events == 0
    assert _contar(db, SportsEvent, liga) == 0


def test_resultado_trae_marcador_y_estadisticas(db) -> None:
    p = _proveedor()
    liga = _liga(db, p)
    p.events["1"] = _partido("1", AHORA - timedelta(hours=3))
    ingest(db, p, Sport.football, AHORA - timedelta(hours=4))
    p.events["1"] = _partido(
        "1", AHORA - timedelta(hours=3), status="finished", marcador=(2, 1),
        stats=(StatData("home", Period.full, "corners", Decimal(6)), StatData("away", Period.full, "corners", Decimal(5))),
    )  # fmt: skip
    informe = ingest(db, p, Sport.football, AHORA)
    assert informe.results == 1
    evento = _evento(db, liga, "1")
    db.refresh(evento)
    assert (evento.status, evento.home_score, evento.away_score) == ("finished", 2, 1)
    stats = db.execute(select(SportsEventStat).where(SportsEventStat.event_id == evento.id)).scalars().all()
    assert sorted((s.participant_id == evento.home_id, s.stat, s.value) for s in stats) == [
        (False, "corners", Decimal("5.00")),
        (True, "corners", Decimal("6.00")),
    ]
    # Ya terminado, no se vuelve a pedir.
    assert ingest(db, p, Sport.football, AHORA + timedelta(minutes=15)).results == 0


def test_error_del_proveedor_no_tumba_la_corrida(db) -> None:
    p = _proveedor(ProveedorQueFalla, roto="1")
    _liga(db, p)
    p.events["1"] = _partido("1", AHORA - timedelta(hours=3))
    p.events["2"] = _partido("2", AHORA - timedelta(hours=3))
    ingest(db, p, Sport.football, AHORA - timedelta(hours=4))
    p.events["2"] = _partido("2", AHORA - timedelta(hours=3), status="finished", marcador=(0, 0))
    informe = ingest(db, p, Sport.football, AHORA)
    assert informe.errors == 1
    assert informe.results == 1


def test_sincroniza_ligas_nuevas_apagadas(db) -> None:
    p = _proveedor()
    p.competitions_data[Sport.football] = [CompetitionData(Sport.football, "140", "La Liga", "Spain", "2026")]
    assert sync_competitions(db, p, Sport.football) == 1
    assert sync_competitions(db, p, Sport.football) == 0
    liga = db.execute(select(SportsCompetition).where(SportsCompetition.provider == p.name)).scalar_one()
    assert (liga.provider_ref, liga.name, liga.season, liga.enabled) == ("140", "La Liga", "2026", False)


def test_candado_impide_dos_corridas_a_la_vez(test_database) -> None:
    engine = create_engine(test_database)
    with ingest_lock(engine) as primera:
        assert primera is True
        with ingest_lock(engine) as segunda:
            assert segunda is False
    with ingest_lock(engine) as tercera:
        assert tercera is True
    engine.dispose()


# --------------------------------------------------------------------------
# Liquidacion
# --------------------------------------------------------------------------


def _recomendacion(db, evento: SportsEvent, period: str = "full", market: str = "football.corners") -> SportsRecommendation:
    rec = SportsRecommendation(
        mode="daily", event_id=evento.id, market_key=market, period=period, line=Decimal("9.5"),
        selection="over", odds=Decimal("1.90"), odds_source="provider", band="weak", decision="RECOMMEND",
    )  # fmt: skip
    db.add(rec)
    db.commit()
    return rec


def _apuesta(db, evento: SportsEvent, user_id: str, period: str = "full") -> SportsBet:
    bet = SportsBet(
        user_id=uuid.UUID(user_id), event_id=evento.id, market_key="football.corners", period=period,
        line=Decimal("9.5"), selection="over", odds=Decimal("1.855"), stake_cents=1000, currency="COP",
    )  # fmt: skip
    db.add(bet)
    db.commit()
    return bet


def _jugado(db, p: FakeSportsProvider, liga: SportsCompetition, ref: str, status: str, stats: tuple[StatData, ...]) -> SportsEvent:
    p.events[ref] = _partido(ref, AHORA - timedelta(hours=3))
    ingest(db, p, Sport.football, AHORA - timedelta(hours=4))
    evento = _evento(db, liga, ref)
    p.events[ref] = _partido(ref, AHORA - timedelta(hours=3), status=status, marcador=(1, 1), stats=stats)
    return evento


_CORNERS_10 = (StatData("home", Period.full, "corners", Decimal(6)), StatData("away", Period.full, "corners", Decimal(4)))


def test_terminado_liquida_recomendacion_y_apuesta(db, owner) -> None:
    p = _proveedor()
    liga = _liga(db, p)
    evento = _jugado(db, p, liga, "1", "finished", _CORNERS_10)
    rec = _recomendacion(db, evento)
    bet = _apuesta(db, evento, owner["id"])
    ingest(db, p, Sport.football, AHORA)

    assert settle_pending(db, AHORA) >= 2
    db.refresh(rec)
    db.refresh(bet)
    assert rec.settlement == "won"
    assert (bet.status, bet.profit_cents, bet.settled_at) == ("won", 855, AHORA)


def test_aplazado_anula_recomendacion_y_apuesta(db, owner) -> None:
    p = _proveedor()
    liga = _liga(db, p)
    evento = _jugado(db, p, liga, "1", "postponed", ())
    rec = _recomendacion(db, evento)
    bet = _apuesta(db, evento, owner["id"])
    ingest(db, p, Sport.football, AHORA)

    settle_pending(db, AHORA)
    db.refresh(rec)
    db.refresh(bet)
    assert rec.settlement == "void"
    assert (bet.status, bet.profit_cents) == ("void", 0)


def test_sin_estadistica_queda_pendiente(db, owner) -> None:
    p = _proveedor()
    liga = _liga(db, p)
    # Terminado, con corners del partido pero sin los del primer tiempo.
    evento = _jugado(db, p, liga, "1", "finished", _CORNERS_10)
    rec = _recomendacion(db, evento, period="first_half")
    bet = _apuesta(db, evento, owner["id"], period="first_half")
    ingest(db, p, Sport.football, AHORA)

    settle_pending(db, AHORA)
    db.refresh(rec)
    db.refresh(bet)
    assert rec.settlement == "pending"
    assert (bet.status, bet.profit_cents, bet.settled_at) == ("pending", None, None)


def test_partido_sin_terminar_no_se_liquida(db, owner) -> None:
    p = _proveedor()
    liga = _liga(db, p)
    p.events["1"] = _partido("1", AHORA + timedelta(hours=2))
    ingest(db, p, Sport.football, AHORA)
    rec = _recomendacion(db, _evento(db, liga, "1"))
    settle_pending(db, AHORA)
    db.refresh(rec)
    assert rec.settlement == "pending"


def test_lo_liquidado_no_se_vuelve_a_tocar(db, owner) -> None:
    p = _proveedor()
    liga = _liga(db, p)
    evento = _jugado(db, p, liga, "1", "finished", _CORNERS_10)
    bet = _apuesta(db, evento, owner["id"])
    ingest(db, p, Sport.football, AHORA)
    settle_pending(db, AHORA)
    settle_pending(db, AHORA + timedelta(hours=1))
    db.refresh(bet)
    assert bet.settled_at == AHORA


@pytest.mark.parametrize("status", ["cancelled", "abandoned", "suspended"])
def test_no_jugado_es_devolucion(db, owner, status: str) -> None:
    p = _proveedor()
    liga = _liga(db, p)
    evento = _jugado(db, p, liga, "1", status, ())
    bet = _apuesta(db, evento, owner["id"])
    ingest(db, p, Sport.football, AHORA)
    settle_pending(db, AHORA)
    db.refresh(bet)
    assert bet.status == "void"
