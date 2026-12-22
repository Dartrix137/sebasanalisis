"""El detalle de los jugadores de la NBA en la base (pedido del 2026-12-11).

Cubre la ingesta del detalle (API-NBA, aqui el simulado), la union de las
cuotas de jugador con el jugador por su nombre, el historial que ve el modelo
(la NBA y la NBA Cup juntas) y la carga de temporadas pasadas.
"""

from __future__ import annotations

import random
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.sports_ingest import _ingest_odds
from app.core.sports_players import (
    history_refs,
    ingest_players,
    load_player_history,
    missing_players,
    player_games,
    roster,
)
from app.engine.sports.markets import Period
from app.models import (
    SportsCompetition,
    SportsEvent,
    SportsOdds,
    SportsParlay,
    SportsParlayLeg,
    SportsParticipant,
    SportsPlayerStat,
)
from app.sports_data.base import BoxScore, OddsData, PlayerLine
from app.sports_data.fake import FakePlayerStats, FakeSportsProvider
from tests.api.deportes_util import etapa

AHORA = datetime(2026, 12, 11, 18, 0, tzinfo=UTC)


def _ref() -> str:
    return str(random.randint(10**8, 10**9))


def _liga(db: Session, ref: str = "12", provider: str | None = None, enabled: bool = True) -> SportsCompetition:
    comp = SportsCompetition(
        sport="basketball", provider=provider or f"t{_ref()}", provider_ref=ref,
        name="NBA" if ref == "12" else "Liga", season="2026-2027", enabled=enabled,
    )  # fmt: skip
    db.add(comp)
    db.flush()
    return comp


def _equipo(db: Session, comp: SportsCompetition, name: str) -> SportsParticipant:
    p = SportsParticipant(sport="basketball", provider=comp.provider, provider_ref=_ref(), name=name, kind="team")
    db.add(p)
    db.flush()
    return p


def _partido(
    db: Session, comp: SportsCompetition, local: SportsParticipant, visita: SportsParticipant,
    starts_at: datetime, status: str = "finished",
) -> SportsEvent:  # fmt: skip
    ev = SportsEvent(
        competition_id=comp.id, provider_ref=_ref(), starts_at=starts_at, status=status,
        home_id=local.id, away_id=visita.id,
        home_score=110 if status == "finished" else None, away_score=100 if status == "finished" else None,
    )  # fmt: skip
    db.add(ev)
    db.flush()
    return ev


def _linea(ref: str, name: str, side: str, minutes: str = "30", pts: int = 20) -> PlayerLine:
    return PlayerLine(ref, name, side, Decimal(minutes), pts, 6, 4)


def _box(ev_start: datetime, home: str, away: str, players: tuple[PlayerLine, ...], season: str = "2026") -> BoxScore:
    return BoxScore(_ref(), season, ev_start, home, away, players, home.split()[-1], away.split()[-1])


def test_la_ingesta_guarda_el_detalle_de_los_jugadores_una_vez(db: Session) -> None:
    comp = _liga(db)
    hornets, knicks = _equipo(db, comp, "Charlotte Hornets"), _equipo(db, comp, "New York Knicks")
    # Un detalle a medias de hace mas de 24 horas vale como esta.
    inicio = AHORA - timedelta(hours=30)
    ev = _partido(db, comp, hornets, knicks, inicio)
    db.commit()
    nba = FakePlayerStats()
    ref_a, ref_b = _ref(), _ref()
    nba.box_scores[(inicio.date(), "Charlotte Hornets", "New York Knicks")] = _box(
        inicio, "Charlotte Hornets", "New York Knicks",
        (_linea(ref_a, "Moussa Diabate", "home", pts=15), _linea(ref_b, "Jalen Brunson", "away", "34.5", 30)),
    )  # fmt: skip

    assert ingest_players(db, nba, AHORA) == (1, 0)
    filas = db.execute(select(SportsPlayerStat).where(SportsPlayerStat.event_id == ev.id)).scalars().all()
    assert sorted((f.side, f.points, float(f.minutes or 0)) for f in filas) == [("away", 30, 34.5), ("home", 15, 30.0)]
    jugador = db.execute(
        select(SportsParticipant).where(SportsParticipant.provider_ref == ref_a, SportsParticipant.provider == nba.name)
    ).scalar_one()
    assert (jugador.kind, jugador.sport, jugador.name) == ("player", "basketball", "Moussa Diabate")
    db.refresh(ev)
    assert ev.players_loaded_at == AHORA
    # La segunda corrida no lo vuelve a pedir ni duplica.
    assert ingest_players(db, nba, AHORA + timedelta(hours=2)) == (0, 0)


