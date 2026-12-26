"""API-Basketball (api-sports.io, v1) como proveedor de datos del baloncesto (Fase 6).

Fuente: la documentacion oficial, https://api-sports.io/documentation/basketball/v1
(API-BASKETBALL 1.5.2), leida el 2026-12-10 desde un navegador (el sitio
rechaza la lectura automatica), y lo que respondio la API con la llave del
plan Pro ese mismo dia. Lo que sale de ahi:

- **Base y llave**: `https://v1.basketball.api-sports.io/`, la misma llave y
  las mismas reglas HTTP que el futbol (`apisports_client.py`). El plan Pro da
  7.500 consultas al dia.
- **Partidos** (`/games`): `id`, `date` (todas las ligas de ese dia),
  `league` + `season`, y `timezone`. "Games are updated every 15 seconds".
  Estados: NS sin empezar; Q1, Q2, Q3, Q4, OT, BT y HT en juego; FT
  terminado; AOT "After Over Time" terminado; POST aplazado; CANC cancelado;
  SUSP suspendido; AWD "Game Awarded"; ABD abandonado. `scores.home` /
  `scores.away` traen `quarter_1` a `quarter_4`, `over_time` y `total`, que
  incluye la prorroga (comprobado: 103 + 6 = 109). `paging` llega en null.
  `league.season` es texto (`"2026-2027"`) o un numero (`2026`) segun la liga.
- **Ligas** (`/leagues`): `seasons` con `season`, `start` y `end`; no hay un
  `current` como en el futbol.
- **Cuotas** (`/odds?game=`): "pre-match odds between 1 and 7 days before the
  game", historial de 7 dias, "Odds are updated once a day". La respuesta no
  trae la hora de la casa (`update`): la cuota se guarda con la hora en que se
  pidio. Apuestas usadas, por id de `/bets` (leidas con la llave): 2
  "Home/Away", 3 "Asian Handicap", 4 "Over/Under", 5 "Over/Under 1st Half",
  28 "Home Team Total Goals (Including OT)" y 29 "Away Team Total Goals
  (Including OT)". Desde el 2026-12-26, tambien las de cada mitad y cada cuarto, de
  los dos equipos y de uno (`_OVER_UNDER_BETS`); 29 partidos de la NBA y 15 de la
  Euroliga las traian todas. Los valores son `Home` / `Away`, `Over 210.5` /
  `Under 210.5`, y en el handicap `Home +2` / `Away +2`.
- **Cuotas de jugador** (NBA; vistas con la llave el 2026-12-11): cada casa usa
  su propio id para la misma apuesta (Betano, 238 "Player Points and Assists";
  el catalogo de `/bets`, 160), asi que se reconocen por el **nombre**. Los
  valores son `Nombre - Over 22.5` / `Nombre - Under 22.5`, y en los "Milestones"
  `Nombre - 15` (15 o mas, sin la otra cara: se guarda como mas de 14,5). Hay
  variantes "Home ..." y "Away ..." con el mismo formato. **"Player Runs" de
  Betano son rebotes**: no lo dice nadie, lo muestran las lineas, que el
  2026-12-11 coincidian con el promedio de rebotes de cada jugador en API-NBA
  (Towns 12,5 con 12,2; Diabate 10,5 con 9,9; Brunson 2,5 con 3,0) y no con sus
  puntos ni sus asistencias. El jugador va por su nombre (`player_name`).

Reglas de la traduccion (decididas aqui):

- AWD se toma como `cancelled`, como en el futbol: no se jugo, y la apuesta se
  devuelve. SUSP es `suspended` (devolucion).
- El marcador es el `total`, con la prorroga: el `full` del baloncesto la
  incluye (`engine/sports/settlement.py`). La primera mitad es
  `quarter_1 + quarter_2` de cada lado; si falta un cuarto, ese lado no lleva
  el dato (nunca un cero). El total va tambien como estadistica del partido,
  para que la ingesta no lo crea sin estadisticas y lo vuelva a pedir.
- Los cuartos, las mitades y la prorroga van en `periods_json` (`_periods`), solo
  si suman el total. La NCAA juega por mitades: llegan en los cuartos 2 y 4, con
  el 1 y el 3 en cero (5.502 marcadores leidos el 2026-12-24).
- Ganador, handicap y totales del partido van con la prorroga, como el
  marcador: el ganador no tiene empate, los totales de cada equipo lo dicen
  ("Including OT"), y "Over/Under" y "Asian Handicap" son los del partido (hay
  apuestas aparte para cada cuarto y cada mitad).
- **La segunda mitad y el ultimo cuarto van sin la prorroga.** El proveedor no lo
  dice: se dedujo de las cuotas del 2026-12-26. La linea del partido supera a la suma
  de las dos mitades en 0,5 a 1,6 puntos segun la casa (la NBA anota 1,3 por partido en
  prorrogas), y la de la segunda mitad coincide con la del tercer cuarto mas la del
  ultimo.
- **Una casa puede mandar un tramo por otro.** El 2026-12-26, en los 29 partidos de la
  NBA, BetVictor traia como primer cuarto de cada equipo las lineas de la primera mitad
  (56,5 donde las demas daban 28,5). La que no cuadra con la linea del partido completo no
  se guarda (`_without_mislabeled`).
- **El numero del handicap es la linea del local**: "Away +2" es el visitante
  con -2. No lo dice la documentacion; lo muestran las cuotas de nueve casas
  el 2026-12-10: "Home N" y "Away N" son las dos caras de la misma linea (sus
  probabilidades implicitas suman 1 mas el margen) y, con el visitante
  favorito, "Away +15.5" pagaba 4,40. La linea se guarda como la de la opcion
  elegida (`settlement.py`): el visitante con el signo contrario.
- Solo lineas enteras o de medio punto; una de cuarto es una apuesta dividida
  que el motor no liquida.
- Un partido mal formado (sin fecha, sin equipos, el mismo equipo a los dos
  lados, un estado desconocido) es un `SportsProviderError`; en el calendario
  se salta y se anota, sin perder el resto del dia.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable, Collection, Iterator, Mapping
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from statistics import median
from typing import Any

import httpx

from app.engine.sports.markets import Period, Sport
from app.sports_data.apisports_client import ApiSportsClient, short_status
from app.sports_data.base import (
    CompetitionData,
    EventData,
    HistoryGame,
    OddsData,
    SportsProviderError,
    StatData,
)
from app.sports_data.images import image_url

logger = logging.getLogger("app.sports_data")

BASE_URL = "https://v1.basketball.api-sports.io"
PROVIDER = "apisports"

#: Estado corto de API-Basketball -> `sports_events.status`.
STATUS_MAP: Mapping[str, str] = {
    "NS": "scheduled",
    "Q1": "live",
    "Q2": "live",
    "Q3": "live",
    "Q4": "live",
    "OT": "live",
    "BT": "live",
    "HT": "live",
    "FT": "finished",
    "AOT": "finished",
    "POST": "postponed",
    "CANC": "cancelled",
    "SUSP": "suspended",
    "AWD": "cancelled",
    "ABD": "abandoned",
}
_FINISHED = frozenset({"FT", "AOT"})

#: Id de la apuesta en `/bets` -> (mercado, periodo, prefijo de la opcion).
#: El prefijo es el lado del total de un equipo (`home_over`...).
_OVER_UNDER_BETS: Mapping[int, tuple[str, Period, str]] = {
    4: ("basketball.points", Period.full, ""),
    5: ("basketball.points", Period.first_half, ""),
    31: ("basketball.points", Period.second_half, ""),
    16: ("basketball.points", Period.q1, ""),
    45: ("basketball.points", Period.q2, ""),
    46: ("basketball.points", Period.q3, ""),
    47: ("basketball.points", Period.q4, ""),
    28: ("basketball.team_points", Period.full, "home_"),
    29: ("basketball.team_points", Period.full, "away_"),
    20: ("basketball.team_points", Period.first_half, "home_"),
    21: ("basketball.team_points", Period.first_half, "away_"),
    50: ("basketball.team_points", Period.second_half, "home_"),
    51: ("basketball.team_points", Period.second_half, "away_"),
    23: ("basketball.team_points", Period.q1, "home_"),
    24: ("basketball.team_points", Period.q1, "away_"),
    52: ("basketball.team_points", Period.q2, "home_"),
    53: ("basketball.team_points", Period.q2, "away_"),
    54: ("basketball.team_points", Period.q3, "home_"),
    55: ("basketball.team_points", Period.q3, "away_"),
    56: ("basketball.team_points", Period.q4, "home_"),
    57: ("basketball.team_points", Period.q4, "away_"),
}
#: Nombre de la apuesta de jugador (en minusculas, sin "home " ni "away ") -> mercado.
_PLAYER_BETS: Mapping[str, str] = {
    "player points": "basketball.player_points",
    "player rebounds": "basketball.player_rebounds",
    "player runs": "basketball.player_rebounds",
    "player assists": "basketball.player_assists",
    "player points and rebounds": "basketball.player_points_rebounds",
    "player points and assists": "basketball.player_points_assists",
    "player assists and rebounds": "basketball.player_rebounds_assists",
    "player points, assists and rebounds": "basketball.player_pra",
}
_MILESTONE_BETS: Mapping[str, str] = {
    "player points milestones": "basketball.player_points",
    "player rebounds milestones": "basketball.player_rebounds",
    "player assists milestones": "basketball.player_assists",
}
_PLAYER_OVER_UNDER = re.compile(r"^(.+?) - (Over|Under) (\d+(?:\.\d+)?)$")
_PLAYER_MILESTONE = re.compile(r"^(.+?) - (\d+)$")

_WINNER_BET = 2
_HANDICAP_BET = 3

_OVER_UNDER = re.compile(r"^(Over|Under) (\d+(?:\.\d+)?)$")
_HANDICAP = re.compile(r"^(Home|Away) ([+-]?\d+(?:\.\d+)?)$")
_SIDES = {"Home": "home", "Away": "away"}


def _parse_datetime(value: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        raise SportsProviderError(f"fecha que no se entiende: {value!r}") from None
    if parsed.tzinfo is None:
        raise SportsProviderError(f"fecha sin zona horaria: {value!r}")
    return parsed.astimezone(UTC)


def _parse_day(value: object) -> date | None:
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        return None


def _odd(value: Mapping[str, Any]) -> Decimal | None:
    try:
        odd = Decimal(str(value.get("odd")))
    except InvalidOperation:
        return None
    return odd if odd.is_finite() and odd > 1 else None


def _line(text: str) -> Decimal | None:
    line = Decimal(text)
    if (line * 2) != (line * 2).to_integral_value():
        return None
    return line


def _points(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return None
    return value


def _periods(scores: Mapping[str, Any], totals: Mapping[str, int | None]) -> dict[str, object] | None:
    """Los puntos de cada tramo, [local, visitante]. None si falta un cuarto o no suman el total.

    `halves` va siempre, sin la prorroga; `quarters`, si de verdad jugaron cuartos
    (ninguno termina 0-0); `over_time`, si la hubo.
    """
    quarters: dict[str, list[int]] = {}
    extra: dict[str, int | None] = {}
    for side in ("home", "away"):
        s = scores.get(side) or {}
        points = [_points(s.get(f"quarter_{n}")) for n in (1, 2, 3, 4)]
        quarters[side] = [p for p in points if p is not None]
        extra[side] = _points(s.get("over_time"))
        if len(quarters[side]) != 4 or sum(quarters[side]) + (extra[side] or 0) != totals[side]:
            return None
    pairs = [list(pair) for pair in zip(quarters["home"], quarters["away"], strict=True)]
    out: dict[str, object] = {"halves": [[a[0] + b[0], a[1] + b[1]] for a, b in (pairs[:2], pairs[2:])]}
    if all(sum(pair) > 0 for pair in pairs):
        out["quarters"] = pairs
    if extra["home"] is not None and extra["away"] is not None:
        out["over_time"] = [extra["home"], extra["away"]]
    return out


#: Que parte del partido es cada tramo, mas o menos.
_SHARE: Mapping[Period, Decimal] = {
    Period.full: Decimal(1),
    **dict.fromkeys((Period.first_half, Period.second_half), Decimal("0.5")),
    **dict.fromkeys((Period.q1, Period.q2, Period.q3, Period.q4), Decimal("0.25")),
}


def _without_mislabeled(odds: list[OddsData]) -> list[OddsData]:
    """Quita las lineas de puntos que una casa manda con el tramo cambiado.

    Un cuarto ronda la cuarta parte de la linea del partido, una mitad la mitad, y un
    equipo la mitad de los dos. Si la mediana de las lineas de una casa se aparta mas
    del 40 % de eso, son de otro tramo: salen todas las suyas de ese mercado y tramo,
    las de los dos equipos. Sin linea del partido completo no hay con que comparar, y
    se quedan (despues las compara entre casas `engine/sports/consensus.py`).
    """
    full = [o.line for o in odds if o.market_key == "basketball.points" and o.period is Period.full and o.line is not None]
    if not full:
        return odds
    lines: dict[tuple[str, str, Period, str], list[Decimal]] = {}
    for o in odds:
        if o.line is not None and o.market_key in ("basketball.points", "basketball.team_points"):
            side = o.selection.rpartition("_")[0]
            lines.setdefault((o.bookmaker, o.market_key, o.period, side), []).append(o.line)
    bad: set[tuple[str, str, Period]] = set()
    for (bookmaker, market_key, period, side), values in lines.items():
        expected = median(full) * _SHARE[period] / (2 if side else 1)
        if not Decimal("0.6") <= median(values) / expected <= Decimal("1.4"):
            bad.add((bookmaker, market_key, period))
    for bookmaker, market_key, period in sorted(bad):
        logger.info("api-sports: %s de %s (%s) descartado: no es de ese tramo", market_key, bookmaker, period.value)
    return [o for o in odds if (o.bookmaker, o.market_key, o.period) not in bad]


class ApiSportsBasketball(ApiSportsClient):
    name = PROVIDER
    api = "basketball"

    def __init__(
        self,
        api_key: str,
        base_url: str = BASE_URL,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        super().__init__(api_key, base_url, transport, sleep)
        self._clock = clock if clock is not None else (lambda: datetime.now(UTC))

    # ------------------------------------------------------------------
    # SportsDataProvider
    # ------------------------------------------------------------------

    def competitions(self, sport: Sport) -> list[CompetitionData]:
        if sport is not Sport.basketball:
            raise ValueError("API-Basketball solo trae baloncesto")
        today = self._clock().date()
        out: list[CompetitionData] = []
        for item in self._get_all("/leagues", {}):
            if item.get("id") is None:
                continue
            # La temporada en curso es la ultima que ya empezo: entre dos
            # temporadas queda la que termino, hasta que empiece la siguiente.
            started = [
                (start, s["season"])
                for s in item.get("seasons") or []
                if s.get("season") is not None
                and (start := _parse_day(s.get("start"))) is not None
                and start <= today
            ]
            if not started:
                continue
            out.append(
                CompetitionData(
                    sport=Sport.basketball,
                    provider_ref=str(item["id"]),
                    name=str(item.get("name") or ""),
                    country=(item.get("country") or {}).get("name"),
                    season=str(max(started, key=lambda pair: pair[0])[1]),
                    image_url=image_url(item.get("logo")),
                )
            )
        return out

    def fixtures(self, day: date) -> list[EventData]:
        events: list[EventData] = []
        for item in self._get_all("/games", {"date": day.isoformat(), "timezone": "UTC"}):
            try:
                events.append(self._event(item))
            except SportsProviderError as exc:
                logger.warning("api-sports: partido de baloncesto del calendario saltado: %s", exc)
        return events

    def result(self, event_ref: str) -> EventData:
        items = self._get_all("/games", {"id": event_ref, "timezone": "UTC"})
        if len(items) != 1:
            raise SportsProviderError(f"api-sports: el partido de baloncesto {event_ref} no aparece")
        return self._event(items[0])

    def odds(self, event_ref: str) -> list[OddsData]:
        captured_at = self._clock()
        items = self._get_all("/odds", {"game": event_ref})
        return [o for item in items for o in self._item_odds(item, event_ref, captured_at)]

    def odds_for_league(self, league: str, season: str, refs: Collection[str]) -> dict[str, list[OddsData]]:
        """Las de la liga entera en una consulta (comprobado el 2026-12-23)."""
        captured_at = self._clock()
        out: dict[str, list[OddsData]] = {}
        for page in self._pages("/odds", {"league": league, "season": season}):
            for item in page:
                ref = str((item.get("game") or {}).get("id"))
                if ref in refs:
                    out.setdefault(ref, []).extend(self._item_odds(item, ref, captured_at))
        return out

    def _item_odds(self, item: Mapping[str, Any], event_ref: str, captured_at: datetime) -> list[OddsData]:
        return _without_mislabeled([
            OddsData(
                event_ref=event_ref,
                market_key=market_key,
                period=period,
                selection=selection,
                line=line,
                bookmaker=str(book.get("name") or book.get("id")),
                odds=odd,
                captured_at=captured_at,
                player_name=player,
            )
            for book in item.get("bookmakers") or []
            for bet in book.get("bets") or []
            for market_key, period, selection, line, odd, player in self._bet(bet)
        ])  # fmt: skip

    def history_listing(self, league: str, start: date, end: date) -> list[HistoryGame]:
        """Los partidos terminados de la liga de `start` a `end` (inclusive), para cargar
        historial (`core/sports_history`). Una consulta por la liga y una por temporada
        que toque el rango: `/games` con `league` y `season` trae la temporada entera,
        con el marcador y los cuartos, asi que no queda nada por pedir.
        """
        out: list[HistoryGame] = []
        items = self._get_all("/leagues", {"id": league})
        if not items:
            # No es una liga sin partidos: es una respuesta que no sirve.
            raise SportsProviderError(f"api-sports: la liga {league} de baloncesto llego vacia")
        for item in items:
            for s in item.get("seasons") or []:
                first, last = _parse_day(s.get("start")), _parse_day(s.get("end"))
                if s.get("season") is None or first is None or last is None or first > end or last < start:
                    continue
                for game in self._get_all("/games", {"league": league, "season": str(s["season"]), "timezone": "UTC"}):
                    try:
                        data = self._event(game)
                    except SportsProviderError as exc:
                        logger.warning("api-sports: partido de baloncesto del historial saltado: %s", exc)
                        continue
                    if data.status == "finished" and start <= data.starts_at.date() <= end:
                        out.append(HistoryGame(data))
        return out

    def history_event(self, game: HistoryGame) -> EventData:
        return game.data

    # ------------------------------------------------------------------
    # Traduccion
    # ------------------------------------------------------------------

    @staticmethod
    def _player_bet(bet: Mapping[str, Any]) -> Iterator[tuple[str, Period, str, Decimal | None, Decimal, str | None]]:
        name = str(bet.get("name") or "").strip().lower()
        name = name.removeprefix("home ").removeprefix("away ")
        market_key = _PLAYER_BETS.get(name)
        milestone = _MILESTONE_BETS.get(name)
        if market_key is None and milestone is None:
            return
        for value in bet.get("values") or []:
            text = str(value.get("value") or "").strip()
            odd = _odd(value)
            if odd is None:
                continue
            if market_key is not None:
                match = _PLAYER_OVER_UNDER.match(text)
                line = None if match is None else _line(match.group(3))
                if match is not None and line is not None:
                    yield market_key, Period.full, match.group(2).lower(), line, odd, match.group(1).strip()
            elif milestone is not None:
                m = _PLAYER_MILESTONE.match(text)
                if m is not None and int(m.group(2)) > 0:
                    yield milestone, Period.full, "over", Decimal(m.group(2)) - Decimal("0.5"), odd, m.group(1).strip()

    @classmethod
    def _bet(cls, bet: Mapping[str, Any]) -> Iterator[tuple[str, Period, str, Decimal | None, Decimal, str | None]]:
        yield from cls._player_bet(bet)
        bet_id = bet.get("id")
        for value in bet.get("values") or []:
            text = str(value.get("value") or "").strip()
            odd = _odd(value)
            if odd is None:
                continue
            if bet_id == _WINNER_BET:
                if text in _SIDES:
                    yield "basketball.winner", Period.full, _SIDES[text], None, odd, None
            elif bet_id == _HANDICAP_BET:
                match = _HANDICAP.match(text)
                line = None if match is None else _line(match.group(2))
                if match is not None and line is not None:
                    side = _SIDES[match.group(1)]
                    # El numero es la linea del local: el visitante va con la contraria.
                    yield "basketball.handicap", Period.full, side, (line if side == "home" else -line) + 0, odd, None
            elif isinstance(bet_id, int) and bet_id in _OVER_UNDER_BETS:
                market_key, period, prefix = _OVER_UNDER_BETS[bet_id]
                match = _OVER_UNDER.match(text)
                line = None if match is None else _line(match.group(2))
                if match is not None and line is not None:
                    yield market_key, period, prefix + match.group(1).lower(), line, odd, None

    @classmethod
    def _event(cls, item: Mapping[str, Any]) -> EventData:
        try:
            return cls._translate_event(item)
        except (KeyError, TypeError, ValueError, AttributeError) as exc:
            raise SportsProviderError(f"api-sports: partido de baloncesto mal formado ({type(exc).__name__})") from None

    @staticmethod
    def _translate_event(item: Mapping[str, Any]) -> EventData:
        league = item.get("league") or {}
        teams = item.get("teams") or {}
        home = teams.get("home") or {}
        away = teams.get("away") or {}
        short = short_status((item.get("status") or {}).get("short"))
        if short not in STATUS_MAP:
            raise SportsProviderError(f"api-sports: estado desconocido {short!r} en el partido {item.get('id')}")
        if item.get("id") is None or not item.get("date"):
            raise SportsProviderError("api-sports: partido sin id o sin fecha")
        if home.get("id") is None or away.get("id") is None or home.get("id") == away.get("id"):
            raise SportsProviderError(f"api-sports: el partido {item.get('id')} no trae dos equipos distintos")
        if league.get("id") is None or league.get("season") is None:
            raise SportsProviderError(f"api-sports: el partido {item.get('id')} no trae liga o temporada")

        scores = item.get("scores") or {}
        totals: dict[str, int | None] = {"home": None, "away": None}
        stats: list[StatData] = []
        if short in _FINISHED:
            for side in ("home", "away"):
                s = scores.get(side) or {}
                totals[side] = _points(s.get("total"))
                if totals[side] is not None:
                    stats.append(StatData(side, Period.full, "points", Decimal(totals[side] or 0)))
                q1, q2 = _points(s.get("quarter_1")), _points(s.get("quarter_2"))
                if q1 is not None and q2 is not None:
                    stats.append(StatData(side, Period.first_half, "points", Decimal(q1 + q2)))
        return EventData(
            provider_ref=str(item["id"]),
            competition_ref=str(league["id"]),
            season=str(league["season"]),
            starts_at=_parse_datetime(str(item["date"])),
            status=STATUS_MAP[short],
            home_ref=str(home["id"]),
            home_name=str(home.get("name") or ""),
            away_ref=str(away["id"]),
            away_name=str(away.get("name") or ""),
            home_score=totals["home"],
            away_score=totals["away"],
            periods_json=_periods(scores, totals) if short in _FINISHED else None,
            stats=tuple(stats),
            home_image_url=image_url(home.get("logo")),
            away_image_url=image_url(away.get("logo")),
        )
