"""La combinada: cuenta y liquidacion (Fase 6, combinadas, tarea 1).

Puro, sin DB ni red. Una combinada junta de 2 a 6 selecciones de partidos
distintos y paga si todas ganan.

**Veredicto.** Se recomienda ("Apostar") solo si cada seleccion lo es por si
sola; si no, "No apostar" con los indices de las que fallan. No hay umbral ni
tope de cuota para la combinada entera (el tope de cuota es por seleccion) ni
banda de conjunto.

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
from app.engine.sports.evaluate import Evaluation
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
    with decimal.localcontext() as ctx:
        ctx.prec = _PRECISION
        product = Decimal(1)
        for o in odds:
            product *= o
        return product.quantize(_ODDS_STEP, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class ParlayEvaluation:
    decision: Decision
    #: `Π p_i`; None si alguna seleccion no tiene estimacion.
    model_probability: float | None
    #: `Π q_i`; None si a alguna le falta su probabilidad de mercado.
    market_probability: float | None
    #: `Π(1 + edge_i) - 1`; None si alguna no tiene `edge`.
    edge: float | None
    #: Indices (desde 0) de las selecciones que no son "Apostar".
    failing: tuple[int, ...]


def combine(legs: Sequence[Evaluation]) -> ParlayEvaluation:
    """El veredicto y las cifras de conjunto de una combinada."""
    if not MIN_LEGS <= len(legs) <= MAX_LEGS:
        raise ValueError(f"una combinada lleva de {MIN_LEGS} a {MAX_LEGS} selecciones")
    failing = tuple(i for i, leg in enumerate(legs) if leg.decision is not Decision.recommend)

    probs = [leg.model_probability for leg in legs]
    market = [leg.market_probability for leg in legs]
    edges = [leg.edge for leg in legs]

    model_probability: float | None = None
    market_probability: float | None = None
    edge: float | None = None
    if all(p is not None for p in probs) and all(q is not None for q in market):
        model_probability = 1.0
        market_probability = 1.0
        for p, q in zip(probs, market, strict=True):
            assert p is not None and q is not None
            model_probability *= p
            market_probability *= q
    if all(e is not None for e in edges) and model_probability is not None:
        growth = 1.0
        for e in edges:
            assert e is not None
            growth *= 1.0 + e
        edge = growth - 1.0
    return ParlayEvaluation(
        decision=Decision.no_bet if failing else Decision.recommend,
        model_probability=model_probability,
        market_probability=market_probability,
        edge=edge,
        failing=failing,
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
    voided = [odds for odds, result in legs if result is Settlement.void]
    effective = current_odds(total, voided)

    if any(result is Settlement.lost for _, result in legs):
        return ParlayOutcome(Settlement.lost, effective)
    if any(result is None for _, result in legs):
        return None
    if len(voided) == len(legs):
        return ParlayOutcome(Settlement.void, Decimal("1.000"))
    return ParlayOutcome(Settlement.won, effective)
