"""Desempeno de lo que ya cerro: resultados, caida y calibracion (bloque F, 2026-12-26).

Describe opciones ya liquidadas, para el administrador. No decide nada: el criterio con
el que un mercado supera o no al mercado es el de §8.5 y vive en `backtest.py`.

**Una unidad por opcion**: la ganada deja `cuota - 1`, la perdida -1 y la devuelta 0. Las
devueltas cuentan en el ROI, porque el dinero estuvo apostado, y no en la calibracion,
porque no hubo un resultado que comparar. Una media ganada deja la mitad de `cuota - 1` y una
media perdida, -0,5; en los conteos van con las ganadas y las perdidas. Una linea de cuarto
(`split`) tampoco entra en la calibracion: no tiene un solo resultado que comparar.

**Por partido**: varias opciones de un mismo partido no son independientes. Los
intervalos remuestrean partidos enteros, nunca opciones, y con menos de `MIN_GROUPS`
partidos no se dan: serian mas estrechos de lo que se sabe.

**Base de las probabilidades**: con una linea entera, la estimada y la de la cuota son
las de ganar contando la devolucion. Aqui se comparan con lo que paso cuando no hubo
devolucion, asi que las dos se dividen por `1 - p_void`.
"""

from __future__ import annotations

import math
from collections.abc import Hashable, Sequence
from dataclasses import dataclass

import numpy as np

from app.engine.frequency import wilson_interval
from app.engine.sports.backtest import CONFIDENCE, LOG_FLOOR, Interval, max_drawdown
from app.engine.sports.settlement import LOST, WON, Settlement

#: Partidos cerrados desde los que se da un intervalo.
MIN_GROUPS = 30
#: Remuestreos: los pide una pantalla, no un veredicto (que usa 10.000).
SAMPLES = 2_000
#: Los grupos de la calibracion: de 10 en 10 puntos.
BINS = 10


@dataclass(frozen=True)
class Graded:
    """Una opcion con su cierre. `settlement` None = pendiente."""

    #: El partido.
    group: Hashable
    settlement: Settlement | None
    odds: float
    model_probability: float | None = None
    market_probability: float | None = None
    void_probability: float = 0.0
    #: Con linea de cuarto: el monto va por mitades a dos lineas.
    split: bool = False

    @property
    def net(self) -> float | None:
        if self.settlement is None:
            return None
        if self.settlement is Settlement.void:
            return 0.0
        net = self.odds - 1.0 if self.settlement in WON else -1.0
        return net / 2.0 if self.settlement in (Settlement.half_won, Settlement.half_lost) else net


@dataclass(frozen=True)
class Summary:
    total: int
    won: int
    lost: int
    void: int
    pending: int
    mean_odds: float | None
    #: Las que se esperaba ganar segun el modelo, entre las ganadas y las perdidas que
    #: tienen su estimacion (`compared`).
    expected_won: float | None
    compared: int
    profit_units: float
    roi: float | None
    roi_ci: Interval | None
    max_drawdown: float


@dataclass(frozen=True)
class CalibrationBin:
    low: float
    high: float
    count: int
    #: Medias de lo que dijo el modelo y de lo que decia la cuota.
    model: float
    market: float
    observed: float
    #: Wilson al 95 %. Supone opciones independientes.
    interval: Interval


@dataclass(frozen=True)
class Comparison:
    """El error del modelo frente al de la cuota (log-loss por opcion). Menor es mejor."""

    groups: int
    options: int
    model_log_loss: float
    market_log_loss: float
    #: Modelo menos cuota: negativa = el modelo describio mejor lo que paso.
    diff: float
    diff_ci: Interval | None


def void_from_edge(probability: float, odds: float, edge: float) -> float:
    """La probabilidad de devolucion con la que se calculo `edge = p * o + p_void - 1`.

    Una recomendacion guarda `p`, la cuota y el `edge`, no la devolucion. Menos de una
    milesima es el redondeo de la cuota."""
    void = edge + 1.0 - probability * odds
    return min(void, 1.0 - probability) if void >= 1e-3 else 0.0


