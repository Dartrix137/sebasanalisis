"""Tenis (Fase 6, tarea 6): saque y resto, cadena de Markov y Elo por superficie.

**Cadena de Markov.** Con `p_a`, la frecuencia con la que el jugador A (el
local, el jugador 1 del proveedor) gana un punto con su saque, y `p_b`, la de B
con el suyo, el partido se arma por pisos, cada uno con su formula cerrada o
una recursion:

- juego al saque: `p^4 (1 + 4q + 10q^2) + 20 p^3 q^3 p^2 / (1 - 2pq)`, con
  `q = 1 - p` (el ultimo termino es el deuce);
- tie-break a 7 con diferencia de 2: recursion por punto; el que saca primero
  saca un punto, y despues dos cada uno. Desde 6-6, cada par de puntos tiene un
  saque de cada uno, y la probabilidad de ganarlo sale cerrada;
- set: recursion por juego, alternando el saque; a 6-6, tie-break. El primero
  en sacar el tie-break es el que saco primero en el set;
- partido: recursion por set, con la distribucion conjunta de los juegos de
  cada uno, de donde salen el total y la diferencia de juegos. El que saca
  primero en un set es el que no saco el ultimo juego del anterior (el
  tie-break cuenta como un juego).

Quien saca primero en el partido no se sabe antes del sorteo: la distribucion
es el promedio de los dos casos.

Simplificacion: todos los sets, tambien el ultimo, van con tie-break a 7 en el
6-6. Los Grand Slams juegan el ultimo set con un tie-break a 10, que cambia muy
poco el ganador y el total de juegos (el tie-break cuenta como un juego en los
dos casos).

**Saque y resto.** Lo que gana un jugador al saque y al resto, sobre los puntos
de los partidos de la misma superficie dentro de la ventana y antes de la
fecha, se encoge hacia el promedio del circuito en esa superficie con `k`
puntos (`(ganados + k * promedio) / (jugados + k)`). Cada partido se combina
como Barnett y Clarke: el saque de A contra B es el promedio de la superficie
mas lo que A saca por encima del promedio menos lo que B resta por encima del
suyo.

**Elo por superficie.** El `Elo` de siempre, sin ventaja de local, con un
ajuste separado por superficie sobre los sets ganados.

Una estimacion es la frecuencia que el modelo le asigna a cada resultado a
partir de los partidos anteriores: no anticipa el partido.
"""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date

import numpy as np
import numpy.typing as npt
from scipy.optimize import minimize

from app.engine.sports.evaluate import VOID
from app.engine.sports.events import AWAY, HOME, Event
from app.engine.sports.markets import Period
from app.engine.sports.models.counts import StatRow, over_under
from app.engine.sports.models.elo import Elo, FittedElo

FloatArray = npt.NDArray[np.float64]

SERVE_PLAYED = "service_points_played"
SERVE_WON = "service_points_won"
SETS = "sets"
#: El ranking ATP o WTA de cada jugador la semana del partido (version 2). No es
#: una estadistica del proveedor: lo arma la API con `sports_events.home_rank`.
RANK = "rank"

#: Superficies que el proveedor reporta; cualquier otra no entra al modelo.
SURFACES = ("Hard", "Clay", "Grass", "Carpet")

#: Ningun saque se estima por fuera de este rango: la cadena se degenera en 0 y 1.
_P_MIN, _P_MAX = 0.01, 0.99
#: Masa menor que esta no cuenta como posible (redondeo).
_EPS = 1e-12


def _check_p(p: float) -> None:
    if not 0.0 <= p <= 1.0:
        raise ValueError(f"probabilidad invalida: {p}")


def hold_probability(p: float) -> float:
    """Probabilidad de ganar un juego con el saque, ganando cada punto con `p`."""
    _check_p(p)
    q = 1.0 - p
    deuce = p * p / (1.0 - 2.0 * p * q) if p * q < 0.5 else 0.5
    return p**4 * (1.0 + 4.0 * q + 10.0 * q * q) + 20.0 * p**3 * q**3 * deuce


