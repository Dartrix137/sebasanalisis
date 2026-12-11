"""Tests del modelo de los mercados de jugador de la NBA (pedido del 2026-12-11).

Lo que importa:

- la media sale de los minutos proyectados por el ritmo por minuto reciente
  (ultimos 5, 10 y 20 partidos) y por el rival;
- las combinaciones se estiman como un solo dato (la dispersion del combo, con
  la correlacion entre sus partes), nunca sumando probabilidades sueltas;
- con participacion o minutos inciertos no hay estimacion ("minutos");
- nunca mira un partido del dia que estima ni posterior.
"""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from app.engine.sports.evaluate import VOID
from app.engine.sports.models.basketball_players import (
    MISSING_MINUTES,
    MISSING_PLAYER,
    PlayerGame,
    PlayerPropModel,
    PlayerSeasonAverage,
)

PTS = ("points",)
INICIO = date(2026, 10, 20)
AS_OF = date(2026, 12, 20)


def _partidos(
    jugador: str = "p1",
    equipo: str = "A",
    rivales: tuple[str, ...] = ("B", "C", "D"),
    n: int = 30,
    minutos: float | list[float] = 30.0,
    puntos: float | list[float] = 30.0,
    rebotes: float | list[float] = 8.0,
    asistencias: float = 4.0,
    temporada: str = "2026",
    inicio: date = INICIO,
) -> list[PlayerGame]:
    out = []
    for i in range(n):
        m = minutos[i] if isinstance(minutos, list) else minutos
        p = puntos[i] if isinstance(puntos, list) else puntos
        r = rebotes[i] if isinstance(rebotes, list) else rebotes
        out.append(
            PlayerGame(
                event_id=f"{equipo}-{i}",
                competition="12",
                season=temporada,
                date=inicio + timedelta(days=2 * i),
                player=jugador,
                team=equipo,
                opponent=rivales[i % len(rivales)],
                minutes=m,
                stats={"points": p, "rebounds": r, "assists": asistencias},
            )
        )
    return out


def _rival(equipo: str, n: int = 30, puntos_por_minuto: float = 1.0) -> list[PlayerGame]:
    """Lo que le hacen a `equipo`: un jugador rival por partido, 40 minutos."""
    return [
        PlayerGame(
            event_id=f"vs-{equipo}-{i}",
            competition="12",
            season="2026",
            date=INICIO + timedelta(days=2 * i + 1),
            player=f"r-{equipo}",
            team=f"X{i % 3}",
            opponent=equipo,
            minutes=40.0,
            stats={"points": 40.0 * puntos_por_minuto, "rebounds": 10.0, "assists": 5.0},
        )
        for i in range(n)
    ]


def test_la_media_es_minutos_por_ritmo() -> None:
    fitted = PlayerPropModel().fit(_partidos(), PTS, AS_OF)
    proj, missing = fitted.projection("p1", "A", "B")
    assert missing is None and proj is not None
    assert proj.minutes == pytest.approx(30.0)
    assert proj.mean == pytest.approx(30.0, rel=0.02)


def test_el_ritmo_reciente_pesa_mas_que_el_viejo() -> None:
    puntos = [20.0] * 20 + [40.0] * 10
    fitted = PlayerPropModel().fit(_partidos(puntos=puntos), PTS, AS_OF)
    proj, _ = fitted.projection("p1", "A", "B")
    assert proj is not None
    promedio = sum(puntos) / len(puntos)
    assert proj.mean > promedio + 5


def test_un_rival_que_concede_mas_sube_la_media() -> None:
    base = _partidos() + _partidos(jugador="q", equipo="Z", rivales=("A",))
    flojo = base + _rival("B", puntos_por_minuto=1.5) + _rival("C", puntos_por_minuto=1.0)
    fitted = PlayerPropModel().fit(flojo, PTS, AS_OF)
    contra_b, _ = fitted.projection("p1", "A", "B")
    contra_c, _ = fitted.projection("p1", "C", "A")
    assert contra_b is not None and contra_c is not None
    assert contra_b.mean > contra_c.mean


