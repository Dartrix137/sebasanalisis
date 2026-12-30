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
  gano un set; `player_total`, el dato de un jugador (o la suma de varios) contra
  la linea. Tres son solo del futbol y miran el marcador: `result`, el 1X2 con el
  empate como opcion; `double_chance`, dos de esos tres resultados a la vez; y
  `both_score`, si marcan los dos. El empate no valido es un `winner`: el empate
  se devuelve.
- `periods`: en que tramos del partido existe. En el futbol, `first_half` y
  `second_half` son los dos tiempos; en el baloncesto, las dos mitades, y `q1` a
  `q4` los cuartos. La segunda mitad y el ultimo cuarto van sin la prorroga; el
  partido completo del baloncesto la cuenta. `set` es un set del tenis. De donde
  salen los que no manda el proveedor, en `periods.py`.
- `selections`: las opciones del mercado. `needs_line` dice si va con linea
  (los totales y los handicap).
- `quarter_lines`: si acepta lineas de cuarto (-0,25, -0,75...): el handicap asiatico del
  futbol y sus amarillas (2,25, 2,75; estas, solo con la cuota del usuario: las del
  proveedor se descartan). La mitad del monto va a cada linea vecina (`split_line`), y
  puede cerrar en media ganada o media perdida.
- `winners`: cuantas opciones ganan a la vez. Es 1 en todos menos en la doble
  oportunidad, donde siempre ganan dos de las tres: sus probabilidades suman 2.

Los mercados de jugador de la NBA (pedido del usuario el 2026-12-11) van por
jugador: la cuota, la recomendacion y la apuesta llevan el jugador aparte
(`player_id`), y `PLAYER_MARKETS` dice que datos del jugador suma cada uno. La
prorroga cuenta; un jugador que no jugo es devolucion (`settlement.py`).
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
    second_half = "second_half"
    q1 = "q1"
    q2 = "q2"
    q3 = "q3"
    q4 = "q4"
    set = "set"


class MarketKind(str, Enum):
    total = "total"
    team_total = "team_total"
    winner = "winner"
    handicap = "handicap"
    set_winner = "set_winner"
    player_total = "player_total"
    result = "result"
    double_chance = "double_chance"
    both_score = "both_score"


@dataclass(frozen=True)
class MarketSpec:
    key: str
    sport: Sport
    stat: str
    kind: MarketKind
    periods: tuple[Period, ...]
    selections: tuple[str, ...]
    needs_line: bool
    winners: int = 1
    quarter_lines: bool = False


OVER_UNDER: tuple[str, ...] = ("over", "under")
HOME_AWAY: tuple[str, ...] = ("home", "away")
TEAM_OVER_UNDER: tuple[str, ...] = ("home_over", "home_under", "away_over", "away_under")
HOME_DRAW_AWAY: tuple[str, ...] = ("home", "draw", "away")
DOUBLE_CHANCE: tuple[str, ...] = ("home_draw", "home_away", "draw_away")
YES_NO: tuple[str, ...] = ("yes", "no")

_FULL: tuple[Period, ...] = (Period.full,)
_FULL_AND_HALF: tuple[Period, ...] = (Period.full, Period.first_half)
_FULL_AND_SET: tuple[Period, ...] = (Period.full, Period.set)
_FULL_AND_HALVES: tuple[Period, ...] = (Period.full, Period.first_half, Period.second_half)
_ALL_BASKETBALL: tuple[Period, ...] = (*_FULL_AND_HALVES, Period.q1, Period.q2, Period.q3, Period.q4)


def _spec(
    key: str,
    stat: str,
    kind: MarketKind,
    periods: tuple[Period, ...],
    selections: tuple[str, ...],
) -> MarketSpec:
    sport = Sport(key.split(".", 1)[0])
    needs_line = kind in (MarketKind.total, MarketKind.team_total, MarketKind.handicap, MarketKind.player_total)
    winners = 2 if kind is MarketKind.double_chance else 1
    quarter_lines = (sport is Sport.football and kind is MarketKind.handicap) or key == "football.yellow_cards"
    return MarketSpec(key, sport, stat, kind, periods, selections, needs_line, winners, quarter_lines)


#: Los mercados de jugador de la NBA y los datos del jugador que suma cada uno.
PLAYER_MARKETS: dict[str, tuple[str, ...]] = {
    "basketball.player_points": ("points",),
    "basketball.player_rebounds": ("rebounds",),
    "basketball.player_assists": ("assists",),
    "basketball.player_points_rebounds": ("points", "rebounds"),
    "basketball.player_points_assists": ("points", "assists"),
    "basketball.player_rebounds_assists": ("rebounds", "assists"),
    "basketball.player_pra": ("points", "rebounds", "assists"),
}