def tiebreak_probability(p_first: float, p_other: float) -> float:
    """Probabilidad de que gane el tie-break el que saca primero.

    `p_first`: lo que gana al saque el que saca primero; `p_other`, el otro.
    """
    _check_p(p_first)
    _check_p(p_other)
    on_serve, on_return = p_first, 1.0 - p_other
    # Desde 6-6: cada par de puntos lleva un saque de cada uno.
    both = on_serve * on_return
    none = (1.0 - on_serve) * (1.0 - on_return)
    from_six_all = both / (both + none) if both + none > 0 else 0.5

    states: dict[tuple[int, int], float] = {(0, 0): 1.0}
    won = 0.0
    for total in range(12):
        for x in range(total + 1):
            y = total - x
            mass = states.pop((x, y), 0.0)
            if mass == 0.0:
                continue
            first_serves = ((total + 1) // 2) % 2 == 0
            p_point = on_serve if first_serves else on_return
            for nx, ny, p in ((x + 1, y, p_point), (x, y + 1, 1.0 - p_point)):
                if nx == 7:
                    won += mass * p
                elif ny == 7:
                    pass
                else:
                    states[(nx, ny)] = states.get((nx, ny), 0.0) + mass * p
    return won + states.get((6, 6), 0.0) * from_six_all


def set_scores(p_a: float, p_b: float, a_serves_first: bool) -> dict[tuple[int, int], float]:
    """La distribucion del marcador final de un set `(juegos de A, juegos de B)`."""
    hold_a, hold_b = hold_probability(p_a), hold_probability(p_b)
    tiebreak_a = tiebreak_probability(p_a, p_b) if a_serves_first else 1.0 - tiebreak_probability(p_b, p_a)
    states: dict[tuple[int, int], float] = {(0, 0): 1.0}
    final: dict[tuple[int, int], float] = {}
    for total in range(13):
        for i in range(total + 1):
            j = total - i
            mass = states.pop((i, j), 0.0)
            if mass == 0.0:
                continue
            if i == 6 and j == 6:
                final[(7, 6)] = final.get((7, 6), 0.0) + mass * tiebreak_a
                final[(6, 7)] = final.get((6, 7), 0.0) + mass * (1.0 - tiebreak_a)
                continue
            a_serves = (total % 2 == 0) == a_serves_first
            p_game = hold_a if a_serves else 1.0 - hold_b
            for ni, nj, p in ((i + 1, j, p_game), (i, j + 1, 1.0 - p_game)):
                if (max(ni, nj) >= 6 and abs(ni - nj) >= 2) or max(ni, nj) == 7:
                    final[(ni, nj)] = final.get((ni, nj), 0.0) + mass * p
                else:
                    states[(ni, nj)] = states.get((ni, nj), 0.0) + mass * p
    return final


@dataclass(frozen=True)
class TennisDistribution:
    """Lo que la cadena le asigna a cada resultado del partido, con A de local."""

    best_of: int
    p_match: float
    #: Por set n (desde 1): (A lo gana, B lo gana). Lo que falta para 1 es que no se juegue.
    p_set: tuple[tuple[float, float], ...]
    #: Distribucion conjunta de los juegos: `games[a][b]`.
    games: tuple[tuple[float, ...], ...]
    #: Por set n: la probabilidad de cada marcador `(juegos de A, juegos de B)`. Suma la de
    #: que ese set se juegue.
    set_games: tuple[Mapping[tuple[int, int], float], ...] = ()

    def winner(self) -> dict[str, float]:
        return {HOME: self.p_match, AWAY: 1.0 - self.p_match}

    def set_winner(self, set_number: int) -> dict[str, float] | None:
        """El ganador del set; si puede no jugarse, la devolucion va en `VOID`."""
        if not 1 <= set_number <= self.best_of:
            return None
        a, b = self.p_set[set_number - 1]
        out = {HOME: a, AWAY: b}
        if set_number > self.best_of // 2 + 1:
            out[VOID] = max(1.0 - a - b, 0.0)
        return out

    def games_total(self) -> tuple[float, ...]:
        size = len(self.games)
        totals = [0.0] * (2 * size - 1)
        for a, row in enumerate(self.games):
            for b, p in enumerate(row):
                totals[a + b] += p
        return tuple(totals)

    def games_diff(self) -> dict[int, float]:
        out: dict[int, float] = defaultdict(float)
        for a, row in enumerate(self.games):
            for b, p in enumerate(row):
                if p > _EPS:
                    out[a - b] += p
        return dict(out)

    def sets_total(self) -> tuple[float, ...]:
        """Cuantos sets se juegan: el partido acaba en n si se juega el n y no el n + 1."""
        need = self.best_of // 2 + 1
        played = [1.0] * need + [a + b for a, b in self.p_set[need:]] + [0.0]
        return tuple([0.0] * need + [max(p - q, 0.0) for p, q in zip(played[need - 1 :], played[need:], strict=False)])

    def total_sets(self, line: float) -> dict[str, float]:
        return over_under(self.sets_total(), line)

    def total(self, line: float) -> dict[str, float]:
        return over_under(self.games_total(), line)

    def games_over_under(self, line: float, side: str | None, set_number: int | None) -> dict[str, float] | None:
        """Mas y menos de los juegos: de los dos o de uno (`side`), del partido o de un set.
        Si el set puede no jugarse, esa parte es devolucion."""
        if set_number is None:
            scores = {(a, b): p for a, row in enumerate(self.games) for b, p in enumerate(row)}
        elif 1 <= set_number <= len(self.set_games):
            scores = dict(self.set_games[set_number - 1])
        else:
            return None
        dist = [0.0] * (max(a + b for a, b in scores) + 1)
        for (a, b), p in scores.items():
            dist[a + b if side is None else a if side == HOME else b] += p
        out = over_under(dist, line)
        if set_number is not None and set_number > self.best_of // 2 + 1:
            out[VOID] = out.get(VOID, 0.0) + max(1.0 - sum(dist), 0.0)
        return out if side is None else {k if k == VOID else f"{side}_{k}": p for k, p in out.items()}

    def handicap(self, line: float) -> dict[str, float]:
        """La linea va sumada al local: el local cubre si `diferencia + linea > 0`."""
        if (line * 2) != np.floor(line * 2):
            raise ValueError(f"linea invalida: {line}")
        diff = self.games_diff()
        out = {
            HOME: sum(p for d, p in diff.items() if d + line > 0),
            AWAY: sum(p for d, p in diff.items() if d + line < 0),
        }
        if line == np.floor(line):
            out[VOID] = sum(p for d, p in diff.items() if d + line == 0)
        return out


def _match(p_a: float, p_b: float, best_of: int, a_serves_first: bool) -> tuple[float, list[list[float]], FloatArray, list[dict[tuple[int, int], float]]]:
    need = best_of // 2 + 1
    size = 7 * best_of + 1
    scores = {first: set_scores(p_a, p_b, first) for first in (True, False)}
    p_set_a = {first: sum(p for (a, b), p in s.items() if a > b) for first, s in scores.items()}

    start = np.zeros((size, size))
    start[0, 0] = 1.0
    states: dict[tuple[int, int, bool], FloatArray] = {(0, 0, a_serves_first): start}
    final = np.zeros((size, size))
    won = 0.0
    per_set: list[list[float]] = []
    per_set_games: list[dict[tuple[int, int], float]] = []
    for _ in range(best_of):
        set_a = set_b = 0.0
        set_games: dict[tuple[int, int], float] = defaultdict(float)
        following: dict[tuple[int, int, bool], FloatArray] = {}
        for (sa, sb, first), grid in states.items():
            mass = float(grid.sum())
            set_a += mass * p_set_a[first]
            set_b += mass * (1.0 - p_set_a[first])
            for (ga, gb), p in scores[first].items():
                set_games[(ga, gb)] += mass * p
                shifted = np.zeros((size, size))
                shifted[ga:, gb:] = grid[: size - ga, : size - gb] * p
                key = (sa + (ga > gb), sb + (gb > ga), first if (ga + gb) % 2 == 0 else not first)
                if key[0] == need or key[1] == need:
                    final += shifted
                    if key[0] == need:
                        won += float(shifted.sum())
                else:
                    previous = following.get(key)
                    following[key] = shifted if previous is None else np.add(previous, shifted)
        per_set.append([set_a, set_b])
        per_set_games.append(set_games)
        states = following
    return won, per_set, final, per_set_games


def match_distribution(p_a: float, p_b: float, best_of: int) -> TennisDistribution:
    """La cadena de Markov del partido. `p_a`, `p_b`: lo que gana cada uno al saque."""
    if best_of not in (3, 5):
        raise ValueError(f"best_of invalido: {best_of}")
    _check_p(p_a)
    _check_p(p_b)
    halves = [_match(p_a, p_b, best_of, first) for first in (True, False)]
    p_match = (halves[0][0] + halves[1][0]) / 2.0
    p_set = tuple(
        ((x[0] + y[0]) / 2.0, (x[1] + y[1]) / 2.0) for x, y in zip(halves[0][1], halves[1][1], strict=True)
    )
    grid = (halves[0][2] + halves[1][2]) / 2.0
    games = tuple(tuple(float(v) for v in row) for row in grid)
    set_games = tuple(
        {k: (x.get(k, 0.0) + y.get(k, 0.0)) / 2.0 for k in sorted(x.keys() | y.keys())}
        for x, y in zip(halves[0][3], halves[1][3], strict=True)
    )
    return TennisDistribution(best_of, p_match, p_set, games, set_games)


# ---------- Saque y resto ----------


@dataclass(frozen=True)
class SurfacePoints:
    """Los puntos de una superficie: lo que gana el circuito al saque y cada jugador."""

    average: float
    #: Por jugador: (puntos jugados con su saque, ganados).
    serve: Mapping[str, tuple[float, float]]
    #: Por jugador: (puntos jugados al resto, ganados).
    returns: Mapping[str, tuple[float, float]]
    matches: Mapping[str, int]


def _serve_pair(row: StatRow) -> tuple[tuple[float, float], tuple[float, float]] | None:
    played = row.pair(Period.full, SERVE_PLAYED)
    won = row.pair(Period.full, SERVE_WON)
    if played is None or won is None:
        return None
    if min(played) <= 0 or not (0 <= won[0] <= played[0] and 0 <= won[1] <= played[1]):
        return None
    return (played[0], won[0]), (played[1], won[1])


def _in_window(row: StatRow, as_of: date, window_days: int) -> bool:
    return row.date < as_of and (as_of - row.date).days <= window_days


def surface_points(history: Sequence[StatRow], as_of: date, window_days: int) -> dict[str, SurfacePoints]:
    """Suma los puntos al saque y al resto por superficie, antes de `as_of`."""
    serve: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(lambda: [0.0, 0.0]))
    returns: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(lambda: [0.0, 0.0]))
    matches: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for row in history:
        if row.surface not in SURFACES or not _in_window(row, as_of, window_days):
            continue
        pair = _serve_pair(row)
        if pair is None:
            continue
        s = row.surface
        for player, own, rival in ((row.home, pair[0], pair[1]), (row.away, pair[1], pair[0])):
            serve[s][player][0] += own[0]
            serve[s][player][1] += own[1]
            returns[s][player][0] += rival[0]
            returns[s][player][1] += rival[0] - rival[1]
            matches[s][player] += 1
    out: dict[str, SurfacePoints] = {}
    for s, players in serve.items():
        played = sum(v[0] for v in players.values())
        won = sum(v[1] for v in players.values())
        out[s] = SurfacePoints(
            won / played,
            {p: (v[0], v[1]) for p, v in players.items()},
            {p: (v[0], v[1]) for p, v in returns[s].items()},
            dict(matches[s]),
        )
    return out


