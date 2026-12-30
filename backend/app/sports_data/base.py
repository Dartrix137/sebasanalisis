"""Contrato de los proveedores de datos deportivos (Fase 6, tarea 4).

La aplicacion habla con `SportsDataProvider`, nunca con un proveedor
directamente, como con `PaymentProvider`. Calendario, resultados, estadisticas
y cuotas llegan solo de aqui: la unica cuota que escribe el usuario es la de
"Analizar mi apuesta".

Lo que no se negocia: un dato que el proveedor no manda no llega como cero ni
como un valor por defecto. Una estadistica en `null` o ausente simplemente no
esta en `EventData.stats`, y la liquidacion deja la apuesta pendiente.
"""

from __future__ import annotations

from collections.abc import Collection, Iterator, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Protocol, runtime_checkable

from app.engine.sports.markets import Period, Sport


class SportsProviderError(RuntimeError):
    """El proveedor no respondio, respondio con error o con algo que no se entiende."""


class SportsEventGone(SportsProviderError):
    """El proveedor dice que el partido no existe: lo retiro (por ejemplo, porque
    cambio un jugador) o le dio otro numero. Lo resuelve `core/sports_ingest`."""


class SportsBudgetExceeded(SportsProviderError):
    """No se pidio: se llego a un tope de consultas. No es un fallo del proveedor.

    `reason`: `limit`, el maximo del bloque (`ApiSportsClient.limited`);
    `time`, su maximo de tiempo; `reserve`, quedan en el dia las que se guardan
    para la ingesta; `day`, no queda ninguna.
    """

    def __init__(self, message: str, reason: str) -> None:
        super().__init__(message)
        self.reason = reason


class SportsProviderUnavailable(RuntimeError):
    """No hay proveedor configurado para ese deporte."""


@dataclass(frozen=True)
class CompetitionData:
    sport: Sport
    provider_ref: str
    name: str
    country: str | None
    season: str
    #: Si el proveedor trae estadisticas de sus partidos (corners, faltas,
    #: tarjetas). None = no lo dice.
    has_statistics: bool | None = None
    #: La direccion de su logo (`images.image_url`).
    image_url: str | None = None


@dataclass(frozen=True)
class StatData:
    #: `home` o `away`.
    side: str
    period: Period
    #: El nombre del dato en el catalogo (`fouls`, `corners`, `goals`...).
    stat: str
    value: Decimal


@dataclass(frozen=True)
class EventData:
    provider_ref: str
    competition_ref: str
    season: str
    starts_at: datetime
    #: Uno de `models.sports.EVENT_STATUSES`.
    status: str
    home_ref: str
    home_name: str
    away_ref: str
    away_name: str
    referee_name: str | None = None
    surface: str | None = None
    #: Tenis: el nombre del torneo, si el proveedor lo manda.
    tournament: str | None = None
    best_of: int | None = None
    #: Marcador del partido completo (en el futbol, de los 90 minutos).
    home_score: int | None = None
    away_score: int | None = None
    #: Los sets del tenis o los cuartos del baloncesto, como los guarda `sports_events.periods_json`.
    periods_json: dict[str, object] | None = None
    #: Solo lo que el proveedor mando; nunca un cero en lugar de un dato que falta.
    stats: tuple[StatData, ...] = field(default=())
    #: Tenis: el ranking ATP o WTA de cada jugador la semana del partido, si el
    #: proveedor lo manda (Cito: en el resultado y el historial, no en el calendario).
    home_rank: int | None = None
    away_rank: int | None = None
    #: La direccion del escudo de cada equipo (`images.image_url`).
    home_image_url: str | None = None
    away_image_url: str | None = None


@dataclass(frozen=True)
class HistoryGame:
    """Un partido terminado de la lista del historial de una liga."""

    #: Lo que ya trae la lista.
    data: EventData
    #: Lo que el proveedor necesita para pedir sus estadisticas; None = `data` ya esta completo.
    pending: Any = None


@dataclass(frozen=True)
class OddsData:
    event_ref: str
    market_key: str
    period: Period
    selection: str
    line: Decimal | None
    bookmaker: str
    odds: Decimal
    #: Cuando la casa actualizo esa cuota, segun el proveedor.
    captured_at: datetime
    set_number: int | None = None
    #: Mercados de jugador: el nombre tal como lo manda la casa. La ingesta lo
    #: une con el jugador del detalle de los partidos (`sports_participants`).
    player_name: str | None = None


@dataclass(frozen=True)
class LiveLine:
    """Mas y menos goles de una linea, con las dos opciones abiertas."""

    period: Period
    line: Decimal
    over: Decimal
    under: Decimal


@dataclass(frozen=True)
class LiveData:
    """Un partido de futbol en juego, como va en el momento de la consulta."""

    event_ref: str
    #: `first_half`, `halftime` o `second_half`; None en otro momento (prorroga, terminado...).
    phase: str | None
    minute: int
    home_goals: int
    away_goals: int
    #: La casa no esta tomando apuestas.
    suspended: bool
    goals: tuple[LiveLine, ...] = ()


