"""Caminata walk-forward de un mercado para el tramo A."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, timedelta

import pytest

from app.engine.sports.markets import Period
from app.engine.sports.models.counts import StatRow
from app.engine.sports.walk_forward_market import (
    MarketObservation,
    Predictor,
    holdout_seasons_by_competition,
    main_line,
    walk_forward_market,
)

INICIO = date(2020, 8, 1)


def _filas() -> list[StatRow]:
    filas: list[StatRow] = []
    for s, anio in enumerate(range(2020, 2024)):
        for semana in range(20):
            dia = date(anio, 8, 1) + timedelta(days=7 * semana)
            for comp in ("L1", "L2"):
                filas.append(
                    StatRow(
                        event_id=f"{comp}-{s}-{semana}", competition=comp, season=f"{anio}-{anio + 1}", date=dia,
                        home="A", away="B", referee=None, stats={(Period.full, "corners"): (5.0, 4.0)},
                    )  # fmt: skip
                )
    return filas


def test_las_dos_ultimas_temporadas_de_cada_liga_son_de_prueba() -> None:
    assert holdout_seasons_by_competition(_filas()) == {
        "L1": ("2022-2023", "2023-2024"),
        "L2": ("2022-2023", "2023-2024"),
    }


def test_main_line_es_la_mediana_al_medio_punto() -> None:
    assert main_line([9, 10, 11]) == 10.5
    assert main_line([9.0, 10.0]) == 9.5
    assert main_line([-2.0, -1.0, 0.5]) == -0.5
    with pytest.raises(ValueError):
        main_line([])


def test_el_ajuste_solo_ve_el_pasado_de_su_liga_y_se_rehace_cada_semana() -> None:
    filas = _filas()
    vistos: list[tuple[date, int, set[str]]] = []

    def ajustar(pasado: Sequence[StatRow], hasta: date) -> Predictor:
        assert all(f.date < hasta for f in pasado)
        vistos.append((hasta, len(pasado), {f.competition for f in pasado}))

        def predecir(fila: StatRow) -> MarketObservation | None:
            assert fila.date >= hasta
            return MarketObservation(
                event_id=fila.event_id, date=fila.date, competition=fila.competition, line=8.5,
                outcome="over", model={"over": 0.6, "under": 0.4}, baseline={"over": 0.5, "under": 0.5},
            )  # fmt: skip

        return predecir

    obs = walk_forward_market(filas, holdout_seasons_by_competition(filas), ajustar, refit_days=7)
    # 2 ligas x 2 temporadas de prueba x 20 semanas.
    assert len(obs) == 80
    assert all(len(ligas) == 1 for _, _, ligas in vistos)
    # Semanal: un ajuste por semana con partidos, por liga.
    assert len(vistos) == 80
    assert [o.date for o in obs if o.competition == "L1"] == sorted(o.date for o in obs if o.competition == "L1")


def test_lo_que_no_se_puede_estimar_se_salta() -> None:
    filas = _filas()

    def ajustar(pasado: Sequence[StatRow], hasta: date) -> Predictor:
        return lambda fila: None

    assert walk_forward_market(filas, holdout_seasons_by_competition(filas), ajustar) == []


def test_observacion_valida_que_salio_una_opcion_estimada() -> None:
    with pytest.raises(ValueError):
        MarketObservation(
            event_id="x", date=INICIO, competition="L", line=8.5, outcome="void",
            model={"over": 0.6, "under": 0.4}, baseline={"over": 0.5, "under": 0.5},
        )  # fmt: skip
    with pytest.raises(ValueError):
        MarketObservation(
            event_id="x", date=INICIO, competition="L", line=8.5, outcome="over",
            model={"over": 0.6, "under": 0.4}, baseline={"over": 1.0},
        )  # fmt: skip