def _shrink(counts: tuple[float, float], prior: float, k: float) -> float:
    played, won = counts
    return (won + k * prior) / (played + k)


def _combine(points: SurfacePoints, a: str, b: str, k: float) -> tuple[float, float]:
    avg = points.average
    f_a, f_b = _shrink(points.serve[a], avg, k), _shrink(points.serve[b], avg, k)
    g_a, g_b = _shrink(points.returns[a], 1.0 - avg, k), _shrink(points.returns[b], 1.0 - avg, k)
    p_a = avg + (f_a - avg) - (g_b - (1.0 - avg))
    p_b = avg + (f_b - avg) - (g_a - (1.0 - avg))
    return min(max(p_a, _P_MIN), _P_MAX), min(max(p_b, _P_MIN), _P_MAX)


def serve_probabilities(
    history: Sequence[StatRow], player: str, surface: str, as_of: date, *, k: float = 300.0, window_days: int = 730
) -> float | None:
    """Lo que gana `player` al saque en `surface`, encogido hacia el promedio. None sin datos."""
    points = surface_points(history, as_of, window_days).get(surface)
    if points is None or player not in points.serve:
        return None
    return _shrink(points.serve[player], points.average, k)


def return_probabilities(
    history: Sequence[StatRow], player: str, surface: str, as_of: date, *, k: float = 300.0, window_days: int = 730
) -> float | None:
    """Lo que gana `player` al resto en `surface`, encogido hacia el promedio. None sin datos."""
    points = surface_points(history, as_of, window_days).get(surface)
    if points is None or player not in points.returns:
        return None
    return _shrink(points.returns[player], 1.0 - points.average, k)


