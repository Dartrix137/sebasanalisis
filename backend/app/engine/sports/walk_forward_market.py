"""Caminata walk-forward de un mercado para el tramo A (§8.5, criterio alterno).

Lo que fija el tramo A, n.º 1: la misma particion por temporada y el mismo
ajuste walk-forward que el backtest con cuotas. Por liga, las dos ultimas
temporadas son de prueba (`N_TEST_SEASONS`); el modelo y la linea base se
ajustan con lo anterior a la fecha y se rehacen cada `refit_days` dias. Cada
ajuste ve solo los partidos de su liga, estrictamente anteriores a la fecha de
corte, y estima los partidos de los dias siguientes hasta el proximo ajuste.

Sin cuotas historicas no hay linea de la casa: la linea de cada partido la fija
`main_line` antes de ver ningun resultado de prueba, con la mediana del
historial de la liga hasta la fecha al medio punto. Es la misma para el modelo
y para la linea base, y siempre de medio punto, sin devolucion.

Puro: sin DB ni red. `scripts/backtest_sports.py` arma las filas y escribe el
CSV que lee el subcomando `market`.
"""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from statistics import median

from app.engine.sports.backtest import DEFAULT_REFIT_DAYS, N_TEST_SEASONS
from app.engine.sports.models.counts import StatRow


@dataclass(frozen=True)
class MarketObservation:
    """Un partido de prueba con las dos estimaciones sobre las mismas opciones."""

    event_id: str
    date: date
    competition: str
    line: float | None
    outcome: str
    model: Mapping[str, float]
    baseline: Mapping[str, float]

    def __post_init__(self) -> None:
        if set(self.model) != set(self.baseline):
            raise ValueError("el modelo y la linea base tienen que cubrir las mismas opciones")
        if self.outcome not in self.model:
            raise ValueError(f"salio {self.outcome!r}, que no es una opcion estimada")


#: Lo que devuelve un ajuste: estima un partido de prueba, o None si no puede.
Predictor = Callable[[StatRow], MarketObservation | None]
Fit = Callable[[Sequence[StatRow], date], Predictor]


def main_line(values: Sequence[float]) -> float:
    """La linea principal: `floor(mediana) + 0.5` (10 y 10,4 -> 10,5; 9,5 -> 9,5)."""
    if not values:
        raise ValueError("sin historial no hay linea")
    return math.floor(median(values)) + 0.5


def holdout_seasons_by_competition(rows: Sequence[StatRow], n: int = N_TEST_SEASONS) -> dict[str, tuple[str, ...]]:
    seasons: dict[str, set[str]] = defaultdict(set)
    for r in rows:
        seasons[r.competition].add(r.season)
    return {comp: tuple(sorted(s)[-n:]) for comp, s in sorted(seasons.items()) if len(s) > n}


def walk_forward_market(
    rows: Sequence[StatRow],
    test_seasons: Mapping[str, Sequence[str]],
    fit: Fit,
    refit_days: int = DEFAULT_REFIT_DAYS,
) -> list[MarketObservation]:
    out: list[MarketObservation] = []
    by_competition: dict[str, list[StatRow]] = defaultdict(list)
    for r in rows:
        by_competition[r.competition].append(r)
    for competition, seasons in sorted(test_seasons.items()):
        history = sorted(by_competition.get(competition, []), key=lambda r: (r.date, r.event_id))
        test = [r for r in history if r.season in seasons]
        i = 0
        while i < len(test):
            as_of = test[i].date
            until = as_of + timedelta(days=refit_days)
            predictor = fit([r for r in history if r.date < as_of], as_of)
            while i < len(test) and test[i].date < until:
                observation = predictor(test[i])
                if observation is not None:
                    out.append(observation)
                i += 1
    return out
