"""Los datos que acompanian a una opcion en la tarjeta: "¿Por que recomendamos esta apuesta?".

Puro, sin DB ni red. Con los ultimos partidos de un equipo (o de un jugador)
dice cuanto promedia y en cuantos se habria cumplido la opcion. Describe lo que
ya paso: ni entra en la estimacion ni cambia la recomendacion, y se muestra
igual cuando va en contra de ella.

- **La opcion se cuenta con `settle`**, la misma funcion que liquida las
  apuestas: "se cumplio" es exactamente "esa apuesta habria ganado".
- **Cada partido se mira desde el lado del equipo.** En una opcion de lado
  (ganador, handicap, total de un equipo, ganador de set, "local o empate"), los
  partidos del otro equipo se cuentan desde su rival (`as_rival`): para "gana
  Norte" contra Sur, cuantas veces gano Norte y cuantas perdio Sur. Un total, el
  empate, "gana cualquiera" o ambos marcan se cuentan igual desde los dos.
- Una media ganada (linea de cuarto) cuenta como cumplida; una media perdida, no.
- Un partido sin el dato no cuenta (nunca entra como un cero), y con menos de
  `MIN_GAMES` no se dice nada.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from app.engine.sports.markets import MarketKind, MarketSpec, Period
from app.engine.sports.settlement import (
    AWAY,
    HOME,
    WON,
    EventResult,
    Settlement,
    settle,
    side_value,
)

#: Cuantos partidos se miran por equipo, del mas reciente hacia atras.
LAST_GAMES = 10
#: Con menos partidos con el dato no se muestra nada.
MIN_GAMES = 5
#: Y con menos de local (o de visitante), no se da el promedio aparte.
MIN_VENUE_GAMES = 3

#: La misma opcion con los lados cambiados. Las que no estan no son de un lado.
_MIRROR = {
    "home": "away",
    "away": "home",
    "home_over": "away_over",
    "away_over": "home_over",
    "home_under": "away_under",
    "away_under": "home_under",
    "home_draw": "draw_away",
    "draw_away": "home_draw",
}
_HOME_SIDE = frozenset({"home", "home_over", "home_under", "home_draw"})


@dataclass(frozen=True)
class PastGame:
    """Un partido ya jugado y el lado que ocupo el equipo: `home` o `away`."""

    result: EventResult
    side: str


@dataclass(frozen=True)
class Averages:
    games: int
    own: float
    rival: float


@dataclass(frozen=True)
class TeamFacts:
    games: int
    #: En cuantos se habria ganado la opcion, y en cuantos se habria devuelto.
    hits: int
    voids: int
    #: La opcion se conto desde el rival del equipo.
    as_rival: bool
    #: Null en el ganador de un set: los juegos del partido no lo describen.
    averages: Averages | None
    #: Solo los partidos que jugo en el mismo lado que en este.
    venue: Averages | None


@dataclass(frozen=True)
class PlayerFacts:
    games: int
    hits: int
    voids: int
    average: float
    minutes: float


@dataclass(frozen=True)
class RefereeFacts:
    #: Null: el proveedor todavia no lo confirma.
    name: str | None
    games: int
    #: El total por partido, de los dos equipos; null con menos de `MIN_GAMES`.
    average: float | None


#: Los conteos que dependen del arbitro: los que su factor cambia en el modelo.
REFEREE_STATS = frozenset({"fouls", "yellow_cards"})


def _other(side: str) -> str:
    return AWAY if side == HOME else HOME


def _seen_from(selection: str, side: str, game_side: str) -> tuple[str, bool]:
    """La opcion en un partido pasado del equipo que hoy es `side`, y si se cuenta desde su rival."""
    if selection not in _MIRROR:
        return selection, False
    as_rival = (selection in _HOME_SIDE) != (side == HOME)
    return (selection if game_side == side else _MIRROR[selection]), as_rival


def _averages(pairs: Sequence[tuple[float, float]]) -> Averages:
    n = len(pairs)
    return Averages(n, sum(p[0] for p in pairs) / n, sum(p[1] for p in pairs) / n)


def team_facts(
    spec: MarketSpec,
    period: Period,
    selection: str,
    line: float | None,
    set_number: int | None,
    side: str,
    games: Sequence[PastGame],
) -> TeamFacts | None:
    """Los datos del equipo que en este partido es `side`. `games`, del mas reciente al mas antiguo."""
    outcomes: list[Settlement] = []
    pairs: list[tuple[str, tuple[float, float]]] = []
    as_rival = False
    for game in games:
        past, as_rival = _seen_from(selection, side, game.side)
        outcome = settle(spec, period, past, line, game.result, set_number)
        # Un set que no se jugo no dice nada de ese set.
        unplayed = period is Period.set and (set_number or 0) > len(game.result.sets)
        if outcome is None or unplayed:
            continue
        if spec.kind is not MarketKind.set_winner:
            own = side_value(spec, period, game.side, game.result, set_number)
            rival = side_value(spec, period, _other(game.side), game.result, set_number)
            if own is None or rival is None:
                continue
            pairs.append((game.side, (own, rival)))
        outcomes.append(outcome)
        if len(outcomes) == LAST_GAMES:
            break
    if len(outcomes) < MIN_GAMES:
        return None
    venue = [pair for played, pair in pairs if played == side]
    return TeamFacts(
        games=len(outcomes),
        hits=sum(1 for o in outcomes if o in WON),
        voids=outcomes.count(Settlement.void),
        as_rival=as_rival,
        averages=_averages([pair for _, pair in pairs]) if pairs else None,
        venue=_averages(venue) if len(venue) >= MIN_VENUE_GAMES else None,
    )


def player_facts(
    spec: MarketSpec, selection: str, line: float, player: str, results: Sequence[EventResult]
) -> PlayerFacts | None:
    """Los datos de un jugador en los partidos que jugo, del mas reciente al mas antiguo."""
    outcomes: list[Settlement] = []
    values: list[float] = []
    minutes: list[float] = []
    for result in results:
        box = (result.players or {}).get(player)
        if box is None or box.get("minutes", 0) <= 0:
            continue
        outcome = settle(spec, Period.full, selection, line, result, None, player)
        if outcome is None:
            continue
        outcomes.append(outcome)
        values.append(sum(box[stat] for stat in spec.stat.split("+")))
        minutes.append(box["minutes"])
        if len(outcomes) == LAST_GAMES:
            break
    n = len(outcomes)
    if n < MIN_GAMES:
        return None
    return PlayerFacts(
        n, outcomes.count(Settlement.won), outcomes.count(Settlement.void), sum(values) / n, sum(minutes) / n
    )


def referee_facts(
    spec: MarketSpec, period: Period, name: str | None, results: Sequence[EventResult]
) -> RefereeFacts | None:
    """El arbitro y su promedio por partido en faltas o amarillas; None en los demas mercados.

    `results` son sus partidos, del mas reciente al mas antiguo. En el mercado de un equipo
    tambien va el total de los dos: es lo que describe al arbitro."""
    if spec.stat not in REFEREE_STATS:
        return None
    if name is None:
        return RefereeFacts(None, 0, None)
    totals: list[float] = []
    for result in results:
        home, away = (side_value(spec, period, side, result) for side in (HOME, AWAY))
        if home is None or away is None:
            continue
        totals.append(home + away)
        if len(totals) == LAST_GAMES:
            break
    n = len(totals)
    return RefereeFacts(name, n, sum(totals) / n if n >= MIN_GAMES else None)