def point_probabilities(
    history: Sequence[StatRow],
    a: str,
    b: str,
    surface: str,
    as_of: date,
    *,
    k: float = 300.0,
    window_days: int = 730,
) -> tuple[float, float] | None:
    """El saque de A contra B y el de B contra A (Barnett y Clarke). None sin datos de alguno."""
    points = surface_points(history, as_of, window_days).get(surface)
    if points is None or a not in points.serve or b not in points.serve:
        return None
    return _combine(points, a, b, k)


# ---------- Modelos que ajusta la API ----------


@dataclass(frozen=True)
class FittedTennisMarkov:
    points: Mapping[str, SurfacePoints]
    k: float
    min_matches: int

    def point_probabilities(self, home: str, away: str, surface: str | None) -> tuple[float, float] | None:
        points = self.points.get(surface) if surface is not None else None
        if points is None:
            return None
        if min(points.matches.get(home, 0), points.matches.get(away, 0)) < self.min_matches:
            return None
        return _combine(points, home, away, self.k)

    def distribution(self, home: str, away: str, surface: str | None, best_of: int | None) -> TennisDistribution | None:
        if best_of not in (3, 5):
            return None
        pair = self.point_probabilities(home, away, surface)
        if pair is None:
            return None
        return match_distribution(pair[0], pair[1], best_of)


