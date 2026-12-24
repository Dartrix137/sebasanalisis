"""Carga del historial de un deporte (Fase 6).

Los modelos se ajustan con el historial de la liga en la base
(`core/sports_analysis.Analyzer.history`), y la ingesta solo junta partidos
desde que se enciende. Esta carga trae los partidos terminados de antes, con sus
estadisticas.

**Futbol y baloncesto (api-sports), automatica** (decidido por el usuario el
2026-12-14): la ingesta de cada 15 minutos llama a `load_pending_history` al
final de la corrida, y carga por partes los ultimos `HISTORY_DAYS` dias de cada
liga encendida que no lo tenga completo.

- `sports_history_loads` dice, por liga, cuanto va y si termino. Que falta lo
  dicen los partidos de la base: en cada corrida se pide la lista de la liga (una
  consulta, mas una por temporada) y se salta lo que ya esta (`_known`).
- Topes, por API: `RUN_LIMIT` consultas y `RUN_SECONDS` por corrida, para no
  demorar la ingesta;
  `SPORTS_HISTORY_DAILY_REQUESTS` por dia UTC, que se suman en
  `sports_api_usage`; y `DAY_RESERVE`, las que le deja siempre a la ingesta, segun
  lo que la propia API dice que quedan.
- **Primero los marcadores de todas** (2026-12-23): la lista de una temporada ya los
  trae, asi que con dos o tres consultas por liga quedan listos sus mercados de goles.
  Las estadisticas, una consulta por partido, siguen despues, liga por liga, en el
  orden del catalogo (`core/sports_catalog.py`).
- Primero lo mas reciente: es lo que mas pesa en los modelos.
- Un partido que falla se deja para otra pasada (`GAMES_RETRY`), al final de la
  lista; a la tercera vez que falla se guarda con lo que trae la lista, sin
  estadisticas. Tres fallos seguidos cortan la liga: lo probable es que la API
  este caida.
- La NBA y la NBA Cup comparten historial (`sports_players.history_refs`):
  encender una carga las dos. Despues de los partidos va el detalle de sus
  jugadores, de la API-NBA, que tiene su propia cuota. Uno que llega sin los
  jugadores de un equipo tambien tiene tres intentos.
- **Un dato nuevo** (`sports_ingest.STATS_VERSION`; el 2026-12-24, los tiros y las
  rojas del futbol y los cuartos del baloncesto): los partidos guardados antes se
  vuelven a pedir una vez, despues de los que no tienen nada, con los mismos topes.
  En el baloncesto no cuesta una consulta por partido: vienen en la lista.
- Una liga en pausa por el tope del dia no pide nada hasta el dia siguiente.
- Volver a encender una liga (`reset_history`) la revisa otra vez, para llenar el
  hueco de cuando estuvo apagada, y vuelve a pedir el detalle de jugadores que la
  API-NBA no tenia.

**A mano** (`scripts/load_sports_history.py`): `load_leagues` es la misma carga,
de una vez, sin tope por corrida ni por dia, pero con la misma reserva. El tenis
(Cito, decidido por el usuario el 2026-12-10: los ultimos 90 dias) solo se carga
a mano, con `load_history`.

- Cada partido se guarda con el mismo `_upsert_event` de la ingesta: es
  idempotente, y un partido que la ingesta ya tenia se alinea con sus lados
  (el resultado de Cito trae al ganador como jugador 1).
- Las temporadas en curso las trae `sync_competitions`, una vez al dia. Las que
  solo aparecen en el historial se crean apagadas si son pasadas: no hay nada que
  ingestar en ellas, y el historial de una liga sirve aunque este apagada (el
  modelo lo lee por liga, de todas sus temporadas). Una mas nueva que la encendida
  entra encendida, como en `sync_competitions`.
- Cada partido queda con `result_checked_at` en la hora de la carga: la
  ingesta no vuelve a pedir su resultado.
- Un partido que la base rechaza, o que no cuadra con uno guardado, se anota y
  la carga sigue.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable
from contextlib import AbstractContextManager, nullcontext
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Literal, Protocol, cast

from sqlalchemy import exists, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.sports_catalog import load_order
from app.core.sports_ingest import (
    _RECOVERABLE,
    RESULTS_WINDOW,
    STATS_VERSION,
    _upsert_event,
    sync_competitions,
)
from app.core.sports_players import (
    NBA_REFS,
    PLAYERS_WINDOW,
    history_refs,
    load_player_history,
    missing_players,
)
from app.engine.sports.markets import Sport
from app.models import (
    SportsApiUsage,
    SportsCompetition,
    SportsEvent,
    SportsEventStat,
    SportsHistoryLoad,
)
from app.sports_data.base import (
    EventData,
    HistoryGame,
    LeagueHistoryProvider,
    PlayerStatsProvider,
    SportsBudgetExceeded,
    SportsDataProvider,
    SportsProviderError,
)

logger = logging.getLogger("app.sports_history")

#: Partidos por commit.
BATCH = 200


class HistoryProvider(SportsDataProvider, Protocol):
    def history(self, start: date, end: date, leagues: frozenset[str] | None = None) -> Iterable[EventData]:
        """`leagues`: las ligas elegidas. Cito no las usa: trae sus circuitos."""
        ...


@dataclass
class HistoryReport:
    events: int = 0
    competitions: int = 0
    errors: int = 0
    #: Partidos de la NBA que recibieron el detalle de sus jugadores.
    players: int = 0
    #: Ligas que quedaron completas en esta corrida.
    completed: int = 0
    #: El tope que la detuvo (`SportsBudgetExceeded.reason`), si la detuvo uno.
    stopped: str | None = None


def _competition(
    db: Session, provider: HistoryProvider, sport: Sport, ref: str, season: str
) -> SportsCompetition:
    same_league = (
        SportsCompetition.sport == sport.value,
        SportsCompetition.provider == provider.name,
        SportsCompetition.provider_ref == ref,
    )
    found = db.execute(select(SportsCompetition).where(*same_league, SportsCompetition.season == season)).scalar()
    if found is not None:
        return found
    # Una temporada pasada va apagada: no hay que ingestarla. Una mas nueva que todas
    # (el historial la vio antes que `sync_competitions`) sigue a la liga encendida.
    known = list(db.execute(select(SportsCompetition).where(*same_league)).scalars())
    latest = max(known, key=lambda c: c.season, default=None)
    comp = SportsCompetition(
        sport=sport.value, provider=provider.name, provider_ref=ref,
        name=latest.name if latest else f"{ref} {season}", country=latest.country if latest else None, season=season,
        enabled=latest is not None and season > latest.season and any(c.enabled for c in known), has_statistics=True,
    )  # fmt: skip
    db.add(comp)
    db.flush()
    return comp


def load_history(
    db: Session, provider: HistoryProvider, sport: Sport, start: date, end: date, now: datetime
) -> HistoryReport:
    """Guarda los partidos terminados de `start` a `end`. Quien llama tiene el candado de la ingesta."""
    report = HistoryReport()
    report.competitions = sync_competitions(db, provider, sport)
    db.commit()
    chosen = frozenset(
        db.execute(
            select(SportsCompetition.provider_ref).where(
                SportsCompetition.sport == sport.value,
                SportsCompetition.provider == provider.name,
                SportsCompetition.enabled.is_(True),
            )
        ).scalars()
    )
    leagues: dict[tuple[str, str], SportsCompetition] = {}
    pending = 0
    for data in provider.history(start, end, leagues=chosen):
        key = (data.competition_ref, data.season)
        try:
            if key not in leagues:
                leagues[key] = _competition(db, provider, sport, *key)
            # Un savepoint por partido: un rechazo no se lleva los anteriores del lote.
            with db.begin_nested():
                event = _upsert_event(db, leagues[key], provider.name, data)
                event.result_checked_at = now
        except _RECOVERABLE as exc:
            report.errors += 1
            logger.warning(
                "Historial %s: partido %s rechazado (la base o un dato que no cuadra): %s",
                sport.value,
                data.provider_ref,
                type(exc).__name__,
            )
            continue
        report.events += 1
        pending += 1
        if pending >= BATCH:
            db.commit()
            pending = 0
    db.commit()
    return report


# --------------------------------------------------------------------------
# Futbol y baloncesto: por liga, por partes y con tope
# --------------------------------------------------------------------------

#: Los deportes de api-sports, que cargan su historial solos.
AUTO_SPORTS = (Sport.football, Sport.basketball)
#: La ventana de los modelos (`window_days`), hasta ayer.
HISTORY_DAYS = 730
#: Consultas por corrida de la ingesta y por API: la carga tiene el candado, y no
#: puede demorar la corrida siguiente.
RUN_LIMIT = 150
#: Y como mucho este tiempo por API: con una API lenta, 150 consultas serian una hora.
RUN_SECONDS = 300
#: Consultas del dia que la carga nunca toca: son de la ingesta (calendario,
#: resultados y cuotas). Decidido por el usuario el 2026-12-14.
DAY_RESERVE = 2500
#: Cada cuantos partidos se confirma lo guardado, con su gasto.
SAVE_EVERY = 20
#: Cuanto espera una liga a la que le fallaron partidos, y una cuya lista o cuyo
#: detalle de jugadores fallo.
GAMES_RETRY = timedelta(hours=6)
LEAGUE_RETRY = timedelta(hours=1)
MAX_CONSECUTIVE_FAILURES = 3
#: Veces que puede fallar un partido, o llegar a medias su detalle de jugadores.
MAX_FAILURES = 3


class _Meter:
    """El presupuesto de una API en esta corrida, y su gasto en la base.

    Sin `daily_limit` (la carga a mano) no hay maximo ni se anota el gasto; la
    reserva del dia vale siempre.
    """

    def __init__(self, db: Session, client: LeagueHistoryProvider, now: datetime, daily_limit: int | None) -> None:
        self.db, self.client, self.day = db, client, now.astimezone(UTC).date()
        self.tracked = daily_limit is not None
        self.max_requests: int | None = None
        self.ends_the_day = False
        if daily_limit is not None:
            spent = db.scalar(
                select(SportsApiUsage.requests).where(SportsApiUsage.api == client.api, SportsApiUsage.day == self.day)
            )
            left = max(0, daily_limit - (spent or 0))
            self.max_requests = min(RUN_LIMIT, left)
            self.ends_the_day = left <= RUN_LIMIT
        self._recorded = client.requests_made

    def limited(self) -> AbstractContextManager[None]:
        return self.client.limited(self.max_requests, DAY_RESERVE, RUN_SECONDS if self.tracked else None)

    def is_pause(self, exc: SportsBudgetExceeded) -> bool:
        """Si no se puede pedir mas hoy; si no, sigue en la corrida siguiente."""
        return exc.reason in ("reserve", "day") or (exc.reason == "limit" and self.ends_the_day)

    def commit(self) -> None:
        """Confirma lo guardado junto con las consultas que costo."""
        made = self.client.requests_made
        if self.tracked and made > self._recorded:
            row = insert(SportsApiUsage).values(api=self.client.api, day=self.day, requests=made - self._recorded)
            self.db.execute(
                row.on_conflict_do_update(
                    index_elements=[SportsApiUsage.api, SportsApiUsage.day],
                    set_={"requests": SportsApiUsage.requests + row.excluded.requests},
                )
            )
        self.db.commit()
        self._recorded = made


def history_state(
    load: SportsHistoryLoad | None, now: datetime
) -> Literal["loading", "complete", "paused", "waiting"]:
    """El estado que ve el administrador. Sin fila, la carga empieza en la corrida siguiente."""
    if load is None:
        return "loading"
    if load.completed_at is not None:
        return "complete"
    # El tope se reinicia con el dia de api-sports, a las 00:00 UTC.
    if load.paused_at is not None and load.paused_at.astimezone(UTC).date() == now.astimezone(UTC).date():
        return "paused"
    if load.retry_after is not None and load.retry_after > now:
        return "waiting"
    return "loading"


def reset_history(db: Session, comp: SportsCompetition) -> None:
    """Una liga que se enciende revisa su historial otra vez: pudo estar apagada meses.

    Solo se pedira lo que falte, incluido el detalle de jugadores que la API-NBA no
    tenia: es la forma de repararlo si respondio mal. No hace commit.
    """
    leagues = select(SportsCompetition.id).where(
        SportsCompetition.sport == comp.sport,
        SportsCompetition.provider == comp.provider,
        SportsCompetition.provider_ref.in_(history_refs(comp)),
    )
    db.execute(
        update(SportsEvent)
        .where(
            SportsEvent.competition_id.in_(leagues),
            SportsEvent.players_loaded_at.is_(None),
            SportsEvent.players_checked_at.is_not(None),
        )
        .values(players_checked_at=None)
    )
    db.execute(
        update(SportsHistoryLoad)
        .where(
            SportsHistoryLoad.sport == comp.sport,
            SportsHistoryLoad.provider == comp.provider,
            SportsHistoryLoad.provider_ref.in_(history_refs(comp)),
        )
        .values(loaded=0, total=None, completed_at=None, paused_at=None, retry_after=None, failed_games={})
    )


def _enabled_refs(db: Session, provider: str, sport: Sport) -> list[str]:
    """Las ligas encendidas, con las que comparten su historial."""
    comps = db.execute(
        select(SportsCompetition)
        .where(
            SportsCompetition.sport == sport.value,
            SportsCompetition.provider == provider,
            SportsCompetition.enabled.is_(True),
        )
        .order_by(SportsCompetition.provider_ref)
    ).scalars()
    return list(dict.fromkeys(ref for c in comps for ref in history_refs(c)))


def _loads(db: Session, provider: str, sport: Sport) -> list[SportsHistoryLoad]:
    """La fila de cada liga encendida; crea las que falten. En el orden del catalogo."""
    refs = _enabled_refs(db, provider, sport)
    if not refs:
        return []
    mine = (SportsHistoryLoad.sport == sport.value, SportsHistoryLoad.provider == provider)
    existing = set(db.execute(select(SportsHistoryLoad.provider_ref).where(*mine)).scalars())
    db.add_all(
        SportsHistoryLoad(sport=sport.value, provider=provider, provider_ref=ref) for ref in refs if ref not in existing
    )
    db.commit()
    loads = db.execute(
        select(SportsHistoryLoad)
        .where(*mine, SportsHistoryLoad.provider_ref.in_(refs))
        .order_by(SportsHistoryLoad.created_at, SportsHistoryLoad.provider_ref)
    ).scalars()
    return sorted(loads, key=lambda load: load_order(sport.value, load.provider_ref))


def _known(db: Session, load: SportsHistoryLoad) -> dict[str, bool]:
    """Los partidos de la liga que ya respondio el proveedor, y si traen todos los datos
    de ahora (`STATS_VERSION`). Los que no, se vuelven a pedir al final.

    En el futbol, los que tienen sus estadisticas, o aquellos cuyo resultado se pidio
    cuando la ingesta ya no lo reintenta (`RESULTS_WINDOW`): el proveedor no las tiene.
    En el baloncesto basta el marcador, que viene en la lista.
    """
    if load.sport == Sport.football.value:
        answered = exists().where(
            SportsEventStat.event_id == SportsEvent.id, SportsEventStat.period == "full"
        ) | (SportsEvent.result_checked_at >= SportsEvent.starts_at + RESULTS_WINDOW)
    else:
        answered = SportsEvent.home_score.is_not(None)
    rows = db.execute(
        select(SportsEvent.provider_ref, SportsEvent.stats_version)
        .join(SportsCompetition, SportsCompetition.id == SportsEvent.competition_id)
        .where(
            SportsCompetition.sport == load.sport,
            SportsCompetition.provider == load.provider,
            SportsCompetition.provider_ref == load.provider_ref,
            SportsEvent.status == "finished",
            answered,
        )
    )
    return {ref: version >= STATS_VERSION for ref, version in rows}


def _store(
    db: Session, provider: LeagueHistoryProvider, sport: Sport, data: EventData, now: datetime | None
) -> bool:
    """Guarda un partido. Sin `now` queda sin marcar como consultado: le faltan sus estadisticas."""
    try:
        with db.begin_nested():
            comp = _competition(db, cast(HistoryProvider, provider), sport, data.competition_ref, data.season)
            event = _upsert_event(db, comp, provider.name, data)
            if now is not None:
                event.result_checked_at = now
                event.stats_version = STATS_VERSION
    except _RECOVERABLE as exc:
        logger.warning(
            "Historial %s: partido %s rechazado (la base o un dato que no cuadra): %s",
            sport.value, data.provider_ref, type(exc).__name__,
        )  # fmt: skip
        return False
    return True


def _listing(provider: LeagueHistoryProvider, load: SportsHistoryLoad, start: date, end: date) -> list[HistoryGame]:
    games = provider.history_listing(load.provider_ref, start, end)
    return sorted(games, key=lambda g: g.data.starts_at, reverse=True)


def _load_scores(
    db: Session, provider: LeagueHistoryProvider, load: SportsHistoryLoad, games: list[HistoryGame], meter: _Meter
) -> None:
    """Los marcadores de la lista de una liga recien encendida, sin sus estadisticas."""
    saved = set(
        db.execute(
            select(SportsEvent.provider_ref)
            .join(SportsCompetition, SportsCompetition.id == SportsEvent.competition_id)
            .where(
                SportsCompetition.sport == load.sport,
                SportsCompetition.provider == load.provider,
                SportsCompetition.provider_ref == load.provider_ref,
            )
        ).scalars()
    )
    new = [g for g in games if g.pending is not None and g.data.provider_ref not in saved]
    for n, game in enumerate(new, start=1):
        _store(db, provider, Sport(load.sport), game.data, None)
        if n % BATCH == 0:
            meter.commit()
    load.total = len(games)
    meter.commit()


def _load_games(
    db: Session, provider: LeagueHistoryProvider, load: SportsHistoryLoad, games: list[HistoryGame],
    now: datetime, meter: _Meter, report: HistoryReport,
) -> bool:  # fmt: skip
    """Los partidos que le faltan a la liga. True si no quedo ninguno por pedir.

    Uno que falla `MAX_FAILURES` veces se guarda con lo que trae la lista; si ni asi
    entra en la base, se deja.
    """
    sport = Sport(load.sport)
    known = _known(db, load)
    todo = [g for g in games if not known.get(g.data.provider_ref, False)]
    missing = len(todo)
    fails = dict(load.failed_games)
    # Los que ya fallaron van al final: una API caida no gasta los intentos de los mismos.
    # Y los que ya tienen sus estadisticas pero no los datos nuevos, despues de los demas.
    todo = sorted((g for g in todo if fails.get(g.data.provider_ref, 0) < MAX_FAILURES),
                  key=lambda g: (fails.get(g.data.provider_ref, 0), g.data.provider_ref in known))  # fmt: skip
    loaded = len(games) - missing
    load.total = len(games)

    def save() -> None:
        # La fila de la liga se toca solo aqui: escrita antes, quedaria bloqueada mientras
        # se espera a la API, y con ella el panel que suspende o enciende la liga.
        load.loaded, load.failed_games = loaded, dict(fails)
        meter.commit()

    save()
    failed = consecutive = 0
    retry = False
    try:
        for n, game in enumerate(todo, start=1):
            ref = game.data.provider_ref
            data: EventData | None = None
            try:
                data = provider.history_event(game)
                consecutive = 0
            except SportsBudgetExceeded:
                raise
            except Exception as exc:  # noqa: BLE001 - aqui solo falla la consulta de ese partido
                logger.warning(
                    "Historial %s: partido %s sin estadisticas: %s",
                    sport.value, ref, exc if isinstance(exc, SportsProviderError) else type(exc).__name__,
                )  # fmt: skip
                failed += 1
                consecutive += 1
                fails[ref] = fails.get(ref, 0) + 1
                if fails[ref] >= MAX_FAILURES:
                    data = game.data
            if data is None:
                retry = True
            elif _store(db, provider, sport, data, now):
                loaded += 1
                report.events += 1
                fails.pop(ref, None)
            elif consecutive == 0:
                failed += 1
                fails[ref] = fails.get(ref, 0) + 1
                retry = retry or fails[ref] < MAX_FAILURES
            if consecutive >= MAX_CONSECUTIVE_FAILURES and n < len(todo):
                retry = True
                break
            if n % SAVE_EVERY == 0:
                save()
    finally:
        report.errors += failed
        save()
    if retry:
        load.retry_after = now + GAMES_RETRY
    return not retry


def _load_players(
    db: Session, players: PlayerStatsProvider, load: SportsHistoryLoad, start: date, now: datetime,
    meter: _Meter, report: HistoryReport,
) -> bool:  # fmt: skip
    """El detalle de los jugadores de una liga de la NBA. Los de los ultimos dias son de la
    ingesta (`sports_players.ingest_players`). True si no quedo ninguno por pedir."""
    since = datetime.combine(start, time.min, tzinfo=UTC)
    missing = missing_players(db, load.provider, (load.provider_ref,), since, now - PLAYERS_WINDOW)
    load.loaded = max(0, (load.total or 0) - sum(len(events) for events in missing.values()))
    meter.commit()
    retry = False
    for season, events in missing.items():
        joined, _, partial = load_player_history(db, players, {season: events}, now)
        fails = dict(load.failed_games)
        waiting = 0
        for ev in partial:
            logger.warning("Historial: el partido %s de la NBA llego sin los jugadores de un equipo", ev.provider_ref)
            fails[ev.provider_ref] = fails.get(ev.provider_ref, 0) + 1
            if fails[ev.provider_ref] >= MAX_FAILURES:
                ev.players_checked_at = now
            else:
                waiting += 1
        report.errors += len(partial)
        report.players += joined
        load.loaded += len(events) - waiting
        load.failed_games = fails
        meter.commit()
        retry = retry or waiting > 0
    if retry:
        load.retry_after = now + GAMES_RETRY
    return not retry


def _run(
    db: Session, provider: LeagueHistoryProvider, loads: list[SportsHistoryLoad], days: int, now: datetime,
    players: PlayerStatsProvider | None, daily_limit: int | None, report: HistoryReport,
) -> HistoryReport:  # fmt: skip
    end = now.astimezone(UTC).date() - timedelta(days=1)
    start = end - timedelta(days=days - 1)
    meter = _Meter(db, provider, now, daily_limit)
    # El detalle de jugadores es otra API, con su propia cuota. El simulado no tiene cuota.
    counted = players is not None and hasattr(players, "limited")
    players_meter = _Meter(db, cast(LeagueHistoryProvider, players), now, daily_limit) if counted else None
    paused = False
    listings: dict[str, list[HistoryGame]] = {}
    broken: dict[str, Exception] = {}
    with meter.limited(), players_meter.limited() if players_meter else nullcontext():
        # Los marcadores de las recien encendidas, antes que las estadisticas de ninguna.
        # Un fallo de aqui lo anota la vuelta de abajo, sin volver a pedir nada.
        for load in loads:
            if load.total is not None or load.sport != Sport.football.value:
                continue
            try:
                listings[load.provider_ref] = _listing(provider, load, start, end)
                _load_scores(db, provider, load, listings[load.provider_ref], meter)
            except SportsBudgetExceeded:
                break
            except Exception as exc:  # noqa: BLE001 - una liga rara no frena las demas
                db.rollback()
                broken[load.provider_ref] = exc
        for load in loads:
            if paused:
                load.paused_at = now
                continue
            load.paused_at = None
            current = meter
            try:
                if load.provider_ref in broken:
                    raise broken[load.provider_ref]
                games = listings.pop(load.provider_ref, None)
                if games is None:
                    games = _listing(provider, load, start, end)
                done = _load_games(db, provider, load, games, now, meter, report)
                if done and players is not None and load.sport == "basketball" and load.provider_ref in NBA_REFS:
                    current = players_meter or meter
                    done = _load_players(db, players, load, start, now, current, report)
                if done:
                    load.completed_at = now
                    load.retry_after = None
                    load.failed_games = {}
                    report.completed += 1
            except SportsBudgetExceeded as exc:
                report.stopped = exc.reason
                if current.is_pause(exc):
                    load.paused_at = now
                    paused = current is meter
                elif current is meter:
                    break
            except Exception as exc:  # noqa: BLE001 - una liga rara no frena las demas ni la ingesta
                db.rollback()
                report.errors += 1
                load.retry_after = now + LEAGUE_RETRY
                logger.warning(
                    "Historial %s: la liga %s fallo; sigue en una hora: %s: %s",
                    load.sport, load.provider_ref, type(exc).__name__,
                    exc if isinstance(exc, SportsProviderError) else "",
                )  # fmt: skip
            current.commit()
    meter.commit()
    if players_meter is not None:
        players_meter.commit()
    return report


def load_pending_history(
    db: Session, provider: SportsDataProvider, sport: Sport, now: datetime, daily_limit: int,
    players: PlayerStatsProvider | None = None,
) -> HistoryReport:  # fmt: skip
    """Una parte del historial de las ligas encendidas que no lo tienen completo.

    La llama la ingesta al final de su corrida, con su candado. Un proveedor que no
    da historial por liga (Cito, el simulado) no hace nada, ni con el tope en 0.
    """
    report = HistoryReport()
    if daily_limit <= 0 or sport not in AUTO_SPORTS or not hasattr(provider, "history_listing"):
        return report
    loads = [
        load
        for load in _loads(db, provider.name, sport)
        if history_state(load, now) == "loading"
    ]
    if not loads:
        return report
    return _run(db, cast(LeagueHistoryProvider, provider), loads, HISTORY_DAYS, now, players, daily_limit, report)


def load_leagues(
    db: Session, provider: LeagueHistoryProvider, sport: Sport, days: int, now: datetime,
    players: PlayerStatsProvider | None = None,
) -> HistoryReport:  # fmt: skip
    """La misma carga, a mano y de una vez: todas las ligas encendidas, completas o no,
    sin mas tope que la reserva del dia. Quien llama tiene el candado de la ingesta."""
    if days == HISTORY_DAYS:
        loads = _loads(db, provider.name, sport)
    else:
        # Una ventana mas corta no dice si la liga esta completa: estas filas no se guardan.
        loads = [
            SportsHistoryLoad(sport=sport.value, provider=provider.name, provider_ref=ref, loaded=0, failed_games={})
            for ref in _enabled_refs(db, provider.name, sport)
        ]
    return _run(db, provider, loads, days, now, players, None, HistoryReport())
