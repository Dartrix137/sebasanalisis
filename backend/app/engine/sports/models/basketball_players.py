"""Modelo de los mercados de jugador de la NBA (pedido del usuario el 2026-12-11).

Puro, sin DB ni red. Estima el dato de un jugador en un partido (puntos,
rebotes, asistencias o una suma de ellos) a partir de sus partidos anteriores,
y da la probabilidad de mas y de menos de una linea. Es una estimacion a partir
de resultados anteriores: no anticipa el partido.

Lo que pidio el cliente (requerimientos, mercados individuales) y como se toma:

- **Ultimos 5, 10 y 20 partidos**: el ritmo por minuto del dato es una mezcla
  de los tres tramos (`weight_5`, `weight_10`, `weight_20`), encogida hacia el
  ritmo de la liga con `prior_minutes` minutos de peso.
- **Minutos disputados y proyectados**: la media de los minutos de los ultimos
  5 partidos jugados, mezclada con la de los ultimos 10 (`minutes_weight`).
- **Rival**: lo que el rival le concede a los jugadores contrarios por minuto
  en sus ultimos `opponent_games` partidos, contra el ritmo de la liga, encogido
  con `opponent_prior_minutes`.
- **Las combinaciones se estiman conjuntamente**: el dato del mercado es la
  suma de sus partes partido a partido, y su dispersion (`alpha`, la de la
  binomial negativa: varianza = mu + alpha mu^2) se mide sobre esa suma. Asi
  entra la correlacion entre puntos, rebotes y asistencias; nunca se suman ni
  se multiplican probabilidades sueltas.
- **Desactivar si no se confirma la participacion o los minutos son
  inciertos**: el proveedor no trae lesiones ni alineaciones, asi que se mira lo
  que se puede ver en los partidos anteriores. Sin estimacion
  (`MISSING_MINUTES`) si el jugador no jugo el ultimo partido de su equipo, si
  jugo menos del `min_team_share` de los ultimos `team_games` de su equipo, si
  lleva mas de `max_days_idle` dias sin jugar, si sus minutos de los ultimos 10
  varian demasiado (coeficiente de variacion > `max_minutes_cv`) o si se le
  proyectan menos de `min_minutes`. Con menos de `min_games` partidos jugados,
  o si su ultimo equipo no juega ese partido (un traspaso), `MISSING_PLAYER`.
- **Prorroga**: cuenta, como en la liquidacion (el detalle del partido la trae).

La linea base del tramo A (`PlayerSeasonAverage`) es la que fija
`PLATAFORMA_COMPLETA.md` §8.5: el promedio del propio jugador en la temporada
hasta esa fecha, con la misma distribucion y la misma forma de medir `alpha`.
"""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date

import numpy as np
from numpy.typing import NDArray
from scipy.stats import nbinom, poisson

from app.engine.sports.models.counts import dispersion, over_under

FloatArray = NDArray[np.float64]

MISSING_PLAYER = "jugador"
MISSING_MINUTES = "minutos"

COMPONENTS: tuple[str, ...] = ("points", "rebounds", "assists")


@dataclass(frozen=True)
class PlayerGame:
    """Un jugador en un partido. `minutes` 0 es que estuvo en la planilla y no jugo."""

    event_id: str
    competition: str
    season: str
    date: date
    player: str
    team: str
    opponent: str
    minutes: float
    #: `points`, `rebounds`, `assists`; un dato que falta no va (nunca un cero).
    stats: Mapping[str, float]

    @property
    def played(self) -> bool:
        return self.minutes > 0

    def value(self, components: Sequence[str]) -> float | None:
        total = 0.0
        for c in components:
            part = self.stats.get(c)
            if part is None:
                return None
            total += part
        return total


@dataclass(frozen=True)
class PlayerProjection:
    minutes: float
    rate: float
    opponent_factor: float
    mean: float


def stat_pmf(mean: float, alpha: float) -> FloatArray:
    """La masa del dato de 0 hasta muy lejos de la media: binomial negativa, o Poisson con `alpha` 0."""
    var = mean + alpha * mean * mean
    top = int(mean + 12.0 * math.sqrt(max(var, 1.0))) + 20
    k = np.arange(top + 1)
    if alpha <= 1e-9:
        pmf: FloatArray = np.asarray(poisson.pmf(k, mean), dtype=np.float64)
    else:
        size = 1.0 / alpha
        pmf = np.asarray(nbinom.pmf(k, size, size / (size + mean)), dtype=np.float64)
    out: FloatArray = pmf / pmf.sum()
    return out