@dataclass(frozen=True)
class TennisMarkov:
    k: float = 300.0
    window_days: int = 730
    #: Partidos minimos de un jugador en la superficie, con datos de saque, para estimarlo.
    min_matches: int = 5

    @property
    def name(self) -> str:
        return "tennis_markov"

    def fit(self, history: Sequence[StatRow], as_of: date) -> FittedTennisMarkov:
        return FittedTennisMarkov(surface_points(history, as_of, self.window_days), self.k, self.min_matches)


def _log_rank(rank: float, cap: float) -> float:
    return math.log(min(max(rank, 1.0), cap))


def _known_rank(value: float | None) -> float | None:
    return value if value is not None and value > 0 else None


@dataclass(frozen=True)
class FittedTennisRanked:
    """La version 2 ajustada: el saque de A contra B sale de

    `logit p = base[superficie] + saque[A] - resto[B] + peso * (log rank B - log rank A)`.
    """

    base: Mapping[str, float]
    #: Base de una superficie sin partidos en el historial: el promedio por puntos.
    pooled: float
    rank_weight: float
    serve: Mapping[str, float]
    returns: Mapping[str, float]
    #: El ultimo ranking conocido de cada jugador en el historial.
    last_rank: Mapping[str, float]
    rank_cap: float

    def _rank(self, player: str, given: float | None) -> float | None:
        known = _known_rank(given)
        return known if known is not None else self.last_rank.get(player)

    def point_probabilities(
        self, home: str, away: str, surface: str | None, ranks: tuple[float | None, float | None] | None = None
    ) -> tuple[float, float] | None:
        if surface not in SURFACES:
            return None
        given = ranks or (None, None)
        rank_a, rank_b = self._rank(home, given[0]), self._rank(away, given[1])
        if rank_a is None or rank_b is None:
            return None
        base = self.base.get(surface, self.pooled)
        la, lb = _log_rank(rank_a, self.rank_cap), _log_rank(rank_b, self.rank_cap)

        def serve(x: str, y: str, lx: float, ly: float) -> float:
            eta = base + self.serve.get(x, 0.0) - self.returns.get(y, 0.0) + self.rank_weight * (ly - lx)
            return min(max(1.0 / (1.0 + math.exp(-eta)), _P_MIN), _P_MAX)

        return serve(home, away, la, lb), serve(away, home, lb, la)

    def distribution(
        self,
        home: str,
        away: str,
        surface: str | None,
        best_of: int | None,
        ranks: tuple[float | None, float | None] | None = None,
    ) -> TennisDistribution | None:
        if best_of not in (3, 5):
            return None
        pair = self.point_probabilities(home, away, surface, ranks)
        if pair is None:
            return None
        return match_distribution(pair[0], pair[1], best_of)