class LiveProvider(Protocol):
    name: str
    #: Consultas que quedan del dia; None si el proveedor no lo dice.
    day_remaining: int | None

    def live(self) -> list[LiveData]:
        """Todos los partidos de futbol en juego, en una consulta."""
        ...


@dataclass(frozen=True)
class PlayerLine:
    player_ref: str
    name: str
    #: `home` o `away`.
    side: str
    #: None si el proveedor no los dio (pero si dio algun dato).
    minutes: Decimal | None
    points: int | None
    rebounds: int | None
    assists: int | None


@dataclass(frozen=True)
class BoxScore:
    game_ref: str
    season: str
    starts_at: datetime
    home_name: str
    away_name: str
    players: tuple[PlayerLine, ...]
    #: Apodos de API-NBA ("Clippers"), para unirlo con el partido de API-Basketball.
    home_nickname: str = ""
    away_nickname: str = ""


class PlayerStatsProvider(Protocol):
    """El detalle de los jugadores de la NBA (API-NBA): `apisports_nba.py`."""

    name: str

    def box_score(self, starts_at: datetime, home_name: str, away_name: str) -> BoxScore | None:
        """El detalle del partido terminado, o None si todavia no esta."""
        ...

    def season_box_scores(
        self, season: int, games: Sequence[tuple[datetime, str, str]] | None = None
    ) -> Iterator[BoxScore]:
        """Los de la temporada; con `games` (inicio, local, visitante), solo esos, y uno al
        que le falten los jugadores de un equipo va con `players` vacio."""
        ...


@dataclass(frozen=True)
class ListedMatch:
    """Un partido del listado de un dia, en cualquier estado: su numero y sus dos lados."""

    ref: str
    home_ref: str
    away_ref: str


@runtime_checkable
class MatchListing(Protocol):
    """Un proveedor que puede listar todos los partidos de un dia (el tenis de Cito).

    Con el, la ingesta reconoce un partido retirado o con otro numero.
    """

    def listing(self, day: date) -> list[ListedMatch]:
        """Todos los partidos del dia (UTC) de sus ligas, tambien los cerrados. Si no
        puede traer el listado completo, error: un listado a medias no sirve."""
        ...


@runtime_checkable
class PlayerPhotos(Protocol):
    """Un proveedor que da la foto de un jugador en una consulta aparte (el tenis de Cito)."""

    def photo_url(self, player_ref: str) -> str | None:
        """La direccion de su foto, o None si no la tiene."""
        ...


class SportsDataProvider(Protocol):
    #: Lo que se guarda en `sports_competitions.provider` y `sports_participants.provider`.
    name: str

    def competitions(self, sport: Sport) -> list[CompetitionData]: ...

    def fixtures(self, day: date) -> list[EventData]:
        """Los partidos de ese dia (UTC) de todas las ligas; la ingesta filtra las suyas."""
        ...

    def result(self, event_ref: str) -> EventData: ...

    def odds(self, event_ref: str) -> list[OddsData]: ...


@runtime_checkable
class FirstHalfFouls(Protocol):
    """Un proveedor que da las faltas del primer tiempo con el partido en juego (API-Football).

    Despues del partido a veces ya no las manda, y sin ellas una apuesta se devuelve."""

    def first_half_fouls(self, event_ref: str, home_ref: str, away_ref: str) -> tuple[StatData, ...]:
        """Las de los dos equipos, o vacio si el segundo tiempo no ha empezado o falta algo:
        antes, el primer tiempo puede no estar completo."""
        ...


@runtime_checkable
class DayOdds(Protocol):
    """Un proveedor que da las cuotas de un dia entero (API-Football)."""

    def odds_for_day(self, day: date, refs: Collection[str]) -> dict[str, list[OddsData]]:
        """Las cuotas de los partidos `refs` que se juegan ese dia (UTC). Uno que no
        aparece no tiene cuotas. Si falla una pagina, error: a medias no sirve."""
        ...


@runtime_checkable
class LeagueOdds(Protocol):
    """Un proveedor que da las cuotas de una liga entera (API-Basketball)."""

    def odds_for_league(self, league: str, season: str, refs: Collection[str]) -> dict[str, list[OddsData]]:
        """Como `DayOdds.odds_for_day`, de los partidos `refs` de esa liga y temporada."""
        ...


class LeagueHistoryProvider(SportsDataProvider, Protocol):
    """Un proveedor de api-sports: da el historial por liga y cuenta sus consultas."""

    api: str
    requests_made: int

    def limited(
        self, max_requests: int | None, reserve: int, seconds: float | None = None
    ) -> AbstractContextManager[None]: ...

    def history_listing(self, league: str, start: date, end: date) -> list[HistoryGame]:
        """Los partidos terminados de la liga de `start` a `end` (inclusive), sin pedir
        nada por partido."""
        ...

    def history_event(self, game: HistoryGame) -> EventData:
        """El partido con sus estadisticas: una consulta, o ninguna si ya las trae."""
        ...
