"""Puntos del baloncesto por partido (Fase 6, tarea 5; opcion (a) del usuario).

Los puntos de cada lado son una normal bivariada:

    local     = m + localia + ofensiva[local] + defensiva[visitante] + e_local
    visitante = m + ofensiva[visitante] + defensiva[local] + e_visitante

con `defensiva` los puntos que un equipo deja hacer. Se ajusta por minimos
cuadrados ponderados por antiguedad (`exp(-xi * dias)`) con una penalizacion
`ridge` sobre ofensiva y defensiva, y la covarianza de (e_local, e_visitante)
sale de los residuos: el ritmo de un partido mueve a los dos lados a la vez, y
por eso el total varia mas que la diferencia.

**Opcion (a)** (decidida por el usuario el 2026-12-09): por partido y no por
posesion. Las posesiones necesitan las estadisticas de cada partido, que el
plan gratis de api-sports no alcanza a traer. Se pasa a posesiones con el plan
pago.

Las probabilidades salen de discretizar la normal en los enteros (correccion de
continuidad). En el partido completo no hay empate (hay prorroga): la masa de
la diferencia 0 se quita y se reparte. Con linea entera, la masa justo en la
linea es devolucion (`VOID`). El ganador del partido sigue saliendo de `Elo`.

La linea base del tramo A es `LeagueAveragePoints`: el promedio de la liga para
todos, con la misma normal.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any

import numpy as np
from numpy.typing import NDArray
from scipy.stats import norm

from app.engine.sports.evaluate import VOID
from app.engine.sports.markets import Period
from app.engine.sports.models.counts import StatRow, rows_before

FloatArray = NDArray[np.float64]

STAT = "points"
SIDES = ("home", "away")


def _check_line(line: float) -> bool:
    """Devuelve si la linea es entera; una de cuarto es un error."""
    if (line * 2) != math.floor(line * 2):
        raise ValueError(f"linea invalida: {line}")
    return line == math.floor(line)


def discrete_normal(mean: float, var: float, *, exclude_zero: bool = False) -> tuple[FloatArray, FloatArray]:
    """La normal en los enteros: `P(k) = Phi(k + 1/2) - Phi(k - 1/2)`, normalizada."""
    sd = math.sqrt(max(var, 1e-9))
    ks = np.arange(math.floor(mean - 8 * sd), math.ceil(mean + 8 * sd) + 1, dtype=np.float64)
    pmf: FloatArray = np.asarray(norm.cdf((ks + 0.5 - mean) / sd) - norm.cdf((ks - 0.5 - mean) / sd), dtype=np.float64)
    if exclude_zero:
        pmf = np.where(ks == 0, 0.0, pmf)
    return ks, pmf / pmf.sum()


def _over_under(ks: FloatArray, pmf: FloatArray, line: float, over: str, under: str) -> dict[str, float]:
    whole = _check_line(line)
    out = {over: float(pmf[ks > line].sum()), under: float(pmf[ks < line].sum())}
    if whole:
        out[VOID] = float(pmf[ks == line].sum())
    return out


@dataclass(frozen=True)
class _PointsDistribution:
    #: Covarianza de (local, visitante) alrededor de la media.
    covariance: tuple[tuple[float, float], tuple[float, float]]
    #: Si el tramo admite empate (la primera mitad si; el partido no).
    ties: bool

    def means(self, home: str, away: str) -> tuple[float, float] | None:
        raise NotImplementedError

    def total(self, home: str, away: str, line: float) -> dict[str, float] | None:
        means = self.means(home, away)
        if means is None:
            return None
        (vh, c), (_, va) = self.covariance
        ks, pmf = discrete_normal(means[0] + means[1], vh + va + 2 * c)
        return _over_under(ks, pmf, line, "over", "under")

    def team_total(self, home: str, away: str, side: str, line: float) -> dict[str, float] | None:
        if side not in SIDES:
            raise ValueError(f"lado invalido: {side}")
        means = self.means(home, away)
        if means is None:
            return None
        i = SIDES.index(side)
        ks, pmf = discrete_normal(means[i], self.covariance[i][i])
        return _over_under(ks, pmf, line, f"{side}_over", f"{side}_under")

    def handicap(self, home: str, away: str, line: float) -> dict[str, float] | None:
        """La linea va sumada al local: el local cubre si `diferencia + linea > 0`."""
        whole = _check_line(line)
        means = self.means(home, away)
        if means is None:
            return None
        (vh, c), (_, va) = self.covariance
        ks, pmf = discrete_normal(means[0] - means[1], vh + va - 2 * c, exclude_zero=not self.ties)
        out = {"home": float(pmf[ks + line > 0].sum()), "away": float(pmf[ks + line < 0].sum())}
        if whole:
            out[VOID] = float(pmf[ks + line == 0].sum())
        return out


@dataclass(frozen=True)
class FittedPoints(_PointsDistribution):
    teams: tuple[str, ...]
    offence: tuple[float, ...]
    defence: tuple[float, ...]
    intercept: float
    home_advantage: float
    known: frozenset[str]

    def means(self, home: str, away: str) -> tuple[float, float] | None:
        if home not in self.known or away not in self.known:
            return None
        i = self.teams.index(home)
        j = self.teams.index(away)
        return (
            self.intercept + self.home_advantage + self.offence[i] + self.defence[j],
            self.intercept + self.offence[j] + self.defence[i],
        )


def _weighted_covariance(
    rh: NDArray[Any], ra: NDArray[Any], w: NDArray[Any]
) -> tuple[tuple[float, float], tuple[float, float]]:
    total = float(w.sum())
    vh = float(np.dot(w, rh * rh)) / total
    va = float(np.dot(w, ra * ra)) / total
    c = float(np.dot(w, rh * ra)) / total
    return ((vh, c), (c, va))


@dataclass(frozen=True)
class PointsModel:
    xi: float = 0.004
    window_days: int = 2 * 365
    #: Partidos minimos de un equipo en la ventana para estimarlo.
    min_games: int = 10
    #: Penalizacion sobre ofensiva y defensiva, en puntos^2 por unidad de peso.
    ridge: float = 5.0

    @property
    def name(self) -> str:
        return "points_normal"

    def fit(self, history: Sequence[StatRow], period: Period, as_of: date) -> FittedPoints:
        ties = period is not Period.full
        past = rows_before(history, STAT, period, as_of, self.window_days)
        if not past:
            return FittedPoints(((1.0, 0.0), (0.0, 1.0)), ties, (), (), (), 0.0, 0.0, frozenset())
        teams = tuple(sorted({r.home for r, _ in past} | {r.away for r, _ in past}))
        games: Counter[str] = Counter()
        for r, _ in past:
            games[r.home] += 1
            games[r.away] += 1
        index = {t: n for n, t in enumerate(teams)}
        n = len(teams)
        m = len(past)
        w = np.exp(-self.xi * np.array([(as_of - r.date).days for r, _ in past], dtype=np.float64))

        # Dos observaciones por partido: la del local y la del visitante.
        design = np.zeros((2 * m, 2 + 2 * n))
        target = np.zeros(2 * m)
        for row_n, (r, (h, a)) in enumerate(past):
            i, j = index[r.home], index[r.away]
            design[2 * row_n, [0, 1, 2 + i, 2 + n + j]] = 1.0
            design[2 * row_n + 1, [0, 2 + j, 2 + n + i]] = 1.0
            target[2 * row_n] = h
            target[2 * row_n + 1] = a
        weights = np.repeat(w, 2)
        gram = design.T @ (design * weights[:, None])
        penalty = np.full(2 + 2 * n, self.ridge)
        penalty[:2] = 0.0
        beta = np.linalg.solve(gram + np.diag(penalty), design.T @ (weights * target))
        residual = target - design @ beta
        covariance = _weighted_covariance(residual[0::2], residual[1::2], w)
        return FittedPoints(
            covariance=covariance,
            ties=ties,
            teams=teams,
            offence=tuple(float(v) for v in beta[2 : 2 + n]),
            defence=tuple(float(v) for v in beta[2 + n :]),
            intercept=float(beta[0]),
            home_advantage=float(beta[1]),
            known=frozenset(t for t in teams if games[t] >= self.min_games),
        )


@dataclass(frozen=True)
class FittedLeaguePoints(_PointsDistribution):
    mean_home: float
    mean_away: float

    def means(self, home: str, away: str) -> tuple[float, float] | None:
        return self.mean_home, self.mean_away


@dataclass(frozen=True)
class LeagueAveragePoints:
    """Linea base del tramo A: el promedio de la liga hasta la fecha, misma normal."""

    xi: float = 0.004
    window_days: int = 2 * 365
    min_rows: int = 30

    @property
    def name(self) -> str:
        return "league_average"

    def fit(self, history: Sequence[StatRow], period: Period, as_of: date) -> FittedLeaguePoints | None:
        past = rows_before(history, STAT, period, as_of, self.window_days)
        if len(past) < self.min_rows:
            return None
        h = np.array([p[0] for _, p in past], dtype=np.float64)
        a = np.array([p[1] for _, p in past], dtype=np.float64)
        w = np.exp(-self.xi * np.array([(as_of - r.date).days for r, _ in past], dtype=np.float64))
        mean_home = float(np.average(h, weights=w))
        mean_away = float(np.average(a, weights=w))
        covariance = _weighted_covariance(h - mean_home, a - mean_away, w)
        return FittedLeaguePoints(covariance, period is not Period.full, mean_home, mean_away)