@dataclass(frozen=True)
class TennisRanked:
    """Version 2 del tenis (2026-12-15): saque y resto contra quien, con el ranking.

    Una regresion logistica sobre los puntos al saque de cada partido del
    circuito, con una base por superficie, el saque y el resto de cada jugador
    (los dos a la vez, asi cada uno se mide contra la fuerza de sus rivales) y
    el logaritmo del ranking ATP o WTA de esa semana. La penalizacion `ridge`
    encoge el saque y el resto de cada jugador hacia cero, es decir, hacia lo
    que dice su ranking: con pocos partidos manda el ranking, y con muchos, sus
    puntos. El resultado alimenta la misma cadena de Markov de la version 1.

    El ranking de cada partido va en `StatRow` como el dato `RANK` del partido
    completo. Un ranking que falta en el historial toma el ultimo conocido del
    jugador, y si no tiene ninguno, `rank_cap`. Para estimar un partido hace
    falta el ranking de los dos (del partido o, si no, el ultimo del historial).

    Elegido con los partidos del 19 de octubre al 8 de noviembre de 2026
    (`docs/superpowers/specs/2026-12-15-tenis-fuerza-del-rival-design.md`):
    no es un backtest y no valida ningun mercado.
    """

    ridge: float = 200.0
    window_days: int = 730
    #: Ranking a partir del cual todos cuentan igual (y el de quien no tiene).
    rank_cap: float = 2000.0

    @property
    def name(self) -> str:
        return "tennis_ranked"

    def fit(self, history: Sequence[StatRow], as_of: date) -> FittedTennisRanked:
        rows = sorted(
            (r for r in history if r.surface in SURFACES and _in_window(r, as_of, self.window_days)),
            key=lambda r: r.date,
        )
        last_rank: dict[str, float] = {}
        obs: list[tuple[str, str, str, float, float, float | None, float | None]] = []
        for row in rows:
            raw = row.stats.get((Period.full, RANK)) or (None, None)
            rank_home, rank_away = _known_rank(raw[0]), _known_rank(raw[1])
            for player, rank in ((row.home, rank_home), (row.away, rank_away)):
                if rank is not None:
                    last_rank[player] = rank
            pair = _serve_pair(row)
            if pair is None:
                continue
            assert row.surface is not None
            obs.append((row.home, row.away, row.surface, pair[0][0], pair[0][1], rank_home, rank_away))
            obs.append((row.away, row.home, row.surface, pair[1][0], pair[1][1], rank_away, rank_home))

        if not obs:
            return FittedTennisRanked({}, 0.5, 0.0, {}, {}, last_rank, self.rank_cap)

        def log_rank(player: str, rank: float | None) -> float:
            known = rank if rank is not None else last_rank.get(player, self.rank_cap)
            return _log_rank(known, self.rank_cap)

        players = sorted({o[0] for o in obs})
        index = {p: i for i, p in enumerate(players)}
        surfaces = sorted({o[2] for o in obs})
        s_index = {s: i for i, s in enumerate(surfaces)}
        n_p, n_s = len(players), len(surfaces)
        server = np.array([index[o[0]] for o in obs])
        receiver = np.array([index[o[1]] for o in obs])
        surface = np.array([s_index[o[2]] for o in obs])
        played = np.array([o[3] for o in obs])
        won = np.array([o[4] for o in obs])
        gap = np.array([log_rank(o[1], o[6]) - log_rank(o[0], o[5]) for o in obs])
        ridge = self.ridge

        def objective(x: FloatArray) -> tuple[float, FloatArray]:
            base, weight = x[:n_s], x[n_s]
            serve, ret = x[n_s + 1 : n_s + 1 + n_p], x[n_s + 1 + n_p :]
            eta = base[surface] + serve[server] - ret[receiver] + weight * gap
            log_p = -np.logaddexp(0.0, -eta)
            log_q = -np.logaddexp(0.0, eta)
            value = -float(np.sum(won * log_p + (played - won) * log_q))
            value += 0.5 * ridge * float(np.sum(serve**2) + np.sum(ret**2))
            residual = won - played * np.exp(log_p)
            grad = np.concatenate(
                [
                    -np.bincount(surface, residual, n_s),
                    [-float(np.sum(residual * gap))],
                    -np.bincount(server, residual, n_p) + ridge * serve,
                    np.bincount(receiver, residual, n_p) + ridge * ret,
                ]
            )
            return value, grad

        start = np.zeros(n_s + 1 + 2 * n_p)
        start[:n_s] = 0.5
        solution = minimize(objective, start, jac=True, method="L-BFGS-B")
        x = solution.x
        base = {s: float(x[s_index[s]]) for s in surfaces}
        weights = np.bincount(surface, played, n_s)
        pooled = float(np.sum(x[:n_s] * weights) / np.sum(weights))
        return FittedTennisRanked(
            base,
            pooled,
            float(x[n_s]),
            {p: float(x[n_s + 1 + i]) for p, i in index.items()},
            {p: float(x[n_s + 1 + n_p + i]) for p, i in index.items()},
            last_rank,
            self.rank_cap,
        )


