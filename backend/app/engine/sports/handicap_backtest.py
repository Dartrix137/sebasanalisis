"""El handicap asiatico contra las cuotas de cierre (PLATAFORMA_COMPLETA.md 8.5, 2026-12-26).

Python puro. No cabe en `backtest.py`, que supone un solo resultado por partido: aqui una
linea entera puede devolverse y una de cuarto decidir solo la mitad del monto.

Cada partido se mide sobre la parte del monto que se decidio (`_decided`): la log-loss va
pesada por ella, con la probabilidad condicional a que no haya devolucion. La de la cuota
sin margen ya lo es: una cuota justa cumple `1 / o = p / (1 - p_void)`.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from app.engine.sports.backtest import (
    BOOTSTRAP_SAMPLES,
    LOG_FLOOR,
    MIN_TEST_RECOMMENDATIONS,
    Interval,
    bootstrap_mean_ci,
    max_drawdown,
)
from app.engine.sports.evaluate import BandThresholds, best_of, evaluate_selection
from app.engine.sports.events import AWAY, HOME
from app.engine.sports.markets import Period, market
from app.engine.sports.odds import MarginMethod, remove_margin
from app.engine.sports.performance import Graded
from app.engine.sports.recommendation import Policy
from app.engine.sports.settlement import EventResult, Settlement, settle

KEY = "football.handicap"
MIN_EDGE = 0.05

#: Cuanto del monto se decidio y si se gano, visto desde el local.
_DECIDED = {
    Settlement.won: (1.0, True),
    Settlement.half_won: (0.5, True),
    Settlement.half_lost: (0.5, False),
    Settlement.lost: (1.0, False),
}


@dataclass(frozen=True)
class HandicapGame:
    group: str
    home_goals: int
    away_goals: int
    #: La del local.
    line: float
    odds: Mapping[str, float]
    model: Mapping[str, float]
    #: El promedio de la liga, con la misma forma que `model`.
    baseline: Mapping[str, float]


@dataclass(frozen=True)
class HandicapReport:
    games: int
    #: Los que decidieron algo: los demas se devolvieron enteros.
    decided: int
    model_log_loss: float
    market_log_loss: float
    baseline_log_loss: float
    #: Modelo menos mercado: negativa a favor del modelo.
    diff: float
    diff_ci: Interval | None
    #: Modelo menos promedio de la liga.
    baseline_diff: float
    baseline_diff_ci: Interval | None
    recommendations: int
    roi: float | None
    roi_ci: Interval | None
    max_drawdown: float

    @property
    def primary(self) -> bool:
        return self.diff_ci is not None and self.diff_ci.high < 0.0

    @property
    def secondary(self) -> bool:
        return (
            self.recommendations >= MIN_TEST_RECOMMENDATIONS and self.roi_ci is not None and self.roi_ci.low > 0.0
        )

    @property
    def passed(self) -> bool:
        return self.primary and self.secondary


def _settle(game: HandicapGame, selection: str) -> Settlement:
    result = EventResult("finished", game.home_goals, game.away_goals, {}, (), None)
    line = game.line if selection == HOME else -game.line
    outcome = settle(market(KEY), Period.full, selection, line, result)
    assert outcome is not None  # siempre hay marcador
    return outcome


def _conditional(probs: Mapping[str, float]) -> float:
    return probs[HOME] / (probs[HOME] + probs[AWAY])


def _loss(p_home: float, weight: float, home_won: bool) -> float:
    return -weight * math.log(max(p_home if home_won else 1.0 - p_home, LOG_FLOOR))


def _net(game: HandicapGame) -> float | None:
    """Unidades a la cuota de cierre de lo que se habria recomendado; None sin recomendacion."""
    policy = Policy(MIN_EDGE, MarginMethod.proportional, None)
    best = best_of([
        evaluate_selection(
            game.model, game.odds, side, policy, BandThresholds(medium=MIN_EDGE), market_key=KEY, period=Period.full,
            line=game.line if side == HOME else -game.line,
        )
        for side in (HOME, AWAY)
    ])  # fmt: skip
    return None if best is None else Graded(game.group, _settle(game, best.selection), game.odds[best.selection]).net


def measure(games: Sequence[HandicapGame], samples: int = BOOTSTRAP_SAMPLES, seed: int = 0) -> HandicapReport:
    """El informe de unos partidos, en el orden en que se jugaron."""
    rows: list[tuple[float, float, float]] = []
    for game in games:
        outcome = _settle(game, HOME)
        if outcome is Settlement.void:
            continue
        weight, won = _DECIDED[outcome]
        fair = remove_margin([game.odds[HOME], game.odds[AWAY]], MarginMethod.proportional)
        rows.append((
            _loss(_conditional(game.model), weight, won),
            _loss(fair[0], weight, won),
            _loss(_conditional(game.baseline), weight, won),
        ))  # fmt: skip
    if not rows:
        raise ValueError("ningun partido decidio el handicap")
    model, close, base = (math.fsum(r[i] for r in rows) / len(rows) for i in range(3))
    diffs, base_diffs = [r[0] - r[1] for r in rows], [r[0] - r[2] for r in rows]
    nets = [n for n in (_net(g) for g in games) if n is not None]
    return HandicapReport(
        games=len(games),
        decided=len(rows),
        model_log_loss=model,
        market_log_loss=close,
        baseline_log_loss=base,
        diff=model - close,
        diff_ci=bootstrap_mean_ci(diffs, samples, seed),
        baseline_diff=model - base,
        baseline_diff_ci=bootstrap_mean_ci(base_diffs, samples, seed),
        recommendations=len(nets),
        roi=math.fsum(nets) / len(nets) if nets else None,
        roi_ci=bootstrap_mean_ci(nets, samples, seed + 1),
        max_drawdown=max_drawdown(nets),
    )



