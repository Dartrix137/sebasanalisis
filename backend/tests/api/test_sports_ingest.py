"""Tests de la ingesta y la liquidacion programadas de deportes (Fase 6, tarea 7).

Con un proveedor simulado propio por test (`FakeSportsProvider(name=...)`): la
ingesta solo toca las ligas de ese proveedor, asi que lo que dejan otros tests
en la base no se mezcla.
"""

from __future__ import annotations

import uuid
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, func, select

from app.core.sports_ingest import STATS_VERSION, _swapped, ingest, ingest_lock, sync_competitions
from app.core.sports_settlement import settle_pending
from app.engine.sports.markets import Period, Sport
from app.models import (
    SportsBet,
    SportsCompetition,
    SportsEvent,
    SportsEventStat,
    SportsOdds,
    SportsParlay,
    SportsParlayLeg,
    SportsParticipant,
    SportsRecommendation,
)
from app.sports_data.base import (
    CompetitionData,
    EventData,
    ListedMatch,
    OddsData,
    SportsProviderError,
    StatData,
)
from app.sports_data.fake import FakeSportsProvider
from tests.api.deportes_util import etapa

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


def test_cuotas_de_los_partidos_que_empiezan_en_72_horas(db) -> None:
    p = _como_api()
    liga = _liga(db, p)
    p.events["1"] = _partido("1", AHORA + timedelta(hours=71))
    p.events["2"] = _partido("2", AHORA + timedelta(hours=73))
    for ref in ("1", "2"):
        p.odds_data[ref] = [_cuota(ref, "over", "1.90")]
    ingest(db, p, Sport.football, AHORA)
    assert p.cuotas == ["1"]
    assert _contar(db, SportsOdds, liga) == 1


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


def test_cuota_que_no_cambio_no_se_repite_aunque_llegue_con_otra_hora(db) -> None:
    # El baloncesto no trae la hora de la casa: cada consulta llega con la hora
    # en que se pidio. Una cuota igual a la ultima guardada no es una fila nueva.
    p = _proveedor()
    liga = _liga(db, p)
    p.events["1"] = _partido("1", AHORA + timedelta(hours=8))
    p.odds_data["1"] = [_cuota("1", "over", "1.90"), _cuota("1", "under", "1.95")]
    ingest(db, p, Sport.football, AHORA)
    luego = AHORA + timedelta(hours=3)
    p.odds_data["1"] = [_cuota("1", "over", "1.90", captured=luego), _cuota("1", "under", "1.80", captured=luego)]
    assert ingest(db, p, Sport.football, luego).odds == 1
    # Y si vuelve al valor de antes, eso si es un cambio.
    despues = AHORA + timedelta(hours=6)
    p.odds_data["1"] = [_cuota("1", "over", "1.90", captured=despues), _cuota("1", "under", "1.95", captured=despues)]
    assert ingest(db, p, Sport.football, despues).odds == 1
    filas = db.execute(
        select(SportsOdds.selection, SportsOdds.odds, SportsOdds.captured_at)
        .join(SportsEvent).where(SportsEvent.competition_id == liga.id)
        .order_by(SportsOdds.captured_at, SportsOdds.selection)
    ).all()  # fmt: skip
    assert [(s, o, c.astimezone(UTC)) for s, o, c in filas] == [
        ("over", Decimal("1.900"), AHORA),
        ("under", Decimal("1.950"), AHORA),
        ("under", Decimal("1.800"), luego),
        ("under", Decimal("1.950"), despues),
    ]


def test_una_linea_que_la_casa_retiro_no_se_sigue_analizando(db) -> None:
    # Una cuota que no cambio no se vuelve a guardar; pero una que ya no llega
    # en la ultima consulta del partido no es una cuota vigente.
    from app.core.sports_analysis import Analyzer

    p = _proveedor()
    liga = _liga(db, p)
    p.events["1"] = _partido("1", AHORA + timedelta(hours=20))
    p.odds_data["1"] = [
        _cuota("1", "over", "1.90"), _cuota("1", "under", "1.90"),
        replace(_cuota("1", "over", "2.10"), line=Decimal("10.5")),
        replace(_cuota("1", "under", "1.70"), line=Decimal("10.5")),
    ]  # fmt: skip
    ingest(db, p, Sport.football, AHORA)
    luego = AHORA + timedelta(hours=3, minutes=1)
    # La casa retiro la linea 9,5; la 10,5 sigue igual (la misma hora de la casa).
    p.odds_data["1"] = p.odds_data["1"][2:]
    ingest(db, p, Sport.football, luego)
    evento = _evento(db, liga, "1")
    lineas = {g.line for g in Analyzer(db, luego).odds_groups(evento, "football")}
    assert lineas == {10.5}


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
    # Los dos terminan; el resultado del 1 falla.
    p.events["1"] = _partido("1", AHORA - timedelta(hours=3), status="finished", marcador=(1, 1))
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
        review_json={"day": "2026-12-12", "events": 1, "markets": 1, "odds_captured_at": None},
    )  # fmt: skip
    db.add(rec)
    db.commit()
    return rec