def over_under_from(mean: float, alpha: float, line: float) -> dict[str, float]:
    return over_under(tuple(float(p) for p in stat_pmf(mean, alpha)), line)


def _window(history: Sequence[PlayerGame], as_of: date, window_days: int) -> list[PlayerGame]:
    games = [g for g in history if g.date < as_of and (as_of - g.date).days <= window_days]
    games.sort(key=lambda g: (g.date, g.event_id))
    return games


def _by_player(games: Sequence[PlayerGame]) -> dict[str, list[PlayerGame]]:
    out: dict[str, list[PlayerGame]] = defaultdict(list)
    for g in games:
        out[g.player].append(g)
    return out


def _rate(games: Sequence[PlayerGame], components: Sequence[str]) -> tuple[float, float]:
    """(suma del dato, suma de minutos) de los partidos jugados con el dato."""
    total = minutes = 0.0
    for g in games:
        v = g.value(components)
        if g.played and v is not None:
            total += v
            minutes += g.minutes
    return total, minutes


def _alpha(by_player: Mapping[str, Sequence[PlayerGame]], components: Sequence[str], min_games: int) -> float:
    """`alpha` por momentos, sobre el dato del mercado (la suma de sus partes).

    La media de cada partido es el ritmo por minuto del jugador en la ventana
    por sus minutos de ese partido.
    """
    values: list[float] = []
    means: list[float] = []
    for games in by_player.values():
        played = [(g.minutes, g.value(components)) for g in games if g.played]
        rows = [(m, v) for m, v in played if v is not None]
        if len(rows) < min_games:
            continue
        minutes = sum(m for m, _ in rows)
        rate = sum(v for _, v in rows) / minutes
        for m, v in rows:
            values.append(v)
            means.append(rate * m)
    if not values:
        return 0.0
    vals = np.asarray(values, dtype=np.float64)
    mus = np.asarray(means, dtype=np.float64)
    return dispersion(vals, mus, np.ones_like(vals))


@dataclass(frozen=True)
class FittedPlayerProps:
    model: PlayerPropModel
    components: tuple[str, ...]
    as_of: date
    league_rate: float
    alpha: float
    players: Mapping[str, tuple[PlayerGame, ...]]
    team_events: Mapping[str, tuple[str, ...]]
    opponent_factors: Mapping[str, float]

    def projection(self, player: str, home: str, away: str) -> tuple[PlayerProjection | None, str | None]:
        m = self.model
        games = self.players.get(player, ())
        played = [g for g in games if g.played and g.value(self.components) is not None]
        if len(played) < m.min_games:
            return None, MISSING_PLAYER
        last = games[-1]
        if last.team not in (home, away):
            return None, MISSING_PLAYER
        opponent = away if last.team == home else home

        team_events = self.team_events.get(last.team, ())
        played_events = {g.event_id for g in played}
        if not team_events or team_events[-1] not in played_events:
            return None, MISSING_MINUTES
        recent_team = team_events[-m.team_games :]
        share = sum(1 for e in recent_team if e in played_events) / len(recent_team)
        if share < m.min_team_share:
            return None, MISSING_MINUTES
        if (self.as_of - played[-1].date).days > m.max_days_idle:
            return None, MISSING_MINUTES
        last10 = np.asarray([g.minutes for g in played[-10:]], dtype=np.float64)
        if float(last10.std()) / float(last10.mean()) > m.max_minutes_cv:
            return None, MISSING_MINUTES
        last5 = float(np.mean([g.minutes for g in played[-5:]]))
        minutes = m.minutes_weight * last5 + (1.0 - m.minutes_weight) * float(last10.mean())
        if minutes < m.min_minutes:
            return None, MISSING_MINUTES

        blend = 0.0
        for n, w in ((5, m.weight_5), (10, m.weight_10), (20, m.weight_20)):
            total, mins = _rate(played[-n:], self.components)
            blend += w * (total / mins)
        _, recent_minutes = _rate(played[-20:], self.components)
        rate = (recent_minutes * blend + m.prior_minutes * self.league_rate) / (recent_minutes + m.prior_minutes)
        factor = self.opponent_factors.get(opponent, 1.0)
        return PlayerProjection(minutes, rate, factor, minutes * rate * factor), None

    def estimate(
        self, player: str, home: str, away: str, line: float
    ) -> tuple[dict[str, float] | None, str | None]:
        proj, missing = self.projection(player, home, away)
        if proj is None:
            return None, missing
        return over_under_from(proj.mean, self.alpha, line), None


