"""Goles del futbol con el partido en juego (decidido por el usuario el 2026-12-14).

    media de lo que falta = media del partido * parte de los goles que queda

- La **media del partido** sale de las cuotas de antes del inicio (`market_mean`):
  la media de la Poisson que da esa probabilidad, sin el margen, a "mas de" la
  linea. Medido en 1.216 partidos que la curva no habia visto, es mejor punto de
  partida que `DixonColes`.
- La **parte que queda** (`remaining_share`) es una curva medida en 2.885 partidos
  de cuatro ligas: no es pareja, porque los goles se cargan al final de cada tiempo.
- Lo que falta es Poisson, y se le suman los goles ya marcados.

No usa quien va ganando ni las expulsiones: se probaron y no mejoran. Detalle y
numeros: `docs/superpowers/specs/2026-12-14-deportes-en-vivo-design.md`.

**Sin medir contra las cuotas en vivo**: el proveedor no guarda su historial.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import Enum

import numpy as np
from scipy.optimize import brentq
from scipy.stats import poisson

from app.engine.sports.markets import Period
from app.engine.sports.models.counts import over_under

#: El `edge` minimo en vivo: el calculo se desvia hasta 4 puntos de la frecuencia
#: real, que en una cuota de 2 son 8 centavos por unidad.
LIVE_MIN_EDGE = 0.10
#: El ultimo minuto en que se recomienda. Mas tarde pesa el descuento, que no se conoce.
FULL_CUTOFF = 75
HALF_CUTOFF = 35

#: Parte de los goles del partido que falta en cada minuto. En el primer tiempo, la
#: del 45 incluye el descuento; en el segundo, el 90 es lo que se marca en el suyo.
_FIRST_HALF = ((0, 5, 10, 15, 20, 25, 30, 35, 40, 45),
               (1.0, 0.9649, 0.9201, 0.8755, 0.8321, 0.7899, 0.7416, 0.6945, 0.6422, 0.5708))  # fmt: skip
_SECOND_HALF = ((45, 50, 55, 60, 65, 70, 75, 80, 85, 90),
                (0.561, 0.5099, 0.4557, 0.399, 0.3425, 0.2863, 0.2365, 0.1842, 0.1292, 0.0185))  # fmt: skip
_AT_HALFTIME = 0.561
_MAX_GOALS = 25


class Phase(str, Enum):
    first_half = "first_half"
    halftime = "halftime"
    second_half = "second_half"


@dataclass(frozen=True)
class LiveState:
    phase: Phase
    minute: float
    home_goals: int
    away_goals: int

    @property
    def goals(self) -> int:
        return self.home_goals + self.away_goals


def market_mean(p_over: float, line: float) -> float:
    """La media de goles con la que "mas de `line`" tiene probabilidad `p_over` (sin margen)."""
    if line < 0.5 or line % 1 != 0.5:
        raise ValueError(f"hace falta una linea de medio gol: {line}")
    if not 0.0 < p_over < 1.0:
        raise ValueError(f"probabilidad fuera de rango: {p_over}")
    k = math.floor(line)
    return float(brentq(lambda mean: float(poisson.sf(k, mean)) - p_over, 1e-6, 60.0))


def remaining_share(phase: Phase, minute: float, period: Period) -> float:
    """La parte de los goles del partido que falta por marcar en el tramo."""
    if period not in (Period.full, Period.first_half):
        raise ValueError(f"el futbol no tiene el tramo {period.value}")
    if phase is Phase.first_half:
        left = float(np.interp(minute, *_FIRST_HALF))
        return left if period is Period.full else max(left - _AT_HALFTIME, 0.0)
    if period is Period.first_half:
        return 0.0
    return _AT_HALFTIME if phase is Phase.halftime else float(np.interp(minute, *_SECOND_HALF))


def tradable(state: LiveState, period: Period) -> bool:
    """Si a esta altura del partido se recomienda ese tramo. El segundo tiempo suelto no se estima en vivo."""
    if period not in (Period.full, Period.first_half):
        return False
    if period is Period.first_half:
        return state.phase is Phase.first_half and state.minute <= HALF_CUTOFF
    return state.phase is not Phase.second_half or state.minute <= FULL_CUTOFF


def live_goals(mean: float, state: LiveState, period: Period, line: float) -> dict[str, float]:
    """Mas y menos de `line` goles en el tramo, con lo que ya se marco (y `VOID` si es entera).

    Para el primer tiempo el marcador tiene que ser el del primer tiempo: solo
    vale con la fase `first_half` (`tradable`).
    """
    left = mean * remaining_share(state.phase, state.minute, period)
    rest = np.asarray(poisson.pmf(np.arange(_MAX_GOALS + 1), left), dtype=np.float64)
    rest = rest / rest.sum()
    return over_under([0.0] * state.goals + [float(p) for p in rest], line)
