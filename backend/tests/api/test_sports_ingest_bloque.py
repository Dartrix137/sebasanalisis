"""Tests de las cuotas en bloque, el calendario de 7 dias y el registro de
sincronizacion (correcciones del cliente, bloque A, entrega 1)."""

from __future__ import annotations

import uuid
from collections.abc import Collection
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.core.sports_analysis import DataStatus, odds_status
from app.core.sports_ingest import ingest, refresh_event_odds
from app.core.sports_sync import overdue, record
from app.engine.sports.markets import Period, Sport
from app.models import SportsCompetition, SportsEvent, SportsOdds, SportsSyncStatus
from app.sports_data.base import EventData, OddsData, SportsProviderError
from app.sports_data.fake import FakeSportsProvider

AHORA = datetime(2026, 12, 12, 12, 0, tzinfo=UTC)
CUARTO = timedelta(minutes=15)


class PorDia(FakeSportsProvider):
    """Como API-Football: cuotas de un dia en una consulta; anota lo que le piden."""

    def __init__(self) -> None:
        super().__init__(name=f"fake-{uuid.uuid4().hex[:8]}")
        self.dias: list[date] = []
        self.calendario: list[date] = []
        self.por_partido: list[str] = []
        self.roto = False
        self.dias_rotos: set[date] = set()
        self.requests_made = 0

    def fixtures(self, day: date) -> list[EventData]:
        self.calendario.append(day)
        self.requests_made += 1
        if day in self.dias_rotos:
            raise SportsProviderError("calendario caido")
        return super().fixtures(day)

    def odds(self, event_ref: str) -> list[OddsData]:
        self.por_partido.append(event_ref)
        return super().odds(event_ref)

    def odds_for_day(self, day: date, refs: Collection[str]) -> dict[str, list[OddsData]]:
        self.dias.append(day)
        self.requests_made += 1
        if self.roto:
            raise SportsProviderError("pagina 2 caida")
        del_dia = {r for r, e in self.events.items() if e.starts_at.astimezone(UTC).date() == day}
        return {r: list(self.odds_data[r]) for r in refs if r in del_dia and r in self.odds_data}


class PorLiga(FakeSportsProvider):
    """Como API-Basketball: cuotas de una liga en una consulta."""

    def __init__(self) -> None:
        super().__init__(name=f"fake-{uuid.uuid4().hex[:8]}")
        self.ligas: list[tuple[str, str]] = []

    def odds_for_league(self, league: str, season: str, refs: Collection[str]) -> dict[str, list[OddsData]]:
        self.ligas.append((league, season))
        return {r: list(self.odds_data[r]) for r in refs if r in self.odds_data}


def _liga(db, p: FakeSportsProvider, sport: str = "football", ref: str = "39") -> SportsCompetition:
    liga = SportsCompetition(
        sport=sport, provider=p.name, provider_ref=ref, name="Liga", season="2026", enabled=True
    )
    db.add(liga)
    db.commit()
    return liga


def _partido(ref: str, empieza: datetime, liga: str = "39") -> EventData:
    return EventData(
        provider_ref=ref, competition_ref=liga, season="2026", starts_at=empieza, status="scheduled",
        home_ref=f"L{ref}", home_name=f"Local {ref}", away_ref=f"V{ref}", away_name=f"Visita {ref}",
    )  # fmt: skip


def _cuota(ref: str, odd: str = "1.90", captured: datetime = AHORA) -> OddsData:
    return OddsData(
        event_ref=ref, market_key="football.corners", period=Period.full, selection="over",
        line=Decimal("9.5"), bookmaker="Casa", odds=Decimal(odd), captured_at=captured,
    )  # fmt: skip


def _evento(db, liga: SportsCompetition, ref: str) -> SportsEvent:
    return db.execute(
        select(SportsEvent).where(SportsEvent.competition_id == liga.id, SportsEvent.provider_ref == ref)
    ).scalar_one()


def _cuotas(db, evento: SportsEvent) -> list[SportsOdds]:
    return list(db.execute(select(SportsOdds).where(SportsOdds.event_id == evento.id)).scalars())


# ---------- Cuotas en bloque ----------


