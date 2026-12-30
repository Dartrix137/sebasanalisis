"""Une cada mercado del catalogo con su modelo (Fase 6, tarea 5).

`probabilities` recibe el mercado, el tramo, la linea y el contexto del partido
(los equipos, el arbitro y los modelos ya ajustados, por mercado y tramo) y
devuelve la probabilidad de cada opcion, con la devolucion en `VOID` si la
linea es entera. Es lo que consume `evaluate.evaluate_selection`.

Si no puede estimar, devuelve None y deja el motivo en `ctx.missing`, para que
la respuesta diga "informacion insuficiente" con lo que falta, nunca un numero
inventado (foco 5 del plan):

- `MISSING_STAT`: no hay modelo de ese dato y tramo; por ejemplo, la liga no
  trae estadisticas de sus partidos, o no hay historial.
- `MISSING_TEAM`: el modelo no conoce a un equipo (pocos partidos).
- `MISSING_LINE`: el mercado va con linea y no vino.
- `MISSING_EVENT`: al partido le falta un dato que el modelo necesita (en el
  tenis, la superficie o a cuantos sets se juega).

Que modelo usa cada mercado:

- goles del futbol: `DixonColes` (cada tramo con su propio ajuste);
- ganador (1X2), doble oportunidad, ambos marcan y empate no valido: la misma
  matriz de marcadores de `DixonColes`. En el empate no valido, el empate va en
  `VOID`; en la doble oportunidad las tres opciones suman 2 (ganan dos);
- handicap asiatico: la diferencia de goles de esa matriz. En una linea de cuarto (tambien
  en las amarillas) cada
  probabilidad es el promedio de sus dos lineas vecinas (`markets.split_line`): asi la de
  ganar es la parte del monto que se espera ganar, la de `VOID` la que se espera de
  vuelta, y `edge = p * o + p_void - 1` sigue siendo exacta;
- goles de un equipo: el margen de esa misma matriz, con `side`;
- corners, faltas y amarillas: `CountModel` (o su linea base). Los corners de un
  equipo, la distribucion de su lado con el mismo ajuste;
- ganador del baloncesto: `Elo`;
- rebotes y asistencias de un equipo de la NBA: `CountModel`, como los corners;
- total, total por equipo y handicap del baloncesto: `PointsModel` (o su linea
  base). El total por equipo es un mercado por lado: se pide con `side`.

- jugadores de la NBA: `PlayerPropModel`, con el jugador en `ctx.player`; si
  no estima, el motivo es el suyo (`jugador` o `minutos`).

- tenis: `TennisMarkov` (la cadena de Markov) o `TennisRanked` (la version 2,
  con el ranking en `ctx.ranks`) para todos sus mercados, o
  `SurfaceElo` solo para el ganador. El ganador de un set se pide con
  `set_number`, y la linea del handicap de juegos va con el signo del local. El
  total de sets sale de la probabilidad de que se juegue cada uno. Los juegos de un
  jugador y los de un set salen de la misma cadena; un set que puede no jugarse lleva
  esa parte en `VOID`.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

import numpy as np
import numpy.typing as npt

from app.engine.sports.evaluate import VOID
from app.engine.sports.events import AWAY, DRAW, HOME
from app.engine.sports.markets import (
    TEAM_BOX_MARKETS,
    MarketKind,
    MarketSpec,
    Period,
    Sport,
    split_line,
)
from app.engine.sports.models.basketball_players import FittedPlayerProps
from app.engine.sports.models.basketball_points import FittedLeaguePoints, FittedPoints
from app.engine.sports.models.counts import FittedCount, FittedLeagueAverage, over_under
from app.engine.sports.models.dixon_coles import FittedDixonColes
from app.engine.sports.models.elo import FittedElo
from app.engine.sports.models.tennis import (
    FittedSurfaceElo,
    FittedTennisMarkov,
    FittedTennisRanked,
    TennisDistribution,
)

#: El dato de los mercados de juegos del tenis.
GAMES = "games"

MISSING_STAT = "estadistica"
MISSING_TEAM = "equipo"
MISSING_LINE = "linea"
MISSING_EVENT = "partido"

Fitted = (
    FittedCount
    | FittedLeagueAverage
    | FittedDixonColes
    | FittedPoints
    | FittedLeaguePoints
    | FittedElo
    | FittedTennisMarkov
    | FittedTennisRanked
    | FittedSurfaceElo
    | FittedPlayerProps
)


@dataclass
class EventContext:
    home: str
    away: str
    referee: str | None = None
    #: Modelos ajustados con lo anterior al partido, por (mercado, tramo).
    fitted: Mapping[tuple[str, Period], Fitted] = field(default_factory=dict)
    #: Tenis: la superficie y a cuantos sets se juega.
    surface: str | None = None
    best_of: int | None = None
    #: Mercados de jugador: el id del jugador.
    player: str | None = None
    #: Tenis: el ranking de cada jugador la semana del partido (None si no se sabe).
    ranks: tuple[float | None, float | None] | None = None
    #: Lo que falto para estimar; lo llena `probabilities`.
    missing: list[str] = field(default_factory=list)


def goals_distribution(fitted: FittedDixonColes, home: str, away: str) -> tuple[float, ...] | None:
    """La distribucion del total de goles, de la matriz de marcadores."""
    matrix = fitted.score_matrix(home, away)
    if matrix is None:
        return None
    size = matrix.shape[0]
    totals = np.zeros(2 * size - 1)
    for i in range(size):
        totals[i : i + size] += matrix[i]
    totals = totals / totals.sum()
    return tuple(float(p) for p in totals)


def _count_total(
    spec: MarketSpec, fitted: Fitted, ctx: EventContext, line: float, side: str | None
) -> dict[str, float] | None:
    """Mas y menos de un conteo: de los dos equipos, o de uno con `side`."""
    dist: Sequence[float] | None
    if isinstance(fitted, FittedDixonColes):
        dist = (
            goals_distribution(fitted, ctx.home, ctx.away)
            if side is None
            else team_goals_distribution(fitted, ctx.home, ctx.away, side)
        )
    elif isinstance(fitted, FittedCount | FittedLeagueAverage):
        dist = (
            fitted.total_distribution(ctx.home, ctx.away, ctx.referee)
            if side is None
            else fitted.side_distribution(ctx.home, ctx.away, ctx.referee, side)
        )
    else:
        raise TypeError(f"{type(fitted).__name__} no sirve para {spec.key}")
    if dist is None:
        return None
    parts = split_line(line) if spec.quarter_lines else (line,)
    probs: dict[str, float] = {}
    for part in parts:
        for key, value in over_under(dist, part).items():
            probs[key] = probs.get(key, 0.0) + value / len(parts)
    return probs if side is None else {k if k == VOID else f"{side}_{k}": p for k, p in probs.items()}


def team_goals_distribution(fitted: FittedDixonColes, home: str, away: str, side: str) -> tuple[float, ...] | None:
    """La distribucion de los goles de un equipo: el margen de la matriz de marcadores."""
    matrix = fitted.score_matrix(home, away)
    if matrix is None:
        return None
    goals = matrix.sum(axis=1 if side == HOME else 0)
    return tuple(float(p) for p in goals / goals.sum())


def _football_result(spec: MarketSpec, fitted: FittedDixonColes, home: str, away: str) -> dict[str, float] | None:
    """Los mercados que se deciden con el marcador, de la matriz de marcadores."""
    if spec.kind is MarketKind.both_score:
        matrix = fitted.score_matrix(home, away)
        if matrix is None:
            return None
        yes = float(matrix[1:, 1:].sum() / matrix.sum())
        return {"yes": yes, "no": 1.0 - yes}
    result = fitted.estimate(home, away)
    if result is None or spec.kind is MarketKind.result:
        return result
    if spec.kind is MarketKind.winner:
        return {HOME: result[HOME], AWAY: result[AWAY], VOID: result[DRAW]}
    return {
        "home_draw": result[HOME] + result[DRAW],
        "home_away": result[HOME] + result[AWAY],
        "draw_away": result[DRAW] + result[AWAY],
    }


def goal_handicap(matrix: npt.NDArray[np.float64], line: float) -> dict[str, float]:
    """El handicap asiatico de una matriz de marcadores (filas del local). La linea va
    sumada al local."""
    goals = np.arange(matrix.shape[0])
    margin = goals[:, None] - goals[None, :]
    out = {HOME: 0.0, AWAY: 0.0, VOID: 0.0}
    parts = split_line(line)
    for part in parts:
        for key, mask in ((HOME, margin + part > 0), (AWAY, margin + part < 0), (VOID, margin + part == 0)):
            out[key] += float(matrix[mask].sum() / matrix.sum()) / len(parts)
    return out if out[VOID] > 0 else {HOME: out[HOME], AWAY: out[AWAY]}


_SCORE_KINDS = frozenset(
    {MarketKind.result, MarketKind.double_chance, MarketKind.both_score, MarketKind.winner}
)


def _tennis(
    spec: MarketSpec, fitted: Fitted, line: float | None, ctx: EventContext, side: str | None, set_number: int | None
) -> dict[str, float] | None:
    if isinstance(fitted, FittedSurfaceElo) and spec.kind is MarketKind.winner:
        return fitted.estimate(ctx.home, ctx.away, ctx.surface)
    dist: TennisDistribution | None
    if isinstance(fitted, FittedTennisRanked):
        dist = fitted.distribution(ctx.home, ctx.away, ctx.surface, ctx.best_of, ctx.ranks)
    elif isinstance(fitted, FittedTennisMarkov):
        dist = fitted.distribution(ctx.home, ctx.away, ctx.surface, ctx.best_of)
    else:
        raise TypeError(f"{type(fitted).__name__} no sirve para {spec.key}")
    if dist is None:
        return None
    if spec.kind is MarketKind.winner:
        return dist.winner()
    if spec.kind is MarketKind.set_winner:
        assert set_number is not None
        return dist.set_winner(set_number)
    assert line is not None
    if spec.stat == GAMES and spec.kind in (MarketKind.total, MarketKind.team_total):
        return dist.games_over_under(line, side, set_number)
    if spec.kind is MarketKind.total:
        return dist.total_sets(line)
    if spec.kind is MarketKind.handicap:
        return dist.handicap(line)
    raise TypeError(f"{type(fitted).__name__} no sirve para {spec.key}")


def probabilities(
    spec: MarketSpec,
    period: Period,
    line: float | None,
    ctx: EventContext,
    side: str | None = None,
    set_number: int | None = None,
) -> dict[str, float] | None:
    if period not in spec.periods:
        raise ValueError(f"{spec.key} no tiene el tramo {period.value}")
    if spec.kind is MarketKind.team_total and side not in ("home", "away"):
        raise ValueError(f"{spec.key} es un mercado por lado: falta side='home' o 'away'")
    if period is Period.set and (set_number is None or set_number < 1):
        raise ValueError(f"{spec.key} necesita el numero de set (desde 1)")
    if (spec.kind is MarketKind.player_total) != (ctx.player is not None):
        raise ValueError(f"{spec.key}: el jugador va solo en los mercados de jugador")
    if spec.needs_line and line is None:
        ctx.missing.append(MISSING_LINE)
        return None
    fitted = ctx.fitted.get((spec.key, period))
    if fitted is None:
        ctx.missing.append(MISSING_STAT)
        return None

    probs: dict[str, float] | None
    if spec.kind is MarketKind.player_total:
        if not isinstance(fitted, FittedPlayerProps):
            raise TypeError(f"{type(fitted).__name__} no sirve para {spec.key}")
        assert line is not None and ctx.player is not None
        probs, reason = fitted.estimate(ctx.player, ctx.home, ctx.away, line)
        if probs is None:
            ctx.missing.append(reason or MISSING_TEAM)
            return None
        return probs
    if spec.sport is Sport.tennis:
        if ctx.surface is None or ctx.best_of is None:
            ctx.missing.append(MISSING_EVENT)
            return None
        probs = _tennis(spec, fitted, line, ctx, side, set_number)
    elif spec.key in TEAM_BOX_MARKETS or (
        spec.sport is Sport.football and spec.kind in (MarketKind.total, MarketKind.team_total)
    ):
        assert line is not None
        probs = _count_total(spec, fitted, ctx, line, side if spec.kind is MarketKind.team_total else None)
    elif spec.sport is Sport.football and spec.kind is MarketKind.handicap and isinstance(fitted, FittedDixonColes):
        assert line is not None
        matrix = fitted.score_matrix(ctx.home, ctx.away)
        probs = None if matrix is None else goal_handicap(matrix, line)
    elif spec.sport is Sport.football and spec.kind in _SCORE_KINDS and isinstance(fitted, FittedDixonColes):
        probs = _football_result(spec, fitted, ctx.home, ctx.away)
    elif spec.kind is MarketKind.winner and spec.sport is not Sport.football and isinstance(fitted, FittedElo):
        probs = fitted.estimate(ctx.home, ctx.away)
    elif isinstance(fitted, FittedPoints | FittedLeaguePoints):
        if spec.kind is MarketKind.total:
            assert line is not None
            probs = fitted.total(ctx.home, ctx.away, line)
        elif spec.kind is MarketKind.team_total:
            assert line is not None and side is not None
            probs = fitted.team_total(ctx.home, ctx.away, side, line)
        elif spec.kind is MarketKind.handicap:
            assert line is not None
            probs = fitted.handicap(ctx.home, ctx.away, line)
        else:
            raise TypeError(f"{type(fitted).__name__} no sirve para {spec.key}")
    else:
        raise TypeError(f"{type(fitted).__name__} no sirve para {spec.key}")

    if probs is None:
        ctx.missing.append(MISSING_TEAM)
        return None
    return probs
