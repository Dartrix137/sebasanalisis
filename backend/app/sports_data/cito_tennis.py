"""Cito (TennisAPI.dev) como proveedor de datos del tenis (Fase 6, tarea 6).

Elegido por el usuario el 2026-12-10 (D2), con el plan Pro, que se compra
despues; mientras tanto corre con la cuenta gratis (30 dias de historial, 500
creditos al mes). No es una fuente oficial de la ATP ni de la WTA, y al usuario
no le importa.

Fuente: la documentacion oficial, https://citoapi.com/docs/api/tennis/,
https://citoapi.com/docs/ y https://citoapi.com/docs/rate-limits/, leidas el
2026-12-10, y respuestas reales de la cuenta gratis del mismo dia. Lo que sale
de ahi:

- **Base y llave**: `https://api.citoapi.com/api/v1/tennis/`, con la llave en
  la cabecera `x-api-key`; nunca en la URL ni en un log.
- **Calendario** (`/schedule?date=&limit=&page=`): las filas en `items`,
  paginadas con `page` y `has_next`. Cada fila trae `canonical_id` ("el id que
  una fila conserva para siempre"), `tour` (ATP o WTA), `circuit` (`tour` o
  `itf`), `match_type` (`singles`/`doubles`), `surface` (Clay, Grass, Hard,
  Carpet; las exhibiciones llegan con `Unknown`), `status`, `starts_at`,
  `player1` y `player2` con su `id`, `tournament_id` y `tournament_name`. No trae ni los sets ni
  `best_of`.
- **Partido** (`/matches/{id}`): `status` y `outcome` (COMPLETED, RETIREMENT,
  WALKOVER, DEFAULT, ABANDONED...), `best_of`, `sets` con `player1_games` y
  `player2_games` por set, `winner_id`, `tournament.level` (`G` es Grand Slam)
  y `stats` por `winner` y `loser` (o `player1` y `player2`), con
  `service_points_played` y `service_points_won`. Un dato no publicado llega en
  null ("null rather than estimating numbers"). En un retiro, `score` dice
  `"4-6 4-1 RET"` y `sets` trae los sets terminados; si el retiro fue en el
  primer set, trae tambien el set en curso (`"4-2 RET"` con `sets` [[4, 2]]).
  `player1.rank` y `player2.rank` son el ranking de esa semana (cambia de
  semana a semana; comprobado el 2026-12-15). El calendario no lo trae.
- **Partido retirado**: un partido que Cito retira (cambio un jugador) o al que
  le da otro numero desaparece del calendario y de `/matches` (visto el
  2026-12-15). El detalle de un numero que Cito no tiene responde 404
  (`SportsEventGone`; comprobado con uno inexistente). `listing` da todo el
  calendario de un dia, tambien lo cerrado, para que la ingesta lo resuelva.
- **Cuotas** (`/odds/{id}`): por casa (`bookmakers[].markets[]`), con `key`
  `h2h`, `set_winner` (con `set_number`), `spreads` (handicap de juegos),
  `totals` (total de juegos), `set_handicap` y `set_totals`; cada opcion con
  `price` decimal, `point` (su linea) y `player_id`. `status` es `open`,
  `closed` (la cuota de cierre), `suspended` o `illiquid` (sin precios).
  `last_update` es la hora de la casa.
- **Jugador** (`/players/{id}`): `proxied_image_url`, la direccion de su foto, o
  null. Una consulta por jugador; el calendario no la trae (2026-12-24).
- **Limites**: cada consulta reciente cuesta 1 credito (`X-Cito-Credits-*`);
  `x-ratelimit-monthly-remaining` dice los que quedan en el mes y
  `x-ratelimit-remaining-minute` los del minuto. Todo 429 trae `Retry-After`.

Reglas de la traduccion (decididas aqui, ver el registro de la tarea 6):

- **Una liga por circuito y anio**: `ATP` (circuito y challengers) y `WTA`
  (circuito y WTA 125), con la temporada del anio del partido. El historial de
  un jugador se junta entre torneos, que es lo que pide el modelo. El ITF
  (`circuit = itf`), los dobles y las exhibiciones no entran.
- El jugador 1 del proveedor es el local y el 2 el visitante; las cuotas se
  asignan por el id del jugador, nunca por el nombre ni por el orden.
- `best_of` del proveedor; si no viene, 5 en el cuadro principal masculino de
  un Grand Slam y 3 en lo demas.
- Del calendario no se toman los partidos ya cerrados: su resultado, con sets
  y estadisticas, llega por `result()` (la ingesta lo pide para los partidos
  que empezaron y siguen abiertos). Asi una consulta del calendario nunca pisa
  los sets ya guardados.
- WALKOVER y CANCELLED son `cancelled` (no se jugo: devolucion); RETIREMENT y
  DEFAULT son `retired` (solo sobreviven los sets terminados); ABANDONED,
  `abandoned`; SUSPENDED, `suspended`; POSTPONED, `postponed`.
- La fuente de contratos entre usuarios del proveedor (su clave literal esta
  en `EXCLUDED_BOOKMAKERS`) no es una casa de apuestas: no entra a las cuotas.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Iterator, Mapping
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

import httpx

from app.engine.sports.markets import Period, Sport
from app.sports_data.base import (
    CompetitionData,
    EventData,
    ListedMatch,
    OddsData,
    SportsEventGone,
    SportsProviderError,
    StatData,
)
from app.sports_data.images import image_url

logger = logging.getLogger("app.sports_data")

BASE_URL = "https://api.citoapi.com/api/v1/tennis"
PROVIDER = "cito"

_TIMEOUT = httpx.Timeout(20.0, connect=10.0)
_RETRY_STATUSES = frozenset({429, 500, 502, 503, 504})
_ATTEMPTS = 3
_BACKOFF_SECONDS = 2.0
_MINUTE_SECONDS = 60.0
_PAGE_SIZE = 50
_MAX_PAGES = 40
#: Historial: filas por pagina (el maximo de /matches), dias por consulta y
#: paginas como mucho por circuito y semana.
_HISTORY_PAGE_SIZE = 100
_HISTORY_DAYS = 7
_HISTORY_MAX_PAGES = 60

TOURS = {"ATP": "ATP (circuito y challengers)", "WTA": "WTA (circuito y WTA 125)"}
SURFACES = frozenset({"Hard", "Clay", "Grass", "Carpet"})
#: Codigos de torneo de los Grand Slams en los ids de Cito (`{tour}_{anio}_{codigo}`).
_GRAND_SLAM_CODES = frozenset({"580", "520", "540", "560"})
#: Claves del proveedor que no son casas de apuestas (la fuente de contratos
#: entre usuarios, con el nombre que le da Cito): no entran al promedio de cuotas.
EXCLUDED_BOOKMAKERS = frozenset({"prediction-market"})

_STATUSES = {
    "SCHEDULED": "scheduled",
    "NOT_STARTED": "scheduled",
    "LIVE": "live",
    "IN_PROGRESS": "live",
    "INTERRUPTED": "live",
    "COMPLETED": "finished",
    "FINISHED": "finished",
    "RETIREMENT": "retired",
    "RETIRED": "retired",
    "DEFAULT": "retired",
    "WALKOVER": "cancelled",
    "CANCELLED": "cancelled",
    "ABANDONED": "abandoned",
    "POSTPONED": "postponed",
    "SUSPENDED": "suspended",
}
_CLOSED = frozenset({"finished", "retired", "cancelled", "abandoned"})

_SERVE_STATS = ("service_points_played", "service_points_won")
_OPEN_MARKETS = frozenset({"open", "closed"})


def current_year() -> int:
    return datetime.now(UTC).year


def _parse_datetime(value: object) -> datetime:
    if not isinstance(value, str):
        raise SportsProviderError("partido sin fecha")
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        raise SportsProviderError(f"fecha que no se entiende: {value!r}") from None
    if parsed.tzinfo is None:
        raise SportsProviderError(f"fecha sin zona horaria: {value!r}")
    return parsed.astimezone(UTC)


def _count(value: object) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int) and value >= 0:
        return Decimal(value)
    return None


def _decimal(value: object) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return Decimal(str(value))
    except InvalidOperation:
        return None


def _player(item: Mapping[str, Any], key: str) -> tuple[str, str]:
    player = item.get(key)
    if not isinstance(player, Mapping) or not player.get("id"):
        raise SportsProviderError(f"partido sin {key}")
    ref = str(player.get("canonical_id") or player["id"])
    return ref, str(player.get("name") or ref)


def _rank(item: Mapping[str, Any], key: str) -> int | None:
    """El ranking del jugador la semana del partido; None si no viene o no sirve."""
    player = item.get(key)
    rank = player.get("rank") if isinstance(player, Mapping) else None
    if not isinstance(rank, int) or isinstance(rank, bool) or rank <= 0:
        return None
    return rank


def _status(item: Mapping[str, Any]) -> str:
    """El estado del partido. El desenlace (`outcome`) manda si dice como termino
    distinto de lo normal: un COMPLETED con desenlace RETIREMENT es un retiro."""
    raw = str(item.get("status") or item.get("outcome") or "").upper()
    outcome = str(item.get("outcome") or "").upper()
    if _STATUSES.get(outcome) in _CLOSED - {"finished"}:
        raw = outcome
    status = _STATUSES.get(raw)
    if status is None:
        raise SportsProviderError(f"estado desconocido: {raw!r}")
    return status


def _tournament(item: Mapping[str, Any]) -> str | None:
    """El nombre del torneo como lo manda el calendario; None si no viene."""
    name = item.get("tournament_name")
    return (name.strip()[:120] or None) if isinstance(name, str) else None


def _best_of(item: Mapping[str, Any]) -> int:
    given = item.get("best_of")
    if given in (3, 5):
        return int(given)
    if str(item.get("tour") or "").upper() != "ATP" or item.get("qualifying_round"):
        return 3
    tournament = item.get("tournament")
    if isinstance(tournament, Mapping) and tournament.get("level") == "G":
        return 5
    ref = str(item.get("canonical_tournament_id") or item.get("tournament_id") or "")
    return 5 if ref.rsplit("_", 1)[-1] in _GRAND_SLAM_CODES else 3


def _sets(item: Mapping[str, Any]) -> list[list[int]] | None:
    raw = item.get("sets")
    if not isinstance(raw, list):
        return None
    out: list[list[int]] = []
    for s in sorted(raw, key=lambda x: int(x.get("set_number") or 0) if isinstance(x, Mapping) else 0):
        if not isinstance(s, Mapping):
            return None
        a, b = s.get("player1_games"), s.get("player2_games")
        if not isinstance(a, int) or not isinstance(b, int) or isinstance(a, bool) or isinstance(b, bool):
            return None
        out.append([a, b])
    return out


def _winner_is_player1(item: Mapping[str, Any]) -> bool | None:
    """Si el ganador es el jugador 1: por `winner_side`, o por su id en cualquiera
    de sus formas (`id` o `canonical_id`). None si no se sabe."""
    side = item.get("winner_side")
    if side in (1, 2) and not isinstance(side, bool):
        return bool(side == 1)
    winner = str(item.get("winner_id") or "")
    if not winner:
        return None
    for key, is_one in (("player1", True), ("player2", False)):
        player = item.get(key)
        if isinstance(player, Mapping) and winner in (str(player.get("id")), str(player.get("canonical_id"))):
            return is_one
    return None


def _complete(games: list[int]) -> bool:
    """Si un set termino por las reglas del tenis: 6 con dos de ventaja, 7-5 o 7-6."""
    high, low = max(games), min(games)
    return (high >= 6 and high - low >= 2) or (high == 7 and low in (5, 6))


class CitoTennis:
    name = PROVIDER

    def __init__(
        self,
        api_key: str,
        base_url: str = BASE_URL,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] | None = None,
    ) -> None:
        if not api_key:
            raise ValueError("falta la llave de Cito")
        self._sleep = sleep if sleep is not None else time.sleep
        self._client = httpx.Client(
            base_url=base_url,
            headers={"x-api-key": api_key},
            timeout=_TIMEOUT,
            transport=transport,
        )
        self._month_exhausted = False
        self._minute_exhausted = False
        #: Cuanto cobro Cito la ultima consulta por cada credito normal.
        self._last_multiplier = 1
        #: Jugador 1 y 2 de cada partido visto, para asignar las cuotas por id.
        self._players: dict[str, tuple[str, str]] = {}

    # ------------------------------------------------------------------
    # HTTP
    # ------------------------------------------------------------------

    def _get(self, path: str, params: Mapping[str, str] | None = None) -> dict[str, Any]:
        """Una consulta, con reintentos. Nunca pone la llave en un mensaje."""
        if self._month_exhausted:
            raise SportsProviderError("Cito: no quedan creditos del mes")
        if self._minute_exhausted:
            self._sleep(_MINUTE_SECONDS)
            self._minute_exhausted = False

        last = ""
        for attempt in range(_ATTEMPTS):
            if attempt:
                self._sleep(_BACKOFF_SECONDS * 2 ** (attempt - 1))
            try:
                response = self._client.get(path, params=dict(params or {}))
            except httpx.HTTPError as exc:
                last = type(exc).__name__
                continue
            self._read_limits(response)
            if response.status_code in _RETRY_STATUSES:
                last = f"HTTP {response.status_code}"
                continue
            if response.status_code == 404 and path.startswith("/matches/"):
                raise SportsEventGone(f"Cito {path}: el partido no existe")
            if response.status_code != 200:
                raise SportsProviderError(f"Cito {path}: HTTP {response.status_code}")
            try:
                body = response.json()
            except ValueError:
                raise SportsProviderError(f"Cito {path}: respuesta que no es JSON") from None
            if not isinstance(body, dict) or body.get("success") is False:
                raise SportsProviderError(f"Cito {path}: respuesta inesperada")
            return body
        raise SportsProviderError(f"Cito {path}: sin respuesta tras {_ATTEMPTS} intentos ({last})")

    def _read_limits(self, response: httpx.Response) -> None:
        if response.headers.get("x-ratelimit-monthly-remaining") == "0":
            self._month_exhausted = True
        if response.headers.get("x-ratelimit-remaining-minute") == "0":
            self._minute_exhausted = True
        try:
            self._last_multiplier = int(response.headers.get("x-cito-credit-multiplier") or 1)
        except ValueError:
            self._last_multiplier = 1

    # ------------------------------------------------------------------
    # SportsDataProvider
    # ------------------------------------------------------------------

    def competitions(self, sport: Sport) -> list[CompetitionData]:
        """Los dos circuitos, del anio en curso y del siguiente (el calendario cruza el anio)."""
        if sport is not Sport.tennis:
            return []
        year = current_year()
        return [
            CompetitionData(Sport.tennis, tour, name, None, str(y), has_statistics=True)
            for y in (year, year + 1)
            for tour, name in TOURS.items()
        ]

    def fixtures(self, day: date) -> list[EventData]:
        out: list[EventData] = []
        for page in range(1, _MAX_PAGES + 1):
            body = self._get(
                "/schedule", {"date": day.isoformat(), "limit": str(_PAGE_SIZE), "page": str(page)}
            )
            for item in body.get("items") or []:
                if not isinstance(item, Mapping) or not self._wanted(item):
                    continue
                try:
                    event = self._event(item, fixture=True)
                except SportsProviderError as exc:
                    logger.warning("Cito: partido %s del calendario no se entiende: %s", item.get("canonical_id"), exc)
                    continue
                if event is not None:
                    out.append(event)
            if not body.get("has_next"):
                break
        return out

    def listing(self, day: date) -> list[ListedMatch]:
        """Todos los partidos del circuito del dia en el calendario, tambien los cerrados."""
        out: list[ListedMatch] = []
        for page in range(1, _MAX_PAGES + 1):
            body = self._get(
                "/schedule", {"date": day.isoformat(), "limit": str(_PAGE_SIZE), "page": str(page)}
            )
            for item in body.get("items") or []:
                if not isinstance(item, Mapping) or not self._wanted(item):
                    continue
                ref = item.get("canonical_id") or item.get("id")
                try:
                    home, away = _player(item, "player1")[0], _player(item, "player2")[0]
                except SportsProviderError:
                    continue
                if ref:
                    out.append(ListedMatch(str(ref), home, away))
            if not body.get("has_next"):
                return out
        raise SportsProviderError(f"Cito: el calendario del {day.isoformat()} tiene mas de {_MAX_PAGES} paginas")

    def result(self, event_ref: str) -> EventData:
        item = self._get(f"/matches/{event_ref}")
        event = self._event(item, fixture=False)
        assert event is not None
        return event

    def photo_url(self, player_ref: str) -> str | None:
        return image_url(self._get(f"/players/{player_ref}").get("proxied_image_url"))

    def odds(self, event_ref: str) -> list[OddsData]:
        body = self._get(f"/odds/{event_ref}")
        players = self._players.get(event_ref)
        if players is None:
            home, away = body.get("home"), body.get("away")
            if not isinstance(home, Mapping) or not isinstance(away, Mapping):
                return []
            players = (str(home.get("player_id")), str(away.get("player_id")))
        sides = {players[0]: "home", players[1]: "away"}
        out: list[OddsData] = []
        for book in body.get("bookmakers") or []:
            if not isinstance(book, Mapping) or not book.get("key") or book["key"] in EXCLUDED_BOOKMAKERS:
                continue
            for m in book.get("markets") or []:
                if isinstance(m, Mapping):
                    out.extend(self._market(event_ref, str(book["key"]), m, sides))
        return out

    def history(self, start: date, end: date, leagues: frozenset[str] | None = None) -> Iterator[EventData]:
        """Los partidos terminados o con retiro de `start` a `end` (inclusive), con su saque.

        Para cargar historial (`core/sports_history`). `leagues` no se usa: los
        circuitos son los de `TOURS`. Una consulta por circuito,
        semana y pagina de 100 a `/matches` con `include=stats`. Solo para lo de
        los ultimos 90 dias: Cito cobra lo anterior con un multiplicador y el
        plan Pro mensual tiene un cupo chico para eso; si una consulta sale con
        multiplicador, se detiene sin pedir mas.
        """
        day = start
        while day <= end:
            until = min(day + timedelta(days=_HISTORY_DAYS - 1), end)
            for tour in TOURS:
                for page in range(1, _HISTORY_MAX_PAGES + 1):
                    body = self._get(
                        "/matches",
                        {
                            "tour": tour,
                            "date_start": day.isoformat(),
                            "date_end": until.isoformat(),
                            "include": "stats",
                            "page_size": str(_HISTORY_PAGE_SIZE),
                            "page": str(page),
                        },
                    )
                    if self._last_multiplier > 1:
                        raise SportsProviderError(
                            f"Cito cobro {day.isoformat()} como historial antiguo "
                            f"(multiplicador {self._last_multiplier}): se detiene"
                        )
                    for item in body.get("items") or []:
                        if not isinstance(item, Mapping) or not self._wanted(item):
                            continue
                        try:
                            event = self._event(item, fixture=False)
                        except SportsProviderError as exc:
                            logger.warning("Cito: partido %s del historial no se entiende: %s", item.get("id"), exc)
                            continue
                        if event is not None and event.status in ("finished", "retired"):
                            yield event
                    if not body.get("has_next"):
                        break
            day = until + timedelta(days=1)

    # ------------------------------------------------------------------
    # Traduccion
    # ------------------------------------------------------------------

    @staticmethod
    def _wanted(item: Mapping[str, Any]) -> bool:
        return (
            str(item.get("tour") or "").upper() in TOURS
            and item.get("circuit") in (None, "tour")
            and item.get("match_type") in (None, "singles")
            and not str(item.get("category") or "").lower().startswith("itf")
            and item.get("winner_partner_id") is None
            and item.get("surface") in SURFACES
        )

    def _event(self, item: Mapping[str, Any], *, fixture: bool) -> EventData | None:
        ref = item.get("canonical_id") or item.get("id")
        if not ref:
            raise SportsProviderError("partido sin id")
        status = _status(item)
        if fixture and status in _CLOSED:
            return None
        starts_at = _parse_datetime(item.get("starts_at") or item.get("scheduled_at"))
        home_ref, home_name = _player(item, "player1")
        away_ref, away_name = _player(item, "player2")
        if home_ref == away_ref:
            raise SportsProviderError("el mismo jugador a los dos lados")
        self._players[str(ref)] = (home_ref, away_ref)
        tour = str(item.get("tour") or "").upper()
        surface = item.get("surface") if item.get("surface") in SURFACES else None

        home_score = away_score = None
        periods: dict[str, object] | None = None
        stats: tuple[StatData, ...] = ()
        if status in ("finished", "retired"):
            sets = _sets(item)
            if sets is not None and status == "retired":
                # En un retiro solo cuentan los sets terminados del principio: en
                # el primer set el proveedor manda tambien el set en curso.
                done = 0
                while done < len(sets) and _complete(sets[done]):
                    done += 1
                sets = sets[:done]
            if sets is not None and (sets or status == "retired"):
                home_score = sum(1 for a, b in sets if a > b)
                away_score = sum(1 for a, b in sets if b > a)
                periods = {"sets": sets}
                if status == "retired":
                    periods["retired_in_set"] = len(sets) + 1
            stats = self._stats(item)
        return EventData(
            provider_ref=str(ref),
            competition_ref=tour,
            season=str(starts_at.year),
            starts_at=starts_at,
            status=status,
            home_ref=home_ref,
            home_name=home_name,
            away_ref=away_ref,
            away_name=away_name,
            surface=surface,
            tournament=_tournament(item),
            best_of=_best_of(item),
            home_score=home_score,
            away_score=away_score,
            periods_json=periods,
            stats=stats,
            home_rank=_rank(item, "player1"),
            away_rank=_rank(item, "player2"),
        )

    @staticmethod
    def _stats(item: Mapping[str, Any]) -> tuple[StatData, ...]:
        raw = item.get("stats")
        if not isinstance(raw, Mapping):
            return ()
        if "player1" in raw or "player2" in raw:
            by_side = {"home": raw.get("player1"), "away": raw.get("player2")}
        else:
            winner_is_home = _winner_is_player1(item)
            if winner_is_home is None:
                return ()
            by_side = {
                "home": raw.get("winner" if winner_is_home else "loser"),
                "away": raw.get("loser" if winner_is_home else "winner"),
            }
        out: list[StatData] = []
        for side, values in by_side.items():
            if not isinstance(values, Mapping):
                continue
            for stat in _SERVE_STATS:
                value = _count(values.get(stat))
                if value is not None:
                    out.append(StatData(side, Period.full, stat, value))
        return tuple(out)

    @staticmethod
    def _market(
        event_ref: str, book: str, m: Mapping[str, Any], sides: Mapping[str, str]
    ) -> list[OddsData]:
        if m.get("status") not in _OPEN_MARKETS:
            return []
        key = m.get("key")
        period, set_number = Period.full, None
        if key == "h2h":
            market_key = "tennis.winner"
        elif key == "set_winner":
            market_key, period = "tennis.set_winner", Period.set
            set_number = m.get("set_number")
            if not isinstance(set_number, int) or set_number < 1:
                return []
        elif key == "totals":
            market_key = "tennis.games"
        elif key == "set_totals":
            market_key = "tennis.sets"
        elif key == "spreads":
            market_key = "tennis.games_handicap"
        else:
            return []
        try:
            captured_at = _parse_datetime(m.get("last_update") or m.get("captured_at"))
        except SportsProviderError:
            return []

        out: list[OddsData] = []
        for o in m.get("outcomes") or []:
            if not isinstance(o, Mapping):
                return []
            price = _decimal(o.get("price"))
            if price is None or price <= 1:
                return []
            line: Decimal | None = None
            if market_key in ("tennis.games", "tennis.sets"):
                selection = str(o.get("name") or "").lower()
                if selection not in ("over", "under"):
                    return []
                line = _decimal(o.get("point") if o.get("point") is not None else m.get("line"))
            else:
                selection = sides.get(str(o.get("player_id")), "")
                if not selection:
                    return []
                if market_key == "tennis.games_handicap":
                    line = _decimal(o.get("point"))
            if market_key in ("tennis.games", "tennis.sets", "tennis.games_handicap") and (
                line is None or line * 2 != (line * 2).to_integral_value()
            ):
                return []
            out.append(OddsData(event_ref, market_key, period, selection, line, book, price, captured_at, set_number))
        return out