def test_el_futbol_pide_las_cuotas_una_vez_por_dia_y_no_por_partido(db) -> None:
    p = PorDia()
    liga = _liga(db, p)
    for i in range(3):
        p.events[str(i)] = _partido(str(i), AHORA + timedelta(hours=5 + i))
        p.odds_data[str(i)] = [_cuota(str(i))]
    report = ingest(db, p, Sport.football, AHORA)
    assert report.odds == 3 and report.errors == 0
    assert p.dias == [AHORA.date()] and p.por_partido == []
    assert all(_evento(db, liga, str(i)).odds_checked_at == AHORA for i in range(3))


def test_un_partido_que_empieza_pronto_se_pide_solo_y_cada_hora(db) -> None:
    p = PorDia()
    liga = _liga(db, p)
    p.events["1"] = _partido("1", AHORA + timedelta(hours=2, minutes=50))
    p.events["2"] = _partido("2", AHORA + timedelta(hours=8))
    p.odds_data["1"] = [_cuota("1")]
    for minutos in (0, 45, 60):
        ingest(db, p, Sport.football, AHORA + timedelta(minutes=minutos))
    assert p.por_partido == ["1", "1"] and p.dias == [AHORA.date()]
    assert len(_cuotas(db, _evento(db, liga, "1"))) == 1


def test_el_bloque_no_pisa_una_cuota_mas_nueva(db) -> None:
    p = PorDia()
    liga = _liga(db, p)
    p.events["1"] = _partido("1", AHORA + timedelta(hours=10))
    p.odds_data["1"] = [_cuota("1", "2.00", AHORA)]
    ingest(db, p, Sport.football, AHORA)
    p.odds_data["1"] = [_cuota("1", "1.80", AHORA - timedelta(hours=4))]
    ingest(db, p, Sport.football, AHORA + timedelta(hours=3))
    assert [o.odds for o in _cuotas(db, _evento(db, liga, "1"))] == [Decimal("2.000")]


def test_el_bloque_del_dia_se_repite_a_las_3_horas(db) -> None:
    p = PorDia()
    _liga(db, p)
    p.events["1"] = _partido("1", AHORA + timedelta(hours=10))
    for horas in (0, 2, 3):
        ingest(db, p, Sport.football, AHORA + timedelta(hours=horas))
    assert len(p.dias) == 2


def test_los_partidos_que_van_entrando_no_repiten_el_dia(db) -> None:
    p = PorDia()
    liga = _liga(db, p)
    # El 15 de diciembre: uno entra en las 72 horas ahora; el otro, en 15 minutos.
    p.events["1"] = _partido("1", AHORA + timedelta(hours=71))
    p.events["2"] = _partido("2", AHORA + timedelta(hours=72, minutes=10))
    p.odds_data["2"] = [_cuota("2")]
    ingest(db, p, Sport.football, AHORA)
    ingest(db, p, Sport.football, AHORA + CUARTO)
    assert p.dias == [date(2026, 12, 15)]
    # El dia se guarda entero: el segundo no espera a la siguiente vuelta.
    assert len(_cuotas(db, _evento(db, liga, "2"))) == 1


def test_un_partido_ausente_del_bloque_conserva_sus_cuotas_y_queda_consultado(db) -> None:
    p = PorDia()
    liga = _liga(db, p)
    p.events["1"] = _partido("1", AHORA + timedelta(hours=10))
    p.odds_data["1"] = [_cuota("1")]
    ingest(db, p, Sport.football, AHORA)
    del p.odds_data["1"]
    despues = AHORA + timedelta(hours=3)
    ingest(db, p, Sport.football, despues)
    evento = _evento(db, liga, "1")
    assert evento.odds_checked_at == despues
    assert [o.last_seen_at for o in _cuotas(db, evento)] == [AHORA]


def test_un_bloque_que_falla_no_marca_nada_y_se_repite(db) -> None:
    p = PorDia()
    liga = _liga(db, p)
    p.events["1"] = _partido("1", AHORA + timedelta(hours=10))
    p.odds_data["1"] = [_cuota("1")]
    p.roto = True
    assert ingest(db, p, Sport.football, AHORA).errors == 1
    assert _evento(db, liga, "1").odds_checked_at is None
    p.roto = False
    assert ingest(db, p, Sport.football, AHORA + CUARTO).odds == 1