_SPECS: tuple[MarketSpec, ...] = (
    _spec("football.goals", "goals", MarketKind.total, _FULL_AND_HALVES, OVER_UNDER),
    _spec("football.team_goals", "goals", MarketKind.team_total, _FULL_AND_HALVES, TEAM_OVER_UNDER),
    # Las del primer tiempo no llegan en todos los partidos: se estiman como una parte de las
    # del partido (`models/counts.CountShare`) y se leen en juego (`core/sports_ingest`). Solo
    # con la cuota del usuario (`OWN_BET_ONLY`). Las del segundo tiempo y las de un equipo por
    # tiempo no se ofrecen.
    _spec("football.fouls", "fouls", MarketKind.total, _FULL_AND_HALF, OVER_UNDER),
    _spec("football.team_fouls", "fouls", MarketKind.team_total, _FULL, TEAM_OVER_UNDER),
    _spec("football.yellow_cards", "yellow_cards", MarketKind.total, _FULL_AND_HALVES, OVER_UNDER),
    _spec("football.team_yellow_cards", "yellow_cards", MarketKind.team_total, _FULL_AND_HALVES, TEAM_OVER_UNDER),
    _spec("football.corners", "corners", MarketKind.total, _FULL_AND_HALVES, OVER_UNDER),
    _spec("football.team_corners", "corners", MarketKind.team_total, _FULL_AND_HALVES, TEAM_OVER_UNDER),
    _spec("football.shots", "shots", MarketKind.total, _FULL_AND_HALVES, OVER_UNDER),
    _spec("football.team_shots", "shots", MarketKind.team_total, _FULL_AND_HALVES, TEAM_OVER_UNDER),
    _spec("football.shots_on_target", "shots_on_target", MarketKind.total, _FULL_AND_HALVES, OVER_UNDER),
    _spec("football.team_shots_on_target", "shots_on_target", MarketKind.team_total, _FULL_AND_HALVES, TEAM_OVER_UNDER),
    _spec("football.result", "goals", MarketKind.result, _FULL, HOME_DRAW_AWAY),
    _spec("football.double_chance", "goals", MarketKind.double_chance, _FULL, DOUBLE_CHANCE),
    _spec("football.both_score", "goals", MarketKind.both_score, _FULL, YES_NO),
    _spec("football.draw_no_bet", "goals", MarketKind.winner, _FULL, HOME_AWAY),
    _spec("football.handicap", "goals", MarketKind.handicap, _FULL, HOME_AWAY),
    _spec("basketball.winner", "points", MarketKind.winner, _FULL, HOME_AWAY),
    _spec("basketball.points", "points", MarketKind.total, _ALL_BASKETBALL, OVER_UNDER),
    _spec("basketball.team_points", "points", MarketKind.team_total, _ALL_BASKETBALL, TEAM_OVER_UNDER),
    _spec("basketball.handicap", "points", MarketKind.handicap, _FULL, HOME_AWAY),
    # Solo la NBA: la suma de sus jugadores (`TEAM_BOX_MARKETS`).
    _spec("basketball.team_rebounds", "rebounds", MarketKind.team_total, _FULL, TEAM_OVER_UNDER),
    _spec("basketball.team_assists", "assists", MarketKind.team_total, _FULL, TEAM_OVER_UNDER),
    *(
        _spec(key, "+".join(parts), MarketKind.player_total, _FULL, OVER_UNDER)
        for key, parts in PLAYER_MARKETS.items()
    ),
    _spec("tennis.winner", "sets", MarketKind.winner, _FULL, HOME_AWAY),
    _spec("tennis.set_winner", "games", MarketKind.set_winner, (Period.set,), HOME_AWAY),
    _spec("tennis.sets", "sets", MarketKind.total, _FULL, OVER_UNDER),
    _spec("tennis.games", "games", MarketKind.total, _FULL_AND_SET, OVER_UNDER),
    _spec("tennis.player_games", "games", MarketKind.team_total, _FULL_AND_SET, TEAM_OVER_UNDER),
    _spec("tennis.games_handicap", "games", MarketKind.handicap, _FULL, HOME_AWAY),
)

#: Los mercados del lanzamiento, por clave.
CATALOG: dict[str, MarketSpec] = {spec.key: spec for spec in _SPECS}


#: Tramos que solo se estiman con la cuota que escribe el usuario ("Analizar mi apuesta"):
#: los tiempos de los conteos del futbol, que el historial con que se mide no trae
#: (PLATAFORMA_COMPLETA.md 8.5), y los juegos de un set del tenis, sin cuotas del proveedor. No
#: se recomiendan por iniciativa propia, aunque el proveedor de cuotas de alguno.
OWN_BET_ONLY: frozenset[tuple[str, Period]] = frozenset(
    (spec.key, period)
    for spec in _SPECS
    if (spec.sport is Sport.football and spec.stat != "goals")
    or (spec.sport is Sport.tennis and spec.kind is not MarketKind.set_winner)
    for period in spec.periods
    if period is not Period.full
)

#: Los mercados de un equipo que salen de sumar el detalle de sus jugadores (NBA).
TEAM_BOX_MARKETS: frozenset[str] = frozenset({"basketball.team_rebounds", "basketball.team_assists"})


#: Los mercados cuyo modelo se comparo con las cuotas de cierre. Ninguno de los dos supero al
#: mercado (PLATAFORMA_COMPLETA.md 8.5). Los demas estan sin medir contra cuotas.
MEASURED_AGAINST_ODDS: frozenset[str] = frozenset({"football.result", "football.handicap"})


def market(key: str) -> MarketSpec:
    """El mercado de una clave. Una clave desconocida lanza `KeyError` con ella."""
    try:
        return CATALOG[key]
    except KeyError:
        raise KeyError(key) from None


def split_line(line: float) -> tuple[float, ...]:
    """Las lineas en que se reparte el monto: una de cuarto va por mitades a las dos vecinas."""
    if (line * 2).is_integer():
        return (line,)
    if not (line * 4).is_integer():
        raise ValueError(f"linea invalida: {line}")
    return (line - 0.25, line + 0.25)


def is_player_market(key: str) -> bool:
    """Si el mercado va por jugador."""
    return key in PLAYER_MARKETS
