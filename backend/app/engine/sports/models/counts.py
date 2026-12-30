"""Conteos de un partido por equipo: corners, faltas, tarjetas (Fase 6, tarea 5).

Cada lado del partido saca un conteo binomial negativo con media

    mu_local     = exp(c + localia + ataque[local] + contra[visitante]) * rho[arbitro]
    mu_visitante = exp(c + ataque[visitante] + contra[local]) * rho[arbitro]

`ataque` es lo que un equipo genera (corners que saca, faltas que comete,
tarjetas que recibe) y `contra` lo que provoca en el rival. La media se ajusta
por maxima verosimilitud de Poisson, ponderada por antiguedad como Dixon-Coles
(`exp(-xi * dias)`), con una penalizacion `ridge` pequena que deja los
parametros identificados y frena a los equipos con pocos partidos. La
dispersion (`alpha`, Var = mu + alpha mu^2) sale por momentos de los residuos:
con `alpha` 0 queda Poisson.

**Arbitro**: `rho` es lo observado sobre lo esperado en sus partidos, encogido
hacia 1 con su numero de partidos: `(n * razon + k_ref) / (n + k_ref)`, con
`k_ref = 10`. Se alterna unas pocas veces con el ajuste de los equipos, para
que los equipos no se queden con el efecto de sus arbitros. Sin arbitro, o con
uno desconocido, el factor es 1.

La distribucion del total es la convolucion de los dos lados, de 0 a
`MAX_COUNT`. Como el modelo de goles, no ve ningun partido de la fecha que
estima ni posterior.

La linea base del criterio alterno (§8.5, tramo A, n.º 2) es
`LeagueAverageCount`: la misma distribucion con el promedio de la liga para
todos los equipos y sin arbitro.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date
from typing import Any

import numpy as np
from numpy.typing import NDArray
from scipy.optimize import minimize
from scipy.stats import nbinom, poisson

from app.engine.sports.evaluate import VOID
from app.engine.sports.markets import Period

FloatArray = NDArray[np.float64]

#: Mayor total que se modela. Ningun total de corners, faltas o tarjetas se acerca; en
#: los tiros queda fuera como mucho el 0,4 % de la masa.
MAX_COUNT = 60


@dataclass(frozen=True)
class StatRow:
    """Un partido con sus datos por tramo: `(periodo, dato) -> (local, visitante)`.

    Un dato que falta va en None o no va: nunca un cero inventado.
    """

    event_id: str
    competition: str
    season: str
    date: date
    home: str
    away: str
    referee: str | None
    stats: Mapping[tuple[Period, str], tuple[float | None, float | None]]
    #: Superficie del tenis (`Hard`, `Clay`, `Grass`, `Carpet`); None en los demas deportes.
    surface: str | None = None

    def pair(self, period: Period, stat: str) -> tuple[float, float] | None:
        value = self.stats.get((period, stat))
        if value is None or value[0] is None or value[1] is None:
            return None
        return float(value[0]), float(value[1])


def rows_before(
    history: Sequence[StatRow], stat: str, period: Period, as_of: date, window_days: int
) -> list[tuple[StatRow, tuple[float, float]]]:
    """Los partidos con el dato, estrictamente antes de `as_of` y dentro de la ventana, en orden."""
    out: list[tuple[StatRow, tuple[float, float]]] = []
    for row in history:
        if not row.date < as_of or (as_of - row.date).days > window_days:
            continue
        pair = row.pair(period, stat)
        if pair is not None:
            out.append((row, pair))
    out.sort(key=lambda item: (item[0].date, item[0].event_id))
    return out


def side_pmf(mean: float, alpha: float, max_count: int = MAX_COUNT) -> FloatArray:
    """La masa de un lado de 0 a `max_count`: binomial negativa, o Poisson con `alpha` 0."""
    k = np.arange(max_count + 1)
    if alpha <= 1e-9:
        pmf: FloatArray = np.asarray(poisson.pmf(k, mean), dtype=np.float64)
        return pmf
    size = 1.0 / alpha
    nb: FloatArray = np.asarray(nbinom.pmf(k, size, size / (size + mean)), dtype=np.float64)
    return nb


def total_pmf(mean_home: float, mean_away: float, alpha: float, max_count: int = MAX_COUNT) -> tuple[float, ...]:
    total = np.convolve(side_pmf(mean_home, alpha, max_count), side_pmf(mean_away, alpha, max_count))[: max_count + 1]
    total = total / total.sum()
    return tuple(float(p) for p in total)


def _one_side(means: tuple[float, float], alpha: float, side: str, max_count: int) -> tuple[float, ...]:
    if side not in ("home", "away"):
        raise ValueError(f"lado invalido: {side}")
    pmf = side_pmf(means[0] if side == "home" else means[1], alpha, max_count)
    return tuple(float(p) for p in pmf / pmf.sum())


def over_under(dist: Sequence[float], line: float) -> dict[str, float]:
    """Mas y menos de la linea. Con linea entera, la masa justo en ella es devolucion (`VOID`)."""
    if line < 0 or (line * 2) != math.floor(line * 2):
        raise ValueError(f"linea invalida: {line}")
    over = sum(p for k, p in enumerate(dist) if k > line)
    under = sum(p for k, p in enumerate(dist) if k < line)
    if line == math.floor(line):
        at = sum(p for k, p in enumerate(dist) if k == line)
        return {"over": over, "under": under, VOID: at}
    return {"over": over, "under": under}


def dispersion(values: FloatArray, means: FloatArray, weights: FloatArray) -> float:
    """`alpha` por momentos: E[(x - mu)^2 - x] = alpha mu^2. Nunca negativo."""
    denominator = float(np.dot(weights, means**2))
    if denominator <= 0:
        return 0.0
    return max(float(np.dot(weights, (values - means) ** 2 - values)) / denominator, 0.0)


@dataclass(frozen=True)
class FittedCount:
    teams: tuple[str, ...]
    attack: tuple[float, ...]
    against: tuple[float, ...]
    intercept: float
    home_advantage: float
    referees: Mapping[str, float]
    alpha: float
    known: frozenset[str]
    max_count: int = MAX_COUNT

    def referee_factor(self, referee: str | None) -> float:
        if referee is None:
            return 1.0
        return self.referees.get(referee, 1.0)

    def means(self, home: str, away: str, referee: str | None) -> tuple[float, float] | None:
        if home not in self.known or away not in self.known:
            return None
        i = self.teams.index(home)
        j = self.teams.index(away)
        rho = self.referee_factor(referee)
        mean_home = math.exp(self.intercept + self.home_advantage + self.attack[i] + self.against[j]) * rho
        mean_away = math.exp(self.intercept + self.attack[j] + self.against[i]) * rho
        return mean_home, mean_away

    def total_distribution(self, home: str, away: str, referee: str | None) -> tuple[float, ...] | None:
        means = self.means(home, away, referee)
        if means is None:
            return None
        return total_pmf(means[0], means[1], self.alpha, self.max_count)

    def side_distribution(self, home: str, away: str, referee: str | None, side: str) -> tuple[float, ...] | None:
        """La de un solo lado (`home` o `away`)."""
        means = self.means(home, away, referee)
        return None if means is None else _one_side(means, self.alpha, side, self.max_count)


@dataclass(frozen=True)
class CountModel:
    xi: float = 0.002
    window_days: int = 2 * 365
    #: Partidos minimos de un equipo en la ventana para estimarlo.
    min_matches: int = 6
    #: Partidos con los que el factor del arbitro pesa igual que el 1 hacia el que se encoge.
    k_ref: float = 10.0
    ridge: float = 1e-3
    referee_rounds: int = 3
    #: Hasta donde llega la distribucion. Los rebotes de un equipo de la NBA piden mas de 60.
    max_count: int = MAX_COUNT

    @property
    def name(self) -> str:
        return "count_negbin"

    def fit(self, history: Sequence[StatRow], stat: str, period: Period, as_of: date) -> FittedCount:
        past = rows_before(history, stat, period, as_of, self.window_days)
        if not past:
            return FittedCount((), (), (), 0.0, 0.0, {}, 0.0, frozenset())
        teams = tuple(sorted({r.home for r, _ in past} | {r.away for r, _ in past}))
        counts: Counter[str] = Counter()
        for r, _ in past:
            counts[r.home] += 1
            counts[r.away] += 1
        known = frozenset(t for t in teams if counts[t] >= self.min_matches)
        index = {t: n for n, t in enumerate(teams)}
        h = np.array([index[r.home] for r, _ in past])
        a = np.array([index[r.away] for r, _ in past])
        x = np.array([p[0] for _, p in past], dtype=np.float64)
        y = np.array([p[1] for _, p in past], dtype=np.float64)
        w = np.exp(-self.xi * np.array([(as_of - r.date).days for r, _ in past], dtype=np.float64))
        names = [r.referee for r, _ in past]

        referees: dict[str, float] = {}
        n = len(teams)
        params: FloatArray = np.zeros(2 * n + 2, dtype=np.float64)
        params[2 * n] = math.log(max(float(np.average(np.concatenate([x, y]))), 0.1))
        offset: NDArray[Any]
        for _ in range(max(self.referee_rounds, 1)):
            offset = np.log(np.array([referees.get(name, 1.0) if name else 1.0 for name in names]))
            params = _fit_means(params, h, a, x, y, w, offset, n, self.ridge)
            mean_home, mean_away = _means(params, h, a, n)
            referees = self._referee_factors(names, x + y, mean_home + mean_away, w)

        offset = np.log(np.array([referees.get(name, 1.0) if name else 1.0 for name in names]))
        mean_home, mean_away = _means(params, h, a, n)
        mean_home = mean_home * np.exp(offset)
        mean_away = mean_away * np.exp(offset)
        alpha = dispersion(np.concatenate([x, y]), np.concatenate([mean_home, mean_away]), np.concatenate([w, w]))
        return FittedCount(
            teams=teams,
            attack=tuple(float(v) for v in params[:n]),
            against=tuple(float(v) for v in params[n : 2 * n]),
            intercept=float(params[2 * n]),
            home_advantage=float(params[2 * n + 1]),
            referees=referees,
            alpha=alpha,
            known=known,
            max_count=self.max_count,
        )

    def _referee_factors(
        self, names: Sequence[str | None], observed: NDArray[Any], expected: NDArray[Any], weights: NDArray[Any]
    ) -> dict[str, float]:
        obs: dict[str, float] = {}
        exp: dict[str, float] = {}
        games: Counter[str] = Counter()
        for name, o, e, wt in zip(names, observed, expected, weights, strict=True):
            if not name:
                continue
            obs[name] = obs.get(name, 0.0) + float(wt * o)
            exp[name] = exp.get(name, 0.0) + float(wt * e)
            games[name] += 1
        factors: dict[str, float] = {}
        for name, count in games.items():
            ratio = obs[name] / exp[name] if exp[name] > 0 else 1.0
            factors[name] = (count * ratio + self.k_ref) / (count + self.k_ref)
        return dict(sorted(factors.items()))


@dataclass(frozen=True)
class CountShare(CountModel):
    """Un tramo estimado como una parte fija del partido completo: las faltas del primer
    tiempo, que el proveedor no manda en todos los partidos (2026-12-30).

    Se ajusta con el historial del **partido completo**. Si cada falta cae en el tramo con
    probabilidad `share`, sin depender de las demas, una binomial negativa de media `m` y
    dispersion `alpha` queda en otra de media `share * m` y la misma `alpha`.

    `share` se midio en 119 partidos de 18 ligas (2.782 faltas): 45,1 % (+-1,9), sin
    diferencias entre ligas (chi2 8,0 con 17 grados) y con la variacion entre partidos que
    da ese reparto (0,93 veces la binomial). No esta medido contra resultados futuros ni
    contra cuotas.
    """

    share: float = 0.45

    def __post_init__(self) -> None:
        if not 0.0 < self.share < 1.0:
            raise ValueError(f"la parte del tramo tiene que ser una fraccion: {self.share!r}")

    @property
    def name(self) -> str:
        return "count_share"

    def fit(self, history: Sequence[StatRow], stat: str, period: Period, as_of: date) -> FittedCount:
        fitted = super().fit(history, stat, Period.full, as_of)
        return replace(fitted, intercept=fitted.intercept + math.log(self.share))


def _means(params: FloatArray, h: NDArray[Any], a: NDArray[Any], n: int) -> tuple[FloatArray, FloatArray]:
    attack = params[:n]
    against = params[n : 2 * n]
    c = params[2 * n]
    home = params[2 * n + 1]
    return np.exp(c + home + attack[h] + against[a]), np.exp(c + attack[a] + against[h])


def poisson_nll(
    params: FloatArray,
    h: NDArray[Any],
    a: NDArray[Any],
    x: FloatArray,
    y: FloatArray,
    w: FloatArray,
    offset: FloatArray,
    n: int,
    ridge: float,
) -> tuple[float, FloatArray]:
    """Menos la log-verosimilitud de Poisson ponderada (sin factoriales) y su gradiente."""
    attack = params[:n]
    against = params[n : 2 * n]
    c = params[2 * n]
    home = params[2 * n + 1]
    log_h = c + home + attack[h] + against[a] + offset
    log_a = c + attack[a] + against[h] + offset
    mh = np.exp(log_h)
    ma = np.exp(log_a)
    value = -float(np.dot(w, x * log_h - mh + y * log_a - ma))
    value += ridge * float(np.dot(attack, attack) + np.dot(against, against))
    gh = w * (x - mh)
    ga = w * (y - ma)
    grad_attack = np.bincount(h, weights=gh, minlength=n) + np.bincount(a, weights=ga, minlength=n)
    grad_against = np.bincount(a, weights=gh, minlength=n) + np.bincount(h, weights=ga, minlength=n)
    grad = -np.concatenate([grad_attack, grad_against, [gh.sum() + ga.sum(), gh.sum()]])
    grad[:n] += 2.0 * ridge * attack
    grad[n : 2 * n] += 2.0 * ridge * against
    return value, grad


def _fit_means(
    start: FloatArray,
    h: NDArray[Any],
    a: NDArray[Any],
    x: FloatArray,
    y: FloatArray,
    w: FloatArray,
    offset: FloatArray,
    n: int,
    ridge: float,
) -> FloatArray:
    result = minimize(poisson_nll, start, args=(h, a, x, y, w, offset, n, ridge), jac=True, method="L-BFGS-B")
    params: FloatArray = np.asarray(result.x, dtype=np.float64)
    return params


@dataclass(frozen=True)
class FittedLeagueAverage:
    mean_home: float
    mean_away: float
    alpha: float
    max_count: int = MAX_COUNT

    def total_distribution(self, home: str, away: str, referee: str | None) -> tuple[float, ...] | None:
        return total_pmf(self.mean_home, self.mean_away, self.alpha, self.max_count)

    def side_distribution(self, home: str, away: str, referee: str | None, side: str) -> tuple[float, ...] | None:
        """La de un solo lado (`home` o `away`)."""
        return _one_side((self.mean_home, self.mean_away), self.alpha, side, self.max_count)


@dataclass(frozen=True)
class LeagueAverageCount:
    """Linea base del tramo A: el promedio de la liga hasta la fecha, misma distribucion."""

    xi: float = 0.002
    window_days: int = 2 * 365
    #: Partidos minimos de la liga para estimar.
    min_rows: int = 30
    max_count: int = MAX_COUNT

    @property
    def name(self) -> str:
        return "league_average"

    def fit(self, history: Sequence[StatRow], stat: str, period: Period, as_of: date) -> FittedLeagueAverage | None:
        past = rows_before(history, stat, period, as_of, self.window_days)
        if len(past) < self.min_rows:
            return None
        x = np.array([p[0] for _, p in past], dtype=np.float64)
        y = np.array([p[1] for _, p in past], dtype=np.float64)
        w = np.exp(-self.xi * np.array([(as_of - r.date).days for r, _ in past], dtype=np.float64))
        mean_home = float(np.average(x, weights=w))
        mean_away = float(np.average(y, weights=w))
        alpha = dispersion(
            np.concatenate([x, y]),
            np.concatenate([np.full_like(x, mean_home), np.full_like(y, mean_away)]),
            np.concatenate([w, w]),
        )
        return FittedLeagueAverage(mean_home, mean_away, alpha, self.max_count)
