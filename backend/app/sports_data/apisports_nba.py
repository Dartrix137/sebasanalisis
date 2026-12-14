"""API-NBA (api-sports.io, v2): el detalle de los jugadores de la NBA (pedido del 2026-12-11).

Fuente: la documentacion oficial, https://api-sports.io/documentation/nba/v2
(API-NBA 2.2.5), leida el 2026-12-11 desde un navegador (el sitio rechaza la
lectura automatica), y lo que respondio la API con la llave del plan Pro ese
mismo dia. Lo que sale de ahi:

- **Base y llave**: `https://v2.nba.api-sports.io/`, la misma llave que el
  resto de api-sports, en la cabecera `x-apisports-key`, solo `GET`
  (`apisports_client.py`). El plan Pro da 7.500 consultas al dia.
- **Partidos** (`/games`): con `date` (la fecha UTC del inicio: el 2026-12-11
  trajo los partidos de las 00:00 a las 03:30 UTC) o con `league` +
  `season` (cuatro cifras, la del anio en que empieza: 2025 es 2025-26).
  Estados (`status.short`): 1 sin empezar, 2 en juego, 3 terminado, 4 aplazado,
  5 demorado, 6 cancelado. `stage` (no lo describe la documentacion; lo muestra
  la temporada 2025): 1 pretemporada (2-18 oct), 2 temporada regular, 3
  playoffs. Equipos en `teams.home` y `teams.visitors`, con `name` y `nickname`.
- **Detalle de los jugadores** (`/players/statistics`): con `game`, o con
  `team` + `season` (la temporada entera de un equipo, pretemporada incluida).
  Cada fila: `player.id` (unico y fijo entre temporadas, segun la
  documentacion), `firstname`, `lastname`, `team.id`, `game.id`, `min` (texto:
  "36"), `points`, `totReb`, `assists`. **Un jugador que no jugo no viene**: el
  partido del 2026-12-11 trajo 21 filas, todas con minutos.

Lo que no esta en la API y se decide aqui:

- **Union con API-Basketball** (de donde salen el calendario, el resultado y
  las cuotas): por la fecha UTC del inicio y los dos equipos. El nombre de
  API-Basketball ("Los Angeles Clippers") termina en el apodo de API-NBA
  ("Clippers"; su nombre es "LA Clippers"): `same_team`.
- **Union con las cuotas de jugador**, que llegan con el nombre: `player_key`
  (sin tildes, sin puntuacion, sin "Jr.", "III"...).
- Una fila sin minutos y sin ningun dato no dice nada: no va. Los minutos
  "mm:ss" se pasan a minutos con decimales.
"""

from __future__ import annotations

import re
import unicodedata
from collections import defaultdict
from collections.abc import Callable, Iterator, Mapping, Sequence
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

import httpx

from app.sports_data.apisports_client import ApiSportsClient
from app.sports_data.base import BoxScore, PlayerLine, SportsProviderError

BASE_URL = "https://v2.nba.api-sports.io"
#: Lo que se guarda en `sports_participants.provider` de los jugadores.
PROVIDER = "apisports-nba"

_FINISHED = 3
_SEASON_STAGES = frozenset({2, 3})
_SUFFIXES = frozenset({"jr", "sr", "ii", "iii", "iv", "v"})


def player_key(name: str) -> str:
    """El nombre de un jugador para compararlo: sin tildes, puntuacion ni sufijos."""
    text = unicodedata.normalize("NFKD", name)
    text = "".join(c for c in text if not unicodedata.combining(c)).lower()
    text = re.sub(r"['.]", "", text)
    words = [w for w in re.split(r"[^a-z0-9]+", text) if w]
    while len(words) > 2 and words[-1] in _SUFFIXES:
        words.pop()
    return " ".join(words)


def same_team(basketball_name: str, team: Mapping[str, Any]) -> bool:
    """Si el equipo de API-Basketball es el de API-NBA (por nombre o por apodo)."""
    name = basketball_name.strip().lower()
    full = str(team.get("name") or "").strip().lower()
    nickname = str(team.get("nickname") or "").strip().lower()
    return bool(name) and (name == full or (bool(nickname) and (name == nickname or name.endswith(" " + nickname))))


def _minutes(value: object) -> Decimal | None:
    if value is None or str(value).strip() == "":
        return None
    text = str(value).strip()
    try:
        if ":" in text:
            mins, secs = text.split(":", 1)
            return Decimal(mins) + Decimal(secs) / 60
        return Decimal(text)
    except (InvalidOperation, ValueError):
        return None