@dataclass(frozen=True)
class PlayerPropModel:
    window_days: int = 730
    weight_5: float = 0.25
    weight_10: float = 0.35
    weight_20: float = 0.40
    prior_minutes: float = 100.0
    minutes_weight: float = 0.6
    opponent_games: int = 20
    opponent_prior_minutes: float = 2400.0
    min_games: int = 10
    min_minutes: float = 15.0
    max_minutes_cv: float = 0.35
    max_days_idle: int = 21
    team_games: int = 10
    min_team_share: float = 0.7

    @property
    def name(self) -> str:
        return "player_props"

    def fit(self, history: Sequence[PlayerGame], components: Sequence[str], as_of: date) -> FittedPlayerProps:
        comps = tuple(components)
        games = _window(history, as_of, self.window_days)
        total, minutes = _rate(games, comps)
        league_rate = total / minutes if minutes > 0 else 0.0

        team_events: dict[str, list[str]] = defaultdict(list)
        seen: set[tuple[str, str]] = set()
        allowed: dict[str, list[PlayerGame]] = defaultdict(list)
        for g in games:
            if (g.team, g.event_id) not in seen:
                seen.add((g.team, g.event_id))
                team_events[g.team].append(g.event_id)
            allowed[g.opponent].append(g)

        factors: dict[str, float] = {}
        if league_rate > 0:
            for team, rows in allowed.items():
                events: list[str] = []
                for g in reversed(rows):
                    if g.event_id not in events:
                        events.append(g.event_id)
                    if len(events) >= self.opponent_games:
                        break
                keep = set(events)
                t, mins = _rate([g for g in rows if g.event_id in keep], comps)
                k = self.opponent_prior_minutes
                factors[team] = (t + k * league_rate) / ((mins + k) * league_rate)

        by_player = _by_player(games)
        return FittedPlayerProps(
            model=self,
            components=comps,
            as_of=as_of,
            league_rate=league_rate,
            alpha=_alpha(by_player, comps, self.min_games),
            players={p: tuple(gs) for p, gs in by_player.items()},
            team_events={t: tuple(es) for t, es in team_events.items()},
            opponent_factors=factors,
        )


@dataclass(frozen=True)
class FittedPlayerSeasonAverage:
    components: tuple[str, ...]
    alpha: float
    min_games: int
    seasons: Mapping[tuple[str, str], tuple[float, ...]]

    def season_values(self, player: str, season: str) -> tuple[float, ...]:
        """Los valores del dato en los partidos jugados de la temporada, hasta la fecha."""
        return self.seasons.get((player, season), ())

    def season_mean(self, player: str, season: str) -> float | None:
        values = self.season_values(player, season)
        return sum(values) / len(values) if values else None

    def estimate(self, player: str, season: str, line: float) -> tuple[dict[str, float] | None, str | None]:
        values = self.season_values(player, season)
        if len(values) < self.min_games:
            return None, MISSING_PLAYER
        mean = sum(values) / len(values)
        return over_under_from(mean, self.alpha, line), None


@dataclass(frozen=True)
class PlayerSeasonAverage:
    """La linea base del tramo A: el promedio del jugador en la temporada hasta la fecha."""

    window_days: int = 730
    min_games: int = 10

    @property
    def name(self) -> str:
        return "player_season_average"

    def fit(
        self, history: Sequence[PlayerGame], components: Sequence[str], as_of: date
    ) -> FittedPlayerSeasonAverage:
        comps = tuple(components)
        games = _window(history, as_of, self.window_days)
        seasons: dict[tuple[str, str], list[float]] = defaultdict(list)
        for g in games:
            v = g.value(comps)
            if g.played and v is not None:
                seasons[(g.player, g.season)].append(v)
        return FittedPlayerSeasonAverage(
            components=comps,
            alpha=_alpha(_by_player(games), comps, self.min_games),
            min_games=self.min_games,
            seasons={k: tuple(v) for k, v in seasons.items()},
        )
