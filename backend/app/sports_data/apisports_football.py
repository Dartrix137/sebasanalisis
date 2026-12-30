"""API-Football (api-sports.io, v3) como proveedor de datos del futbol (Fase 6, tarea 4).

Fuente: la documentacion oficial, https://www.api-football.com/documentation-v3,
y su OpenAPI (https://www.api-football.com/public/doc/openapi.yaml, version
3.9.3), leidas el 2026-12-09 desde un navegador (el sitio rechaza la lectura
automatica). Lo que sale de ahi:

- **Base y llave**: `https://v3.football.api-sports.io/`, solo `GET`, con la
  llave en la cabecera `x-apisports-key` y ninguna otra cabecera propia ("If
  you make non-GET requests or add headers that are not in the list, you will
  receive an error"). La llave es la misma para todos los deportes de
  api-sports; cada deporte tiene su propia URL y su propia cuota diaria.
- **Respuesta**: `{get, parameters, errors, results, paging{current,total},
  response}`. Codigos documentados: 200, 204 (sin contenido), 499 (time out) y
  500. La documentacion no describe el contenido de `errors` ni un 429: un
  `errors` no vacio es un error que no se reintenta; 429, 499 y 5xx se
  reintentan con espera creciente.
- **Limites**: `x-ratelimit-requests-remaining` (consultas del dia) y
  `X-RateLimit-Remaining` (del minuto). Pasarse del limite por minuto puede
  bloquear la cuenta "without prior notice": con 0 en el minuto se espera un
  minuto antes de la siguiente; con 0 en el dia no se pide mas.
- **Partidos** (`/fixtures`): `date` (todas las ligas de ese dia) y
  `timezone`; `id` para uno. Estados: TBD y NS programado; 1H, HT, 2H, ET, BT, P, INT y
  LIVE en juego; SUSP "Suspended by referee's decision, may be rescheduled
  another day"; FT, AET y PEN terminado; PST aplazado; CANC cancelado; ABD
  abandonado; AWD ("Technical Loss") y WO ("WalkOver") "Not Played".
  `fixture.referee` puede venir en null. `score.fulltime` es el marcador de
  los 90 minutos y `score.halftime` el del primer tiempo; `goals` incluye la
  prorroga.
- **Estadisticas** (`/fixtures/statistics?fixture=&half=true`): por equipo,
  `statistics` del partido y `statistics_1h` / `statistics_2h` por mitad
  ("Data start from 2024 season for half parameter"). Tipos usados: `STAT_MAP`. Un valor puede venir en `null`: el ejemplo
  oficial trae `Fouls` del primer tiempo en null. Con la llave, un cero llega
  como `0`; las ligas menores no traen ninguna estadistica (lista vacia), y lo
  dice `coverage.fixtures.statistics_fixtures` de `/leagues`.
- **Cuotas** (`/odds?fixture=`): paginadas (10 por pagina, parametro `page`),
  "between 1 and 14 days before the fixture", historial de 7 dias, se
  actualizan cada 3 horas. `odd` es texto (`'2.35'`). Apuestas usadas, por id
  de `/odds/bets`: 5 "Goals Over/Under", 6 "Goals Over/Under First Half" y 45
  "Corners Over Under", con valores `Over 2.5` / `Under 2.5`; y, leidas en
  `/odds/bets` con la llave, 77 "Total Corners (1st Half)", 153 "Yellow
  Over/Under", 155 "Yellow Over/Under (1st Half)" y 173 "Fouls. Total".
- **Historial** (`history_listing` y `history_event`; comprobado con la llave el
  2026-12-11 en la Premier, liga 39): `/leagues?id=` trae cada temporada (`year`, `start`, `end` y la
  cobertura de estadisticas), y `/fixtures?league=&season=` la temporada entera
  (380 partidos de la 2024, todos FT). Las estadisticas por mitad salen de 2024 en
  adelante; el primer tiempo de `Fouls` puede venir en null. `/fixtures?ids=`
  trae 20 partidos por consulta, pero solo con las estadisticas del partido
  completo, y rechaza `half` (comprobado con la llave el 2026-12-14): las del
  primer tiempo piden una consulta por partido. Cada consulta descuenta una.
- **En vivo** (`/odds/live`, comprobado con la llave el 2026-12-14): una consulta
  trae todos los partidos en juego, con `fixture.status` (`long`, `elapsed`), los
  goles en `teams.*.goals`, `status` (`stopped`, `blocked`, `finished`) y las
  cuotas de una sola casa, cada una con su `suspended`. En el descanso llega
  `stopped` en true y las cuotas abiertas. `update` es cuando cambio algo, no
  cuando se leyo. Apuestas usadas: 25 "Match Goals" y 36 "Over/Under Line" (el
  partido), y 49 "Over/Under (1st Half)"; la linea va en `handicap` y cuenta los
  goles ya marcados. No guarda historial.
- **Plan gratis** (comprobado con la llave el 2026-12-09): 100 consultas al dia
  y 10 por minuto; solo ayer, hoy y manana por `date`; `season` solo de 2022 a
  2024; sin el parametro `ids`. Un rechazo del plan llega en `errors.plan` y no
  descuenta consultas.

Reglas de la traduccion (decididas aqui, ver el registro de la tarea 4):

- AWD y WO se toman como `cancelled`: no se jugaron, y la apuesta se devuelve.
- SUSP es `suspended` (devolucion); INT sigue `live` (se reanuda en minutos).
- Tras prorroga (AET, PEN) el marcador es el de los 90 minutos. Las estadisticas
  del partido incluyen la prorroga, asi que se guarda la suma de los dos tiempos;
  sin uno de los dos (las faltas suelen faltar), no hay dato. Comprobado con la
  llave el 2026-12-24: en 18 partidos sin prorroga de 6 ligas los dos tiempos suman
  el partido, y en los que la tuvieron suman menos.
- Un partido mal formado (sin fecha, sin equipos, el mismo equipo a los dos
  lados, un estado desconocido) es un `SportsProviderError`; en el calendario
  se salta y se anota, sin perder el resto del dia.
- Lineas de cuarto (-0,75: la mitad del monto a cada linea vecina) solo en el handicap
  asiatico. En los totales van las enteras y las de medio punto.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable, Collection, Mapping
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

import httpx

from app.engine.sports.markets import Period, Sport
from app.sports_data.apisports_client import ApiSportsClient, short_status
from app.sports_data.base import (
    CompetitionData,
    EventData,
    HistoryGame,
    LiveData,
    LiveLine,
    OddsData,
    SportsProviderError,
    StatData,
)
from app.sports_data.images import image_url

logger = logging.getLogger("app.sports_data")

BASE_URL = "https://v3.football.api-sports.io"
PROVIDER = "apisports"


#: Estado corto de API-Football -> `sports_events.status`.
STATUS_MAP: Mapping[str, str] = {
    "TBD": "scheduled",
    "NS": "scheduled",
    "1H": "live",
    "HT": "live",
    "2H": "live",
    "ET": "live",
    "BT": "live",
    "P": "live",
    "INT": "live",
    "LIVE": "live",
    "SUSP": "suspended",
    "FT": "finished",
    "AET": "finished",
    "PEN": "finished",
    "PST": "postponed",
    "CANC": "cancelled",
    "ABD": "abandoned",
    "AWD": "cancelled",
    "WO": "cancelled",
}
_AFTER_EXTRA_TIME = frozenset({"AET", "PEN"})
_FINISHED = frozenset({"FT", "AET", "PEN"})

#: Tipo de estadistica de API-Football -> `stat` del catalogo.
STAT_MAP: Mapping[str, str] = {
    "Fouls": "fouls",
    "Corner Kicks": "corners",
    "Yellow Cards": "yellow_cards",
    # Desde el 2026-12-24. En varias ligas `Red Cards` llega en null cuando no hubo: no se
    # guarda, y quien las use decide que significa que falten.
    "Red Cards": "red_cards",
    "Total Shots": "shots",
    "Shots on Goal": "shots_on_target",
}

#: Id de la apuesta en `/odds/bets` -> (mercado, periodo, prefijo de la opcion). El
#: prefijo es el lado del total de un equipo (`home_over`...).
#: Ids de /odds/bets, leidos con la llave el 2026-12-09. La 80 ("Cards
#: Over/Under") cuenta tambien las rojas, y nuestro dato son las amarillas.
BET_MAP: Mapping[int, tuple[str, Period, str]] = {
    5: ("football.goals", Period.full, ""),
    6: ("football.goals", Period.first_half, ""),
    45: ("football.corners", Period.full, ""),
    77: ("football.corners", Period.first_half, ""),
    153: ("football.yellow_cards", Period.full, ""),
    155: ("football.yellow_cards", Period.first_half, ""),
    173: ("football.fouls", Period.full, ""),
    # Leidos el 2026-12-26, en 10 partidos de la Premier: "Goals Over/Under - Second
    # Half"; "Total - Home" y "Total - Away"; los goles de cada equipo por tiempo ("Home
    # Team Total Goals(1st Half)"...), y "Home Corners Over/Under" y "Away Corners...".
    # Los corners de un equipo solo aparecieron para el partido completo.
    26: ("football.goals", Period.second_half, ""),
    16: ("football.team_goals", Period.full, "home_"),
    17: ("football.team_goals", Period.full, "away_"),
    105: ("football.team_goals", Period.first_half, "home_"),
    106: ("football.team_goals", Period.first_half, "away_"),
    107: ("football.team_goals", Period.second_half, "home_"),
    108: ("football.team_goals", Period.second_half, "away_"),
    57: ("football.team_corners", Period.full, "home_"),
    58: ("football.team_corners", Period.full, "away_"),
    # "Total ShotOnGoal" y "Total Shots", leidos el 2026-12-26 en 10 partidos de la Premier
    # (solo de Bet365). Cuentan como nuestro dato: en 167 partidos de esta temporada el
    # proveedor da 27,7 tiros y 8,9 a puerta de media, y las lineas principales van en 27,5 y
    # 9,5. Las tarjetas por equipo (82 y 83) no entran: suman las rojas, que llegan en null en
    # tres de cada cuatro equipos. En 339 partidos ese null fue siempre cero, pero no se toma
    # por tal sin que el proveedor lo diga. Tampoco la 276 ("Away Player
    # Shots Total"): el nombre dice jugador y las lineas parecen del equipo.
    87: ("football.shots_on_target", Period.full, ""),
    211: ("football.shots", Period.full, ""),
    # Leidos el 2026-12-24. La 2 ("Home/Away") es el empate no valido: en 401 parejas de
    # cuotas de la misma casa coincide con su 1X2 sin el empate (0,6 puntos de mediana).
    1: ("football.result", Period.full, ""),
    2: ("football.draw_no_bet", Period.full, ""),
    8: ("football.both_score", Period.full, ""),
    12: ("football.double_chance", Period.full, ""),
    # "Asian Handicap", leido el 2026-12-26: `Home -0.75` y `Away -0.75`, y el numero es la
    # linea del local en las dos. Los de cada tiempo (19 y 104) no entran: no tienen mercado.
    4: ("football.handicap", Period.full, ""),
}
#: Las opciones de los mercados sin linea, como las escribe el proveedor.
_CHOICES: Mapping[str, Mapping[str, str]] = {
    "football.result": {"Home": "home", "Draw": "draw", "Away": "away"},
    "football.draw_no_bet": {"Home": "home", "Away": "away"},
    "football.both_score": {"Yes": "yes", "No": "no"},
    "football.double_chance": {"Home/Draw": "home_draw", "Home/Away": "home_away", "Draw/Away": "draw_away"},
}
#: En vivo: fase de `/odds/live`, y la apuesta -> tramo, la primera que manda.
LIVE_PHASES: Mapping[str, str] = {
    "First Half": "first_half",
    "Halftime": "halftime",
    "Second Half": "second_half",
}
LIVE_BETS: tuple[tuple[int, Period], ...] = ((25, Period.full), (36, Period.full), (49, Period.first_half))
#: Se pide mientras alguien espera la pantalla: un intento y poco tiempo.
_LIVE_TIMEOUT = httpx.Timeout(8.0, connect=4.0)
_OVER_UNDER = re.compile(r"^(Over|Under) (\d+(?:\.\d+)?)$")
_HANDICAP = re.compile(r"^(Home|Away) ([+-]?\d+(?:\.\d+)?)$")


def _parse_datetime(value: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        raise SportsProviderError(f"fecha que no se entiende: {value!r}") from None
    if parsed.tzinfo is None:
        raise SportsProviderError(f"fecha sin zona horaria: {value!r}")
    return parsed.astimezone(UTC)


def _parse_day(value: object) -> date | None:
    """Una fecha `AAAA-MM-DD` de `/leagues`; None si no viene o no se entiende."""
    try:
        return date.fromisoformat(str(value)) if value else None
    except ValueError:
        return None


def _stat_value(value: object) -> Decimal | None:
    """El valor de una estadistica de conteo, o None si no vino."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return Decimal(value) if value >= 0 else None
    if isinstance(value, str) and value.strip().isdigit():
        return Decimal(value.strip())
    return None


