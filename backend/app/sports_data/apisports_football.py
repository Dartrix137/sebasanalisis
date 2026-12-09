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
  ("Data start from 2024 season for half parameter"). Tipos usados: `Fouls`,
  `Corner Kicks` y `Yellow Cards`. Un valor puede venir en `null`: el ejemplo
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
- **Plan gratis** (comprobado con la llave el 2026-12-09): 100 consultas al dia
  y 10 por minuto; solo ayer, hoy y manana por `date`; `season` solo de 2022 a
  2024; sin el parametro `ids`. Un rechazo del plan llega en `errors.plan` y no
  descuenta consultas.

Reglas de la traduccion (decididas aqui, ver el registro de la tarea 4):

- AWD y WO se toman como `cancelled`: no se jugaron, y la apuesta se devuelve.
- SUSP es `suspended` (devolucion); INT sigue `live` (se reanuda en minutos).
- Tras prorroga (AET, PEN) el marcador es el de los 90 minutos, y las
  estadisticas del partido no se guardan, porque incluyen la prorroga; las del
  primer tiempo si.
- Un partido mal formado (sin fecha, sin equipos, el mismo equipo a los dos
  lados, un estado desconocido) es un `SportsProviderError`; en el calendario
  se salta y se anota, sin perder el resto del dia.
- Solo lineas enteras o de medio punto: una de cuarto (2,25) es una apuesta
  dividida que el motor no liquida, y la base guarda la linea con un decimal.
"""

from __future__ import annotations

import logging
import re
import time
from collections.abc import Callable, Mapping
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

import httpx

from app.engine.sports.markets import Period, Sport
from app.sports_data.base import (
    CompetitionData,
    EventData,
    OddsData,
    SportsProviderError,
    StatData,
)

logger = logging.getLogger("app.sports_data")

BASE_URL = "https://v3.football.api-sports.io"
PROVIDER = "apisports"

_TIMEOUT = httpx.Timeout(20.0, connect=10.0)
_RETRY_STATUSES = frozenset({429, 499, 500, 502, 503, 504})
_ATTEMPTS = 3
_BACKOFF_SECONDS = 2.0
_MINUTE_SECONDS = 60.0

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
}

#: Id de la apuesta en `/odds/bets` -> (mercado, periodo).
#: Ids de /odds/bets, leidos con la llave el 2026-12-09. La 80 ("Cards
#: Over/Under") cuenta tambien las rojas, y nuestro dato son las amarillas.
BET_MAP: Mapping[int, tuple[str, Period]] = {
    5: ("football.goals", Period.full),
    6: ("football.goals", Period.first_half),
    45: ("football.corners", Period.full),
    77: ("football.corners", Period.first_half),
    153: ("football.yellow_cards", Period.full),
    155: ("football.yellow_cards", Period.first_half),
    173: ("football.fouls", Period.full),
}
_OVER_UNDER = re.compile(r"^(Over|Under) (\d+(?:\.\d+)?)$")


def _parse_datetime(value: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        raise SportsProviderError(f"fecha que no se entiende: {value!r}") from None
    if parsed.tzinfo is None:
        raise SportsProviderError(f"fecha sin zona horaria: {value!r}")
    return parsed.astimezone(UTC)


def _stat_value(value: object) -> Decimal | None:
    """El valor de una estadistica de conteo, o None si no vino."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return Decimal(value) if value >= 0 else None
    if isinstance(value, str) and value.strip().isdigit():
        return Decimal(value.strip())
    return None