def test_liga_apagada_sigue_trayendo_el_detalle_si_una_seleccion_de_combinada_lo_espera(db: Session, owner: dict) -> None:
    comp = _liga(db, enabled=False)
    hornets, knicks = _equipo(db, comp, "Charlotte Hornets"), _equipo(db, comp, "New York Knicks")
    inicio = AHORA - timedelta(hours=30)
    ev = _partido(db, comp, hornets, knicks, inicio)
    parlay = SportsParlay(user_id=uuid.UUID(owner["id"]), stage_id=etapa(db, owner["id"]), total_odds=Decimal("3.000"), stake_cents=1000, currency="COP")
    db.add(parlay)
    db.flush()
    db.add(
        SportsParlayLeg(
            parlay_id=parlay.id, position=0, event_id=ev.id, market_key="basketball.points",
            period="full", line=Decimal("20.5"), selection="over", odds=Decimal("3.000"),
        )  # fmt: skip
    )
    db.commit()
    nba = FakePlayerStats()
    nba.box_scores[(inicio.date(), "Charlotte Hornets", "New York Knicks")] = _box(
        inicio, "Charlotte Hornets", "New York Knicks", (_linea(_ref(), "Moussa Diabate", "home"),)
    )
    assert ingest_players(db, nba, AHORA) == (1, 0)


def test_sin_detalle_todavia_se_vuelve_a_pedir_despues_de_una_hora(db: Session) -> None:
    comp = _liga(db)
    a, b = _equipo(db, comp, "Boston Celtics"), _equipo(db, comp, "San Antonio Spurs")
    inicio = AHORA - timedelta(hours=30)
    ev = _partido(db, comp, a, b, inicio)
    db.commit()
    nba = FakePlayerStats()
    assert ingest_players(db, nba, AHORA) == (0, 0)
    db.refresh(ev)
    assert ev.players_checked_at == AHORA and ev.players_loaded_at is None
    nba.box_scores[(inicio.date(), "Boston Celtics", "San Antonio Spurs")] = _box(
        inicio, "Boston Celtics", "San Antonio Spurs", (_linea(_ref(), "Jaylen Brown", "home"),)
    )
    assert ingest_players(db, nba, AHORA + timedelta(minutes=30)) == (0, 0)
    assert ingest_players(db, nba, AHORA + timedelta(hours=1)) == (1, 0)


def test_solo_se_pide_el_detalle_de_la_nba(db: Session) -> None:
    euro = _liga(db, ref="120")
    a, b = _equipo(db, euro, "Real Madrid"), _equipo(db, euro, "Barcelona")
    ev = _partido(db, euro, a, b, AHORA - timedelta(hours=5))
    db.commit()
    ingest_players(db, FakePlayerStats(), AHORA)
    db.refresh(ev)
    assert ev.players_checked_at is None


