"""La foto de cada partido antes de empezar (correcciones del cliente, bloque A, entrega 3).
Dias de septiembre de 2031."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.core import sports_snapshots
from app.core.sports_analysis import MARGIN_METHOD, Analyzed
from app.core.sports_snapshots import capture, main_lines
from app.engine.sports.evaluate import BandThresholds, evaluate_selection
from app.engine.sports.markets import Period, Sport
from app.engine.sports.recommendation import Policy
from app.models import SportsMarketSnapshot, SportsRecommendation
from tests.api.deportes_util import Liga, LigaNba


def _ahora(dia: int) -> datetime:
    return datetime(2031, 9, dia, 17, 0, tzinfo=UTC)


def _fotos(db, ev) -> list[SportsMarketSnapshot]:
    db.expire_all()
    return list(
        db.scalars(
            select(SportsMarketSnapshot)
            .where(SportsMarketSnapshot.event_id == ev.id)
            .order_by(SportsMarketSnapshot.market_key, SportsMarketSnapshot.selection)
        )
    )


def _opciones(market_key: str, line: float | None, probs: dict[str, float], odds: dict[str, float]) -> list[Analyzed]:
    return [
        Analyzed(
            evaluate_selection(
                probs, odds, s, Policy(0.05, MARGIN_METHOD, 2.5), BandThresholds(),
                market_key=market_key, period=Period.full,
                line=-line if line is not None and s == "away" else line,
            ),
            None, 1,
        )
        for s in odds
    ]  # fmt: skip


def test_la_linea_es_la_de_cuotas_mas_parejas_y_no_la_que_prefiere_el_modelo() -> None:
    parejas = _opciones("football.corners", 9.5, {"over": 0.5, "under": 0.5}, {"over": 1.9, "under": 1.95})
    # Aqui el modelo se separa mucho mas de la cuota.
    llamativas = _opciones("football.corners", 8.5, {"over": 0.95, "under": 0.05}, {"over": 1.5, "under": 2.5})
    assert main_lines([*llamativas, *parejas]) == parejas


def test_la_devolucion_que_estima_el_modelo_no_decide_la_linea() -> None:
    entera = _opciones(
        "football.corners", 10.0, {"over": 0.1, "under": 0.1, "void": 0.8}, {"over": 1.7, "under": 2.1}
    )
    parejas = _opciones("football.corners", 9.5, {"over": 0.5, "under": 0.5}, {"over": 1.9, "under": 1.95})
    assert main_lines([*entera, *parejas]) == parejas


def test_sin_las_cuotas_de_todas_las_opciones_no_hay_linea() -> None:
    assert main_lines(_opciones("football.corners", 9.5, {"over": 0.5, "under": 0.5}, {"over": 1.9})) == []


def test_las_dos_puntas_de_un_handicap_van_juntas() -> None:
    probs = {"home": 0.5, "away": 0.5}
    a = _opciones("basketball.handicap", -3.5, probs, {"home": 1.9, "away": 1.9})
    b = _opciones("basketball.handicap", 3.5, probs, {"home": 1.3, "away": 3.4})
    assert main_lines([*b, *a]) == a


def test_guarda_lo_que_no_se_recomendo_y_queda_la_ultima(db) -> None:
    ahora = _ahora(1)
    liga = Liga(db, ahora)
    ev = liga.partido(ahora + timedelta(minutes=40))
    lejos = liga.partido(ahora + timedelta(minutes=46), "C", "D")
    empezado = liga.partido(ahora, "E", "F")
    for partido in (ev, lejos, empezado):
        liga.cuotas(partido, {"over": 1.9, "under": 1.9}, cuando=ahora - timedelta(hours=1), visto=ahora - timedelta(hours=1))
    liga.cuotas(ev, {"over": 1.2, "under": 4.0}, line="7.5", cuando=ahora - timedelta(hours=1), visto=ahora - timedelta(hours=1))
    assert capture(db, Sport.football, liga.comp.provider, ahora) == (1, 0)
    mas, menos = _fotos(db, ev)
    assert (mas.selection, menos.selection) == ("over", "under")
    assert float(mas.line) == float(menos.line) == 9.5
    assert mas.market_probability == pytest.approx(0.5)
    assert mas.model_probability + menos.model_probability == pytest.approx(1)
    assert (float(mas.odds), mas.model_version, mas.captured_at) == (1.9, liga.version, ahora)
    assert _fotos(db, lejos) == _fotos(db, empezado) == []
    assert db.scalar(select(SportsRecommendation).where(SportsRecommendation.event_id == ev.id)) is None

    # La corrida siguiente, con otras cuotas, la reemplaza.
    luego = ahora + timedelta(minutes=15)
    liga.cuotas(ev, {"over": 1.8, "under": 2.0}, cuando=luego, visto=luego)
    assert capture(db, Sport.football, liga.comp.provider, luego)[0] == 2  # ahora entra tambien `lejos`
    assert [(float(f.odds), f.captured_at) for f in _fotos(db, ev)] == [(1.8, luego), (2.0, luego)]


def test_sin_cuotas_vigentes_sigue_la_foto_anterior(db) -> None:
    ahora = _ahora(2)
    liga = Liga(db, ahora)
    ev = liga.partido(ahora + timedelta(minutes=40))
    visto = ahora - timedelta(hours=5, minutes=50)
    liga.cuotas(ev, {"over": 1.9, "under": 1.9}, cuando=visto, visto=visto)
    assert capture(db, Sport.football, liga.comp.provider, ahora) == (1, 0)
    assert capture(db, Sport.football, liga.comp.provider, ahora + timedelta(minutes=15)) == (0, 0)
    assert [f.captured_at for f in _fotos(db, ev)] == [ahora, ahora]


def test_un_mercado_apagado_o_sin_historial_no_entra(db) -> None:
    ahora = _ahora(3)
    liga = Liga(db, ahora)
    ev = liga.partido(ahora + timedelta(minutes=20))
    # Los goles de esta liga no llegan a su minimo de historial.
    liga.cuotas(ev, {"over": 1.9, "under": 1.9}, market="football.goals", line="2.5", cuando=ahora)
    liga.cuotas(ev, {"over": 1.9, "under": 1.9}, cuando=ahora)
    liga.ajuste.enabled = False
    db.commit()
    assert capture(db, Sport.football, liga.comp.provider, ahora) == (0, 0)
    assert _fotos(db, ev) == []


def test_un_partido_que_falla_no_deja_sin_foto_a_los_demas(db, monkeypatch) -> None:
    ahora = _ahora(4)
    liga = Liga(db, ahora)
    malo = liga.partido(ahora + timedelta(minutes=10))
    bueno = liga.partido(ahora + timedelta(minutes=20), "C", "D")
    malo_id = malo.id
    for ev in (malo, bueno):
        liga.cuotas(ev, {"over": 1.9, "under": 1.9}, cuando=ahora)
    original = sports_snapshots.Analyzer.analyze

    def analyze(self, event, comp):
        if event.id == malo_id:
            raise RuntimeError("dato raro")
        return original(self, event, comp)

    monkeypatch.setattr(sports_snapshots.Analyzer, "analyze", analyze)
    assert capture(db, Sport.football, liga.comp.provider, ahora) == (1, 1)
    assert len(_fotos(db, bueno)) == 2


def test_un_mercado_de_jugador_guarda_una_linea_por_jugador(db) -> None:
    ahora = _ahora(5)
    nba = LigaNba(db, ahora)
    ev = nba.partido(ahora + timedelta(minutes=30))
    for jugador in ("Jaylen Brown", "Victor Wembanyama"):
        nba.cuotas(ev, jugador, {"over": 1.9, "under": 1.9}, cuando=ahora)
        nba.cuotas(ev, jugador, {"over": 1.4, "under": 2.9}, line="19.5", cuando=ahora)
    assert capture(db, Sport.basketball, nba.comp.provider, ahora) == (1, 0)
    fotos = _fotos(db, ev)
    assert {(f.player_id, f.selection, float(f.line)) for f in fotos} == {
        (p.id, s, 24.5) for p in nba.jugadores.values() for s in ("over", "under")
    }
    assert isinstance(fotos[0].player_id, uuid.UUID)
