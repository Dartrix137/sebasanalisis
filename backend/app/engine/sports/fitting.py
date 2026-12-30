"""Ajusta el modelo de un mercado con su version de parametros (Fase 6, tarea 8).

Lo usa la API de los tres modos: con la version activa del mercado
(`sports_model_versions.params_json`) y el historial de la liga como `StatRow`,
devuelve el modelo ajustado que consume `probabilities.probabilities`.

`params_json` es el que guardo el tramo A (migracion b5d7e2c8a419):

- `by_period`: por tramo, `{"model": <nombre>, **parametros}`. Un tramo que no
  esta no tiene modelo. `count_share` estima un tramo como una parte del partido
  completo, y se ajusta con el historial del partido completo (las faltas del
  primer tiempo).
- `min_history`: partidos minimos de la liga con el dato, dentro de la ventana
  del modelo y antes del partido, para estimar. Es el mismo minimo del tramo A.

Si no puede ajustar, dice que falta, nunca un modelo de relleno (foco 5 del
plan):

- `MISSING_MODEL`: el mercado no tiene version de parametros.
- `MISSING_STAT`: la version no tiene modelo para ese tramo.
- `MISSING_HISTORY`: la liga no tiene historial suficiente con el dato.

Los modelos del tenis (`tennis_markov`, `tennis_ranked`, `tennis_elo`) sirven a todos sus
mercados con un solo ajuste por circuito: el minimo de historial cuenta los
partidos con marcador de sets (`sets` del partido completo), porque los juegos
y los sets sueltos no son un dato del historial.

Los mercados de jugador de la NBA (`player_props`) se ajustan con el detalle de
los jugadores (`PlayerGame`), no con filas de equipos: `fit_player_market`. Su
`min_history` cuenta los partidos de la liga con ese detalle en la ventana.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any

from app.engine.sports.events import Event
from app.engine.sports.markets import MarketSpec, Period, Sport
from app.engine.sports.models.basketball_players import PlayerGame, PlayerPropModel
from app.engine.sports.models.basketball_points import PointsModel
from app.engine.sports.models.counts import CountModel, CountShare, StatRow, rows_before
from app.engine.sports.models.dixon_coles import DixonColes
from app.engine.sports.models.elo import Elo
from app.engine.sports.models.tennis import SETS, SurfaceElo, TennisMarkov, TennisRanked
from app.engine.sports.probabilities import MISSING_STAT, Fitted

MISSING_MODEL = "modelo"
MISSING_HISTORY = "historial"

#: Ventana con la que se cuenta el historial de un modelo sin ventana propia (Elo).
DEFAULT_WINDOW_DAYS = 2 * 365

MarketModel = (
    DixonColes | CountModel | Elo | PointsModel | TennisMarkov | TennisRanked | SurfaceElo | PlayerPropModel
)

MODELS: dict[str, type[MarketModel]] = {
    "dixon_coles": DixonColes,
    "count_negbin": CountModel,
    "count_share": CountShare,
    "elo": Elo,
    "points_normal": PointsModel,
    "tennis_markov": TennisMarkov,
    "tennis_elo": SurfaceElo,
    "tennis_ranked": TennisRanked,
    "player_props": PlayerPropModel,
}


@dataclass(frozen=True)
class FitResult:
    fitted: Fitted | None
    #: Lo que falto para ajustar; None si se pudo.
    missing: str | None
    #: Con cuantos partidos anteriores se ajusto.
    matches: int = 0


def model_from_params(params: Mapping[str, Any]) -> MarketModel:
    """El modelo de `{"model": <nombre>, **parametros}`."""
    name = params.get("model")
    cls = MODELS.get(str(name))
    if cls is None:
        raise ValueError(f"modelo desconocido: {name!r}")
    kwargs = {k: v for k, v in params.items() if k != "model"}
    unknown = set(kwargs) - {f.name for f in dataclasses.fields(cls)}
    if unknown:
        raise ValueError(f"parametros desconocidos para {name}: {sorted(unknown)}")
    return cls(**kwargs)


def events_from_rows(rows: Sequence[StatRow], period: Period, stat: str) -> list[Event]:
    """Los partidos con el dato del tramo como marcador (para Dixon-Coles y Elo)."""
    events: list[Event] = []
    for r in rows:
        pair = r.pair(period, stat)
        if pair is not None:
            events.append(Event(r.event_id, r.competition, r.season, r.date, r.home, r.away, int(pair[0]), int(pair[1])))
    return events


def fit_market(
    spec: MarketSpec,
    period: Period,
    params_json: Mapping[str, Any] | None,
    history: Sequence[StatRow],
    as_of: date,
) -> FitResult:
    """El modelo del mercado y tramo, ajustado con el historial anterior a `as_of`."""
    if params_json is None:
        return FitResult(None, MISSING_MODEL)
    by_period = params_json.get("by_period") or {}
    params = by_period.get(period.value)
    if params is None:
        return FitResult(None, MISSING_STAT)
    model = model_from_params(params)
    if isinstance(model, PlayerPropModel):
        raise TypeError(f"{spec.key} es un mercado de jugador: se ajusta con fit_player_market")
    window = int(getattr(model, "window_days", DEFAULT_WINDOW_DAYS))
    stat = SETS if spec.sport is Sport.tennis else spec.stat
    counted = Period.full if spec.sport is Sport.tennis or isinstance(model, CountShare) else period
    matches = len(rows_before(history, stat, counted, as_of, window))
    if matches < int(params_json.get("min_history", 0)):
        return FitResult(None, MISSING_HISTORY)

    fitted: Fitted
    if isinstance(model, TennisMarkov | TennisRanked | SurfaceElo):
        fitted = model.fit(history, as_of)
    elif isinstance(model, DixonColes | Elo):
        fitted = model.fit(events_from_rows(history, period, spec.stat), as_of)
    elif isinstance(model, CountModel):
        fitted = model.fit(history, spec.stat, period, as_of)
    else:
        fitted = model.fit(history, period, as_of)
    return FitResult(fitted, None, matches)


def fit_player_market(
    spec: MarketSpec,
    params_json: Mapping[str, Any] | None,
    history: Sequence[PlayerGame],
    as_of: date,
) -> FitResult:
    """El modelo de un mercado de jugador, ajustado con el detalle anterior a `as_of`."""
    if params_json is None:
        return FitResult(None, MISSING_MODEL)
    params = (params_json.get("by_period") or {}).get(Period.full.value)
    if params is None:
        return FitResult(None, MISSING_STAT)
    model = model_from_params(params)
    if not isinstance(model, PlayerPropModel):
        raise TypeError(f"{spec.key}: el modelo {type(model).__name__} no es de jugador")
    events = {g.event_id for g in history if g.date < as_of and (as_of - g.date).days <= model.window_days}
    if len(events) < int(params_json.get("min_history", 0)):
        return FitResult(None, MISSING_HISTORY)
    parts = tuple(spec.stat.split("+"))
    return FitResult(model.fit(history, parts, as_of), None, len(events))