def test_las_cuotas_de_jugador_se_unen_con_el_jugador_por_su_nombre(db: Session) -> None:
    comp = _liga(db)
    hornets, knicks = _equipo(db, comp, "Charlotte Hornets"), _equipo(db, comp, "New York Knicks")
    antes = AHORA - timedelta(days=2)
    _partido(db, comp, hornets, knicks, antes)
    proximo = _partido(db, comp, knicks, hornets, AHORA + timedelta(hours=6), status="scheduled")
    db.commit()
    nba = FakePlayerStats()
    nba.box_scores[(antes.date(), "Charlotte Hornets", "New York Knicks")] = _box(
        antes, "Charlotte Hornets", "New York Knicks",
        (_linea(_ref(), "Nikola Jokić", "home"), _linea(_ref(), "Jalen Brunson", "away")),
    )
    ingest_players(db, nba, AHORA)
    assert set(roster(db, proximo)) == {"nikola jokic", "jalen brunson"}

    def cuota(nombre: str | None, mercado: str, seleccion: str) -> OddsData:
        return OddsData(proximo.provider_ref, mercado, Period.full, seleccion, Decimal("20.5"), "Betano",
                        Decimal("1.85"), AHORA, player_name=nombre)  # fmt: skip

    proveedor = FakeSportsProvider()
    proveedor.odds_data[proximo.provider_ref] = [
        cuota("Nikola Jokic", "basketball.player_points", "over"),
        cuota("Jalen Brunson", "basketball.player_points", "over"),
        cuota("Nadie Conocido", "basketball.player_points", "over"),
    ]
    assert _ingest_odds(db, proveedor, proximo, AHORA) == 2
    db.commit()
    guardadas = db.execute(select(SportsOdds).where(SportsOdds.event_id == proximo.id)).scalars().all()
    assert len(guardadas) == 2 and all(o.player_id is not None for o in guardadas)
    # Otra consulta con la misma cuota no la repite: el jugador es parte de la clave.
    assert _ingest_odds(db, proveedor, proximo, AHORA + timedelta(hours=3)) == 0


def test_el_historial_del_modelo_junta_la_nba_y_la_copa(db: Session) -> None:
    proveedor = f"t{_ref()}"
    nba, copa = _liga(db, "12", proveedor), _liga(db, "422", proveedor)
    assert history_refs(nba) == history_refs(copa) == ("12", "422")
    a, b = _equipo(db, nba, "Boston Celtics"), _equipo(db, nba, "San Antonio Spurs")
    d1, d2 = AHORA - timedelta(days=5), AHORA - timedelta(days=2)
    e1, e2 = _partido(db, nba, a, b, d1), _partido(db, copa, b, a, d2)
    db.commit()
    fake = FakePlayerStats()
    jugador = _ref()
    fake.box_scores[(d1.date(), "Boston Celtics", "San Antonio Spurs")] = _box(d1, "Boston Celtics", "San Antonio Spurs", (_linea(jugador, "Jaylen Brown", "home"),))
    fake.box_scores[(d2.date(), "San Antonio Spurs", "Boston Celtics")] = _box(d2, "San Antonio Spurs", "Boston Celtics", (_linea(jugador, "Jaylen Brown", "away", pts=33),))
    ingest_players(db, fake, AHORA)

    juegos = [g for g in player_games(db, copa, AHORA.date(), 730) if g.event_id in (str(e1.id), str(e2.id))]
    assert [(g.team, g.opponent, g.stats["points"]) for g in juegos] == [
        (str(a.id), str(b.id), 20.0),
        (str(a.id), str(b.id), 33.0),
    ]
    assert {g.competition for g in juegos} == {"12", "422"}


def _cargar(db: Session, comp: SportsCompetition, fake: FakePlayerStats) -> tuple[int, int]:
    faltan = missing_players(db, comp.provider, ("12",), AHORA - timedelta(days=730), AHORA - timedelta(days=7))
    unidos, sueltos, a_medias = load_player_history(db, fake, faltan, AHORA)
    assert a_medias == []
    db.commit()
    return unidos, sueltos


def test_un_partido_que_la_api_nba_no_trae_se_pide_una_vez(db: Session) -> None:
    comp = _liga(db)
    a, b = _equipo(db, comp, "Utah Jazz"), _equipo(db, comp, "Miami Heat")
    ev = _partido(db, comp, a, b, AHORA - timedelta(days=60))
    db.commit()
    assert _cargar(db, comp, FakePlayerStats()) == (0, 1)
    db.refresh(ev)
    assert (ev.players_loaded_at, ev.players_checked_at) == (None, AHORA)
    assert _cargar(db, comp, FakePlayerStats()) == (0, 0)