class ApiSportsFootball(ApiSportsClient):
    name = PROVIDER
    api = "football"

    def __init__(
        self,
        api_key: str,
        base_url: str = BASE_URL,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] | None = None,
        **options: Any,
    ) -> None:
        super().__init__(api_key, base_url, transport, sleep, **options)

    # ------------------------------------------------------------------

    def competitions(self, sport: Sport) -> list[CompetitionData]:
        if sport is not Sport.football:
            raise ValueError("API-Football solo trae futbol")
        out: list[CompetitionData] = []
        for item in self._get_all("/leagues", {"current": "true"}):
            league = item.get("league") or {}
            current = [s for s in item.get("seasons") or [] if s.get("current")]
            if not current or league.get("id") is None:
                continue
            coverage = (current[-1].get("coverage") or {}).get("fixtures") or {}
            statistics = coverage.get("statistics_fixtures")
            out.append(
                CompetitionData(
                    sport=Sport.football,
                    provider_ref=str(league["id"]),
                    name=str(league.get("name") or ""),
                    country=(item.get("country") or {}).get("name"),
                    season=str(current[-1]["year"]),
                    has_statistics=statistics if isinstance(statistics, bool) else None,
                    image_url=image_url(league.get("logo")),
                )
            )
        return out

    def fixtures(self, day: date) -> list[EventData]:
        # Por fecha y no por liga y temporada: el plan gratis no admite `season`
        # de la temporada en curso (solo 2022-2024), y una consulta trae todas
        # las ligas del dia (comprobado con la llave el 2026-12-09).
        events: list[EventData] = []
        for item in self._get_all("/fixtures", {"date": day.isoformat(), "timezone": "UTC"}):
            try:
                events.append(self._event(item, ()))
            except SportsProviderError as exc:
                logger.warning("api-sports: partido del calendario saltado: %s", exc)
        return events

    def result(self, event_ref: str) -> EventData:
        items = self._get_all("/fixtures", {"id": event_ref, "timezone": "UTC"})
        if len(items) != 1:
            raise SportsProviderError(f"api-sports: el partido {event_ref} no aparece")
        item = items[0]
        short = short_status(((item.get("fixture") or {}).get("status") or {}).get("short"))
        stats: tuple[StatData, ...] = ()
        if short in _FINISHED:
            raw = self._get_all("/fixtures/statistics", {"fixture": event_ref, "half": "true"})
            stats = self._stats(item, raw, include_full=short not in _AFTER_EXTRA_TIME)
        return self._event(item, stats)

    def first_half_fouls(self, event_ref: str, home_ref: str, away_ref: str) -> tuple[StatData, ...]:
        """Las faltas del primer tiempo, con el segundo en juego. Una consulta.

        `/fixtures/statistics?half=true` no dice en que minuto va el partido. Comprobado con
        la llave el 2026-12-30: en el descanso las del segundo tiempo llegan en null, y en el
        minuto 46 en 0. Por eso se piden las dos, y que sumen las del partido (cuadro en los
        12 partidos revisados en el segundo tiempo y en 29 terminados)."""
        raw = self._get_all("/fixtures/statistics", {"fixture": event_ref, "half": "true"})
        by_team = {str((team.get("team") or {}).get("id")): team for team in raw}
        out: list[StatData] = []
        for side, ref in (("home", home_ref), ("away", away_ref)):
            team = by_team.get(ref) or {}
            full, first, second = (
                _by_stat(team.get(key)).get("fouls") for key in ("statistics", "statistics_1h", "statistics_2h")
            )
            if full is None or first is None or second is None or first + second != full:
                return ()
            out.append(StatData(side, Period.first_half, "fouls", first))
        return tuple(out)

    def history_listing(self, league: str, start: date, end: date) -> list[HistoryGame]:
        """Los partidos terminados de la liga de `start` a `end` (inclusive), para cargar
        historial (`core/sports_history`). Una consulta por la liga y una por temporada
        que toque el rango; las estadisticas de cada partido las pide `history_event`,
        salvo en una temporada sin cobertura de estadisticas.
        """
        out: list[HistoryGame] = []
        items = self._get_all("/leagues", {"id": league})
        if not items:
            # No es una liga sin partidos: es una respuesta que no sirve.
            raise SportsProviderError(f"api-sports: la liga {league} de futbol llego vacia")
        for item in items:
            for season in item.get("seasons") or []:
                year, first, last = season.get("year"), _parse_day(season.get("start")), _parse_day(season.get("end"))
                if year is None or first is None or last is None or first > end or last < start:
                    continue
                coverage = (season.get("coverage") or {}).get("fixtures") or {}
                with_stats = coverage.get("statistics_fixtures") is not False
                for game in self._get_all("/fixtures", {"league": league, "season": str(year), "timezone": "UTC"}):
                    try:
                        data = self._event(game, ())
                    except SportsProviderError as exc:
                        logger.warning("api-sports: partido de futbol del historial saltado: %s", exc)
                        continue
                    if data.status == "finished" and start <= data.starts_at.date() <= end:
                        out.append(HistoryGame(data, game if with_stats else None))
        return out

    def history_event(self, game: HistoryGame) -> EventData:
        if game.pending is None:
            return game.data
        raw = self._get_all("/fixtures/statistics", {"fixture": game.data.provider_ref, "half": "true"})
        short = short_status(game.pending["fixture"]["status"]["short"])
        return self._event(game.pending, self._stats(game.pending, raw, include_full=short not in _AFTER_EXTRA_TIME))

    def odds(self, event_ref: str) -> list[OddsData]:
        items = self._get_all("/odds", {"fixture": event_ref})
        return [o for item in items for o in self._item_odds(item, event_ref)]

    def odds_for_day(self, day: date, refs: Collection[str]) -> dict[str, list[OddsData]]:
        """Las de un dia entero, de 10 en 10 partidos (comprobado el 2026-12-23): una
        consulta por pagina y no por partido."""
        out: dict[str, list[OddsData]] = {}
        for page in self._pages("/odds", {"date": day.isoformat(), "timezone": "UTC"}):
            for item in page:
                ref = str((item.get("fixture") or {}).get("id"))
                if ref in refs:
                    out.setdefault(ref, []).extend(self._item_odds(item, ref))
        return out

    def _item_odds(self, item: Mapping[str, Any], event_ref: str) -> list[OddsData]:
        out: list[OddsData] = []
        update = item.get("update")
        if not update:
            return out
        captured_at = _parse_datetime(str(update))
        for book in item.get("bookmakers") or []:
            for bet in book.get("bets") or []:
                target = BET_MAP.get(bet.get("id"))
                if target is None:
                    continue
                market_key, period, prefix = target
                for value in bet.get("values") or []:
                    parsed = self._selection(market_key, value)
                    if parsed is None:
                        continue
                    selection, line, odd = parsed
                    out.append(
                        OddsData(
                            event_ref=event_ref,
                            market_key=market_key,
                            period=period,
                            selection=prefix + selection,
                            line=line,
                            bookmaker=str(book.get("name") or book.get("id")),
                            odds=odd,
                            captured_at=captured_at,
                        )
                    )
        return out

    def live(self) -> list[LiveData]:
        """Los partidos en juego, con sus cuotas de goles (no una por partido)."""
        out: list[LiveData] = []
        for item in self._get_all("/odds/live", {}):
            try:
                out.append(self._live(item))
            except (KeyError, TypeError, ValueError, AttributeError) as exc:
                logger.warning("api-sports: partido en vivo saltado (%s)", type(exc).__name__)
        return out

    # ------------------------------------------------------------------
    # Traduccion
    # ------------------------------------------------------------------

    @staticmethod
    def _live(item: Mapping[str, Any]) -> LiveData:
        fixture, teams, flags = item["fixture"], item["teams"], item.get("status") or {}
        status = fixture.get("status") or {}
        phase = None if flags.get("finished") else LIVE_PHASES.get(str(status.get("long")))
        home, away = teams["home"]["goals"], teams["away"]["goals"]
        if not (isinstance(home, int) and isinstance(away, int) and home >= 0 and away >= 0):
            raise ValueError("marcador que no se entiende")
        bets = {bet["id"]: bet.get("values") or [] for bet in item.get("odds") or []}
        lines: dict[tuple[Period, Decimal], LiveLine] = {}
        for bet_id, period in LIVE_BETS:
            sides: dict[Decimal, dict[str, Decimal]] = {}
            for value in bets.get(bet_id, []):
                side = str(value.get("value"))
                if side not in ("Over", "Under") or value.get("suspended"):
                    continue
                try:
                    line, odd = Decimal(str(value.get("handicap"))), Decimal(str(value.get("odd")))
                except InvalidOperation:
                    continue
                if line.is_finite() and odd.is_finite() and odd > 1 and line >= 0 and line * 2 % 1 == 0:
                    sides.setdefault(line, {})[side] = odd
            for line, pair in sides.items():
                if len(pair) == 2 and (period, line) not in lines:
                    lines[(period, line)] = LiveLine(period, line, pair["Over"], pair["Under"])
        stopped = bool(flags.get("stopped")) and phase != "halftime"
        return LiveData(
            event_ref=str(fixture["id"]),
            phase=phase,
            minute=int(status.get("elapsed") or 0),
            home_goals=home,
            away_goals=away,
            suspended=bool(flags.get("blocked")) or stopped,
            goals=tuple(lines.values()),
        )

    @staticmethod
    def _selection(market_key: str, value: Mapping[str, Any]) -> tuple[str, Decimal | None, Decimal] | None:
        """La opcion, su linea y su cuota, o None si no es una opcion del mercado."""
        name = str(value.get("value") or "").strip()
        try:
            odd = Decimal(str(value.get("odd")))
        except InvalidOperation:
            return None
        if not odd.is_finite() or odd <= 1:
            return None
        choices = _CHOICES.get(market_key)
        if choices is not None:
            return (choices[name], None, odd) if name in choices else None
        if market_key == "football.handicap":
            match = _HANDICAP.match(name)
            if match is None or (Decimal(match.group(2)) * 4) % 1 != 0:
                return None
            line, side = Decimal(match.group(2)), match.group(1).lower()
            # `+ 0` quita el signo de un cero negativo.
            return side, (line if side == "home" else -line) + 0, odd
        match = _OVER_UNDER.match(name)
        if match is None:
            return None
        line = Decimal(match.group(2))
        if (line * 2) != (line * 2).to_integral_value():
            return None
        return match.group(1).lower(), line, odd

    @classmethod
    def _event(cls, item: Mapping[str, Any], stats: tuple[StatData, ...]) -> EventData:
        try:
            return cls._translate_event(item, stats)
        except (KeyError, TypeError, ValueError, AttributeError) as exc:
            raise SportsProviderError(f"api-sports: partido mal formado ({type(exc).__name__})") from None

    @staticmethod
    def _translate_event(item: Mapping[str, Any], stats: tuple[StatData, ...]) -> EventData:
        fixture = item.get("fixture") or {}
        league = item.get("league") or {}
        teams = item.get("teams") or {}
        home = teams.get("home") or {}
        away = teams.get("away") or {}
        short = short_status((fixture.get("status") or {}).get("short"))
        if short not in STATUS_MAP:
            raise SportsProviderError(f"api-sports: estado desconocido {short!r} en el partido {fixture.get('id')}")
        if fixture.get("id") is None or not fixture.get("date"):
            raise SportsProviderError("api-sports: partido sin id o sin fecha")
        if home.get("id") is None or away.get("id") is None or home.get("id") == away.get("id"):
            raise SportsProviderError(f"api-sports: el partido {fixture.get('id')} no trae dos equipos distintos")
        score = item.get("score") or {}
        fulltime = score.get("fulltime") or {}
        halftime = score.get("halftime") or {}

        half_stats: list[StatData] = []
        for side in ("home", "away"):
            goals = halftime.get(side)
            if isinstance(goals, int) and goals >= 0 and short in _FINISHED:
                half_stats.append(StatData(side, Period.first_half, "goals", Decimal(goals)))

        home_score = fulltime.get("home") if short in _FINISHED else None
        away_score = fulltime.get("away") if short in _FINISHED else None
        return EventData(
            provider_ref=str(fixture["id"]),
            competition_ref=str(league.get("id")),
            season=str(league.get("season")),
            starts_at=_parse_datetime(str(fixture.get("date"))),
            status=STATUS_MAP[short],
            home_ref=str(home.get("id")),
            home_name=str(home.get("name") or ""),
            away_ref=str(away.get("id")),
            away_name=str(away.get("name") or ""),
            referee_name=fixture.get("referee") or None,
            home_score=home_score if isinstance(home_score, int) else None,
            away_score=away_score if isinstance(away_score, int) else None,
            stats=tuple(half_stats) + stats,
            home_image_url=image_url(home.get("logo")),
            away_image_url=image_url(away.get("logo")),
        )

    @staticmethod
    def _stats(item: Mapping[str, Any], raw: list[Any], include_full: bool) -> tuple[StatData, ...]:
        teams = item.get("teams") or {}
        side_of = {
            (teams.get("home") or {}).get("id"): "home",
            (teams.get("away") or {}).get("id"): "away",
        }
        out: list[StatData] = []
        for team in raw:
            side = side_of.get((team.get("team") or {}).get("id"))
            if side is None:
                continue
            blocks: list[tuple[Period, str]] = [(Period.first_half, "statistics_1h")]
            if include_full:
                blocks.insert(0, (Period.full, "statistics"))
            if not include_full:
                out.extend(_ninety_minutes(side, team))
            for period, key in blocks:
                for entry in team.get(key) or []:
                    stat = STAT_MAP.get(str(entry.get("type")))
                    value = _stat_value(entry.get("value"))
                    if stat is not None and value is not None:
                        out.append(StatData(side, period, stat, value))
        return tuple(out)


def _by_stat(entries: Any) -> dict[str, Decimal]:
    out: dict[str, Decimal] = {}
    for entry in entries or []:
        stat, value = STAT_MAP.get(str(entry.get("type"))), _stat_value(entry.get("value"))
        if stat is not None and value is not None:
            out[stat] = value
    return out


def _ninety_minutes(side: str, team: Mapping[str, Any]) -> list[StatData]:
    """Las del partido sin la prorroga: la suma de los dos tiempos, si estan los dos."""
    first, second = _by_stat(team.get("statistics_1h")), _by_stat(team.get("statistics_2h"))
    return [StatData(side, Period.full, stat, first[stat] + second[stat]) for stat in first if stat in second]


def live_client(api_key: str, transport: httpx.BaseTransport | None = None) -> ApiSportsFootball:
    """El cliente de las consultas en vivo: no reintenta, y se rinde a los pocos segundos."""
    return ApiSportsFootball(api_key=api_key, transport=transport, attempts=1, timeout=_LIVE_TIMEOUT)
