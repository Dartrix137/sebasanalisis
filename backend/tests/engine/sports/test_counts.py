"""Conteos por equipo (corners, faltas, tarjetas) con factor del arbitro."""

from __future__ import annotations

import math
from datetime import date, timedelta

import numpy as np
import pytest

from app.engine.sports.evaluate import VOID
from app.engine.sports.markets import Period
from app.engine.sports.models.counts import (
    MAX_COUNT,
    CountModel,
    CountShare,
    LeagueAverageCount,
    StatRow,
    over_under,
)

INICIO = date(2024, 8, 1)
EQUIPOS = ("A", "B", "C", "D", "E", "F")


def _liga(
    *,
    jornadas: int = 30,
    fuerza: dict[str, float] | None = None,
    arbitros: dict[str, float] | None = None,
    semilla: int = 1,
    stat: str = "corners",
    base: float = 5.0,
) -> list[StatRow]:
    """Una liga simulada: cada equipo saca Poisson(base * fuerza) por partido."""
    rng = np.random.default_rng(semilla)
    fuerza = fuerza or {}
    arbitros = arbitros or {}
    nombres = list(arbitros) or [None]
    filas: list[StatRow] = []
    n = 0
    for j in range(jornadas):
        dia = INICIO + timedelta(days=7 * j)
        orden = [str(t) for t in rng.permutation(EQUIPOS)]
        for k in range(0, len(orden), 2):
            local, visita = orden[k], orden[k + 1]
            arbitro = nombres[n % len(nombres)]
            factor = arbitros.get(arbitro, 1.0) if arbitro else 1.0
            h = rng.poisson(base * 1.1 * fuerza.get(local, 1.0) * factor)
            a = rng.poisson(base * fuerza.get(visita, 1.0) * factor)
            filas.append(
                StatRow(
                    event_id=str(n), competition="L", season="2024-2025", date=dia, home=local, away=visita,
                    referee=arbitro, stats={(Period.full, stat): (float(h), float(a))},
                )  # fmt: skip
            )
            n += 1
    return filas


def test_distribucion_suma_1() -> None:
    ajuste = CountModel().fit(_liga(), "corners", Period.full, INICIO + timedelta(days=400))
    dist = ajuste.total_distribution("A", "B", None)
    assert dist is not None
    assert len(dist) == MAX_COUNT + 1
    assert math.isclose(sum(dist), 1.0, abs_tol=1e-9)
    assert all(p >= 0.0 for p in dist)


def test_media_cerca_de_la_simulada() -> None:
    ajuste = CountModel().fit(_liga(jornadas=60), "corners", Period.full, INICIO + timedelta(days=800))
    dist = ajuste.total_distribution("A", "B", None)
    assert dist is not None
    media = sum(k * p for k, p in enumerate(dist))
    assert media == pytest.approx(5.0 * 2.1, rel=0.1)


def test_equipo_fuerte_saca_mas() -> None:
    ajuste = CountModel().fit(_liga(jornadas=60, fuerza={"A": 1.6}), "corners", Period.full, INICIO + timedelta(days=800))
    fuerte = ajuste.total_distribution("A", "B", None)
    normal = ajuste.total_distribution("C", "B", None)
    assert fuerte is not None and normal is not None
    assert sum(k * p for k, p in enumerate(fuerte)) > sum(k * p for k, p in enumerate(normal)) + 1.0


def test_over_under_con_linea_entera_reparte_la_devolucion() -> None:
    dist = [0.1, 0.2, 0.3, 0.4]
    medio = over_under(dist, 1.5)
    assert medio == pytest.approx({"over": 0.7, "under": 0.3})
    entera = over_under(dist, 2.0)
    assert entera == pytest.approx({"over": 0.4, "under": 0.3, VOID: 0.3})
    assert math.isclose(sum(entera.values()), 1.0)


def test_over_under_rechaza_linea_negativa() -> None:
    with pytest.raises(ValueError):
        over_under([0.5, 0.5], -1.0)


def test_arbitro_con_pocos_partidos_se_acerca_a_1() -> None:
    # "Estricto" pita el doble, pero con 2 partidos casi no mueve el factor;
    # con muchos, se acerca a lo que pita.
    filas = _liga(jornadas=60, arbitros={"Estricto": 2.0, "Normal": 1.0, "Otro": 1.0}, stat="fouls", base=11.0)
    estrictos = [f for f in filas if f.referee == "Estricto"]
    pocos = [f for f in filas if f.referee != "Estricto"] + estrictos[:2]
    hasta = INICIO + timedelta(days=800)
    # Lo identificable es el factor relativo a los demas arbitros: el nivel de
    # toda la liga lo absorben los equipos.
    ajuste = CountModel().fit(pocos, "fouls", Period.full, hasta)
    con_pocos = ajuste.referee_factor("Estricto") / ajuste.referee_factor("Normal")
    ajuste = CountModel().fit(filas, "fouls", Period.full, hasta)
    con_muchos = ajuste.referee_factor("Estricto") / ajuste.referee_factor("Normal")
    assert 1.0 < con_pocos < 1.3
    assert con_muchos > 1.6


