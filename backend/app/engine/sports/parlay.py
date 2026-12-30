"""La combinada: cuenta y liquidacion (Fase 6, combinadas, tarea 1).

Puro, sin DB ni red. Una combinada junta de 2 a 6 selecciones de partidos
distintos y paga si todas ganan.

**Veredicto** (cambiado el 2026-12-24 por los ajustes finales del cliente; antes se
recomendaba solo si cada seleccion lo era por si sola). Se evalua como conjunto: su
nivel sale de su `edge`, con el umbral mas exigente de los mercados que la forman. Una
seleccion de nivel bajo no la rechaza por si misma.

**Tope**: nunca queda por encima del nivel de su mejor seleccion. Al multiplicar se
multiplican tambien los errores de la estimacion: dos opciones medias (+8 % cada una)
darian un conjunto de +16,6 %, que pareceria fuerte sin serlo ninguna. Por lo mismo,
una combinada solo de selecciones que no llegan a su umbral nunca se recomienda.

**Cifras de conjunto.** Con selecciones independientes, la ganancia esperada
por unidad de una combinada sin devoluciones es `Π(p_i * o_i) - 1`, y con la
devolucion de cada seleccion (`edge_i = p_i * o_i + pvoid_i - 1`, es decir, lo
que la seleccion devuelve ya esta dentro de su `edge`) queda exacta:

    edge = Π(1 + edge_i) - 1
    model_probability = Π p_i
    market_probability = Π q_i

Es exacta por independencia entre partidos distintos y porque cada seleccion
devuelve por separado: una devuelta sale de la combinada y deja las demas con
la cuota vigente. Si una seleccion no tiene estimacion (o su probabilidad de
mercado), las tres cifras salen en `None`: no se inventa un conjunto.

**Cuota total.** Producto de las cuotas del usuario, a 3 decimales con
`ROUND_HALF_UP`. Los productos y cocientes se hacen con precision 60 antes de
redondear, para que seis cuotas de 1000 (1e18) sean exactas.

**Liquidacion.** Una seleccion perdida pierde la combinada, aunque otras sigan
pendientes. Una devuelta sale: la cuota vigente es la total entre el producto
de las cuotas de las devueltas, a 3 decimales con `ROUND_HALF_UP` antes de la
ganancia (que sale de `settlement.profit_cents`). Si todas se devuelven, la
combinada queda devuelta con cuota vigente 1,000. Con una pendiente y ninguna
perdida todavia no se puede decidir.
"""

from __future__ import annotations

import decimal
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from app.engine.recommendation import Decision
from app.engine.sports.evaluate import (
    Band,
    BandThresholds,
    Evaluation,
    Shortfall,
    band,
    shortfall_of,
)
from app.engine.sports.settlement import Settlement

#: Deporte y mercado con los que la combinada entra a las estadisticas.
PARLAY = "parlay"
MIN_LEGS = 2
MAX_LEGS = 6

_ODDS_STEP = Decimal("0.001")
_ONE = Decimal("1.000")
_PRECISION = 60


def total_odds(odds: Sequence[Decimal]) -> Decimal:
    """El producto de las cuotas, a 3 decimales con `ROUND_HALF_UP`."""
    if not odds:
        raise ValueError("la cuota total necesita al menos una cuota")
    with decimal.localcontext() as ctx:
        ctx.prec = _PRECISION
        product = Decimal(1)
        for o in odds:
            product *= o
        return product.quantize(_ODDS_STEP, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class ParlayEvaluation:
    decision: Decision
    #: El nivel del conjunto; `none` si no se recomienda o si falta alguna cifra.
    band: Band
    #: Por que no se recomienda; None si se recomienda o si falta alguna cifra.
    shortfall: Shortfall | None
    #: `Π p_i`; None si alguna seleccion no tiene estimacion.
    model_probability: float | None
    #: `Π q_i`; None si a alguna le falta su probabilidad de mercado.
    market_probability: float | None
    #: `Π(1 + edge_i) - 1`; None si alguna no tiene `edge`.
    edge: float | None


def _level(
    edge: float, legs: Sequence[Evaluation], thresholds: Sequence[BandThresholds]
) -> tuple[Band, Shortfall | None]:
    strictest = BandThresholds(
        medium=max(t.medium for t in thresholds), strong=max(t.strong for t in thresholds)
    )
    order = list(Band)  # del mejor al peor
    best_leg = min((leg.band for leg in legs), key=order.index)
    own = band(edge, strictest)
    level = max(own, best_leg, key=order.index)
    if level is Band.none and own is not Band.none:
        return level, Shortfall.weak_legs
    return level, shortfall_of(level, edge, len(legs))


def combine(legs: Sequence[Evaluation], thresholds: Sequence[BandThresholds] = (BandThresholds(),)) -> ParlayEvaluation:
    """El veredicto y las cifras de conjunto de una combinada. `thresholds` son los
    cortes de los mercados de sus selecciones."""
    if not MIN_LEGS <= len(legs) <= MAX_LEGS:
        raise ValueError(f"una combinada lleva de {MIN_LEGS} a {MAX_LEGS} selecciones")
    model_probability: float | None = None
    market_probability: float | None = None
    edge: float | None = None
    prob, market, growth = 1.0, 1.0, 1.0
    complete = True
    for leg in legs:
        p, q, e = leg.model_probability, leg.market_probability, leg.edge
        if p is None or q is None or e is None:
            # Falta una cifra de una seleccion: no se inventa un conjunto.
            complete = False
            break
        prob *= p
        market *= q
        growth *= 1.0 + e
    if complete:
        model_probability, market_probability, edge = prob, market, growth - 1.0
    level, why = (Band.none, None) if edge is None else _level(edge, legs, thresholds)
    return ParlayEvaluation(
        decision=Decision.no_bet if level is Band.none else Decision.recommend,
        band=level,
        shortfall=why,
        model_probability=model_probability,
        market_probability=market_probability,
        edge=edge,
    )


def current_odds(total: Decimal, void_odds: Sequence[Decimal]) -> Decimal:
    """La cuota vigente: la total entre el producto de las cuotas de las
    selecciones devueltas, a 3 decimales con `ROUND_HALF_UP`. Nunca baja de
    1,000: una combinada ganada no devuelve menos que el monto (una cuota
    total corregida por debajo de la de una devuelta daria perdida)."""
    with decimal.localcontext() as ctx:
        ctx.prec = _PRECISION
        effective = total
        for odds in void_odds:
            effective /= odds
        return max(effective.quantize(_ODDS_STEP, rounding=ROUND_HALF_UP), _ONE)


@dataclass(frozen=True)
class ParlayOutcome:
    status: Settlement
    #: La cuota vigente: la total sin las selecciones devueltas.
    effective_odds: Decimal


def settle_parlay(
    total: Decimal, legs: Sequence[tuple[Decimal, Settlement | None]]
) -> ParlayOutcome | None:
    """Como cerro la combinada, o None si todavia no se puede decidir.

    Cada seleccion va como (cuota, resultado); `None` es una pendiente. `total`
    es la cuota total registrada (o la corregida)."""
    if not legs:
        raise ValueError("una combinada sin selecciones no se puede liquidar")
    voided = [odds for odds, result in legs if result is Settlement.void]
    effective = current_odds(total, voided)

    if any(result is Settlement.lost for _, result in legs):
        return ParlayOutcome(Settlement.lost, effective)
    if any(result is None for _, result in legs):
        return None
    if len(voided) == len(legs):
        return ParlayOutcome(Settlement.void, Decimal("1.000"))
    return ParlayOutcome(Settlement.won, effective)
