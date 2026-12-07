"""Catalogo de los mercados del lanzamiento de deportes (Fase 6, tarea 1).

Puro, sin DB ni red. Las claves (`football.corners`, ...) son contrato: las
guardan las recomendaciones, las apuestas, las cuotas capturadas y los ajustes
de cada mercado, asi que no se renombran.

Que describe cada mercado:

- `stat`: el dato del partido que lo decide (goles, faltas, puntos, juegos...).
  Lo lee la liquidacion (`settlement.py`).
- `kind`: como se decide. `total` compara la suma de los dos lados contra la
  linea; `team_total`, el dato de un solo lado; `winner`, quien gano;
  `handicap`, la diferencia con la linea sumada a un lado; `set_winner`, quien
  gano un set.
- `periods`: en que tramos del partido existe. En el futbol, `first_half` es el
  primer tiempo; en el baloncesto, la primera mitad. `set` es un set del tenis.
- `selections`: las opciones del mercado. `needs_line` dice si va con linea
  (los totales y los handicap).

Los mercados de jugadores de la NBA estan fuera del 15 de enero y no van aqui.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class Sport(str, Enum):
    football = "football"
    basketball = "basketball"
    tennis = "tennis"


class Period(str, Enum):
    full = "full"
    first_half = "first_half"
    set = "set"


class MarketKind(str, Enum):
    total = "total"
    team_total = "team_total"
    winner = "winner"
    handicap = "handicap"
    set_winner = "set_winner"


@dataclass(frozen=True)
class MarketSpec:
    key: str
    sport: Sport
    stat: str
    kind: MarketKind
    periods: tuple[Period, ...]
    selections: tuple[str, ...]
    needs_line: bool


OVER_UNDER: tuple[str, ...] = ("over", "under")
HOME_AWAY: tuple[str, ...] = ("home", "away")
TEAM_OVER_UNDER: tuple[str, ...] = ("home_over", "home_under", "away_over", "away_under")

_FULL: tuple[Period, ...] = (Period.full,)
_FULL_AND_HALF: tuple[Period, ...] = (Period.full, Period.first_half)


def _spec(
    key: str,
    stat: str,
    kind: MarketKind,
    periods: tuple[Period, ...],
    selections: tuple[str, ...],
) -> MarketSpec:
    sport = Sport(key.split(".", 1)[0])
    needs_line = kind in (MarketKind.total, MarketKind.team_total, MarketKind.handicap)
    return MarketSpec(key, sport, stat, kind, periods, selections, needs_line)


_SPECS: tuple[MarketSpec, ...] = (
    _spec("football.goals", "goals", MarketKind.total, _FULL_AND_HALF, OVER_UNDER),
    _spec("football.fouls", "fouls", MarketKind.total, _FULL_AND_HALF, OVER_UNDER),
    _spec("football.yellow_cards", "yellow_cards", MarketKind.total, _FULL_AND_HALF, OVER_UNDER),
    _spec("football.corners", "corners", MarketKind.total, _FULL_AND_HALF, OVER_UNDER),
    _spec("basketball.winner", "points", MarketKind.winner, _FULL, HOME_AWAY),
    _spec("basketball.points", "points", MarketKind.total, _FULL_AND_HALF, OVER_UNDER),
    _spec("basketball.team_points", "points", MarketKind.team_total, _FULL, TEAM_OVER_UNDER),
    _spec("basketball.handicap", "points", MarketKind.handicap, _FULL, HOME_AWAY),
    _spec("tennis.winner", "sets", MarketKind.winner, _FULL, HOME_AWAY),
    _spec("tennis.set_winner", "games", MarketKind.set_winner, (Period.set,), HOME_AWAY),
    _spec("tennis.games", "games", MarketKind.total, _FULL, OVER_UNDER),
    _spec("tennis.games_handicap", "games", MarketKind.handicap, _FULL, HOME_AWAY),
)

#: Los mercados del lanzamiento, por clave.
CATALOG: dict[str, MarketSpec] = {spec.key: spec for spec in _SPECS}


def market(key: str) -> MarketSpec:
    """El mercado de una clave. Una clave desconocida lanza `KeyError` con ella."""
    try:
        return CATALOG[key]
    except KeyError:
        raise KeyError(key) from None