def test_mas_y_menos_suman_uno_y_linea_entera_trae_devolucion() -> None:
    fitted = PlayerPropModel().fit(_partidos(), PTS, AS_OF)
    probs, missing = fitted.estimate("p1", "A", "B", 29.5)
    assert missing is None and probs is not None
    assert set(probs) == {"over", "under"}
    assert sum(probs.values()) == pytest.approx(1.0)
    assert 0.35 < probs["over"] < 0.65
    entera, _ = fitted.estimate("p1", "A", "B", 30)
    assert entera is not None and entera[VOID] > 0


def test_la_combinacion_usa_la_dispersion_del_combo() -> None:
    # Puntos y rebotes se compensan: la suma es casi fija aunque cada uno varie.
    puntos = [10.0, 40.0] * 15
    rebotes = [30.0, 0.0] * 15
    datos = _partidos(puntos=puntos, rebotes=rebotes)
    solo = PlayerPropModel().fit(datos, PTS, AS_OF)
    combo = PlayerPropModel().fit(datos, ("points", "rebounds"), AS_OF)
    assert combo.alpha < solo.alpha
    probs, _ = combo.estimate("p1", "A", "B", 45.5)
    assert probs is not None and probs["over"] < 0.25


def test_pocos_partidos_o_fuera_del_partido_es_jugador() -> None:
    fitted = PlayerPropModel().fit(_partidos(n=6), PTS, AS_OF)
    assert fitted.projection("p1", "A", "B") == (None, MISSING_PLAYER)
    fitted = PlayerPropModel().fit(_partidos(), PTS, AS_OF)
    assert fitted.projection("p1", "B", "C") == (None, MISSING_PLAYER)
    assert fitted.projection("nadie", "A", "B") == (None, MISSING_PLAYER)


def test_si_falto_al_ultimo_partido_del_equipo_son_minutos() -> None:
    datos = _partidos() + _partidos(jugador="p2", n=31)
    fitted = PlayerPropModel().fit(datos, PTS, AS_OF)
    assert fitted.projection("p1", "A", "B") == (None, MISSING_MINUTES)


def test_minutos_inestables_o_pocos_son_minutos() -> None:
    inestables = [10.0, 40.0] * 15
    fitted = PlayerPropModel().fit(_partidos(minutos=inestables), PTS, AS_OF)
    assert fitted.projection("p1", "A", "B") == (None, MISSING_MINUTES)
    fitted = PlayerPropModel().fit(_partidos(minutos=8.0, puntos=4.0), PTS, AS_OF)
    assert fitted.projection("p1", "A", "B") == (None, MISSING_MINUTES)


def test_mucho_tiempo_sin_jugar_son_minutos() -> None:
    fitted = PlayerPropModel().fit(_partidos(), PTS, AS_OF + timedelta(days=40))
    assert fitted.projection("p1", "A", "B") == (None, MISSING_MINUTES)


def test_no_mira_el_dia_que_estima_ni_despues() -> None:
    datos = _partidos(n=30)
    corte = datos[20].date
    a = PlayerPropModel().fit(datos, PTS, corte)
    b = PlayerPropModel().fit(datos[:20], PTS, corte)
    assert a.projection("p1", "A", "B") == b.projection("p1", "A", "B")


def test_la_linea_base_es_el_promedio_de_la_temporada() -> None:
    viejos = _partidos(puntos=10.0, temporada="2025", inicio=INICIO - timedelta(days=200))
    datos = viejos + _partidos(puntos=[20.0] * 20 + [40.0] * 10)
    base = PlayerSeasonAverage().fit(datos, PTS, AS_OF)
    probs, missing = base.estimate("p1", "2026", 26.5)
    assert missing is None and probs is not None
    assert base.season_mean("p1", "2026") == pytest.approx((20 * 20 + 40 * 10) / 30)
    assert base.estimate("p1", "2027", 26.5) == (None, MISSING_PLAYER)


def test_los_valores_de_la_temporada_para_la_linea() -> None:
    datos = _partidos(puntos=[10.0, 20.0, 30.0] * 10)
    base = PlayerSeasonAverage().fit(datos, PTS, AS_OF)
    assert sorted(base.season_values("p1", "2026"))[:3] == [10.0, 10.0, 10.0]
    assert len(base.season_values("p1", "2026")) == 30