def _apuesta(db, evento: SportsEvent, user_id: str, period: str = "full") -> SportsBet:
    bet = SportsBet(
        user_id=uuid.UUID(user_id), stage_id=etapa(db, user_id), event_id=evento.id, market_key="football.corners", period=period,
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


# --------------------------------------------------------------------------
# Revision final de la rama (2026-12-09)
# --------------------------------------------------------------------------


class ComoApiSports(FakeSportsProvider):
    """Como API-Football: el calendario no trae estadisticas, y cuenta las consultas."""

    def __init__(self, name: str) -> None:
        super().__init__(name=name)
        self.fallar_resultado = 0
        self.resultados: list[str] = []
        self.cuotas: list[str] = []
        self.dias: list[date] = []

    def fixtures(self, day):  # type: ignore[no-untyped-def]
        self.dias.append(day)
        return [replace(e, stats=()) for e in super().fixtures(day)]

    def result(self, event_ref: str) -> EventData:
        self.resultados.append(event_ref)
        if self.fallar_resultado:
            self.fallar_resultado -= 1
            raise SportsProviderError("caido")
        return super().result(event_ref)

    def odds(self, event_ref: str) -> list[OddsData]:
        self.cuotas.append(event_ref)
        return super().odds(event_ref)


def _como_api() -> ComoApiSports:
    return ComoApiSports(name=f"fake-{uuid.uuid4().hex[:8]}")


def _stats_full(db, evento: SportsEvent) -> int:
    return int(
        db.execute(
            select(func.count()).select_from(SportsEventStat).where(
                SportsEventStat.event_id == evento.id, SportsEventStat.period == "full"
            )
        ).scalar_one()
    )


def test_si_falla_el_resultado_al_terminar_se_reintenta(db) -> None:
    p = _como_api()
    liga = _liga(db, p)
    p.events["1"] = _partido("1", AHORA - timedelta(hours=3))
    ingest(db, p, Sport.football, AHORA - timedelta(hours=4))
    # El calendario ve el final, pero el resultado (con las estadisticas) falla.
    p.events["1"] = _partido("1", AHORA - timedelta(hours=3), status="finished", marcador=(1, 0), stats=_CORNERS_10)
    p.fallar_resultado = 1
    assert ingest(db, p, Sport.football, AHORA).errors == 1
    evento = _evento(db, liga, "1")
    assert _stats_full(db, evento) == 0
    # La corrida siguiente lo vuelve a pedir y guarda las estadisticas.
    assert ingest(db, p, Sport.football, AHORA + timedelta(minutes=15)).results == 1
    assert _stats_full(db, evento) == 2


def test_terminado_sin_estadisticas_se_reintenta_cada_3_horas(db) -> None:
    p = _como_api()
    _liga(db, p)
    p.events["1"] = _partido("1", AHORA - timedelta(hours=3))
    ingest(db, p, Sport.football, AHORA - timedelta(hours=4))
    p.events["1"] = _partido("1", AHORA - timedelta(hours=3), status="finished", marcador=(1, 0))
    ingest(db, p, Sport.football, AHORA)
    assert p.resultados == ["1"]
    ingest(db, p, Sport.football, AHORA + timedelta(minutes=15))
    assert p.resultados == ["1"]
    ingest(db, p, Sport.football, AHORA + timedelta(hours=3))
    assert p.resultados == ["1", "1"]


def test_en_una_liga_sin_estadisticas_el_resultado_se_pide_una_sola_vez(db) -> None:
    p = _como_api()
    _liga(db, p).has_statistics = False
    db.commit()
    p.events["1"] = _partido("1", AHORA - timedelta(hours=3))
    ingest(db, p, Sport.football, AHORA - timedelta(hours=4))
    p.events["1"] = _partido("1", AHORA - timedelta(hours=3), status="finished", marcador=(1, 0))
    for horas in (0, 3, 6):
        ingest(db, p, Sport.football, AHORA + timedelta(hours=horas))
    assert p.resultados == ["1"]


def test_abiertos_que_salen_en_el_calendario_no_gastan_consulta_de_resultado(db) -> None:
    p = _como_api()
    _liga(db, p)
    p.events["1"] = _partido("1", AHORA - timedelta(minutes=30), status="live")
    ingest(db, p, Sport.football, AHORA - timedelta(hours=1))
    ingest(db, p, Sport.football, AHORA)
    assert p.resultados == []


def test_abierto_que_no_sale_en_el_calendario_se_pide(db) -> None:
    p = _como_api()
    _liga(db, p)
    ayer = AHORA - timedelta(hours=20)
    p.events["1"] = _partido("1", ayer)
    ingest(db, p, Sport.football, ayer - timedelta(hours=1))
    # Hoy el calendario ya no lo trae (es de ayer) y sigue abierto en la base.
    ingest(db, p, Sport.football, AHORA)
    assert p.resultados == ["1"]


def test_cuotas_se_piden_como_mucho_cada_3_horas(db) -> None:
    p = _como_api()
    _liga(db, p)
    p.events["1"] = _partido("1", AHORA + timedelta(hours=10))
    p.odds_data["1"] = [_cuota("1", "over", "1.90")]
    ingest(db, p, Sport.football, AHORA)
    ingest(db, p, Sport.football, AHORA + timedelta(minutes=15))
    assert p.cuotas == ["1"]
    ingest(db, p, Sport.football, AHORA + timedelta(hours=3))
    assert p.cuotas == ["1", "1"]


def test_un_partido_que_no_cabe_en_la_base_no_tumba_la_corrida(db) -> None:
    p = _proveedor()
    _liga(db, p)
    otra = SportsCompetition(
        sport="football", provider=p.name, provider_ref="40", name="Otra", country="CO", season="2026", enabled=True,
    )  # fmt: skip
    db.add(otra)
    db.commit()
    # El mismo equipo a los dos lados viola ck_sports_events_two_sides.
    p.events["1"] = replace(_partido("1", AHORA + timedelta(hours=5)), away_ref="L")
    p.events["2"] = replace(_partido("2", AHORA + timedelta(hours=5)), competition_ref="40")
    p.odds_data["2"] = [_cuota("2", "over", "1.90")]
    informe = ingest(db, p, Sport.football, AHORA)
    assert informe.errors == 1
    assert _contar(db, SportsEvent, otra) == 1
    assert informe.odds == 1


def test_temporada_nueva_de_una_liga_encendida_entra_encendida(db) -> None:
    # Decision del usuario del 2026-12-09: al cambiar de temporada, la liga
    # elegida se sigue ingestando sin pasar por el admin.
    p = _proveedor()
    vieja = _liga(db, p)  # 39, temporada 2026, encendida
    p.competitions_data[Sport.football] = [
        CompetitionData(Sport.football, "39", "Liga", "CO", "2027"),
        CompetitionData(Sport.football, "40", "Otra", "CO", "2027"),
    ]
    assert sync_competitions(db, p, Sport.football) == 2
    nuevas = {
        c.provider_ref: c.enabled
        for c in db.execute(
            select(SportsCompetition).where(SportsCompetition.provider == p.name, SportsCompetition.season == "2027")
        ).scalars()
    }
    assert nuevas == {"39": True, "40": False}
    # La vieja no se apaga: puede tener partidos pendientes.
    db.refresh(vieja)
    assert vieja.enabled is True



# --------------------------------------------------------------------------
# Calendario por fecha y ligas con estadisticas (2026-12-09)
# --------------------------------------------------------------------------


def test_el_calendario_gasta_una_consulta_por_dia_y_no_por_liga(db) -> None:
    p = _como_api()
    _liga(db, p)
    db.add(SportsCompetition(sport="football", provider=p.name, provider_ref="40", name="Otra", season="2026", enabled=True))
    db.commit()
    ingest(db, p, Sport.football, AHORA, fixture_days=1)
    assert p.dias == [date(2026, 12, 12), date(2026, 12, 13)]


def test_el_calendario_solo_guarda_ligas_encendidas_de_su_temporada(db) -> None:
    p = _proveedor()
    liga = _liga(db, p)  # 39, 2026, encendida
    apagada = SportsCompetition(sport="football", provider=p.name, provider_ref="40", name="Apagada", season="2026")
    db.add(apagada)
    db.commit()
    hora = AHORA + timedelta(hours=5)
    p.events["1"] = _partido("1", hora)
    p.events["2"] = replace(_partido("2", hora), competition_ref="40")
    p.events["3"] = replace(_partido("3", hora), season="2025")
    p.events["4"] = replace(_partido("4", hora), competition_ref="999")
    assert ingest(db, p, Sport.football, AHORA).events == 1
    assert _contar(db, SportsEvent, liga) == 1
    assert _contar(db, SportsEvent, apagada) == 0


def test_sincroniza_si_la_liga_trae_estadisticas(db) -> None:
    p = _proveedor()
    p.competitions_data[Sport.football] = [CompetitionData(Sport.football, "296", "Copa", "TH", "2026", has_statistics=False)]
    sync_competitions(db, p, Sport.football)
    liga = db.execute(select(SportsCompetition).where(SportsCompetition.provider == p.name)).scalar_one()
    assert liga.has_statistics is False
    # La cobertura del proveedor cambia: se actualiza en la liga que ya estaba.
    p.competitions_data[Sport.football] = [CompetitionData(Sport.football, "296", "Copa", "TH", "2026", has_statistics=True)]
    assert sync_competitions(db, p, Sport.football) == 0
    db.refresh(liga)
    assert liga.has_statistics is True


def test_tenis_guarda_jugadores_superficie_y_sets(db) -> None:
    p = _proveedor()
    liga = SportsCompetition(
        sport="tennis", provider=p.name, provider_ref="ATP", name="ATP", country=None, season="2026", enabled=True
    )
    db.add(liga)
    db.commit()
    retirado = EventData(
        provider_ref="t1", competition_ref="ATP", season="2026", starts_at=AHORA - timedelta(hours=3),
        status="retired", home_ref="atp_1", home_name="Uno", away_ref="atp_2", away_name="Dos",
        surface="Clay", best_of=3, home_score=0, away_score=1,
        periods_json={"sets": [[4, 6]], "retired_in_set": 2},
        stats=(StatData("home", Period.full, "service_points_won", Decimal(30)),),
    )  # fmt: skip
    p.events["t1"] = retirado
    ingest(db, p, Sport.tennis, AHORA)
    evento = _evento(db, liga, "t1")
    assert (evento.surface, evento.best_of, evento.periods_json) == ("Clay", 3, {"sets": [[4, 6]], "retired_in_set": 2})
    jugadores = db.execute(select(SportsParticipant).where(SportsParticipant.provider == p.name)).scalars().all()
    assert {(j.provider_ref, j.kind) for j in jugadores} == {("atp_1", "player"), ("atp_2", "player")}


def _tenis(db, p: FakeSportsProvider) -> SportsCompetition:
    liga = SportsCompetition(
        sport="tennis", provider=p.name, provider_ref="ATP", name="ATP", country=None, season="2026", enabled=True
    )
    db.add(liga)
    db.commit()
    return liga


def _partido_tenis(local: str, visita: str, **kw: object) -> EventData:
    base: dict[str, object] = dict(
        provider_ref="t2", competition_ref="ATP", season="2026", starts_at=AHORA - timedelta(hours=3),
        status="scheduled", home_ref=local, home_name=local, away_ref=visita, away_name=visita,
        surface="Hard", best_of=3,
    )  # fmt: skip
    base.update(kw)
    return EventData(**base)  # type: ignore[arg-type]


def test_un_resultado_con_los_jugadores_al_reves_se_alinea_con_el_partido(db) -> None:
    p = _proveedor()
    liga = _tenis(db, p)
    p.events["t2"] = _partido_tenis("atp_1", "atp_2")
    ingest(db, p, Sport.tennis, AHORA - timedelta(hours=4))
    evento = _evento(db, liga, "t2")
    local, visita = evento.home_id, evento.away_id
    # El resultado llega con el ganador (el visitante del calendario) como jugador 1.
    p.events["t2"] = _partido_tenis(
        "atp_2", "atp_1", status="finished", home_score=2, away_score=1,
        periods_json={"sets": [[6, 4], [3, 6], [6, 2]]},
        stats=(StatData("home", Period.full, "service_points_won", Decimal(50)),),
    )  # fmt: skip
    ingest(db, p, Sport.tennis, AHORA)
    db.refresh(evento)
    assert (evento.home_id, evento.away_id) == (local, visita)
    assert (evento.home_score, evento.away_score) == (1, 2)
    assert evento.periods_json == {"sets": [[4, 6], [6, 3], [2, 6]]}
    stat = db.execute(select(SportsEventStat).where(SportsEventStat.event_id == evento.id)).scalar_one()
    assert stat.participant_id == visita


def test_los_cuartos_se_alinean_con_los_lados_del_partido() -> None:
    data = _partido_tenis("a", "b", periods_json={
        "quarters": [[30, 20], [25, 27], [22, 21], [20, 29]], "halves": [[55, 47], [42, 50]], "over_time": [9, 4],
        "retired_in_set": 2,
    })  # fmt: skip
    assert _swapped(data).periods_json == {
        "quarters": [[20, 30], [27, 25], [21, 22], [29, 20]], "halves": [[47, 55], [50, 42]], "over_time": [4, 9],
        "retired_in_set": 2,
    }  # fmt: skip


def test_un_resultado_de_la_ingesta_ya_lleva_los_datos_de_ahora(db) -> None:
    """El historial no lo vuelve a pedir."""
    p = _proveedor()
    liga = _tenis(db, p)
    p.events["t2"] = _partido_tenis("atp_1", "atp_2", status="finished", home_score=2, away_score=0)
    ingest(db, p, Sport.tennis, AHORA)
    assert _evento(db, liga, "t2").stats_version == STATS_VERSION


def test_el_ranking_se_guarda_se_alinea_y_no_se_borra(db) -> None:
    p = _proveedor()
    liga = _tenis(db, p)
    p.events["t2"] = _partido_tenis("atp_1", "atp_2")
    ingest(db, p, Sport.tennis, AHORA - timedelta(hours=4))
    evento = _evento(db, liga, "t2")
    assert (evento.home_rank, evento.away_rank) == (None, None)
    # El resultado llega con el ganador (el visitante del calendario) como jugador 1.
    p.events["t2"] = _partido_tenis(
        "atp_2", "atp_1", status="finished", home_score=2, away_score=0,
        periods_json={"sets": [[6, 4], [6, 2]]}, home_rank=59, away_rank=640, tournament="Rio de Janeiro",
    )  # fmt: skip
    ingest(db, p, Sport.tennis, AHORA)
    db.refresh(evento)
    assert (evento.home_rank, evento.away_rank) == (640, 59)
    # Una actualizacion que no trae el ranking no lo borra.
    p.events["t2"] = replace(p.events["t2"], home_rank=None, away_rank=None, tournament=None)
    evento.result_checked_at = None
    db.commit()
    ingest(db, p, Sport.tennis, AHORA + timedelta(minutes=15))
    db.refresh(evento)
    assert (evento.home_rank, evento.away_rank) == (640, 59)
    assert evento.tournament == "Rio de Janeiro"


def test_un_resultado_con_otros_jugadores_no_pisa_un_partido_cerrado(db) -> None:
    p = _proveedor()
    liga = _tenis(db, p)
    p.events["t2"] = _partido_tenis("atp_1", "atp_2", status="finished", home_score=2, away_score=1)
    ingest(db, p, Sport.tennis, AHORA - timedelta(hours=1))
    evento = _evento(db, liga, "t2")
    local = evento.home_id
    evento.result_checked_at = None
    db.commit()
    p.events["t2"] = _partido_tenis("atp_1", "atp_9", status="finished", home_score=2, away_score=0)
    informe = ingest(db, p, Sport.tennis, AHORA)
    db.refresh(evento)
    assert informe.errors >= 1
    assert (evento.provider_ref, evento.home_id, evento.status, evento.away_score) == ("t2", local, "finished", 1)


def test_en_el_futbol_otro_equipo_sigue_siendo_un_error(db) -> None:
    p = _proveedor()
    liga = _liga(db, p)
    p.events["e1"] = _partido("e1", AHORA - timedelta(hours=3))
    ingest(db, p, Sport.football, AHORA - timedelta(hours=4))
    evento = _evento(db, liga, "e1")
    p.events["e1"] = replace(_partido("e1", AHORA - timedelta(hours=3), status="finished"), away_ref="X")
    informe = ingest(db, p, Sport.football, AHORA)
    db.refresh(evento)
    assert informe.errors >= 1
    assert (evento.provider_ref, evento.status) == ("e1", "scheduled")


def test_tenis_otro_jugador_con_el_mismo_numero_cancela_el_nuestro(db, owner) -> None:
    """Cito corrige un jugador sin cambiar el numero (Cengiz-Kladivova paso a
    Cengiz-Kucmova, 2026-12-14): el partido que teniamos no se juega."""
    p = _proveedor()
    liga = _tenis(db, p)
    p.events["t2"] = _partido_tenis("atp_1", "atp_2")
    ingest(db, p, Sport.tennis, AHORA - timedelta(hours=4))
    evento = _evento(db, liga, "t2")
    bet = _apuesta_tenis(db, evento, owner["id"])
    p.events["t2"] = _partido_tenis(
        "atp_9", "atp_1", away_name="atp_1", status="finished", home_score=2, away_score=0,
        periods_json={"sets": [[6, 1], [6, 1]]},
    )  # fmt: skip
    informe = ingest(db, p, Sport.tennis, AHORA)
    assert informe.errors == 0
    db.refresh(evento)
    assert evento.status == "cancelled"
    assert evento.provider_ref != "t2" and evento.provider_ref.startswith("t2~")
    nuevo = _evento(db, liga, "t2")
    assert (nuevo.status, nuevo.home_score, nuevo.away_score) == ("finished", 2, 0)
    settle_pending(db, AHORA)
    db.refresh(bet)
    assert (bet.status, bet.profit_cents) == ("void", 0)


def test_tenis_el_mismo_jugador_con_otro_identificador_es_el_mismo_partido(db, owner) -> None:
    """Cito cambia el identificador de algunos jugadores (Lucas Trigo,
    `atp_itf_800584962`): con el mismo nombre, es el mismo partido."""
    p = _proveedor()
    liga = _tenis(db, p)
    p.events["t2"] = _partido_tenis("atp_1", "atp_2", home_name="Rocco Piatti", away_name="Yanaki Milev")
    ingest(db, p, Sport.tennis, AHORA - timedelta(hours=4))
    evento = _evento(db, liga, "t2")
    bet = _apuesta_tenis(db, evento, owner["id"])
    # Termina con el ganador primero, con otro identificador y el nombre sin la tilde ni mayusculas.
    p.events["t2"] = _partido_tenis(
        "atp_2", "atp_p_x4jC", home_name="Yanaki Milev", away_name="rocco  piattí", status="finished",
        home_score=2, away_score=0, periods_json={"sets": [[7, 5], [6, 1]]},
    )  # fmt: skip
    informe = ingest(db, p, Sport.tennis, AHORA)
    assert informe.errors == 0
    db.refresh(evento)
    assert (evento.provider_ref, evento.status) == ("t2", "finished")
    assert (evento.home_score, evento.away_score) == (0, 2)
    assert evento.periods_json == {"sets": [[5, 7], [1, 6]]}
    settle_pending(db, AHORA)
    db.refresh(bet)
    assert bet.status == "lost"


# --------------------------------------------------------------------------
# Tenis suspendido: se sigue hasta el final (decidido por el usuario el 2026-12-10)
# --------------------------------------------------------------------------


def _apuesta_tenis(db, evento: SportsEvent, user_id: str) -> SportsBet:
    bet = SportsBet(
        user_id=uuid.UUID(user_id), stage_id=etapa(db, user_id), event_id=evento.id, market_key="tennis.winner", period="full",
        line=None, selection="home", odds=Decimal("1.80"), stake_cents=1000, currency="COP",
    )  # fmt: skip
    db.add(bet)
    db.commit()
    return bet


def _suspendido(db, p: FakeSportsProvider, liga: SportsCompetition) -> SportsEvent:
    p.events["t2"] = _partido_tenis("atp_1", "atp_2")
    ingest(db, p, Sport.tennis, AHORA - timedelta(hours=4))
    p.events["t2"] = _partido_tenis("atp_1", "atp_2", status="suspended", periods_json={"sets": [[6, 4]]})
    ingest(db, p, Sport.tennis, AHORA)
    evento = _evento(db, liga, "t2")
    assert evento.status == "suspended"
    return evento


def test_tenis_suspendido_no_se_devuelve_mientras_puede_reanudarse(db, owner) -> None:
    p = _proveedor()
    liga = _tenis(db, p)
    evento = _suspendido(db, p, liga)
    bet = _apuesta_tenis(db, evento, owner["id"])
    settle_pending(db, AHORA + timedelta(days=2))
    db.refresh(bet)
    assert bet.status == "pending"


def test_tenis_suspendido_se_sigue_hasta_que_termina(db, owner) -> None:
    p = _como_api()
    liga = _tenis(db, p)
    evento = _suspendido(db, p, liga)
    bet = _apuesta_tenis(db, evento, owner["id"])
    # Se reanuda dos dias despues (fuera de la ventana de 48 horas de los abiertos)
    # y el calendario ya no lo trae.
    p.events["t2"] = _partido_tenis(
        "atp_1", "atp_2", status="finished", home_score=2, away_score=1,
        periods_json={"sets": [[6, 4], [3, 6], [6, 2]]},
    )  # fmt: skip
    despues = AHORA + timedelta(days=3)
    p.fixtures = lambda day: []  # type: ignore[method-assign]
    assert ingest(db, p, Sport.tennis, despues).results == 1
    db.refresh(evento)
    assert evento.status == "finished"
    settle_pending(db, despues)
    db.refresh(bet)
    assert (bet.status, bet.profit_cents) == ("won", 800)


def test_tenis_suspendido_mas_de_7_dias_se_devuelve(db, owner) -> None:
    p = _como_api()
    liga = _tenis(db, p)
    evento = _suspendido(db, p, liga)
    bet = _apuesta_tenis(db, evento, owner["id"])
    p.fixtures = lambda day: []  # type: ignore[method-assign]
    # A los 7 dias ya no se consulta, y la apuesta se devuelve.
    tarde = evento.starts_at + timedelta(days=7, minutes=1)
    p.resultados.clear()
    ingest(db, p, Sport.tennis, tarde)
    assert p.resultados == []
    settle_pending(db, tarde)
    db.refresh(bet)
    assert (bet.status, bet.profit_cents) == ("void", 0)


def test_tenis_que_se_reanuda_despues_de_48_horas_se_sigue_en_juego(db, owner) -> None:
    p = _como_api()
    liga = _tenis(db, p)
    evento = _suspendido(db, p, liga)
    bet = _apuesta_tenis(db, evento, owner["id"])
    p.fixtures = lambda day: []  # type: ignore[method-assign]
    # Se reanuda al tercer dia: la corrida lo ve en juego...
    p.events["t2"] = _partido_tenis("atp_1", "atp_2", status="live", periods_json={"sets": [[6, 4]]})
    ingest(db, p, Sport.tennis, AHORA + timedelta(days=3))
    db.refresh(evento)
    assert evento.status == "live"
    # ...y la siguiente, terminado.
    p.events["t2"] = _partido_tenis(
        "atp_1", "atp_2", status="finished", home_score=2, away_score=0,
        periods_json={"sets": [[6, 4], [6, 3]]},
    )  # fmt: skip
    despues = AHORA + timedelta(days=3, hours=2)
    ingest(db, p, Sport.tennis, despues)
    db.refresh(evento)
    assert evento.status == "finished"
    settle_pending(db, despues)
    db.refresh(bet)
    assert bet.status == "won"


# --------------------------------------------------------------------------
# Pendientes del tenis (decididos por el usuario el 2026-12-10)
# --------------------------------------------------------------------------


@pytest.mark.parametrize("deporte", ["football", "tennis"])
def test_un_partido_que_a_los_7_dias_sigue_en_juego_se_devuelve(db, owner, deporte: str) -> None:
    p = _como_api()
    if deporte == "football":
        liga = _liga(db, p)
        p.events["1"] = _partido("1", AHORA - timedelta(hours=3), status="live")
        ingest(db, p, Sport.football, AHORA)
        evento = _evento(db, liga, "1")
        bet = _apuesta(db, evento, owner["id"])
    else:
        liga = _tenis(db, p)
        p.events["t2"] = _partido_tenis("atp_1", "atp_2", status="live")
        ingest(db, p, Sport.tennis, AHORA)
        evento = _evento(db, liga, "t2")
        bet = _apuesta_tenis(db, evento, owner["id"])
    assert evento.status == "live"
    rec = _recomendacion(db, evento, market="football.corners" if deporte == "football" else "tennis.games")
    # Antes de los 7 dias sigue pendiente; despues se devuelve.
    settle_pending(db, evento.starts_at + timedelta(days=6))
    db.refresh(bet)
    assert bet.status == "pending"
    tarde = evento.starts_at + timedelta(days=7, minutes=1)
    settle_pending(db, tarde)
    db.refresh(bet)
    db.refresh(rec)
    assert (bet.status, bet.profit_cents, bet.settled_at, rec.settlement) == ("void", 0, tarde, "void")


def test_un_suspendido_se_consulta_como_mucho_cada_hora(db) -> None:
    p = _como_api()
    liga = _tenis(db, p)
    _suspendido(db, p, liga)
    p.resultados.clear()
    luego = AHORA + timedelta(days=2)
    ingest(db, p, Sport.tennis, luego)
    ingest(db, p, Sport.tennis, luego + timedelta(minutes=15))
    assert p.resultados == ["t2"]
    ingest(db, p, Sport.tennis, luego + timedelta(hours=1))
    assert p.resultados == ["t2", "t2"]


def test_un_suspendido_que_trae_el_calendario_no_se_pide_aparte(db) -> None:
    p = _como_api()
    liga = _tenis(db, p)
    _suspendido(db, p, liga)
    p.resultados.clear()
    # El calendario del dia lo sigue trayendo suspendido: no gasta otra consulta.
    ingest(db, p, Sport.tennis, AHORA + timedelta(hours=2))
    assert p.resultados == []


def test_un_tenis_que_termina_despues_de_48_horas_sin_estadisticas_se_vuelve_a_pedir(db) -> None:
    p = _como_api()
    liga = _tenis(db, p)
    evento = _suspendido(db, p, liga)
    p.fixtures = lambda day: []  # type: ignore[method-assign]
    p.events["t2"] = _partido_tenis(
        "atp_1", "atp_2", status="finished", home_score=2, away_score=0,
        periods_json={"sets": [[6, 4], [6, 3]]},
    )  # fmt: skip
    termina = AHORA + timedelta(days=3)
    ingest(db, p, Sport.tennis, termina)
    db.refresh(evento)
    assert evento.status == "finished"
    p.resultados.clear()
    ingest(db, p, Sport.tennis, termina + timedelta(hours=3))
    assert p.resultados == ["t2"]


def test_un_partido_abierto_despues_de_48_horas_se_sigue_pidiendo_hasta_los_7_dias(db, owner) -> None:
    p = _como_api()
    liga = _liga(db, p)
    p.events["1"] = _partido("1", AHORA - timedelta(hours=3), status="live")
    ingest(db, p, Sport.football, AHORA)
    evento = _evento(db, liga, "1")
    bet = _apuesta(db, evento, owner["id"])
    p.fixtures = lambda day: []  # type: ignore[method-assign]
    # El proveedor publica el final a las 60 horas.
    p.events["1"] = _partido("1", AHORA - timedelta(hours=3), status="finished", marcador=(1, 0), stats=_CORNERS_10)
    luego = AHORA + timedelta(hours=60)
    p.resultados.clear()
    ingest(db, p, Sport.football, luego)
    assert p.resultados == ["1"]
    settle_pending(db, luego)
    db.refresh(bet)
    assert bet.status == "won"


def test_despues_de_48_horas_un_abierto_se_pide_como_mucho_cada_hora(db) -> None:
    p = _como_api()
    _liga(db, p)
    p.events["1"] = _partido("1", AHORA - timedelta(hours=3), status="live")
    ingest(db, p, Sport.football, AHORA)
    p.fixtures = lambda day: []  # type: ignore[method-assign]
    p.resultados.clear()
    luego = AHORA + timedelta(hours=60)
    ingest(db, p, Sport.football, luego)
    ingest(db, p, Sport.football, luego + timedelta(minutes=15))
    assert p.resultados == ["1"]
    ingest(db, p, Sport.football, luego + timedelta(hours=1))
    assert p.resultados == ["1", "1"]


def test_liga_suspendida_sigue_trayendo_el_resultado_de_lo_pendiente(db, owner) -> None:
    """Suspender una liga desde el admin no deja sin resultado lo que ya se
    recomendo o se aposto: se sigue pidiendo y se liquida con el marcador, no se
    devuelve a los 7 dias. Los demas partidos de la liga ya no se piden."""
    p = _proveedor()
    liga = _liga(db, p)
    evento = _jugado(db, p, liga, "1", "finished", _CORNERS_10)
    _jugado(db, p, liga, "2", "finished", _CORNERS_10)
    rec = _recomendacion(db, evento)
    bet = _apuesta(db, evento, owner["id"])
    liga.enabled = False
    db.commit()

    assert ingest(db, p, Sport.football, AHORA).results == 1
    settle_pending(db, AHORA)
    db.refresh(rec)
    db.refresh(bet)
    assert rec.settlement == "won"
    assert bet.status == "won"


def test_liga_suspendida_sigue_trayendo_el_resultado_de_una_seleccion_de_combinada(db, owner) -> None:
    """Si lo unico pendiente del partido es la seleccion de una combinada, tambien
    se sigue pidiendo su resultado aunque la liga este apagada."""
    p = _proveedor()
    liga = _liga(db, p)
    evento = _jugado(db, p, liga, "1", "finished", _CORNERS_10)
    _jugado(db, p, liga, "2", "finished", _CORNERS_10)
    parlay = SportsParlay(user_id=uuid.UUID(owner["id"]), stage_id=etapa(db, owner["id"]), total_odds=Decimal("3.000"), stake_cents=1000, currency="COP")
    db.add(parlay)
    db.flush()
    db.add(
        SportsParlayLeg(
            parlay_id=parlay.id, position=0, event_id=evento.id, market_key="football.corners",
            period="full", line=Decimal("9.5"), selection="over", odds=Decimal("3.000"),
        )  # fmt: skip
    )
    liga.enabled = False
    db.commit()

    assert ingest(db, p, Sport.football, AHORA).results == 1


# --------------------------------------------------------------------------
# Partidos de tenis que el proveedor retira o renumera (2026-12-15)
# --------------------------------------------------------------------------


class CitoFalso(FakeSportsProvider):
    """Como Cito: un partido retirado desaparece del calendario y su detalle no existe,
    y el listado de un dia trae todo, tambien lo cerrado."""

    def __init__(self, name: str) -> None:
        super().__init__(name=name)
        self.gone: set[str] = set()
        self.listing_fails = False

    def fixtures(self, day: date) -> list[EventData]:
        return [e for e in super().fixtures(day) if e.provider_ref not in self.gone and e.status in ("scheduled", "live")]

    def result(self, event_ref: str) -> EventData:
        from app.sports_data.base import SportsEventGone

        if event_ref in self.gone:
            raise SportsEventGone(f"no existe: {event_ref}")
        return super().result(event_ref)

    def listing(self, day: date) -> list[ListedMatch]:
        if self.listing_fails:
            raise SportsProviderError("caido")
        return [
            ListedMatch(e.provider_ref, e.home_ref, e.away_ref)
            for e in self.events.values()
            if e.starts_at.astimezone(UTC).date() == day and e.provider_ref not in self.gone
        ]


def _retirado(db, *, empezo_hace: timedelta = timedelta(hours=3), estado: str = "scheduled"):
    p = _proveedor(CitoFalso)
    liga = _tenis(db, p)
    p.events["t2"] = _partido_tenis("atp_1", "atp_2", starts_at=AHORA - empezo_hace, status=estado)
    ingest(db, p, Sport.tennis, AHORA - empezo_hace - timedelta(hours=1))
    evento = _evento(db, liga, "t2")
    p.gone.add("t2")
    return p, liga, evento


def test_un_partido_retirado_con_otro_rival_se_cancela_y_se_devuelve(db, owner) -> None:
    p, liga, evento = _retirado(db)
    bet = _apuesta_tenis(db, evento, owner["id"])
    # El jugador 1 juega ese dia contra otro: el partido que teniamos no se juega.
    p.events["t9"] = _partido_tenis("atp_1", "atp_7", provider_ref="t9", starts_at=AHORA - timedelta(hours=2))
    ingest(db, p, Sport.tennis, AHORA)
    db.refresh(evento)
    assert evento.status == "cancelled"
    settle_pending(db, AHORA)
    db.refresh(bet)
    assert (bet.status, bet.profit_cents) == ("void", 0)


def test_un_partido_con_otro_numero_toma_su_resultado(db, owner) -> None:
    p, liga, evento = _retirado(db, estado="live")
    bet = _apuesta_tenis(db, evento, owner["id"])
    # Los mismos dos jugadores con otro numero, terminado y con el ganador primero.
    p.events["t9"] = _partido_tenis(
        "atp_2", "atp_1", provider_ref="t9", starts_at=AHORA - timedelta(hours=3), status="finished",
        home_score=2, away_score=0, periods_json={"sets": [[6, 4], [6, 3]]}, home_rank=40, away_rank=90,
    )  # fmt: skip
    ingest(db, p, Sport.tennis, AHORA)
    db.refresh(evento)
    assert (evento.provider_ref, evento.status) == ("t2", "finished")
    assert (evento.home_score, evento.away_score) == (0, 2)
    assert evento.periods_json == {"sets": [[4, 6], [3, 6]]}
    assert (evento.home_rank, evento.away_rank) == (90, 40)
    settle_pending(db, AHORA)
    db.refresh(bet)
    assert bet.status == "lost"


def test_un_partido_retirado_se_espera_una_hora_desde_su_inicio(db) -> None:
    p, liga, evento = _retirado(db, empezo_hace=timedelta(minutes=30))
    ingest(db, p, Sport.tennis, AHORA)
    db.refresh(evento)
    assert evento.status == "scheduled"


def test_sin_el_listado_del_dia_no_se_cancela_nada(db) -> None:
    p, liga, evento = _retirado(db)
    p.listing_fails = True
    informe = ingest(db, p, Sport.tennis, AHORA)
    db.refresh(evento)
    assert evento.status == "scheduled"
    assert informe.errors >= 1


def test_un_partido_que_sigue_por_jugar_horas_despues_y_no_esta_en_el_listado_se_cancela(db) -> None:
    p = _proveedor(CitoFalso)
    liga = _tenis(db, p)
    p.events["t2"] = _partido_tenis("atp_1", "atp_2", starts_at=AHORA - timedelta(hours=8))
    ingest(db, p, Sport.tennis, AHORA - timedelta(hours=9))
    evento = _evento(db, liga, "t2")
    # El detalle lo sigue dando por jugar, pero el calendario ya no lo trae.
    p.fixtures = lambda day: []  # type: ignore[method-assign]
    p.listing = lambda day: []  # type: ignore[method-assign]
    ingest(db, p, Sport.tennis, AHORA)
    db.refresh(evento)
    assert evento.status == "cancelled"


def test_un_partido_demorado_que_sigue_en_el_listado_no_se_toca(db) -> None:
    p = _proveedor(CitoFalso)
    liga = _tenis(db, p)
    p.events["t2"] = _partido_tenis("atp_1", "atp_2", starts_at=AHORA - timedelta(hours=8))
    ingest(db, p, Sport.tennis, AHORA - timedelta(hours=9))
    evento = _evento(db, liga, "t2")
    p.fixtures = lambda day: []  # type: ignore[method-assign]
    ingest(db, p, Sport.tennis, AHORA)
    db.refresh(evento)
    assert evento.status == "scheduled"


class ConNumeroPrincipal(FakeSportsProvider):
    """Como Cito: el detalle de un numero alternativo (`m_1`) responde con el
    numero principal del partido (`m_2026_1`)."""

    def result(self, event_ref: str) -> EventData:
        principal = event_ref if event_ref.startswith("m_2026_") else f"m_2026_{event_ref.removeprefix('m_')}"
        return replace(super().result(event_ref), provider_ref=principal)


def test_el_resultado_va_al_partido_que_se_pidio_aunque_llegue_con_otro_numero(db, owner) -> None:
    p = _proveedor(ConNumeroPrincipal)
    liga = _tenis(db, p)
    p.events["m_1"] = _partido_tenis("atp_1", "atp_2", provider_ref="m_1")
    ingest(db, p, Sport.tennis, AHORA - timedelta(hours=4))
    evento = _evento(db, liga, "m_1")
    bet = _apuesta_tenis(db, evento, owner["id"])
    p.events["m_1"] = _partido_tenis(
        "atp_1", "atp_2", provider_ref="m_1", status="finished", home_score=2, away_score=0,
        periods_json={"sets": [[6, 1], [6, 1]]},
    )  # fmt: skip
    p.fixtures = lambda day: []  # type: ignore[method-assign]
    ingest(db, p, Sport.tennis, AHORA)
    db.refresh(evento)
    # Se queda con el numero principal: el detalle dice que es el mismo partido.
    assert (evento.provider_ref, evento.status, evento.home_score) == ("m_2026_1", "finished", 2)
    assert _contar(db, SportsEvent, liga) == 1
    settle_pending(db, AHORA)
    db.refresh(bet)
    assert bet.status == "won"


# --------------------------------------------------------------------------
# El mismo partido de tenis con dos numeros (2026-12-15)
# --------------------------------------------------------------------------


def _copia(db, evento: SportsEvent, ref: str, **kw: object) -> SportsEvent:
    """Un segundo registro del mismo partido, como los que dejo el numero alternativo."""
    datos: dict[str, object] = dict(
        competition_id=evento.competition_id, provider_ref=ref, starts_at=evento.starts_at, status=evento.status,
        home_id=evento.home_id, away_id=evento.away_id, surface=evento.surface, best_of=evento.best_of,
    )  # fmt: skip
    datos.update(kw)
    copia = SportsEvent(**datos)
    db.add(copia)
    db.commit()
    return copia


def _refs(db, liga: SportsCompetition) -> list[tuple[str, str]]:
    eventos = db.execute(select(SportsEvent).where(SportsEvent.competition_id == liga.id)).scalars()
    return sorted((e.provider_ref, e.status) for e in eventos)


def test_el_calendario_con_otro_numero_no_duplica_el_partido(db, owner) -> None:
    p = _proveedor()
    liga = _tenis(db, p)
    p.events["m_1"] = _partido_tenis("atp_1", "atp_2", provider_ref="m_1", starts_at=AHORA + timedelta(hours=5))
    ingest(db, p, Sport.tennis, AHORA)
    evento = _evento(db, liga, "m_1")
    bet = _apuesta_tenis(db, evento, owner["id"])
    # El calendario siguiente lo trae con el numero principal, con los jugadores al reves.
    del p.events["m_1"]
    p.events["m_2026_1"] = _partido_tenis(
        "atp_2", "atp_1", provider_ref="m_2026_1", starts_at=AHORA + timedelta(hours=5, minutes=30)
    )
    ingest(db, p, Sport.tennis, AHORA + timedelta(minutes=15))
    assert _refs(db, liga) == [("m_2026_1", "scheduled")]
    db.refresh(evento)
    assert evento.starts_at == AHORA + timedelta(hours=5, minutes=30)
    db.refresh(bet)
    assert bet.event_id == evento.id


def test_un_partido_cancelado_no_se_reutiliza(db) -> None:
    p = _proveedor()
    liga = _tenis(db, p)
    p.events["m_1"] = _partido_tenis("atp_1", "atp_2", provider_ref="m_1", starts_at=AHORA + timedelta(hours=5))
    ingest(db, p, Sport.tennis, AHORA)
    evento = _evento(db, liga, "m_1")
    evento.status = "cancelled"
    db.commit()
    del p.events["m_1"]
    p.events["m_2"] = _partido_tenis("atp_1", "atp_2", provider_ref="m_2", starts_at=AHORA + timedelta(hours=6))
    ingest(db, p, Sport.tennis, AHORA + timedelta(minutes=15))
    assert _refs(db, liga) == [("m_1", "cancelled"), ("m_2", "scheduled")]


def test_en_el_futbol_otro_numero_es_otro_partido(db) -> None:
    p = _proveedor()
    liga = _liga(db, p)
    p.events["e1"] = _partido("e1", AHORA + timedelta(hours=5))
    ingest(db, p, Sport.football, AHORA)
    del p.events["e1"]
    p.events["e2"] = _partido("e2", AHORA + timedelta(hours=5))
    ingest(db, p, Sport.football, AHORA + timedelta(minutes=15))
    assert _contar(db, SportsEvent, liga) == 2


def test_un_duplicado_sin_apuestas_se_borra(db, owner) -> None:
    """Lo que habia en produccion: Cengiz-Kucmova con el numero alternativo (con la
    apuesta) y Kucmova-Cengiz con el principal (terminado, sin nada)."""
    p = _proveedor(ConNumeroPrincipal)
    liga = _tenis(db, p)
    p.events["m_1"] = _partido_tenis("atp_1", "atp_2", provider_ref="m_1")
    ingest(db, p, Sport.tennis, AHORA - timedelta(hours=4))
    evento = _evento(db, liga, "m_1")
    bet = _apuesta_tenis(db, evento, owner["id"])
    _copia(db, evento, "m_2026_1", status="finished", home_id=evento.away_id, away_id=evento.home_id,
           home_score=2, away_score=0)  # fmt: skip
    p.events["m_1"] = _partido_tenis(
        "atp_2", "atp_1", provider_ref="m_1", status="finished", home_score=2, away_score=0,
        periods_json={"sets": [[6, 1], [6, 1]]},
    )  # fmt: skip
    # El proveedor tambien tiene el numero principal: segun el orden en que se lean
    # las dos filas, el duplicado se pide antes de borrarse.
    p.events["m_2026_1"] = replace(p.events["m_1"], provider_ref="m_2026_1")
    p.fixtures = lambda day: []  # type: ignore[method-assign]
    informe = ingest(db, p, Sport.tennis, AHORA)
    assert informe.errors == 0
    assert _refs(db, liga) == [("m_2026_1", "finished")]
    db.refresh(evento)
    assert (evento.provider_ref, evento.home_score, evento.away_score) == ("m_2026_1", 0, 2)
    settle_pending(db, AHORA)
    db.refresh(bet)
    assert bet.status == "lost"


def test_renumerar_no_borra_un_partido_con_una_combinada(db, owner) -> None:
    """Una seleccion de una combinada cuenta como algo que depende del partido:
    el duplicado que solo tiene una no se borra, y ninguno de los dos se pierde."""
    from app.models import SportsParlay, SportsParlayLeg

    p = _proveedor(ConNumeroPrincipal)
    liga = _tenis(db, p)
    p.events["m_1"] = _partido_tenis("atp_1", "atp_2", provider_ref="m_1")
    ingest(db, p, Sport.tennis, AHORA - timedelta(hours=4))
    evento = _evento(db, liga, "m_1")
    _apuesta_tenis(db, evento, owner["id"])
    duplicado = _copia(db, evento, "m_2026_1", status="finished", home_id=evento.away_id, away_id=evento.home_id,
                       home_score=2, away_score=0)  # fmt: skip
    parlay = SportsParlay(user_id=uuid.UUID(owner["id"]), stage_id=etapa(db, owner["id"]), total_odds=Decimal("3.240"), stake_cents=1000, currency="COP")
    db.add(parlay)
    db.flush()
    db.add(
        SportsParlayLeg(
            parlay_id=parlay.id, position=0, event_id=duplicado.id, market_key="tennis.winner", period="full",
            selection="home", odds=Decimal("1.800"),
        )  # fmt: skip
    )
    db.commit()
    p.events["m_1"] = _partido_tenis(
        "atp_1", "atp_2", provider_ref="m_1", status="finished", home_score=2, away_score=0,
        periods_json={"sets": [[6, 1], [6, 1]]},
    )  # fmt: skip
    p.events["m_2026_1"] = replace(p.events["m_1"], provider_ref="m_2026_1")
    p.fixtures = lambda day: []  # type: ignore[method-assign]
    informe = ingest(db, p, Sport.tennis, AHORA)
    assert informe.errors == 0
    assert sorted(ref for ref, _ in _refs(db, liga)) == ["m_1", "m_2026_1"]


def test_si_el_principal_tiene_apuestas_se_queda_el_principal(db, owner) -> None:
    p = _proveedor(ConNumeroPrincipal)
    liga = _tenis(db, p)
    p.events["m_1"] = _partido_tenis("atp_1", "atp_2", provider_ref="m_1")
    ingest(db, p, Sport.tennis, AHORA - timedelta(hours=4))
    alterno = _evento(db, liga, "m_1")
    principal = _copia(db, alterno, "m_2026_1")
    bet = _apuesta_tenis(db, principal, owner["id"])
    p.events["m_1"] = _partido_tenis(
        "atp_1", "atp_2", provider_ref="m_1", status="finished", home_score=2, away_score=1,
        periods_json={"sets": [[6, 1], [1, 6], [6, 1]]},
    )  # fmt: skip
    p.events["m_2026_1"] = replace(p.events["m_1"], provider_ref="m_2026_1")
    p.fixtures = lambda day: []  # type: ignore[method-assign]
    informe = ingest(db, p, Sport.tennis, AHORA)
    assert informe.errors == 0
    assert _refs(db, liga) == [("m_2026_1", "finished")]
    settle_pending(db, AHORA)
    db.refresh(bet)
    assert bet.status == "won"


def test_si_los_dos_tienen_apuestas_se_cierran_los_dos(db, owner) -> None:
    p = _proveedor(ConNumeroPrincipal)
    liga = _tenis(db, p)
    p.events["m_1"] = _partido_tenis("atp_1", "atp_2", provider_ref="m_1")
    ingest(db, p, Sport.tennis, AHORA - timedelta(hours=4))
    alterno = _evento(db, liga, "m_1")
    principal = _copia(db, alterno, "m_2026_1")
    apuestas = [_apuesta_tenis(db, alterno, owner["id"]), _apuesta_tenis(db, principal, owner["id"])]
    p.events["m_1"] = _partido_tenis(
        "atp_1", "atp_2", provider_ref="m_1", status="finished", home_score=2, away_score=0,
        periods_json={"sets": [[6, 1], [6, 1]]},
    )  # fmt: skip
    p.events["m_2026_1"] = replace(p.events["m_1"], provider_ref="m_2026_1")
    p.fixtures = lambda day: []  # type: ignore[method-assign]
    informe = ingest(db, p, Sport.tennis, AHORA)
    assert informe.errors == 0
    assert _refs(db, liga) == [("m_1", "finished"), ("m_2026_1", "finished")]
    settle_pending(db, AHORA)
    for bet in apuestas:
        db.refresh(bet)
        assert bet.status == "won"