def test_un_partido_cerca_de_medianoche_se_busca_en_su_dia_utc(db) -> None:
    p = PorDia()
    liga = _liga(db, p)
    # 23:30 del 12 y 00:30 del 13 en UTC: en Bogota los dos son del 12.
    p.events["1"] = _partido("1", datetime(2026, 12, 12, 23, 30, tzinfo=UTC))
    p.events["2"] = _partido("2", datetime(2026, 12, 13, 0, 30, tzinfo=UTC))
    p.odds_data = {"1": [_cuota("1")], "2": [_cuota("2")]}
    ingest(db, p, Sport.football, AHORA)
    assert p.dias == [date(2026, 12, 12), date(2026, 12, 13)]
    assert all(len(_cuotas(db, _evento(db, liga, r))) == 1 for r in ("1", "2"))


def test_el_baloncesto_pide_la_liga_entera_cada_hora(db) -> None:
    p = PorLiga()
    _liga(db, p, "basketball", "12")
    _liga(db, p, "basketball", "120")  # sin partidos: no se pide
    for i in (1, 2):
        p.events[str(i)] = _partido(str(i), AHORA + timedelta(hours=30 * i), "12")
    for minutos in (0, 45, 60):
        ingest(db, p, Sport.basketball, AHORA + timedelta(minutes=minutos))
    assert p.ligas == [("12", "2026")] * 2


@pytest.mark.parametrize("proveedor, deporte, ref", [(PorDia, "football", "39"), (PorLiga, "basketball", "12")])
def test_refrescar_un_partido_no_frena_el_bloque_de_los_demas(db, proveedor, deporte: str, ref: str) -> None:
    """La revision del dia pide las cuotas de la vigente en cada corrida. El 2026-12-29 eso
    dejo sin renovar las de los demas partidos, que a las 6 horas se vencieron."""
    p = proveedor()
    liga = _liga(db, p, deporte, ref)
    for r in ("1", "2"):
        p.events[r] = _partido(r, AHORA + timedelta(hours=14), ref)
        p.odds_data[r] = [_cuota(r)]
    ahora = AHORA
    for i in range(29):  # siete horas, cada cuarto de hora
        ahora = AHORA + i * CUARTO
        ingest(db, p, Sport(deporte), ahora)
        assert refresh_event_odds(db, p, Sport(deporte), _evento(db, liga, "1"), ahora)
    partidos = [_evento(db, liga, r).id for r in ("1", "2")]
    assert odds_status(db, partidos, ahora) == dict.fromkeys(partidos, DataStatus.ready)


def test_la_hora_de_la_primera_cuota_se_pone_una_vez(db) -> None:
    p = PorDia()
    liga = _liga(db, p)
    p.events["1"] = _partido("1", AHORA + timedelta(hours=20))
    ingest(db, p, Sport.football, AHORA)
    assert _evento(db, liga, "1").first_odds_at is None
    p.odds_data["1"] = [_cuota("1")]
    aparece = AHORA + timedelta(hours=3)
    ingest(db, p, Sport.football, aparece)
    p.odds_data["1"] = [_cuota("1", "2.10", aparece + timedelta(hours=1))]
    ingest(db, p, Sport.football, aparece + timedelta(hours=3))
    assert _evento(db, liga, "1").first_odds_at == aparece


def test_un_partido_que_ya_tenia_cuotas_no_recibe_una_primera_hora_falsa(db) -> None:
    p = PorDia()
    liga = _liga(db, p)
    p.events["1"] = _partido("1", AHORA + timedelta(hours=20))
    p.odds_data["1"] = [_cuota("1")]
    ingest(db, p, Sport.football, AHORA)
    evento = _evento(db, liga, "1")
    evento.first_odds_at = None  # como los guardados antes de la columna
    db.commit()
    ingest(db, p, Sport.football, AHORA + timedelta(hours=3))
    assert _evento(db, liga, "1").first_odds_at is None


# ---------- Calendario de 7 dias ----------