@dataclass(frozen=True)
class FittedSurfaceElo:
    by_surface: Mapping[str, FittedElo]

    def estimate(self, home: str, away: str, surface: str | None) -> dict[str, float] | None:
        fitted = self.by_surface.get(surface) if surface is not None else None
        if fitted is None:
            return None
        return fitted.estimate(home, away)


@dataclass(frozen=True)
class SurfaceElo:
    k: float = 32.0
    initial: float = 1500.0
    #: Partidos minimos de un jugador en la superficie para estimarlo.
    min_games: int = 10
    window_days: int = 730

    @property
    def name(self) -> str:
        return "tennis_elo"

    def fit(self, history: Sequence[StatRow], as_of: date) -> FittedSurfaceElo:
        events: dict[str, list[Event]] = defaultdict(list)
        for row in history:
            if row.surface not in SURFACES or not _in_window(row, as_of, self.window_days):
                continue
            sets = row.pair(Period.full, SETS)
            if sets is None:
                continue
            events[row.surface].append(
                Event(row.event_id, row.competition, row.season, row.date, row.home, row.away, int(sets[0]), int(sets[1]))
            )
        elo = Elo(k=self.k, home_advantage=0.0, initial=self.initial, min_games=self.min_games)
        return FittedSurfaceElo({s: elo.fit(sorted(evs, key=lambda e: e.date), as_of) for s, evs in events.items()})