def test_la_carga_de_temporadas_une_por_fecha_y_apodo(db: Session) -> None:
    comp = _liga(db)
    clippers, hornets = _equipo(db, comp, "Los Angeles Clippers"), _equipo(db, comp, "Charlotte Hornets")
    inicio = datetime(2026, 1, 15, 3, 30, tzinfo=UTC)
    ev = _partido(db, comp, clippers, hornets, inicio)
    db.commit()
    fake = FakePlayerStats()
    box = BoxScore(_ref(), "2025", inicio, "LA Clippers", "Charlotte Hornets",
                   (_linea(_ref(), "James Harden", "home"),), "Clippers", "Hornets")  # fmt: skip
    otro = BoxScore(_ref(), "2025", inicio, "Utah Jazz", "Miami Heat", (_linea(_ref(), "X", "home"),), "Jazz", "Heat")
    fake.seasons[2025] = [box, otro]
    assert _cargar(db, comp, fake) == (1, 0)
    db.refresh(ev)
    assert ev.players_loaded_at is not None
    assert db.scalar(select(SportsPlayerStat.points).where(SportsPlayerStat.event_id == ev.id)) == 20
    # Con su detalle, no se vuelve a pedir.
    assert _cargar(db, comp, fake) == (0, 0)
    assert len(db.execute(select(SportsPlayerStat).where(SportsPlayerStat.event_id == ev.id)).all()) == 1




def test_el_analisis_de_la_copa_usa_los_partidos_de_la_nba(db: Session) -> None:
    from app.core.sports_analysis import Analyzer

    proveedor = f"t{_ref()}"
    nba, copa = _liga(db, "12", proveedor), _liga(db, "422", proveedor)
    a, b = _equipo(db, nba, "Boston Celtics"), _equipo(db, nba, "San Antonio Spurs")
    ev = _partido(db, nba, a, b, AHORA - timedelta(days=3))
    db.commit()
    historial = Analyzer(db, AHORA).history(copa, AHORA.date())
    assert str(ev.id) in {r.event_id for r in historial}


def test_un_traspasado_juega_con_su_equipo_nuevo(db: Session) -> None:
    from app.core.sports_players import event_players

    proveedor = f"t{_ref()}"
    nba = _liga(db, "12", proveedor)
    a, b, c = (_equipo(db, nba, n) for n in ("Dallas Mavericks", "Los Angeles Lakers", "Boston Celtics"))
    viejo = _partido(db, nba, a, c, AHORA - timedelta(days=20))
    nuevo = _partido(db, nba, b, c, AHORA - timedelta(days=5))
    luka = SportsParticipant(sport="basketball", provider="apisports-nba", provider_ref=_ref(), name="Luka Doncic", kind="player")
    db.add(luka)
    db.flush()
    for ev in (viejo, nuevo):
        db.add(SportsPlayerStat(event_id=ev.id, player_id=luka.id, side="home", minutes=Decimal(35), points=30, rebounds=8, assists=9))
    db.commit()
    contra_dallas = _partido(db, nba, a, c, AHORA + timedelta(hours=3))
    contra_lakers = _partido(db, nba, c, b, AHORA + timedelta(hours=3))
    assert event_players(db, contra_dallas) == []
    assert [(p.name, p.side) for p in event_players(db, contra_lakers)] == [("Luka Doncic", "away")]


def test_temporada_de_la_nba_de_una_fecha() -> None:
    from datetime import date

    from app.core.sports_players import nba_season

    # La temporada de la API-NBA es el anio en que empieza (octubre).
    assert [nba_season(d) for d in (date(2024, 12, 12), date(2025, 6, 20), date(2025, 10, 2))] == [2024, 2024, 2025]


def _lado_completo(side: str, n: int = 8, minutos: str = "30") -> tuple[PlayerLine, ...]:
    return tuple(_linea(_ref(), f"Jugador {side} {i}", side, minutos) for i in range(n))