class ApiSportsFootball:
    name = PROVIDER

    def __init__(
        self,
        api_key: str,
        base_url: str = BASE_URL,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] | None = None,
    ) -> None:
        if not api_key:
            raise ValueError("falta la llave de api-sports")
        self._sleep = sleep if sleep is not None else time.sleep
        self._client = httpx.Client(
            base_url=base_url,
            headers={"x-apisports-key": api_key},
            timeout=_TIMEOUT,
            transport=transport,
        )
        self._day_exhausted = False
        self._minute_exhausted = False

    # ------------------------------------------------------------------
    # HTTP
    # ------------------------------------------------------------------

    def _get(self, path: str, params: Mapping[str, str]) -> dict[str, Any]:
        """Una consulta, con reintentos. Nunca pone la llave en un mensaje."""
        if self._day_exhausted:
            raise SportsProviderError("api-sports: no quedan consultas del dia")
        if self._minute_exhausted:
            self._sleep(_MINUTE_SECONDS)
            self._minute_exhausted = False

        last = ""
        for attempt in range(_ATTEMPTS):
            if attempt:
                self._sleep(_BACKOFF_SECONDS * 2 ** (attempt - 1))
            try:
                response = self._client.get(path, params=dict(params))
            except httpx.HTTPError as exc:
                last = f"{type(exc).__name__}"
                continue
            self._read_limits(response)
            if response.status_code == 204:
                return {"response": [], "paging": {"current": 1, "total": 1}}
            if response.status_code in _RETRY_STATUSES:
                last = f"HTTP {response.status_code}"
                continue
            if response.status_code != 200:
                raise SportsProviderError(f"api-sports {path}: HTTP {response.status_code}")
            try:
                body = response.json()
            except ValueError:
                raise SportsProviderError(f"api-sports {path}: respuesta que no es JSON") from None
            if not isinstance(body, dict):
                raise SportsProviderError(f"api-sports {path}: respuesta inesperada")
            errors = body.get("errors")
            if errors:
                keys = sorted(errors) if isinstance(errors, dict) else ["errors"]
                raise SportsProviderError(f"api-sports {path}: error del proveedor ({', '.join(keys)})")
            return body
        raise SportsProviderError(f"api-sports {path}: sin respuesta tras {_ATTEMPTS} intentos ({last})")

    def _read_limits(self, response: httpx.Response) -> None:
        if response.headers.get("x-ratelimit-requests-remaining") == "0":
            self._day_exhausted = True
        if response.headers.get("X-RateLimit-Remaining") == "0":
            self._minute_exhausted = True

    def _get_all(self, path: str, params: Mapping[str, str]) -> list[Any]:
        """Todas las paginas de una consulta paginada."""
        body = self._get(path, params)
        items = list(body.get("response") or [])
        paging = body.get("paging") or {}
        try:
            total = int(paging.get("total") or 1)
        except (TypeError, ValueError):
            raise SportsProviderError(f"api-sports {path}: paginacion que no se entiende") from None
        for page in range(2, total + 1):
            items.extend(self._get(path, {**params, "page": str(page)}).get("response") or [])
        return items

    # ------------------------------------------------------------------
    # SportsDataProvider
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
        short = str(((item.get("fixture") or {}).get("status") or {}).get("short") or "")
        stats: tuple[StatData, ...] = ()
        if short in _FINISHED:
            raw = self._get_all("/fixtures/statistics", {"fixture": event_ref, "half": "true"})
            stats = self._stats(item, raw, include_full=short not in _AFTER_EXTRA_TIME)
        return self._event(item, stats)

    def odds(self, event_ref: str) -> list[OddsData]:
        out: list[OddsData] = []
        for item in self._get_all("/odds", {"fixture": event_ref}):
            update = item.get("update")
            if not update:
                continue
            captured_at = _parse_datetime(str(update))
            for book in item.get("bookmakers") or []:
                for bet in book.get("bets") or []:
                    target = BET_MAP.get(bet.get("id"))
                    if target is None:
                        continue
                    market_key, period = target
                    for value in bet.get("values") or []:
                        parsed = self._over_under(value)
                        if parsed is None:
                            continue
                        selection, line, odd = parsed
                        out.append(
                            OddsData(
                                event_ref=event_ref,
                                market_key=market_key,
                                period=period,
                                selection=selection,
                                line=line,
                                bookmaker=str(book.get("name") or book.get("id")),
                                odds=odd,
                                captured_at=captured_at,
                            )
                        )
        return out

    # ------------------------------------------------------------------
    # Traduccion
    # ------------------------------------------------------------------

    @staticmethod
    def _over_under(value: Mapping[str, Any]) -> tuple[str, Decimal, Decimal] | None:
        match = _OVER_UNDER.match(str(value.get("value") or "").strip())
        if match is None:
            return None
        try:
            odd = Decimal(str(value.get("odd")))
        except InvalidOperation:
            return None
        line = Decimal(match.group(2))
        if not odd.is_finite() or odd <= 1 or (line * 2) != (line * 2).to_integral_value():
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
        short = str((fixture.get("status") or {}).get("short") or "")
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
            for period, key in blocks:
                for entry in team.get(key) or []:
                    stat = STAT_MAP.get(str(entry.get("type")))
                    value = _stat_value(entry.get("value"))
                    if stat is not None and value is not None:
                        out.append(StatData(side, period, stat, value))
        return tuple(out)