def _count(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return None
    return value


def _parse_start(game: Mapping[str, Any]) -> datetime:
    start = str((game.get("date") or {}).get("start") or "")
    try:
        parsed = datetime.fromisoformat(start.replace("Z", "+00:00"))
    except ValueError:
        raise SportsProviderError(f"api-nba: fecha que no se entiende en el partido {game.get('id')}") from None
    if parsed.tzinfo is None:
        raise SportsProviderError(f"api-nba: fecha sin zona en el partido {game.get('id')}")
    return parsed.astimezone(UTC)


def _lines(rows: list[Any], home_id: object) -> tuple[PlayerLine, ...]:
    out: list[PlayerLine] = []
    for r in rows:
        player = r.get("player") or {}
        if player.get("id") is None:
            continue
        minutes = _minutes(r.get("min"))
        points, rebounds, assists = _count(r.get("points")), _count(r.get("totReb")), _count(r.get("assists"))
        if minutes is None and points is None and rebounds is None and assists is None:
            continue
        name = f"{player.get('firstname') or ''} {player.get('lastname') or ''}".strip()
        side = "home" if (r.get("team") or {}).get("id") == home_id else "away"
        out.append(PlayerLine(str(player["id"]), name, side, minutes, points, rebounds, assists))
    return tuple(out)


#: Diferencia maxima entre la hora de un partido de API-Basketball y la de API-NBA. Dos
#: partidos de los mismos equipos pueden caer el mismo dia UTC (Miami y Chicago el
#: 1-feb-2026, a la 01:00 y a las 23:00): se toma el de la hora mas cercana.
SAME_GAME_TOLERANCE = timedelta(hours=3)


def _is_game(game: Mapping[str, Any], starts_at: datetime, home_name: str, away_name: str) -> bool:
    """Si el partido de API-NBA es ese, tambien con local y visitante al reves."""
    teams = game.get("teams") or {}
    home, away = teams.get("home") or {}, teams.get("visitors") or {}
    return abs(_parse_start(game) - starts_at) <= SAME_GAME_TOLERANCE and (
        (same_team(home_name, home) and same_team(away_name, away))
        or (same_team(home_name, away) and same_team(away_name, home))
    )


class ApiSportsNba(ApiSportsClient):
    name = PROVIDER
    api = "nba"

    def __init__(
        self,
        api_key: str,
        base_url: str = BASE_URL,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] | None = None,
    ) -> None:
        super().__init__(api_key, base_url, transport=transport, sleep=sleep)
        self._days: dict[date, list[Any]] = {}

    def _games_on(self, day: date) -> list[Any]:
        if day not in self._days:
            self._days[day] = self._get_all("/games", {"date": day.isoformat()})
        return self._days[day]

    def box_score(self, starts_at: datetime, home_name: str, away_name: str) -> BoxScore | None:
        """El detalle del partido terminado que empieza ese dia (UTC) entre esos equipos.

        None si API-NBA no lo tiene o todavia no termino. Si API-NBA tiene local y
        visitante al reves (una cancha neutral, como en la copa), el detalle vuelve
        alineado con el partido que se pidio. Entre dos de los mismos equipos ese dia,
        el de la hora mas cercana, a menos de `SAME_GAME_TOLERANCE`.
        """
        candidates: list[tuple[timedelta, Any, bool]] = []
        for game in self._games_on(starts_at.astimezone(UTC).date()):
            teams = game.get("teams") or {}
            home, away = teams.get("home") or {}, teams.get("visitors") or {}
            if same_team(home_name, home) and same_team(away_name, away):
                swapped = False
            elif same_team(home_name, away) and same_team(away_name, home):
                swapped = True
            else:
                continue
            gap = abs(_parse_start(game) - starts_at)
            if gap <= SAME_GAME_TOLERANCE:
                candidates.append((gap, game, swapped))
        if candidates:
            _, game, swapped = min(candidates, key=lambda c: c[0])
            teams = game.get("teams") or {}
            home, away = teams.get("home") or {}, teams.get("visitors") or {}
            if (game.get("status") or {}).get("short") != _FINISHED:
                return None
            rows = self._get_all("/players/statistics", {"game": str(game["id"])})
            players = _lines(rows, (away if swapped else home).get("id"))
            if not players:
                return None
            if swapped:
                home, away = away, home
            return BoxScore(
                str(game["id"]), str(game.get("season")), _parse_start(game),
                str(home.get("name") or ""), str(away.get("name") or ""), players,
                str(home.get("nickname") or ""), str(away.get("nickname") or ""),
            )  # fmt: skip
        return None

    def season_box_scores(
        self, season: int, games: Sequence[tuple[datetime, str, str]] | None = None
    ) -> Iterator[BoxScore]:
        """Los partidos terminados de una temporada (regular y playoffs), con su detalle.

        Una consulta para la temporada y una por equipo. Con `games` (inicio, local y
        visitante de los que faltan), solo esos, y una por cada equipo que los jugo;
        ahi una temporada vacia es un error, porque quien llama da por respondido lo que
        no llega, y un partido con los jugadores de un solo equipo va con `players` vacio.
        """
        listed = self._get_all("/games", {"league": "standard", "season": str(season)})
        if games is not None and not listed:
            raise SportsProviderError(f"api-nba: la temporada {season} llego vacia")
        played = [
            g
            for g in listed
            if g.get("stage") in _SEASON_STAGES and (g.get("status") or {}).get("short") == _FINISHED
        ]
        if games is not None:
            wanted: dict[date, list[tuple[datetime, str, str]]] = defaultdict(list)
            for game in games:
                wanted[game[0].astimezone(UTC).date()].append(game)
            played = [g for g in played if any(_is_game(g, *w) for w in wanted[_parse_start(g).date()])]
        team_ids = sorted({(g.get("teams") or {}).get(side, {}).get("id") for g in played for side in ("home", "visitors")} - {None})
        rows_by_game: dict[object, list[Any]] = defaultdict(list)
        for team_id in team_ids:
            for r in self._get_all("/players/statistics", {"team": str(team_id), "season": str(season)}):
                rows_by_game[(r.get("game") or {}).get("id")].append(r)
        for g in sorted(played, key=lambda g: (str((g.get("date") or {}).get("start")), g["id"])):
            teams = g.get("teams") or {}
            home, away = teams.get("home") or {}, teams.get("visitors") or {}
            players = _lines(rows_by_game.get(g["id"], []), home.get("id"))
            if games is not None and {p.side for p in players} != {"home", "away"}:
                players = ()
            if players or games is not None:
                yield BoxScore(
                    str(g["id"]), str(season), _parse_start(g),
                    str(home.get("name") or ""), str(away.get("name") or ""), players,
                str(home.get("nickname") or ""), str(away.get("nickname") or ""),
                )  # fmt: skip