def test_los_dias_lejanos_se_piden_cada_6_horas(db) -> None:
    p = PorDia()
    _liga(db, p)
    pedidos = []
    for espera in (timedelta(0), CUARTO, timedelta(hours=6)):
        p.calendario.clear()
        ingest(db, p, Sport.football, AHORA + espera)
        pedidos.append(len(p.calendario))
    assert pedidos == [8, 4, 8]


def test_un_dia_lejano_que_falla_se_repite_en_la_corrida_siguiente(db) -> None:
    p = PorDia()
    _liga(db, p)
    p.dias_rotos = {AHORA.date() + timedelta(days=6)}
    ingest(db, p, Sport.football, AHORA)
    p.dias_rotos = set()
    p.calendario.clear()
    ingest(db, p, Sport.football, AHORA + CUARTO)
    assert len(p.calendario) == 8


# ---------- Registro de sincronizacion ----------


def _estado(db, p: FakeSportsProvider, kind: str) -> SportsSyncStatus | None:
    db.expire_all()
    return db.get(SportsSyncStatus, (p.name, "football", kind))


def test_la_ingesta_anota_lo_que_trajo_y_lo_que_gasto(db) -> None:
    p = PorDia()
    _liga(db, p)
    p.events["1"] = _partido("1", AHORA + timedelta(hours=10))
    ingest(db, p, Sport.football, AHORA)
    ingest(db, p, Sport.football, AHORA + CUARTO)
    calendario = _estado(db, p, "fixtures")
    assert calendario is not None and calendario.last_success_at == AHORA + CUARTO
    assert calendario.requests == 8 and calendario.failing_since is None
    cuotas = _estado(db, p, "odds")
    # La segunda corrida no tenia cuotas que pedir: no se toca.
    assert cuotas is not None and cuotas.last_success_at == AHORA and cuotas.requests == 1
    assert _estado(db, p, "results") is None


def test_un_proveedor_caido_queda_anotado_desde_cuando_y_se_recupera(db) -> None:
    p = PorDia()
    _liga(db, p)
    p.events["1"] = _partido("1", AHORA + timedelta(hours=10))
    p.roto = True
    ingest(db, p, Sport.football, AHORA)
    ingest(db, p, Sport.football, AHORA + CUARTO)
    cuotas = _estado(db, p, "odds")
    assert cuotas is not None and cuotas.last_success_at is None
    assert cuotas.failing_since == AHORA and cuotas.last_error_at == AHORA + CUARTO
    assert cuotas.last_error == "pagina 2 caida"
    p.roto = False
    ingest(db, p, Sport.football, AHORA + 2 * CUARTO)
    cuotas = _estado(db, p, "odds")
    assert cuotas is not None and cuotas.failing_since is None
    assert cuotas.last_success_at == AHORA + 2 * CUARTO


def test_un_fallo_parcial_se_anota_pero_no_es_un_proveedor_caido(db) -> None:
    p = PorDia()
    record(db, p.name, "football", "results", AHORA, ok=4, error="uno roto", requests=None)
    fila = _estado(db, p, "results")
    assert fila is not None and fila.last_success_at == AHORA and fila.last_error == "uno roto"
    assert fila.failing_since is None and fila.requests is None


def test_las_consultas_se_cuentan_por_dia_utc(db) -> None:
    p = PorDia()
    for cuando in (AHORA, AHORA + timedelta(hours=1), AHORA + timedelta(days=1)):
        record(db, p.name, "football", "odds", cuando, ok=1, error=None, requests=18)
    fila = _estado(db, p, "odds")
    assert fila is not None and fila.requests == 18 and fila.day == date(2026, 12, 13)


@pytest.mark.parametrize(("kind", "plazo"), [("fixtures", 1), ("odds", 6)])
def test_se_avisa_solo_pasado_el_plazo(db, kind: str, plazo: int) -> None:
    p = PorDia()
    record(db, p.name, "football", kind, AHORA, ok=0, error="caido", requests=1)

    def vencidas(cuando: datetime) -> int:
        return sum(f.provider == p.name for f in overdue(db, cuando))

    assert vencidas(AHORA + timedelta(hours=plazo) - CUARTO) == 0
    assert vencidas(AHORA + timedelta(hours=plazo)) == 1
