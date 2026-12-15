"""Carga del historial de un deporte (Fase 6; tenis, decidido por el usuario el 2026-12-10)."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import func, select

from app.core.config import get_settings
from app.core.sports_history import load_history
from app.core.sports_ingest import ingest
from app.engine.sports.markets import Period, Sport
from app.models import SportsCompetition, SportsEvent, SportsEventStat
from app.sports_data.base import CompetitionData, EventData, StatData
from app.sports_data.fake import FakeSportsProvider

AHORA = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)


class ConHistorial(FakeSportsProvider):
    def __init__(self) -> None:
        super().__init__(name=f"fake-{uuid.uuid4().hex[:8]}")
        self.pasados: list[EventData] = []
        self.pedido: tuple[date, date] | None = None
        self.ligas: frozenset[str] | None = None

    def competitions(self, sport: Sport) -> list[CompetitionData]:
        return [CompetitionData(Sport.tennis, "ATP", "ATP", None, "2026", has_statistics=True)]

    def history(self, start: date, end: date, leagues: frozenset[str] | None = None) -> Iterator[EventData]:
        self.pedido = (start, end)
        self.ligas = leagues
        yield from self.pasados


def _jugado(ref: str, local: str, visita: str, dias: int, **kw: object) -> EventData:
    base: dict[str, object] = dict(
        provider_ref=ref, competition_ref="ATP", season="2026", starts_at=AHORA - timedelta(days=dias),
        status="finished", home_ref=local, home_name=local, away_ref=visita, away_name=visita,
        surface="Clay", best_of=3, home_score=2, away_score=0, periods_json={"sets": [[6, 3], [6, 4]]},
        stats=(StatData("home", Period.full, "service_points_won", Decimal(40)),
               StatData("away", Period.full, "service_points_won", Decimal(30))),
    )  # fmt: skip
    base.update(kw)
    return EventData(**base)  # type: ignore[arg-type]


def _eventos(db, p: ConHistorial) -> list[SportsEvent]:
    return list(
        db.execute(
            select(SportsEvent)
            .join(SportsCompetition, SportsCompetition.id == SportsEvent.competition_id)
            .where(SportsCompetition.provider == p.name)
        ).scalars()
    )


def test_carga_los_partidos_con_su_saque_y_crea_la_liga_apagada(db) -> None:
    p = ConHistorial()
    p.pasados = [_jugado("h1", "a", "b", 30), _jugado("h2", "a", "c", 20)]
    informe = load_history(db, p, Sport.tennis, date(2026, 9, 12), date(2026, 12, 9), AHORA)
    assert p.pedido == (date(2026, 9, 12), date(2026, 12, 9))
    assert (informe.events, informe.errors) == (2, 0)
    eventos = _eventos(db, p)
    assert sorted(e.provider_ref for e in eventos) == ["h1", "h2"]
    liga = db.get(SportsCompetition, eventos[0].competition_id)
    assert (liga.provider_ref, liga.season, liga.enabled) == ("ATP", "2026", False)
    stats = db.execute(
        select(func.count()).select_from(SportsEventStat).where(SportsEventStat.event_id.in_([e.id for e in eventos]))
    ).scalar_one()
    assert stats == 4


def test_cargar_dos_veces_no_duplica(db) -> None:
    p = ConHistorial()
    p.pasados = [_jugado("h1", "a", "b", 30)]
    load_history(db, p, Sport.tennis, date(2026, 9, 12), date(2026, 12, 9), AHORA)
    load_history(db, p, Sport.tennis, date(2026, 9, 12), date(2026, 12, 9), AHORA)
    assert len(_eventos(db, p)) == 1


def test_un_partido_ya_guardado_se_alinea_y_uno_que_no_cuadra_no_tumba_la_carga(db) -> None:
    p = ConHistorial()
    # La ingesta ya lo vio programado, con "b" como local.
    p.events["h1"] = _jugado("h1", "b", "a", 2, status="scheduled", home_score=None, away_score=None,
                             periods_json=None, stats=())  # fmt: skip
    liga = SportsCompetition(sport="tennis", provider=p.name, provider_ref="ATP", name="ATP", country=None,
                             season="2026", enabled=True)  # fmt: skip
    db.add(liga)
    db.commit()
    ingest(db, p, Sport.tennis, AHORA - timedelta(days=2, hours=1))
    # El historial lo trae con el ganador "a" como jugador 1; y otro partido con otros jugadores.
    p.events["h3"] = _jugado("h3", "x", "y", 2, status="scheduled", home_score=None, away_score=None,
                             periods_json=None, stats=())  # fmt: skip
    p.events["h5"] = _jugado("h5", "w", "y", 2)
    ingest(db, p, Sport.tennis, AHORA - timedelta(days=2, hours=1))
    p.pasados = [
        _jugado("h1", "a", "b", 2), _jugado("h3", "x", "z", 2), _jugado("h4", "a", "c", 3),
        _jugado("h5", "w", "z", 2),
    ]  # fmt: skip
    informe = load_history(db, p, Sport.tennis, date(2026, 9, 12), date(2026, 12, 9), AHORA)
    # h5 ya estaba terminado con otros jugadores: no se pisa.
    assert (informe.events, informe.errors) == (3, 1)
    h1 = next(e for e in _eventos(db, p) if e.provider_ref == "h1")
    assert (h1.status, h1.home_score, h1.away_score, h1.periods_json) == (
        "finished", 0, 2, {"sets": [[3, 6], [4, 6]]},
    )
    # h3 seguia por jugar y llega con otro jugador: el nuestro se cancela y el nuevo se guarda.
    h3 = [e for e in _eventos(db, p) if e.provider_ref.startswith("h3")]
    assert sorted((e.provider_ref == "h3", e.status) for e in h3) == [(False, "cancelled"), (True, "finished")]


def test_lo_cargado_no_se_vuelve_a_pedir_en_la_ingesta(db) -> None:
    p = ConHistorial()
    llamadas: list[str] = []
    original = p.result
    p.result = lambda ref: (llamadas.append(ref), original(ref))[1]  # type: ignore[method-assign]
    p.fixtures = lambda day: []  # type: ignore[method-assign]
    liga = SportsCompetition(sport="tennis", provider=p.name, provider_ref="ATP", name="ATP", country=None,
                             season="2026", enabled=True)  # fmt: skip
    db.add(liga)
    db.commit()
    # Dos partidos de hace dos dias, uno sin estadisticas.
    p.pasados = [_jugado("h1", "a", "b", 2), _jugado("h2", "a", "c", 2, stats=())]
    load_history(db, p, Sport.tennis, date(2026, 9, 12), date(2026, 12, 9), AHORA)
    ingest(db, p, Sport.tennis, AHORA)
    assert llamadas == []


def test_al_proveedor_le_pasa_las_ligas_elegidas(db) -> None:
    # El baloncesto trae el historial por liga y temporada: solo de las ligas
    # con alguna temporada encendida, de este deporte y este proveedor.
    p = ConHistorial()
    db.add_all([
        SportsCompetition(sport="tennis", provider=p.name, provider_ref="ATP", name="ATP", season="2027", enabled=True),
        SportsCompetition(sport="tennis", provider=p.name, provider_ref="WTA", name="WTA", season="2026", enabled=False),
        SportsCompetition(sport="football", provider=p.name, provider_ref="39", name="Liga", season="2026", enabled=True),
    ])  # fmt: skip
    db.commit()
    load_history(db, p, Sport.tennis, date(2026, 9, 12), date(2026, 12, 9), AHORA)
    assert p.ligas == frozenset({"ATP"})


# --------------------------------------------------------------------------
# El comando
# --------------------------------------------------------------------------


@pytest.mark.parametrize(("deporte", "maximo"), [("tennis", 89), ("basketball", 730), ("football", 730)])
def test_el_comando_acepta_hasta_el_maximo_de_dias_de_cada_deporte(
    monkeypatch: pytest.MonkeyPatch, deporte: str, maximo: int
) -> None:
    from scripts import load_sports_history as cli

    monkeypatch.setenv("SPORTS_PROVIDER", "none")
    get_settings.cache_clear()
    try:
        with pytest.raises(SystemExit):
            cli.main([deporte, "--days", str(maximo + 1)])
        # Dentro del maximo pasa a buscar el proveedor (aqui no hay: sale con 1).
        assert cli.main([deporte, "--days", str(maximo)]) == 1
    finally:
        get_settings.cache_clear()


def test_una_temporada_pasada_que_trae_el_historial_entra_apagada(db) -> None:
    # La liga esta elegida en su temporada en curso; la pasada solo aporta historial.
    p = ConHistorial()
    db.add(SportsCompetition(sport="tennis", provider=p.name, provider_ref="ATP", name="ATP", season="2027", enabled=True))
    db.commit()
    p.pasados = [_jugado("h1", "a", "b", 30, season="2025")]
    load_history(db, p, Sport.tennis, date(2026, 9, 12), date(2026, 12, 9), AHORA)
    pasada = db.execute(
        select(SportsCompetition).where(SportsCompetition.provider == p.name, SportsCompetition.season == "2025")
    ).scalar_one()
    assert pasada.enabled is False
    assert len(_eventos(db, p)) == 1