def test_un_detalle_incompleto_no_se_da_por_cargado_hasta_las_24_horas(db: Session) -> None:
    comp = _liga(db)
    local, visita = f"Boston Celtics {_ref()}", f"San Antonio Spurs {_ref()}"
    a, b = _equipo(db, comp, local), _equipo(db, comp, visita)
    inicio = AHORA - timedelta(hours=3)
    ev = _partido(db, comp, a, b, inicio)
    db.commit()
    nba = FakePlayerStats()
    clave = (inicio.date(), local, visita)
    # Solo llego el local: se guarda, pero no se da por cargado (nada se liquida con el).
    nba.box_scores[clave] = _box(inicio, local, visita, _lado_completo("home"))
    ingest_players(db, nba, AHORA)
    db.refresh(ev)
    assert ev.players_loaded_at is None
    assert len(db.execute(select(SportsPlayerStat).where(SportsPlayerStat.event_id == ev.id)).all()) == 8
    # A la hora se vuelve a pedir; a las 24 horas del partido vale lo que haya.
    ingest_players(db, nba, AHORA + timedelta(hours=1))
    db.refresh(ev)
    assert ev.players_loaded_at is None
    ingest_players(db, nba, inicio + timedelta(hours=24))
    db.refresh(ev)
    assert ev.players_loaded_at == inicio + timedelta(hours=24)


def test_un_detalle_completo_se_da_por_cargado_enseguida(db: Session) -> None:
    comp = _liga(db)
    local, visita = f"Miami Heat {_ref()}", f"Orlando Magic {_ref()}"
    a, b = _equipo(db, comp, local), _equipo(db, comp, visita)
    inicio = AHORA - timedelta(hours=3)
    ev = _partido(db, comp, a, b, inicio)
    db.commit()
    nba = FakePlayerStats()
    nba.box_scores[(inicio.date(), local, visita)] = _box(
        inicio, local, visita, _lado_completo("home") + _lado_completo("away")
    )
    ingest_players(db, nba, AHORA)
    db.refresh(ev)
    assert ev.players_loaded_at == AHORA


def test_un_error_inesperado_del_detalle_no_tumba_la_ingesta(db: Session) -> None:
    comp = _liga(db)
    a, b = _equipo(db, comp, f"Utah Jazz {_ref()}"), _equipo(db, comp, f"Denver Nuggets {_ref()}")
    ev = _partido(db, comp, a, b, AHORA - timedelta(hours=30))
    db.commit()

    class Rota(FakePlayerStats):
        def box_score(self, starts_at, home_name, away_name):  # type: ignore[no-untyped-def]
            raise KeyError("id")

    loaded, errors = ingest_players(db, Rota(), AHORA)
    assert errors >= 1
    db.refresh(ev)
    assert ev.players_loaded_at is None


def test_historial_con_dos_partidos_de_los_mismos_equipos_el_mismo_dia_utc(db: Session) -> None:
    comp = _liga(db)
    local, visita = f"Miami Heat {_ref()}", f"Chicago Bulls {_ref()}"
    a, b = _equipo(db, comp, local), _equipo(db, comp, visita)
    temprano = datetime(2026, 2, 1, 1, 0, tzinfo=UTC)
    tarde = datetime(2026, 2, 1, 23, 0, tzinfo=UTC)
    ev1, ev2 = _partido(db, comp, a, b, temprano), _partido(db, comp, a, b, tarde)
    db.commit()
    ref = _ref()
    nba = FakePlayerStats()
    nba.seasons[2025] = [
        _box(temprano, local, visita, (_linea(ref, "Bam Adebayo", "home", pts=10),), season="2025"),
        _box(tarde, local, visita, (_linea(ref, "Bam Adebayo", "home", pts=25),), season="2025"),
    ]
    assert _cargar(db, comp, nba) == (2, 0)
    puntos = lambda ev: db.scalar(select(SportsPlayerStat.points).where(SportsPlayerStat.event_id == ev.id))  # noqa: E731
    assert (puntos(ev1), puntos(ev2)) == (10, 25)
    # Repetir no pide nada.
    assert _cargar(db, comp, nba) == (0, 0)
