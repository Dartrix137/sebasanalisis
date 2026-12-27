"""Los datos de los tramos que no vienen sueltos: segundo tiempo, mitades y cuartos.

Puro, sin DB ni red. Lo usan la liquidacion y el historial de los modelos, para que
los dos lean el mismo numero:

- **Futbol, segundo tiempo**: el dato del partido (90 minutos) menos el del primer
  tiempo, de los goles y de cada conteo de `FOOTBALL_COUNTS`. Se guardan esos dos.
- **Baloncesto**: las dos mitades y los cuatro cuartos, de `periods_json`
  (`sports_data/apisports_basketball._periods`), que ya van **sin la prorroga**. Una
  liga que juega por mitades (la NCAA) no trae cuartos.

- **Rebotes y asistencias de un equipo de la NBA** (`team_box`): la suma de sus jugadores
  en el detalle del partido.

Un tramo que falta no va: nunca un cero inventado. Lo que ya venia no se pisa.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping

from app.engine.sports.markets import Period

Pair = tuple[float | None, float | None]
Stats = Mapping[tuple[Period, str], Pair]

HALVES = (Period.first_half, Period.second_half)
QUARTERS = (Period.q1, Period.q2, Period.q3, Period.q4)
#: Los datos del futbol que se cuentan por tiempo.
FOOTBALL_COUNTS = ("goals", "corners", "fouls", "yellow_cards", "shots", "shots_on_target")

#: Los datos de un equipo que salen de sumar los de sus jugadores.
TEAM_BOX_STATS = ("rebounds", "assists")

#: Minutos que suman los jugadores de un equipo de la NBA en el detalle completo de un partido
#: (240 sin prorroga). Con menos falta alguno.
COMPLETE_TEAM_MINUTES = 230


def team_box(players: Iterable[tuple[str, float | None, Mapping[str, float | None]]]) -> dict[str, tuple[float, float]]:
    """Por dato, la suma de cada lado. `players`: (lado, minutos, datos) de cada jugador del
    detalle.

    Si un lado no suma sus minutos (`COMPLETE_TEAM_MINUTES`) falta algun jugador, y no hay
    ningun dato: la suma quedaria corta y el "menos de" ganaria sin haber ganado. Paso en 95 de
    1.322 partidos de 2025-26. Si a uno que jugo le falta un dato, ese dato no va. El que sale
    sin minutos y con un rebote jugo unos segundos, y suma.
    """
    rows = [(side, minutes or 0.0, values) for side, minutes, values in players]
    for name in ("home", "away"):
        if sum(minutes for side, minutes, _ in rows if side == name) < COMPLETE_TEAM_MINUTES:
            return {}
    out: dict[str, tuple[float, float]] = {}
    for stat in TEAM_BOX_STATS:
        if any(minutes and values.get(stat) is None for _, minutes, values in rows):
            continue
        home, away = (sum(values.get(stat) or 0.0 for side, _, values in rows if side == name) for name in ("home", "away"))
        out[stat] = (float(home), float(away))
    return out


def _second_half(stats: Stats, stat: str) -> tuple[float, float] | None:
    full = stats.get((Period.full, stat)) or (None, None)
    half = stats.get((Period.first_half, stat)) or (None, None)
    if full[0] is None or full[1] is None or half[0] is None or half[1] is None:
        return None
    second = (full[0] - half[0], full[1] - half[1])
    # Un primer tiempo con mas que el partido es un dato malo, no un segundo tiempo.
    return second if min(second) >= 0 else None


def _pairs(value: object, count: int) -> list[tuple[float, float]] | None:
    """`count` pares [local, visitante] de enteros, o None si algo no cuadra."""
    if not isinstance(value, list | tuple) or len(value) != count:
        return None
    out: list[tuple[float, float]] = []
    for item in value:
        if not isinstance(item, list | tuple) or len(item) != 2:
            return None
        if any(isinstance(v, bool) or not isinstance(v, int) for v in item):
            return None
        out.append((float(item[0]), float(item[1])))
    return out


def with_periods(stats: Stats, periods: Mapping[str, object] | None) -> dict[tuple[Period, str], Pair]:
    """Los datos del partido con los tramos que se calculan. `periods` es `periods_json`."""
    out: dict[tuple[Period, str], Pair] = dict(stats)
    for stat in FOOTBALL_COUNTS:
        second = _second_half(stats, stat)
        if second is not None:
            out.setdefault((Period.second_half, stat), second)
    for key, names in (("halves", HALVES), ("quarters", QUARTERS)):
        pairs = _pairs((periods or {}).get(key), len(names))
        for name, pair in zip(names, pairs or (), strict=False):
            out.setdefault((name, "points"), pair)
    return out
