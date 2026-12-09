"""Puntos del baloncesto: normal bivariada por partido (opcion (a), sin posesiones)."""

from __future__ import annotations

import math
from datetime import date, timedelta

import numpy as np
import pytest
from scipy.stats import norm

from app.engine.sports.evaluate import VOID
from app.engine.sports.markets import Period
from app.engine.sports.models.basketball_points import LeagueAveragePoints, PointsModel
from app.engine.sports.models.counts import StatRow

INICIO = date(2023, 10, 20)
EQUIPOS = tuple("ABCDEFGH")


def _liga(*, localia: float = 3.0, fuerza: dict[str, float] | None = None, jornadas: int = 80, semilla: int = 3) -> list[StatRow]:
    rng = np.random.default_rng(semilla)
    fuerza = fuerza or {}
    filas: list[StatRow] = []
    n = 0
    for j in range(jornadas):
        dia = INICIO + timedelta(days=2 * j)
        orden = [str(t) for t in rng.permutation(EQUIPOS)]
        for k in range(0, len(orden), 2):
            local, visita = orden[k], orden[k + 1]
            comun = rng.normal(0, 6)  # ritmo del partido: mueve a los dos lados
            h = round(110 + localia + fuerza.get(local, 0.0) + comun + rng.normal(0, 9))
            a = round(110 + fuerza.get(visita, 0.0) + comun + rng.normal(0, 9))
            if h == a:
                h += 1  # sin empates en el partido completo
            filas.append(
                StatRow(
                    event_id=str(n), competition="NBA", season="2023-2024", date=dia, home=local, away=visita,
                    referee=None, stats={(Period.full, "points"): (float(h), float(a))},
                )  # fmt: skip
            )
            n += 1
    return filas


HASTA = INICIO + timedelta(days=400)


def test_puntos_total_y_handicap_coherentes() -> None:
    # Equipos iguales: P(local -0.5) es 0.5 mas lo que da la localia.
    sin_localia = PointsModel().fit(_liga(localia=0.0), Period.full, HASTA)
    p = sin_localia.handicap("A", "B", -0.5)
    assert p is not None
    assert p["home"] == pytest.approx(0.5, abs=0.04)

    con_localia = PointsModel().fit(_liga(localia=3.0), Period.full, HASTA)
    p = con_localia.handicap("A", "B", -0.5)
    assert p is not None
    sd = math.sqrt(2 * 9**2)
    assert p["home"] == pytest.approx(norm.cdf(3.0 / sd), abs=0.05)
    assert p["home"] + p["away"] == pytest.approx(1.0)


def test_total_reparte_la_devolucion_en_linea_entera() -> None:
    ajuste = PointsModel().fit(_liga(), Period.full, HASTA)
    medio = ajuste.total("A", "B", 223.5)
    entera = ajuste.total("A", "B", 223.0)
    assert medio is not None and entera is not None
    assert set(medio) == {"over", "under"}
    assert medio["over"] + medio["under"] == pytest.approx(1.0)
    assert set(entera) == {"over", "under", VOID}
    assert sum(entera.values()) == pytest.approx(1.0)
    assert 0.0 < entera[VOID] < 0.05
    # El total esperado esta cerca de 223: las dos opciones cerca de la mitad.
    assert medio["over"] == pytest.approx(0.5, abs=0.12)


def test_covarianza_positiva_por_el_ritmo() -> None:
    ajuste = PointsModel().fit(_liga(), Period.full, HASTA)
    assert ajuste.covariance[0][1] > 10.0  # el ritmo comun da var 36


def test_total_por_equipo_es_de_un_solo_lado() -> None:
    ajuste = PointsModel().fit(_liga(fuerza={"A": 8.0}), Period.full, HASTA)
    local = ajuste.team_total("A", "B", "home", 118.5)
    visita = ajuste.team_total("A", "B", "away", 118.5)
    assert local is not None and visita is not None
    assert set(local) == {"home_over", "home_under"}
    assert set(visita) == {"away_over", "away_under"}
    assert local["home_over"] > visita["away_over"] + 0.2
    with pytest.raises(ValueError):
        ajuste.team_total("A", "B", "both", 118.5)


def test_equipo_fuerte_cubre_mas() -> None:
    ajuste = PointsModel().fit(_liga(fuerza={"A": 10.0}), Period.full, HASTA)
    fuerte = ajuste.handicap("A", "B", -0.5)
    normal = ajuste.handicap("C", "B", -0.5)
    assert fuerte is not None and normal is not None
    assert fuerte["home"] > normal["home"] + 0.15


def test_equipo_desconocido_da_none() -> None:
    ajuste = PointsModel().fit(_liga(), Period.full, HASTA)
    assert ajuste.total("A", "Z", 220.5) is None
    assert PointsModel().fit(_liga(jornadas=2), Period.full, HASTA).total("A", "B", 220.5) is None


def test_no_ve_partidos_de_la_fecha_ni_posteriores() -> None:
    filas = _liga()
    hasta = INICIO + timedelta(days=60)
    assert PointsModel().fit(filas, Period.full, hasta) == PointsModel().fit(
        [f for f in filas if f.date < hasta], Period.full, hasta
    )


def test_linea_base_es_igual_para_todos() -> None:
    base = LeagueAveragePoints().fit(_liga(fuerza={"A": 10.0}), Period.full, HASTA)
    assert base is not None
    assert base.handicap("A", "B", -0.5) == base.handicap("C", "D", -0.5)
    p = base.total("A", "B", 223.5)
    assert p is not None and p["over"] + p["under"] == pytest.approx(1.0)