def cluster_ratio_ci(
    sums: Sequence[float], counts: Sequence[int], samples: int = SAMPLES, seed: int = 0
) -> Interval | None:
    """Intervalo de `sum(sums) / sum(counts)` remuestreando grupos enteros."""
    n = len(sums)
    if n < MIN_GROUPS:
        return None
    top, bottom = np.asarray(sums, dtype=np.float64), np.asarray(counts, dtype=np.float64)
    rng = np.random.default_rng(seed)
    ratios = np.empty(samples)
    chunk = max(1, min(samples, 2_000_000 // n))
    for start in range(0, samples, chunk):
        size = min(chunk, samples - start)
        idx = rng.integers(0, n, size=(size, n))
        ratios[start : start + size] = top[idx].sum(axis=1) / bottom[idx].sum(axis=1)
    tail = (1.0 - CONFIDENCE) / 2.0
    low, high = np.quantile(ratios, [tail, 1.0 - tail])
    return Interval(float(low), float(high))


def _by_group(pairs: Sequence[tuple[Hashable, float]]) -> tuple[list[float], list[int]]:
    sums: dict[Hashable, float] = {}
    counts: dict[Hashable, int] = {}
    for group, value in pairs:
        sums[group] = sums.get(group, 0.0) + value
        counts[group] = counts.get(group, 0) + 1
    return list(sums.values()), list(counts.values())


def _compared(rows: Sequence[Graded]) -> list[tuple[Graded, float, float, bool]]:
    """Las ganadas y perdidas con sus dos probabilidades, condicionales a que no haya devolucion."""
    out = []
    for r in rows:
        if r.split or r.settlement not in (Settlement.won, Settlement.lost):
            continue
        if r.model_probability is None or r.market_probability is None or r.void_probability >= 1.0:
            continue
        base = 1.0 - r.void_probability
        model, market = min(r.model_probability / base, 1.0), min(r.market_probability / base, 1.0)
        out.append((r, model, market, r.settlement is Settlement.won))
    return out


def summarize(rows: Sequence[Graded], *, interval: bool = False) -> Summary:
    """El resumen de unas opciones, en el orden en que se jugaron (la caida depende de el)."""
    nets = [(r.group, r.net) for r in rows if r.net is not None]
    closed = [(g, n) for g, n in nets if n is not None]
    count = {s: sum(1 for r in rows if r.settlement is s) for s in (*Settlement, None)}
    compared = _compared(rows)
    profit = math.fsum(n for _, n in closed)
    return Summary(
        total=len(rows),
        won=sum(count[s] for s in WON),
        lost=sum(count[s] for s in LOST),
        void=count[Settlement.void],
        pending=count[None],
        mean_odds=math.fsum(r.odds for r in rows) / len(rows) if rows else None,
        expected_won=math.fsum(m for _, m, _, _ in compared) if compared else None,
        compared=len(compared),
        profit_units=profit,
        roi=profit / len(closed) if closed else None,
        roi_ci=cluster_ratio_ci(*_by_group(closed)) if interval else None,
        max_drawdown=max_drawdown([n for _, n in closed]),
    )


def calibration(rows: Sequence[Graded]) -> list[CalibrationBin]:
    """De lo que el modelo estimo entre 60 y 70 %, cuanto se cumplio. Sin los grupos vacios."""
    bins: dict[int, list[tuple[float, float, bool]]] = {}
    for _, model, market, won in _compared(rows):
        # El margen es para que 0,7 (0,69999... en punto flotante) caiga en 70-80.
        index = min(int(model * BINS + 1e-9), BINS - 1)
        bins.setdefault(index, []).append((model, market, won))
    out = []
    for index, items in sorted(bins.items()):
        n, won_count = len(items), sum(1 for _, _, won in items if won)
        low, high = wilson_interval(won_count, n)
        out.append(
            CalibrationBin(
                low=index / BINS,
                high=(index + 1) / BINS,
                count=n,
                model=math.fsum(m for m, _, _ in items) / n,
                market=math.fsum(k for _, k, _ in items) / n,
                observed=won_count / n,
                interval=Interval(low, high),
            )
        )
    return out


def _binary_log_loss(p: float, happened: bool) -> float:
    return -math.log(max(p if happened else 1.0 - p, LOG_FLOOR))


def compare(rows: Sequence[Graded]) -> Comparison | None:
    """El modelo contra la cuota sobre las mismas opciones; None sin ninguna cerrada."""
    items = _compared(rows)
    if not items:
        return None
    model = [_binary_log_loss(m, won) for _, m, _, won in items]
    market = [_binary_log_loss(k, won) for _, _, k, won in items]
    diffs = [(r.group, a - b) for (r, _, _, _), a, b in zip(items, model, market, strict=True)]
    sums, counts = _by_group(diffs)
    return Comparison(
        groups=len(sums),
        options=len(items),
        model_log_loss=math.fsum(model) / len(items),
        market_log_loss=math.fsum(market) / len(items),
        diff=math.fsum(sums) / len(items),
        diff_ci=cluster_ratio_ci(sums, counts),
    )