def test_sin_arbitro_usa_factor_1() -> None:
    filas = _liga(jornadas=60, arbitros={"Estricto": 2.0, "Normal": 1.0}, stat="fouls", base=11.0)
    ajuste = CountModel().fit(filas, "fouls", Period.full, INICIO + timedelta(days=800))
    assert ajuste.referee_factor(None) == 1.0
    assert ajuste.referee_factor("Desconocido") == 1.0
    assert ajuste.total_distribution("A", "B", None) == ajuste.total_distribution("A", "B", "Desconocido")


def test_equipo_desconocido_o_con_pocos_partidos_da_none() -> None:
    ajuste = CountModel().fit(_liga(jornadas=2), "corners", Period.full, INICIO + timedelta(days=400))
    assert ajuste.total_distribution("A", "B", None) is None
    ajuste = CountModel().fit(_liga(), "corners", Period.full, INICIO + timedelta(days=400))
    assert ajuste.total_distribution("A", "Z", None) is None


def test_no_ve_partidos_de_la_fecha_ni_posteriores() -> None:
    filas = _liga(jornadas=30)
    hasta = INICIO + timedelta(days=7 * 15)
    solo_pasado = [f for f in filas if f.date < hasta]
    assert CountModel().fit(filas, "corners", Period.full, hasta) == CountModel().fit(solo_pasado, "corners", Period.full, hasta)


def test_filas_sin_el_dato_no_cuentan() -> None:
    filas = _liga(jornadas=30)
    sin_dato = [
        StatRow(f.event_id + "x", f.competition, f.season, f.date, f.home, f.away, f.referee, {}) for f in filas
    ]
    hasta = INICIO + timedelta(days=400)
    assert CountModel().fit(filas + sin_dato, "corners", Period.full, hasta) == CountModel().fit(
        filas, "corners", Period.full, hasta
    )


def test_linea_base_usa_el_promedio_de_la_liga_para_todos() -> None:
    filas = _liga(jornadas=60, fuerza={"A": 1.6})
    base = LeagueAverageCount().fit(filas, "corners", Period.full, INICIO + timedelta(days=800))
    a = base.total_distribution("A", "B", "X")
    c = base.total_distribution("C", "D", None)
    assert a is not None and a == c
    assert math.isclose(sum(a), 1.0, abs_tol=1e-9)


def test_una_parte_del_partido_escala_la_media_y_conserva_la_dispersion() -> None:
    """Las faltas del primer tiempo: cada falta del partido cae en el con la misma parte.

    Repartir asi una binomial negativa da otra con la media por la parte y la misma
    dispersion: se comprueba contra la distribucion repartida a mano."""
    filas = _liga(stat="fouls", base=11.0, arbitros={"Uno": 1.2, "Dos": 0.8})
    hoy = INICIO + timedelta(days=7 * 30)
    entero = CountModel().fit(filas, "fouls", Period.full, hoy)
    parte = CountShare(share=0.45).fit(filas, "fouls", Period.first_half, hoy)
    medias, reducidas = entero.means("A", "B", "Uno"), parte.means("A", "B", "Uno")
    assert medias is not None and reducidas is not None
    assert reducidas == pytest.approx([0.45 * m for m in medias])
    assert (parte.alpha, parte.known, dict(parte.referees)) == (entero.alpha, entero.known, dict(entero.referees))

    completa = entero.side_distribution("A", "B", "Uno", "home")
    del_tramo = parte.side_distribution("A", "B", "Uno", "home")
    assert completa is not None and del_tramo is not None
    for k in range(12):
        repartida = sum(
            p * math.comb(n, k) * 0.45**k * 0.55 ** (n - k) for n, p in enumerate(completa) if n >= k
        )
        assert del_tramo[k] == pytest.approx(repartida, abs=1e-6)


def test_la_parte_tiene_que_ser_una_fraccion() -> None:
    for share in (0.0, 1.0, -0.2, 1.5):
        with pytest.raises(ValueError, match="parte"):
            CountShare(share=share)
