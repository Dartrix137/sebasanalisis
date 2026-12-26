"""Los datos de los tramos que no vienen sueltos: segundo tiempo, mitades y cuartos.

Puro, sin DB ni red. Lo usan la liquidacion y el historial de los modelos, para que
los dos lean el mismo numero:

- **Futbol, segundo tiempo**: los goles del partido (90 minutos) menos los del
  primer tiempo. El proveedor solo da esos dos.
- **Baloncesto**: las dos mitades y los cuatro cuartos, de `periods_json`
  (`sports_data/apisports_basketball._periods`), que ya van **sin la prorroga**. Una
  liga que juega por mitades (la NCAA) no trae cuartos.

Un tramo que falta no va: nunca un cero inventado. Lo que ya venia no se pisa.
"""

from __future__ import annotations

from collections.abc import Mapping

from app.engine.sports.markets import Period

Pair = tuple[float | None, float | None]
Stats = Mapping[tuple[Period, str], Pair]

HALVES = (Period.first_half, Period.second_half)
QUARTERS = (Period.q1, Period.q2, Period.q3, Period.q4)


def _second_half_goals(stats: Stats) -> tuple[float, float] | None:
    full = stats.get((Period.full, "goals")) or (None, None)
    half = stats.get((Period.first_half, "goals")) or (None, None)
    if full[0] is None or full[1] is None or half[0] is None or half[1] is None:
        return None
    second = (full[0] - half[0], full[1] - half[1])
    # Un primer tiempo con mas goles que el partido es un dato malo, no un segundo tiempo.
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
    second = _second_half_goals(stats)
    if second is not None:
        out.setdefault((Period.second_half, "goals"), second)
    for key, names in (("halves", HALVES), ("quarters", QUARTERS)):
        pairs = _pairs((periods or {}).get(key), len(names))
        for name, pair in zip(names, pairs or (), strict=False):
            out.setdefault((name, "points"), pair)
    return out
