"""Liquidacion de los mercados de deportes (Fase 6, tarea 2).

Puro, sin DB ni red. Dice como cerro una opcion de un mercado contra el
resultado de un partido: ganada, perdida o devuelta (`void`). Si faltan datos
para decidirlo devuelve `None`, y la apuesta queda pendiente: una apuesta nunca
se liquida con un dato inventado ni con un cero en lugar de un dato que falta.

Reglas fijas (se muestran en la tarjeta de deportes):

- **Partido aplazado, suspendido, cancelado o abandonado** (`postponed`,
  `suspended`, `cancelled`, `abandoned`): devolucion, en todos los mercados. No
  se liquida como perdida. En el tenis un suspendido se sigue hasta que
  termine, y se liquida con el resultado; solo si a los 7 dias del inicio
  sigue suspendido se devuelve (eso lo decide `core/sports_settlement`, que no
  le pasa a `settle` un suspendido del tenis antes de ese plazo). En cualquier
  deporte, un partido que a los 7 dias de su inicio sigue sin terminar tambien
  se devuelve (lo hace `core/sports_settlement`, sin pasar por `settle`).
- **Partido sin terminar** (`scheduled`, `live`): no se liquida todavia.
- **Retiro en el tenis** (`retired`, con `retired_in_set`): devolucion, salvo
  el ganador de un set que ya habia terminado antes del retiro, que se liquida
  con ese set. El set del retiro no termino, y los sets siguientes no se
  jugaron.
- **Linea entera exacta** (un total de 22 juegos que termina en 22, o un
  handicap de -3 con diferencia exacta de 3): devolucion, no perdida.
- **Linea de cuarto** (handicap asiatico, -0,75; amarillas, 2,75): la mitad del monto va a cada linea
  vecina. Si una mitad gana y la otra se devuelve, media ganada; si una pierde y la otra
  se devuelve, media perdida.
- **Empate en un mercado de ganador**: devolucion. Es la regla del empate no
  valido del futbol (`football.draw_no_bet`). En los demas no deberia pasar: el
  baloncesto se define en la prorroga y el tenis no empata. En el ganador (1X2)
  el empate es una opcion mas: gana quien lo aposto y las otras dos pierden.
- **Set que no se jugo** (el partido termino 2-0 y la opcion era el tercer
  set): devolucion. Lo dice el marcador de sets; sin el, o si el set se jugo
  pero el proveedor no mando sus juegos, no se liquida.
- **Mercados de jugador** (NBA): cuenta la prorroga, como en el marcador. Un
  jugador que no jugo (sin fila en el detalle del partido, o con 0 minutos) es
  devolucion: la regla del jugador que no participa. Sin el detalle de los
  jugadores (`players` en None), o con un dato que falta, no se liquida.
- **Juegos del tenis**: solo con todos los sets. Si el proveedor mando menos
  sets de los que dice el marcador, no se liquida: sumar los que hay seria
  liquidar con un total inventado.

Lineas: llegan como `float` o como `Decimal` (asi las entrega la base). La
linea de un handicap es la de la opcion elegida: "local -3" va con la opcion
`home` y la linea -3, y "visitante +3" con `away` y +3. La de un total es la
misma para `over` y `under`.

Prorroga: el `full` del baloncesto la incluye (el marcador final del proveedor
ya la trae); la segunda mitad y el ultimo cuarto, no (§8.5). En el futbol nunca cuenta: el marcador guardado es el de los 90
minutos con el tiempo agregado, tambien en una copa que se definio despues.

De donde sale cada dato:

- Goles (futbol), puntos (baloncesto) y sets (tenis) del partido completo: del
  marcador (`home_score`, `away_score`), y si no esta, de `stats`.
- Juegos del tenis: la suma de los juegos de cada set (`sets`).
- Lo demas (faltas, tarjetas, corners, y todo lo de un tramo): de `stats`, con la
  clave (`side`, `period`, `stat`). El segundo tiempo, las mitades y los cuartos los
  arma `periods.py`.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from enum import Enum

from app.engine.sports.markets import MarketKind, MarketSpec, Period, split_line

HOME = "home"
DRAW = "draw"
AWAY = "away"

#: Estados en los que el partido no se jugo o no se completo: devolucion.
VOID_STATUSES = frozenset({"postponed", "suspended", "cancelled", "abandoned"})
#: Estados que todavia no permiten liquidar.
OPEN_STATUSES = frozenset({"scheduled", "live"})
FINISHED = "finished"
RETIRED = "retired"

#: Datos que el marcador del partido completo ya trae.
SCORE_STATS = frozenset({"goals", "points", "sets"})


class Settlement(str, Enum):
    won = "won"
    lost = "lost"
    void = "void"
    #: Solo con una linea de cuarto: media apuesta se decidio y la otra media se devolvio.
    half_won = "half_won"
    half_lost = "half_lost"


@dataclass(frozen=True)
class EventResult:
    """El resultado de un partido, como lo deja la ingesta.

    `stats` va por (`side`, `period`, `stat`), con `side` 'home' o 'away' y
    `period` el valor de `Period`. `sets` son los juegos de cada set del tenis,
    en orden, incluido el set en curso al retirarse. `retired_in_set` es el
    numero (desde 1) del set en que se retiro un jugador.
    """

    status: str
    home_score: int | None
    away_score: int | None
    stats: Mapping[tuple[str, str, str], float]
    sets: tuple[tuple[int, int], ...]
    retired_in_set: int | None
    #: Detalle de cada jugador del partido (NBA), por id: `minutes`, `points`,
    #: `rebounds`, `assists`. None si todavia no se cargo.
    players: Mapping[str, Mapping[str, float]] | None = None


#: Las que se ganaron, enteras o a medias, y las que se perdieron.
WON = frozenset({Settlement.won, Settlement.half_won})
LOST = frozenset({Settlement.lost, Settlement.half_lost})


def _check(
    spec: MarketSpec, period: Period, selection: str, line: float | None, set_number: int | None
) -> None:
    """Errores de uso: no son datos que falten, son llamadas mal hechas."""
    if period not in spec.periods:
        raise ValueError(f"{spec.key} no tiene el periodo {period.value}")
    if selection not in spec.selections:
        raise ValueError(f"{spec.key} no tiene la opcion {selection}")
    if spec.needs_line and line is None:
        raise ValueError(f"{spec.key} necesita una linea")
    if period is Period.set and (set_number is None or set_number < 1):
        raise ValueError(f"{spec.key} necesita el numero de set (desde 1)")
    if line is not None and not spec.quarter_lines and len(split_line(line)) > 1:
        raise ValueError(f"{spec.key} no va con lineas de cuarto")


def _sets_played(result: EventResult) -> int | None:
    """Cuantos sets se jugaron segun el marcador de sets, o None sin marcador."""
    if result.home_score is None or result.away_score is None:
        return None
    return result.home_score + result.away_score


def side_value(
    spec: MarketSpec, period: Period, side: str, result: EventResult, set_number: int | None = None
) -> float | None:
    """El dato de un lado en un periodo, o None si el proveedor no lo dio."""
    if period is Period.set:
        if set_number is None or set_number > len(result.sets):
            return None
        return float(result.sets[set_number - 1][0 if side == HOME else 1])
    if spec.stat == "games":
        # Solo con todos los sets: con menos, la suma seria un total inventado.
        if not result.sets or _sets_played(result) != len(result.sets):
            return None
        return float(sum(home if side == HOME else away for home, away in result.sets))
    if period is Period.full and spec.stat in SCORE_STATS:
        score = result.home_score if side == HOME else result.away_score
        if score is not None:
            return float(score)
    return result.stats.get((side, period.value, spec.stat))


def _compare(value: float, line: float) -> Settlement:
    """Por encima de la linea gana, por debajo pierde y justo en ella devuelve."""
    if value > line:
        return Settlement.won
    if value < line:
        return Settlement.lost
    return Settlement.void


def _invert(settlement: Settlement) -> Settlement:
    if settlement is Settlement.won:
        return Settlement.lost
    if settlement is Settlement.lost:
        return Settlement.won
    return Settlement.void


def _join(halves: list[Settlement]) -> Settlement:
    """Como cierra el monto entero a partir de cada parte (`split_line`)."""
    if len(set(halves)) == 1:
        return halves[0]
    # Las lineas vecinas se separan medio gol: una mitad se decide y la otra se devuelve.
    return Settlement.half_won if Settlement.won in halves else Settlement.half_lost


def _over_under(total: float, direction: str, line: float) -> Settlement:
    over = _compare(total, line)
    return over if direction == "over" else _invert(over)


def _player(spec: MarketSpec, selection: str, line: float, result: EventResult, player: str) -> Settlement | None:
    if result.players is None:
        return None
    line_up = result.players.get(player)
    if line_up is None:
        return Settlement.void
    # Sin la clave `minutes` el proveedor no los dio: se liquida con lo que trae.
    minutes = line_up.get("minutes")
    if minutes is not None and minutes <= 0:
        return Settlement.void
    parts = [line_up.get(stat) for stat in spec.stat.split("+")]
    if any(v is None for v in parts):
        return None
    return _over_under(float(sum(v for v in parts if v is not None)), selection, line)


def _score_market(spec: MarketSpec, selection: str, home: float, away: float) -> Settlement:
    """Ganador (1X2), doble oportunidad y ambos marcan: ninguno tiene devolucion."""
    if spec.kind is MarketKind.both_score:
        won = selection == ("yes" if home > 0 and away > 0 else "no")
    else:
        outcome = HOME if home > away else AWAY if home < away else DRAW
        # "home_draw" gana con cualquiera de los dos resultados que nombra.
        won = outcome in selection.split("_")
    return Settlement.won if won else Settlement.lost


def _of_set(
    spec: MarketSpec, selection: str, line: float | None, result: EventResult, set_number: int
) -> Settlement | None:
    """Un mercado de un solo set: quien lo gano, o sus juegos."""
    if set_number > len(result.sets):
        played = _sets_played(result)
        # No se jugo (el marcador de sets lo dice): devolucion. Se jugo pero no
        # llegaron sus juegos, o no hay marcador: todavia no se puede decir.
        if result.status == FINISHED and played is not None and set_number > played:
            return Settlement.void
        return None
    home, away = result.sets[set_number - 1]
    if spec.kind is not MarketKind.set_winner:
        assert line is not None  # lo garantiza _check
        if spec.kind is MarketKind.total:
            return _over_under(home + away, selection, line)
        side, direction = selection.split("_", 1)
        return _over_under(home if side == HOME else away, direction, line)
    if home == away:
        return Settlement.void
    gano = HOME if home > away else AWAY
    return Settlement.won if selection == gano else Settlement.lost


def settle(
    spec: MarketSpec,
    period: Period,
    selection: str,
    line: float | Decimal | None,
    result: EventResult,
    set_number: int | None = None,
    player: str | None = None,
) -> Settlement | None:
    """Como cerro `selection` del mercado `spec`, o None si no se puede decir.

    Lanza `ValueError` si la llamada no tiene sentido para el mercado (un
    periodo o una opcion que no son suyos, un total sin linea, el ganador de
    un set sin el numero de set).
    """
    if isinstance(line, Decimal):
        line = float(line)
    _check(spec, period, selection, line, set_number)
    if (spec.kind is MarketKind.player_total) != (player is not None):
        raise ValueError(f"{spec.key}: el jugador va solo en los mercados de jugador")

    if result.status in VOID_STATUSES:
        return Settlement.void
    if result.status == RETIRED:
        # Solo sobrevive lo de un set que termino antes del retiro.
        if (
            period is Period.set
            and set_number is not None
            and result.retired_in_set is not None
            and set_number < result.retired_in_set
        ):
            return _of_set(spec, selection, line, result, set_number)
        return Settlement.void
    if result.status != FINISHED:
        return None

    if spec.kind is MarketKind.player_total:
        assert player is not None and line is not None
        return _player(spec, selection, line, result, player)

    if period is Period.set:
        assert set_number is not None  # lo garantiza _check
        return _of_set(spec, selection, line, result, set_number)

    if spec.kind is MarketKind.team_total:
        side, direction = selection.split("_", 1)
        value = side_value(spec, period, side, result)
        if value is None:
            return None
        assert line is not None
        return _over_under(value, direction, line)

    home = side_value(spec, period, HOME, result)
    away = side_value(spec, period, AWAY, result)
    if home is None or away is None:
        return None

    if spec.kind is MarketKind.total:
        assert line is not None
        return _join([_over_under(home + away, selection, part) for part in split_line(line)])
    if spec.kind in (MarketKind.result, MarketKind.double_chance, MarketKind.both_score):
        return _score_market(spec, selection, home, away)
    if spec.kind is MarketKind.winner:
        margin = home - away if selection == HOME else away - home
        return _compare(margin, 0)
    if spec.kind is MarketKind.handicap:
        assert line is not None
        margin = home - away if selection == HOME else away - home
        return _join([_compare(margin + part, 0) for part in split_line(line)])
    raise ValueError(f"{spec.key}: tipo de mercado sin liquidacion ({spec.kind.value})")


def profit_cents(stake_cents: int, odds: Decimal, settlement: Settlement) -> int:
    """La ganancia neta de una apuesta en centavos: positiva si se gano,
    el monto en negativo si se perdio, 0 si se devolvio. La media ganada y la media
    perdida son la mitad de cada una. Redondea una vez, al centavo, con
    `ROUND_HALF_UP`."""
    if settlement is Settlement.lost:
        return -stake_cents
    if settlement is Settlement.void:
        return 0
    if settlement is Settlement.half_lost:
        return -int((Decimal(stake_cents) / 2).quantize(Decimal(1), rounding=ROUND_HALF_UP))
    ganancia = Decimal(stake_cents) * (odds - Decimal(1))
    if settlement is Settlement.half_won:
        ganancia /= 2
    return int(ganancia.quantize(Decimal(1), rounding=ROUND_HALF_UP))
