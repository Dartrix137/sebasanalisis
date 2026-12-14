"""Los dos comandos del historial: la ingesta, que lo carga solo, y la carga a mano."""

from __future__ import annotations

import logging
from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.sports_history import HISTORY_DAYS, HistoryReport
from app.core.sports_ingest import IngestReport
from app.engine.sports.markets import Sport
from app.sports_data.base import SportsProviderUnavailable


@pytest.fixture
def base(test_database: str) -> Iterator[Any]:
    engine = create_engine(test_database)
    yield engine
    engine.dispose()


@pytest.fixture
def ingesta(base, monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    """`run_sports_ingest` con proveedores de mentira y lo que llamo, en orden."""
    from scripts import run_sports_ingest as cli

    llamadas: list[tuple[str, str]] = []
    proveedores = {s: SimpleNamespace(name=s.value) for s in Sport}
    estado = SimpleNamespace(cli=cli, llamadas=llamadas, historial=[], reventar=False, sin=set())

    def get_provider(sport: Sport) -> Any:
        if sport in estado.sin:
            raise SportsProviderUnavailable("sin llave")
        return proveedores[sport]

    def ingest(_db: Any, provider: Any, sport: Sport, *_a: Any) -> IngestReport:
        llamadas.append(("ingesta", sport.value))
        return IngestReport()

    def historial(_db: Any, provider: Any, sport: Sport, _now: Any, tope: int, players: Any = None) -> HistoryReport:
        assert provider is proveedores[sport]  # la misma instancia: ya sabe cuantas consultas quedan
        llamadas.append(("historial", sport.value))
        estado.historial.append((sport, tope, players))
        if estado.reventar:
            raise RuntimeError("base caida")
        return HistoryReport(events=3)

    monkeypatch.setattr(cli, "engine", base)
    monkeypatch.setattr(cli, "SessionLocal", sessionmaker(bind=base))
    monkeypatch.setattr(cli, "get_provider", get_provider)
    monkeypatch.setattr(cli, "get_player_stats_provider", lambda: "jugadores")
    monkeypatch.setattr(cli, "ingest", ingest)
    monkeypatch.setattr(cli, "ingest_players", lambda *_a: (0, 0))
    monkeypatch.setattr(cli, "load_pending_history", historial)
    return estado


def test_la_ingesta_de_todos_los_deportes_va_antes_que_el_historial(ingesta: SimpleNamespace) -> None:
    assert ingesta.cli.main([]) == 0
    assert ingesta.llamadas == [
        *(("ingesta", s.value) for s in Sport),
        ("historial", "football"),
        ("historial", "basketball"),
    ]
    assert ingesta.historial == [(Sport.football, 3000, None), (Sport.basketball, 3000, "jugadores")]


def test_un_fallo_del_historial_se_avisa_y_no_para_el_otro_deporte(ingesta: SimpleNamespace) -> None:
    ingesta.reventar = True
    assert ingesta.cli.main([]) == 1
    assert len(ingesta.historial) == 2


def test_sin_proveedor_de_un_deporte_no_hay_historial_de_ese_deporte(ingesta: SimpleNamespace) -> None:
    ingesta.sin = {Sport.football}
    assert ingesta.cli.main([]) == 0
    assert [h[0] for h in ingesta.historial] == [Sport.basketball]


def test_la_carga_a_mano_trae_las_ligas_y_avisa_si_la_freno_la_reserva(
    base, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    from scripts import load_sports_history as cli

    proveedor = SimpleNamespace(name="x", history_listing=None)
    visto: list[Any] = []
    monkeypatch.setattr(cli, "engine", base)
    monkeypatch.setattr(cli, "SessionLocal", sessionmaker(bind=base))
    monkeypatch.setattr(cli, "get_provider", lambda _s: proveedor)
    monkeypatch.setattr(cli, "sync_competitions", lambda _db, p, s: visto.append(("ligas", s)) or 4)

    def load_leagues(_db: Any, p: Any, sport: Sport, days: int, _now: Any, players: Any = None) -> HistoryReport:
        visto.append((sport, days, players))
        return HistoryReport(events=10, stopped="reserve")

    monkeypatch.setattr(cli, "load_leagues", load_leagues)
    with caplog.at_level(logging.INFO):
        assert cli.main(["football"]) == 0
    assert visto == [("ligas", Sport.football), (Sport.football, HISTORY_DAYS, None)]
    assert "sigue sola" in caplog.text
