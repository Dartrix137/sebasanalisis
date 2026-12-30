"""Evaluacion de una opcion, su banda y la mejor de varias (Fase 6, tarea 3).

Lo usan los tres modos (§8.5): la recomendacion del dia y el analisis de un
partido evaluan todas las opciones y se quedan con la mejor (`best_of`), y
"analizar mi apuesta" evalua la opcion y la cuota que escribio el usuario.

Para una opcion con probabilidad estimada `p` y cuota decimal `o`:

    edge = p * o + p_void - 1

es lo que paga la cuota por encima de lo que justifica la estimacion, por
unidad apostada. `p_void` es la probabilidad de devolucion (una linea entera
que cae justo en la linea, clave `VOID` de la estimacion): esa masa devuelve
la unidad. Sin devolucion es la misma formula de `recommendation.recommend`.

Se recomienda solo si `edge >= min_edge` (y la cuota no pasa el tope de la
politica). Despejando, la cuota minima es

    o_min = (1 + min_edge - p_void) / p

que, sin devolucion, es la `(1 + min_edge) / p` del criterio alterno de §8.5.

**Bandas** (niveles, cambiados el 2026-12-24 por los ajustes finales del cliente):
miden cuanto pasa `edge`, no la probabilidad de acertar. Media desde el umbral del
mercado (0,05 por defecto) y fuerte desde 0,12; los bordes son inclusivos. Por debajo
del umbral la banda es `none`, que nunca se recomienda; en pantalla es "ajustado" o
"bajo", segun el motivo.
Como la media empieza siempre en el umbral, la banda nunca contradice la decision.
Hasta esa fecha habia una banda debil (de 0,05 a 0,08) que se recomendaba y en
pantalla tambien decia "bajo": era la contradiccion que senalo el cliente.

**El motivo** (`shortfall`): cuanto le falta a la cuota de una opcion que no se
recomienda. Sale del mismo `edge` que el nivel. No decide nada: `near` (la cuota paga
cerca de lo justo) se muestra como "Valor estadistico ajustado", y lo demas como "bajo"
(pedido del cliente, 2026-12-30: una cuota baja no es por si sola un valor bajo).

**Informacion insuficiente** (foco 5 del plan): si no hay estimacion o no hay
cuota, la evaluacion sale con "No apostar", `missing` dice lo que falta, y no
lleva ni probabilidades, ni edge, ni cuota minima: nunca un numero inventado ni
un cero. La probabilidad estimada y la de la cuota viajan siempre juntas, o
ninguna (la misma regla de la pareja que la ruleta).

**Probabilidad de la cuota**: con las cuotas de todas las opciones del mercado
se le quita el margen con el metodo de la politica (`margin_removed=True`). Con
una sola cuota (modo 3: el usuario escribe solo la de su opcion), o con algunas
pero no todas, no hay con que quitarlo, y va la implicita `1/o` con el margen
incluido (`margin_removed=False`), en la base de abajo. Una cuota de una opcion que no es del
mercado es un error.

**Misma base**: con devolucion, la probabilidad de la cuota, con margen o sin
el, es condicional a que no haya devolucion; se multiplica por `1 - p_void`
para que quede en la misma base que la estimacion. Asi, cuando se recomienda, la
estimacion queda por encima de la de la cuota.

**Opciones que se solapan** (doble oportunidad): en cada resultado ganan
`winners` opciones, asi que las probabilidades suman `winners` y no 1. El margen
se quita igual, en proporcion, y se reparte sobre `winners`. El metodo de Shin
supone opciones excluyentes y no se usa ahi.

**El orden de las opciones** (`_rank`, uno solo para la del dia, el partido y la
lista; 2026-12-24). Primero el nivel: una fuerte nunca queda debajo de una media.
Dentro del nivel, la opcion donde la estimacion mas se separa de la probabilidad de
la cuota (`p - p_mercado`), no la de mayor `edge` (decidido el 2026-12-14): el `edge`
multiplica por la cuota, y un error chico de la estimacion en una cuota de 8 pesa
ocho veces.

**La cuota maxima** es de la politica y solo la lleva la recomendacion del dia
(2026-12-24; antes iba en los tres modos). Sin ella salian cuotas de 4 a 10. Una
opcion que la pasa no se recomienda, aunque su `edge` llegue al umbral.

**Bordes**: las comparaciones con el umbral y las bandas toleran 1e-9, porque
`0,7 * 1,6 - 1` da 0,1199999... en punto flotante. La cuota minima se entrega
redondeada hacia arriba a tres decimales (la precision de las cuotas en la
base), para que la cuota que se muestra sea una que si recomienda.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import Enum

from app.engine.recommendation import Decision
from app.engine.sports.markets import Period
from app.engine.sports.odds import MarginMethod, remove_margin, validate_odds
from app.engine.sports.recommendation import Policy

#: Clave de la estimacion para la probabilidad de devolucion (linea entera).
VOID = "void"

#: Lo que falta cuando no hay cuota para la opcion.
MISSING_ODDS = "cuota"

#: Tolerancia de las comparaciones con el umbral, las bandas y la cuota maxima.
EDGE_TOLERANCE = 1e-9
#: Cuanto menos de lo justo puede pagar una cuota y seguir "cerca": del orden del margen de
#: una casa, que en una cuota suelta no se puede quitar. En una combinada se multiplica con
#: cada seleccion, como el margen.
NEAR_MARGIN = 0.05
#: Desde donde el motivo pasa de "baja" a "muy baja". Es de redaccion: no decide nada.
SEVERE_EDGE = -0.25
#: Cuota maxima de la recomendacion del dia si el mercado no tiene la suya. Inclusiva.
DEFAULT_MAX_ODDS = 2.5
#: Decimales de una cuota (`Numeric(8, 3)`).
ODDS_DECIMALS = 3


class Band(str, Enum):
    strong = "strong"
    medium = "medium"
    none = "none"


class Shortfall(str, Enum):
    """Cuanto le falta a la cuota de una opcion que no se recomienda."""

    #: Paga cerca de lo que justifica la estimacion (`NEAR_MARGIN`), y no llega al umbral.
    near = "near"
    #: Paga menos de lo que justifica la estimacion.
    low = "low"
    #: Paga mas de un 25 % menos.
    severe = "severe"
    #: Solo en una combinada: su cuota total alcanza, y ninguna de sus selecciones llega
    #: por si sola (el tope de `parlay.combine`).
    weak_legs = "weak_legs"


@dataclass(frozen=True)
class BandThresholds:
    """Donde empieza cada banda, por `edge`. Bordes inclusivos."""

    medium: float = 0.05
    strong: float = 0.12

    def __post_init__(self) -> None:
        if not self.medium <= self.strong:
            raise ValueError(f"las bandas tienen que ir en orden: media {self.medium} <= fuerte {self.strong}")


def band(edge: float, t: BandThresholds) -> Band:
    if edge >= t.strong - EDGE_TOLERANCE:
        return Band.strong
    if edge >= t.medium - EDGE_TOLERANCE:
        return Band.medium
    return Band.none


def shortfall_of(level: Band, edge: float | None, legs: int = 1) -> Shortfall | None:
    """El motivo de una opcion, o de una combinada de `legs` selecciones, a partir de su
    nivel y su `edge`. None si se recomienda o si no hay numeros."""
    if level is not Band.none or edge is None:
        return None
    if edge >= (1.0 - NEAR_MARGIN) ** legs - 1.0 - EDGE_TOLERANCE:
        return Shortfall.near
    return Shortfall.low if edge >= SEVERE_EDGE - EDGE_TOLERANCE else Shortfall.severe


def min_odds(p: float, min_edge: float, p_void: float = 0.0) -> float:
    """La cuota desde la que `edge >= min_edge`."""
    if not (0.0 < p <= 1.0):
        raise ValueError(f"probabilidad fuera de rango: {p!r}")
    return (1.0 + min_edge - p_void) / p


def fair_odds(p: float, p_void: float = 0.0) -> float:
    """La cuota justa estimada: la que deja el valor esperado en cero, sin
    margen ni umbral (requerimientos del cliente: `1/p` en un mercado sin
    devolucion). Con devolucion, la masa devuelta no se gana ni se pierde:
    `p * o + p_void - 1 = 0`, o sea `(1 - p_void) / p`. Es `min_odds` con umbral
    cero, a `ODDS_DECIMALS` decimales."""
    if not (0.0 < p <= 1.0):
        raise ValueError(f"probabilidad fuera de rango: {p!r}")
    if not (0.0 <= p_void < 1.0) or p + p_void > 1.0 + 1e-9:
        raise ValueError(f"probabilidad de devolucion fuera de rango: {p_void!r}")
    return round((1.0 - p_void) / p, ODDS_DECIMALS)


def round_up_odds(odds: float) -> float:
    """La cuota redondeada hacia arriba a `ODDS_DECIMALS` decimales."""
    scale = float(10**ODDS_DECIMALS)
    return float(math.ceil(odds * scale - 1e-6)) / scale


@dataclass(frozen=True)
class Evaluation:
    market_key: str
    period: Period
    line: float | None
    selection: str
    #: Estimacion propia; None si falta informacion.
    model_probability: float | None
    #: La cuota evaluada; None si no la hay.
    odds: float | None
    #: Probabilidad de la cuota, en la misma base que `model_probability` y
    #: solo junto con ella.
    market_probability: float | None
    #: True si a `market_probability` se le quito el margen de la casa.
    margin_removed: bool
    edge: float | None
    #: Redondeada hacia arriba a la precision de una cuota.
    min_odds: float | None
    band: Band
    decision: Decision
    #: Lo que falta para evaluar; vacio si se pudo.
    missing: tuple[str, ...]
    #: Probabilidad estimada de devolucion (linea entera); 0 sin ella.
    void_probability: float = 0.0
    #: La cuota maxima con la que se evaluo; None = sin tope (todo menos la del dia).
    max_odds: float | None = None


def shortfall(e: Evaluation) -> Shortfall | None:
    return shortfall_of(e.band, e.edge)


def _insufficient(
    market_key: str,
    period: Period,
    line: float | None,
    selection: str,
    odds: float | None,
    missing: tuple[str, ...],
) -> Evaluation:
    return Evaluation(
        market_key=market_key,
        period=period,
        line=line,
        selection=selection,
        model_probability=None,
        odds=odds,
        market_probability=None,
        margin_removed=False,
        edge=None,
        min_odds=None,
        band=Band.none,
        decision=Decision.no_bet,
        missing=missing,
    )


def evaluate_selection(
    probs: Mapping[str, float] | None,
    odds: Mapping[str, float],
    selection: str,
    policy: Policy,
    t: BandThresholds,
    missing: Sequence[str] = (),
    *,
    market_key: str,
    period: Period,
    line: float | None,
    winners: int = 1,
) -> Evaluation:
    """Evalua una opcion de un mercado.

    `probs` es la estimacion de todas las opciones del mercado (con `VOID` si
    hay devolucion) y suma 1, o `winners` si ganan varias a la vez; None si
    falta informacion, y entonces `missing` dice que. `odds` son las cuotas de las opciones de ese mismo mercado y
    linea: todas, o solo la de `selection`.
    """
    if not math.isclose(t.medium, policy.min_edge, abs_tol=1e-12):
        raise ValueError(
            f"la banda media ({t.medium}) tiene que empezar en el umbral del mercado "
            f"({policy.min_edge})"
        )
    selected_odds = float(odds[selection]) if selection in odds else None

    if probs is None:
        if not missing:
            raise ValueError("sin estimacion hay que decir que falta")
        return _insufficient(market_key, period, line, selection, selected_odds, tuple(missing))
    if missing:
        raise ValueError("con estimacion no falta nada: `missing` va vacio")
    if selection == VOID or selection not in probs:
        raise ValueError(f"la opcion {selection!r} no esta en la estimacion")
    if winners > 1 and VOID in probs:
        raise ValueError("un mercado con opciones que se solapan no lleva devolucion")
    total = sum(probs.values())
    if not math.isclose(total, winners, abs_tol=1e-6):
        raise ValueError(f"la estimacion tiene que sumar {winners} (suma {total})")
    if selected_odds is None:
        return _insufficient(market_key, period, line, selection, None, (MISSING_ODDS,))

    outcomes = set(probs) - {VOID}
    foreign = set(odds) - outcomes
    if foreign:
        raise ValueError(f"cuotas de opciones que no son del mercado: {sorted(foreign)}")
    p = float(probs[selection])
    p_void = float(probs.get(VOID, 0.0))
    if set(odds) == outcomes:
        if winners > 1 and policy.margin_method is not MarginMethod.proportional:
            raise ValueError("con opciones que se solapan solo sirve el metodo proporcional")
        keys = list(odds)
        market = remove_margin([float(odds[k]) for k in keys], policy.margin_method)
        # El tope: un promedio de casas distintas puede sumar menos de `winners`.
        market_probability = min(1.0, market[keys.index(selection)] * winners) * (1.0 - p_void)
        margin_removed = True
    else:
        validate_odds([selected_odds, selected_odds])
        market_probability = (1.0 / selected_odds) * (1.0 - p_void)
        margin_removed = False

    edge = p * selected_odds + p_void - 1.0
    eligible = edge >= policy.min_edge - EDGE_TOLERANCE and (
        policy.max_odds is None or selected_odds <= policy.max_odds + EDGE_TOLERANCE
    )
    return Evaluation(
        market_key=market_key,
        period=period,
        line=line,
        selection=selection,
        model_probability=p,
        odds=selected_odds,
        market_probability=market_probability,
        margin_removed=margin_removed,
        edge=edge,
        min_odds=round_up_odds(min_odds(p, policy.min_edge, p_void)) if p > 0.0 else None,
        band=band(edge, t) if eligible else Band.none,
        decision=Decision.recommend if eligible else Decision.no_bet,
        missing=(),
        void_probability=p_void,
        max_odds=policy.max_odds,
    )


#: El orden de los niveles, del mejor al peor.
_LEVEL_ORDER = {Band.strong: 0, Band.medium: 1, Band.none: 2}

RankKey = tuple[int, float, float, str, str, float, str]


def _rank(e: Evaluation) -> RankKey:
    assert e.model_probability is not None and e.market_probability is not None
    return rank_key(
        e.band, e.model_probability, e.market_probability, e.market_key, e.period.value, e.line, e.selection
    )


def rank_key(
    level: Band,
    model_probability: float,
    market_probability: float,
    market_key: str,
    period: str,
    line: float | None,
    selection: str,
) -> RankKey:
    """El orden de las opciones, de la mejor a la peor: el nivel, y dentro de el la
    mayor diferencia entre la estimacion y la probabilidad de la cuota (redondeada a
    1e-9, para que el punto flotante no decida un empate). Desempata la mayor
    probabilidad estimada (la menos arriesgada), despues `market_key` alfabetico, y
    para que sea determinista del todo, periodo, linea y opcion.

    Va con los datos sueltos porque la recomendacion del dia general elige entre las
    filas ya publicadas de cada deporte."""
    difference = round(model_probability - market_probability, 9)
    return (
        _LEVEL_ORDER[level], -difference, -model_probability, market_key, period,
        line if line is not None else -math.inf, selection,
    )  # fmt: skip


def ranked(evaluations: Sequence[Evaluation]) -> list[Evaluation]:
    """Todas, de la mejor a la peor. Las que no se pudieron evaluar, al final y en el
    orden en que llegaron."""
    numeric = sorted((e for e in evaluations if e.edge is not None), key=_rank)
    return numeric + [e for e in evaluations if e.edge is None]


def best_of(evaluations: Sequence[Evaluation]) -> Evaluation | None:
    """La mejor de las que recomiendan, o None: regla de los modos 1 y 2."""
    eligible = [e for e in evaluations if e.decision is Decision.recommend]
    return min(eligible, key=_rank) if eligible else None


def within_max(e: Evaluation) -> bool:
    """Si la cuota no pasa la maxima con la que se evaluo."""
    return e.max_odds is None or (e.odds is not None and e.odds <= e.max_odds + EDGE_TOLERANCE)


def closest_of(evaluations: Sequence[Evaluation]) -> Evaluation | None:
    """La mejor de todas las que tienen numeros, para el "No apostar": primero entre
    las que no pasan su cuota maxima."""
    numeric = [e for e in evaluations if e.edge is not None]
    pool = [e for e in numeric if within_max(e)] or numeric
    return min(pool, key=_rank) if pool else None
