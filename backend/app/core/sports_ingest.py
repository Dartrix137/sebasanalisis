"""Ingesta programada de deportes (Fase 6, tarea 7). La corre `scripts/run_sports_ingest.py`.

Una corrida, por deporte y solo en las ligas encendidas (`enabled`) de ese
proveedor:

1. **Calendario**: los partidos de hoy a +`fixture_days` dias (UTC), una
   consulta por dia con todas las ligas del proveedor (hasta +`NEAR_DAYS` en cada
   corrida; los de mas alla, cada `FAR_REFRESH`); se quedan los de las
   ligas encendidas, de su temporada. Crea o actualiza el partido y sus
   equipos.
2. **Resultados**: de los partidos que empezaron en las ultimas 48 horas y
   - siguen abiertos (`scheduled`, `live`) y el calendario de esta corrida no
     los trajo (los que trajo ya vienen con su estado);
   - o estan terminados y nunca se pidio su resultado (`result_checked_at`
     vacio): el calendario ve el final, pero las estadisticas solo llegan con
     el resultado, y si esa consulta falla, la corrida siguiente la repite;
   - o estan terminados sin estadisticas del partido, y la ultima consulta
     fue hace 3 horas o mas;
   - o, en el tenis, empezaron hace menos de 7 dias
     (`sports_settlement.UNFINISHED_WAIT`) y estan abiertos, suspendidos (como
     mucho cada hora, `SUSPENDED_RETRY`) o terminados sin estadisticas (cada 3
     horas): un suspendido se sigue hasta que termine, tambien despues de
     reanudarse, y un partido que termina despues de 48 horas recibe el mismo
     reintento de sus estadisticas.
   Un abierto o suspendido que el calendario de esta corrida ya trajo no se
   vuelve a pedir. **Un partido retirado o renumerado** (el tenis de Cito,
   2026-12-15): si el detalle ya no existe una hora despues del inicio, o lo
   sigue dando por jugar seis horas despues, se busca en el listado del dia
   (`_withdrawn`): con otro numero toma su resultado; si no esta, se cancela y
   la liquidacion lo devuelve. Si el numero llega con otro jugador (Cito corrige jugadores
   sin cambiar el numero), un abierto se cancela y suelta el numero
   (`_retire`); el mismo jugador con otro identificador y el mismo nombre es
   el mismo partido. Un partido de tenis que llega con otro numero y los mismos
   jugadores, a menos de un dia, es el mismo (`_same_match`): no se duplica.
   Si el detalle responde con otro numero, el partido se queda con ese
   (`_renumber`), y de dos registros del mismo partido se borra el que no
   tiene apuestas ni recomendaciones.
   - o, en cualquier deporte, siguen abiertos despues de las 48 horas: como
     mucho cada hora, hasta los 7 dias en que la liquidacion los devuelve.
   El plan del proveedor cuenta las consultas: lo demas no se vuelve a pedir.
3. **Cuotas**: de los partidos programados que empiezan en menos de 72 horas,
   como mucho cada 3 horas (`odds_checked_at`): el proveedor las actualiza cada 3
   horas. **En bloque si el proveedor puede** (2026-12-23): el futbol, el dia UTC
   entero (`DayOdds`); el baloncesto, la liga entera y cada hora (`LeagueOdds`); el
   tenis, partido por partido. **El bloque llega con retraso**: el 2026-12-23 traia
   las cuotas de cuatro horas antes en partidos cuya consulta propia ya tenia las
   nuevas. Por eso los que empiezan en menos de `NEAR_START` se piden uno por uno,
   cada hora. Un bloque se repite segun la ultima consulta del
   grupo, no segun el partido mas atrasado: los que van entrando a la ventana no lo
   disparan. Un bloque que falla no marca ningun partido; uno que no viene en un
   bloque completo queda consultado y conserva lo que tenia. Cada cuota se guarda con la hora de la casa
   (`captured_at`; el baloncesto no la trae y va la hora de la consulta). Una
   que no cambio (la misma hora o el mismo valor que la ultima guardada de esa
   casa, mercado, linea y opcion) no se repite: se marca vista en esa consulta
   (`last_seen_at`), y el analisis solo usa las de la ultima consulta del
   partido, asi una linea que la casa retiro no sigue como vigente. La ultima
   antes del inicio hace de cuota de cierre (§8.5, criterio alterno, n.º 7).

Cada paso queda anotado en `sports_sync_status` (`core/sports_sync.py`).

Idempotente: equipos por (`sport`, `provider`, `provider_ref`), ligas por
(`sport`, `provider`, `provider_ref`, `season`), partidos por (liga,
`provider_ref`) y estadisticas por (partido, equipo, periodo, dato). Dos
corridas a la vez las impide `ingest_lock`, un candado de Postgres como el de
las renovaciones.

Un error del proveedor, o un dato que la base rechaza, en una liga o en un
partido se anota y la corrida sigue con lo demas. Lo que el proveedor no manda no se escribe: nunca un cero en
lugar de un dato que falta.
"""

from __future__ import annotations

import logging
import unicodedata
import uuid
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import ColumnElement, Engine, and_, exists, inspect, or_, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, aliased

from app.core import sports_sync
from app.core.renewals import advisory_lock
from app.core.sports_catalog import in_catalog, suspended_by_admin
from app.core.sports_players import roster
from app.core.sports_settlement import RESUMES_AFTER_SUSPENSION, UNFINISHED_WAIT
from app.engine.sports.markets import Period, Sport, is_player_market
from app.models import (
    SportsBet,
    SportsCompetition,
    SportsEvent,
    SportsEventStat,
    SportsOdds,
    SportsParlayLeg,
    SportsParticipant,
    SportsRecommendation,
)
from app.sports_data.apisports_nba import player_key
from app.sports_data.base import (
    DayOdds,
    EventData,
    FirstHalfFouls,
    LeagueOdds,
    ListedMatch,
    MatchListing,
    OddsData,
    SportsDataProvider,
    SportsEventGone,
    SportsProviderError,
)

logger = logging.getLogger("app.sports_ingest")

#: Distinto del de las renovaciones y del de la liquidacion.
INGEST_LOCK_KEY = 6_006_202_612

FIXTURE_DAYS = 7
#: Hasta este dia el calendario se pide en cada corrida; los siguientes, cada `FAR_REFRESH`.
NEAR_DAYS = 3
FAR_REFRESH = timedelta(hours=6)
RESULTS_WINDOW = timedelta(hours=48)
#: Que datos se guardan de un partido terminado. 1 (2026-12-24): ademas, los tiros, los
#: tiros a puerta y las rojas del futbol, y los cuartos del baloncesto. Al guardar un
#: dato nuevo se sube, y una migracion reabre las cargas de `sports_history_loads`: el
#: historial de futbol y baloncesto se completa solo.
STATS_VERSION = 1
#: Decidido por el usuario el 2026-12-14 (antes, 24). No puede pasar de los dias del
#: calendario (`FIXTURE_DAYS`): mas alla no hay partidos guardados.
ODDS_WINDOW = timedelta(hours=72)
OPEN_STATUSES = frozenset({"scheduled", "live"})
#: El mismo partido de tenis con otro numero (`_same_match`): a menos de esto.
SAME_MATCH_WINDOW = timedelta(days=1)
#: Un partido de tenis en estos estados se cancela si su numero llega con otros
#: jugadores (`_retire`); uno cerrado nunca se pisa.
REPLACEABLE = OPEN_STATUSES | {"suspended", "postponed"}
#: Cada cuanto se reintenta el resultado de un terminado sin estadisticas.
RESULT_RETRY = timedelta(hours=3)
#: Cada cuanto se vuelve a pedir un partido suspendido, o uno abierto despues de
#: las 48 horas.
SUSPENDED_RETRY = timedelta(hours=1)
#: Cada cuanto se piden las cuotas de un partido.
ODDS_REFRESH = timedelta(hours=3)
#: Las de una liga entera cuestan una consulta, y la NBA las publica el mismo dia.
LEAGUE_ODDS_REFRESH = timedelta(hours=1)
#: A menos de esto del inicio, un partido se pide solo y no en bloque, que llega con retraso.
NEAR_START = timedelta(hours=3)
NEAR_ODDS_REFRESH = timedelta(hours=1)
#: Un abierto cuyo detalle el proveedor ya no tiene se resuelve una hora despues
#: de su inicio (antes puede ser un tropiezo del proveedor).
GONE_GRACE = timedelta(hours=1)
#: Un partido que el detalle sigue dando por jugar tantas horas despues de su
#: inicio se busca en el listado del dia: puede que el proveedor lo haya retirado.
STALE_AFTER = timedelta(hours=6)
#: Las faltas del primer tiempo se leen con el segundo en juego (`_step_first_half_fouls`),
#: contado desde el inicio. Cada partido, una vez (el job corre cada 15 minutos); con algo
#: pendiente de ellas, en cada corrida mientras se este jugando.
FIRST_HALF_ONCE = (timedelta(minutes=75), timedelta(minutes=95))
FIRST_HALF_PENDING = (timedelta(minutes=55), timedelta(minutes=180))
#: Lo que se captura en cada paso sin tumbar la corrida.


class IngestMismatch(SportsProviderError):
    """El proveedor mando un partido guardado con otros participantes: no se pisa."""


_RECOVERABLE = (SportsProviderError, SQLAlchemyError)


@dataclass
class IngestReport:
    competitions: int = 0
    events: int = 0
    results: int = 0
    odds: int = 0
    errors: int = 0


@contextmanager
def ingest_lock(engine: Engine) -> Iterator[bool]:
    """Candado de la ingesta. Entrega False si otra corrida lo tiene."""
    with advisory_lock(engine, INGEST_LOCK_KEY) as acquired:
        yield acquired


def sync_competitions(db: Session, provider: SportsDataProvider, sport: Sport) -> int:
    """Trae las ligas del proveedor. Las nuevas entran apagadas: las elige el admin.

    Salvo una temporada nueva de una liga ya elegida (alguna de sus temporadas
    esta encendida): entra encendida, para que el cambio de temporada no la
    deje sin ingesta (decision del usuario del 2026-12-09). La vieja no se
    apaga sola, porque puede tener partidos pendientes; apagarla, cuando
    termine, ahorra una consulta por corrida.

    Y salvo las del catalogo de fabrica (`core/sports_catalog.py`), que entran
    encendidas si ningun administrador las apago.
    """
    created = 0
    for c in provider.competitions(sport):
        same_league = (
            SportsCompetition.sport == sport.value,
            SportsCompetition.provider == provider.name,
            SportsCompetition.provider_ref == c.provider_ref,
        )
        exists = db.execute(
            select(SportsCompetition.id).where(*same_league, SportsCompetition.season == c.season)
        ).first()
        if exists is not None:
            # La cobertura del proveedor cambia: se actualiza.
            db.execute(
                update(SportsCompetition)
                .where(SportsCompetition.id == exists[0])
                .values(has_statistics=c.has_statistics, **({"image_url": c.image_url} if c.image_url else {}))
            )
            continue
        chosen = (
            db.execute(select(SportsCompetition.season).where(*same_league, SportsCompetition.enabled.is_(True)))
            .scalars()
            .first()
        )
        stock = (
            chosen is None
            and in_catalog(provider.name, sport.value, c.provider_ref)
            and not suspended_by_admin(db, provider.name, sport.value, c.provider_ref)
        )
        db.add(
            SportsCompetition(
                sport=sport.value,
                provider=provider.name,
                provider_ref=c.provider_ref,
                name=c.name,
                country=c.country,
                season=c.season,
                enabled=chosen is not None or stock,
                has_statistics=c.has_statistics,
                image_url=c.image_url,
            )
        )
        created += 1
        if chosen is not None:
            logger.info(
                "Ingesta %s: la liga %s (%s) tiene temporada nueva %s y entra encendida, como la %s",
                sport.value,
                c.provider_ref,
                c.name,
                c.season,
                chosen,
            )
    db.commit()
    return created


def _participant(
    db: Session, sport: str, provider: str, ref: str, name: str, image_url: str | None = None
) -> SportsParticipant:
    found = db.execute(
        select(SportsParticipant).where(
            SportsParticipant.sport == sport,
            SportsParticipant.provider == provider,
            SportsParticipant.provider_ref == ref,
        )
    ).scalar_one_or_none()
    if found is None:
        kind = "player" if sport == Sport.tennis.value else "team"
        found = SportsParticipant(sport=sport, provider=provider, provider_ref=ref, name=name, kind=kind)
        db.add(found)
        db.flush()
    elif name and found.name != name:
        found.name = name
    # Uno que no viene no borra el que habia.
    if image_url is not None and found.image_url != image_url:
        found.image_url = image_url
    return found


#: Lo de `periods_json` que va por lados: [local, visitante], o una lista de esos pares.
_BY_SIDE = frozenset({"sets", "quarters", "halves", "over_time"})


def _flipped(value: object) -> object:
    if not isinstance(value, list):
        return value
    if any(isinstance(v, list) for v in value):
        return [_flipped(v) for v in value]
    return list(reversed(value))


def _swapped(data: EventData) -> EventData:
    """El mismo partido con local y visitante al reves: equipos, marcador, sets y estadisticas."""
    periods = data.periods_json
    if periods is not None:
        periods = {k: _flipped(v) if k in _BY_SIDE else v for k, v in periods.items()}
    flip = {"home": "away", "away": "home"}
    return replace(
        data,
        home_ref=data.away_ref, home_name=data.away_name, away_ref=data.home_ref, away_name=data.home_name,
        home_score=data.away_score, away_score=data.home_score, periods_json=periods,
        home_rank=data.away_rank, away_rank=data.home_rank,
        home_image_url=data.away_image_url, away_image_url=data.home_image_url,
        stats=tuple(replace(s, side=flip[s.side]) for s in data.stats),
    )  # fmt: skip


def _name_key(name: str) -> str:
    """El nombre sin tildes, mayusculas ni espacios de mas."""
    plain = "".join(c for c in unicodedata.normalize("NFKD", name) if not unicodedata.combining(c))
    return " ".join(plain.casefold().split())


def _same(participant: SportsParticipant, ref: str, name: str, by_name: bool) -> bool:
    if participant.provider_ref == ref:
        return True
    return by_name and _name_key(participant.name) == _name_key(name)


def _aligned(db: Session, event: SportsEvent, data: EventData, by_name: bool = False) -> EventData:
    """Los datos con el local y el visitante que ya tiene el partido guardado.

    Un proveedor puede mandar el resultado con los jugadores en otro orden que
    el calendario (el de tenis pone primero al ganador): las cuotas, las
    recomendaciones y las apuestas ya estan anotadas con los lados del partido,
    asi que el resultado se da vuelta. Con otros equipos, es otro partido: error.
    Con `by_name` (el tenis: Cito cambia el identificador de algunos jugadores,
    visto el 2026-12-15), un jugador con otro identificador y el mismo nombre
    es el mismo.
    """
    home = db.get(SportsParticipant, event.home_id)
    away = db.get(SportsParticipant, event.away_id)
    if home is None or away is None:
        return data
    if _same(home, data.home_ref, data.home_name, by_name) and _same(away, data.away_ref, data.away_name, by_name):
        return data
    if _same(away, data.home_ref, data.home_name, by_name) and _same(home, data.away_ref, data.away_name, by_name):
        return _swapped(data)
    raise IngestMismatch(f"el partido {event.provider_ref} llego con otros participantes")


def _has_dependents(db: Session, event: SportsEvent) -> bool:
    """Si tiene apuestas, selecciones de una combinada o recomendaciones: no se borra."""
    return bool(
        db.execute(select(exists().where(SportsBet.event_id == event.id))).scalar()
        or db.execute(select(exists().where(SportsParlayLeg.event_id == event.id))).scalar()
        or db.execute(select(exists().where(SportsRecommendation.event_id == event.id))).scalar()
    )


def _renumber(db: Session, competition: SportsCompetition, event: SportsEvent, ref: str) -> SportsEvent | None:
    """El proveedor respondio el detalle de `event` con otro numero, `ref`.

    Cito responde un numero alternativo (`m_4921591`) con el principal
    (`m_2026_4921591`), visto el 2026-12-15. Es el mismo partido, asi que se
    queda con el principal y devuelve el registro que lo lleva. Si ya habia
    otro registro con ese numero (el mismo partido guardado dos veces), se
    borra el que no tiene apuestas ni recomendaciones (sus cuotas y
    estadisticas se van con el). Si los dos tienen, se quedan los dos y
    devuelve None: cada uno se cierra con el resultado.

    Solo el tenis: en los otros deportes el numero no cambia, y se escribe el
    resultado en el partido que se pidio, como antes.
    """
    if competition.sport != Sport.tennis.value:
        return None
    old = event.provider_ref
    other = db.execute(
        select(SportsEvent).where(SportsEvent.competition_id == competition.id, SportsEvent.provider_ref == ref)
    ).scalar_one_or_none()
    if other is not None and other.id != event.id:
        if _has_dependents(db, other):
            if _has_dependents(db, event):
                logger.warning("Ingesta: los partidos %s y %s son el mismo y los dos tienen apuestas", old, ref)
                return None
            db.delete(event)
            db.flush()
            logger.info("Ingesta: el partido %s era el %s: se borra el repetido", old, ref)
            return other
        db.delete(other)
        db.flush()
    event.provider_ref = ref
    db.flush()
    logger.info("Ingesta: el partido %s ahora lleva el numero %s", old, ref)
    return event


def _same_match(db: Session, competition: SportsCompetition, data: EventData) -> SportsEvent | None:
    """El partido de tenis ya guardado con otro numero: los mismos dos jugadores (por
    identificador o por nombre), en la misma gira y a menos de un dia. Uno cancelado
    no cuenta (los jugadores pueden volver a cruzarse si el proveedor lo repone)."""
    candidates = db.execute(
        select(SportsEvent).where(
            SportsEvent.competition_id == competition.id,
            SportsEvent.starts_at >= data.starts_at - SAME_MATCH_WINDOW,
            SportsEvent.starts_at <= data.starts_at + SAME_MATCH_WINDOW,
            SportsEvent.status != "cancelled",
            SportsEvent.provider_ref != data.provider_ref,
        )
    ).scalars()
    for candidate in candidates:
        try:
            _aligned(db, candidate, data, by_name=True)
        except IngestMismatch:
            continue
        return candidate
    return None


def _retire(db: Session, event: SportsEvent) -> None:
    """Un partido de tenis abierto cuyo numero el proveedor le dio a otros jugadores.

    Cito corrige un jugador sin cambiar el numero del partido (Cengiz-Kladivova
    paso a Cengiz-Kucmova, 2026-12-14). El partido que teniamos no se juega:
    queda `cancelled` (la liquidacion lo devuelve, como hacen las casas cuando
    cambia un jugador) y suelta el numero, para guardar el corregido aparte.
    """
    ref = event.provider_ref
    event.status = "cancelled"
    event.provider_ref = f"{ref[:70]}~{event.id.hex[:8]}"
    db.flush()
    logger.info("Ingesta: el partido %s ahora tiene otros jugadores: el nuestro se cancela", ref)


def _withdrawn(
    db: Session,
    provider: SportsDataProvider,
    competition: SportsCompetition,
    event: SportsEvent,
    listings: dict[date, list[ListedMatch]],
) -> bool:
    """Un partido que el proveedor retiro o renumero (el tenis de Cito). Devuelve si lo resolvio.

    Se mira el listado del dia del partido, y el de antes y el de despues (el dia
    del proveedor puede no ser el UTC):

    - si esta el mismo partido (los mismos dos jugadores) con otro numero, el
      nuestro toma su resultado y conserva su numero: las apuestas y las
      recomendaciones apuntan a el;
    - si no esta ni el nuestro ni otro con los mismos jugadores, no se juega
      (cambio un jugador, por ejemplo): queda `cancelled`, y la liquidacion lo
      devuelve, como hacen las casas;
    - si el nuestro sigue en el listado, no se toca (un partido demorado).

    Sin el listado completo no se decide nada: el error sube y la corrida sigue.
    `listings` guarda los listados de la corrida: cada dia se pide una vez.
    """
    if not isinstance(provider, MatchListing):
        return False
    home = db.get(SportsParticipant, event.home_id)
    away = db.get(SportsParticipant, event.away_id)
    if home is None or away is None:
        return False
    day = event.starts_at.astimezone(UTC).date()
    listed: list[ListedMatch] = []
    for offset in (-1, 0, 1):
        other = day + timedelta(days=offset)
        if other not in listings:
            listings[other] = provider.listing(other)
        listed += listings[other]
    if any(m.ref == event.provider_ref for m in listed):
        return False
    players = {home.provider_ref, away.provider_ref}
    same = next((m for m in listed if {m.home_ref, m.away_ref} == players), None)
    if same is not None:
        data = provider.result(same.ref)
        _upsert_event(db, competition, provider.name, replace(data, provider_ref=event.provider_ref))
        logger.info("Ingesta: el partido %s ahora es el %s del proveedor", event.provider_ref, same.ref)
    else:
        event.status = "cancelled"
        logger.info("Ingesta: el partido %s lo retiro el proveedor: se cancela", event.provider_ref)
    return True


def _upsert_event(
    db: Session, competition: SportsCompetition, provider: str, data: EventData
) -> SportsEvent:
    """Crea o actualiza el partido, sus equipos y sus estadisticas."""
    event = db.execute(
        select(SportsEvent).where(
            SportsEvent.competition_id == competition.id,
            SportsEvent.provider_ref == data.provider_ref,
        )
    ).scalar_one_or_none()
    tennis = competition.sport == Sport.tennis.value
    if event is None and tennis:
        event = _same_match(db, competition, data)
        if event is not None:
            logger.info("Ingesta: el partido %s ahora lleva el numero %s", event.provider_ref, data.provider_ref)
            event.provider_ref = data.provider_ref
    if event is not None:
        try:
            data = _aligned(db, event, data, by_name=tennis)
        except IngestMismatch:
            if not tennis or event.status not in REPLACEABLE:
                raise
            _retire(db, event)
            event = None
    home = _participant(db, competition.sport, provider, data.home_ref, data.home_name, data.home_image_url)
    away = _participant(db, competition.sport, provider, data.away_ref, data.away_name, data.away_image_url)
    if event is None:
        event = SportsEvent(competition_id=competition.id, provider_ref=data.provider_ref)
        db.add(event)
    event.starts_at = data.starts_at
    event.status = data.status
    event.home_id = home.id
    event.away_id = away.id
    event.referee_name = data.referee_name
    event.surface = data.surface
    event.best_of = data.best_of
    # Lo trae el calendario; el resultado sin el no lo borra.
    if data.tournament is not None:
        event.tournament = data.tournament
    event.home_score = data.home_score
    event.away_score = data.away_score
    event.periods_json = data.periods_json
    # El ranking solo llega con el resultado: una actualizacion sin el no lo borra.
    if data.home_rank is not None:
        event.home_rank = data.home_rank
    if data.away_rank is not None:
        event.away_rank = data.away_rank
    db.flush()

    sides = {"home": home.id, "away": away.id}
    # De una vez: son hasta 26 datos por partido, y el historial guarda miles de partidos.
    saved = (
        {
            (row.participant_id, row.period, row.stat): row
            for row in db.execute(select(SportsEventStat).where(SportsEventStat.event_id == event.id)).scalars()
        }
        if data.stats
        else {}
    )
    for s in data.stats:
        stat = saved.get((sides[s.side], s.period.value, s.stat))
        if stat is None:
            stat = SportsEventStat(
                event_id=event.id, participant_id=sides[s.side], period=s.period.value, stat=s.stat, value=s.value
            )
            db.add(stat)
            saved[(stat.participant_id, stat.period, stat.stat)] = stat
        else:
            stat.value = s.value
    return event


#: Decimales de una cuota en la base (`Numeric(8, 3)`).
_ODDS_QUANTUM = Decimal("0.001")


def _ingest_odds(db: Session, event: SportsEvent, odds: Sequence[OddsData], now: datetime) -> int:
    """Guarda las cuotas que trajo una consulta para el partido. Devuelve las nuevas."""
    # La ultima cuota guardada de cada (mercado, periodo, set, linea, opcion, casa, jugador).
    latest: dict[tuple[object, ...], SportsOdds] = {}
    for row in db.execute(
        select(SportsOdds).where(SportsOdds.event_id == event.id).order_by(SportsOdds.captured_at)
    ).scalars():
        latest[(row.market_key, row.period, row.set_number, row.line, row.selection, row.bookmaker, row.player_id)] = row
    had_odds = bool(latest)
    added = 0
    players: dict[str, uuid.UUID] | None = None
    for o in sorted(odds, key=lambda o: o.captured_at):
        player_id: uuid.UUID | None = None
        if is_player_market(o.market_key):
            # La cuota llega con el nombre: se une con un jugador de los dos equipos.
            if players is None:
                players = roster(db, event)
            player_id = players.get(player_key(o.player_name or ""))
            if player_id is None:
                continue
        key = (o.market_key, o.period.value, o.set_number, o.line, o.selection, o.bookmaker, player_id)
        last = latest.get(key)
        stored = o.odds.quantize(_ODDS_QUANTUM, rounding=ROUND_HALF_UP)
        # Ni la misma hora ni el mismo valor que la ultima: el baloncesto no trae
        # la hora de la casa, y cada consulta repetiria todas sus cuotas. La
        # ultima queda marcada como vista en esta consulta: sigue vigente.
        if last is not None and (o.captured_at <= last.captured_at or stored == last.odds):
            last.last_seen_at = now
            continue
        row = SportsOdds(
            event_id=event.id,
            market_key=o.market_key,
            period=o.period.value,
            set_number=o.set_number,
            line=o.line,
            selection=o.selection,
            bookmaker=o.bookmaker,
            odds=o.odds,
            captured_at=o.captured_at,
            last_seen_at=now,
            player_id=player_id,
        )
        db.add(row)
        latest[key] = row
        added += 1
    if added and not had_odds:
        event.first_odds_at = now
    return added


def _error(exc: Exception) -> str:
    """El error para el registro: los del proveedor son mensajes nuestros; uno de la
    base puede llevar datos, y va solo su tipo."""
    return str(exc) if isinstance(exc, SportsProviderError) else type(exc).__name__


def _store_odds(
    db: Session, sport: Sport, event: SportsEvent, odds: Sequence[OddsData], now: datetime, report: IngestReport
) -> str | None:
    """Guarda lo que trajo una consulta y marca el partido. Devuelve el error, si hubo."""
    ref = event.provider_ref
    try:
        report.odds += _ingest_odds(db, event, odds, now)
        event.odds_checked_at = now
        db.commit()
    except _RECOVERABLE as exc:
        db.rollback()
        report.errors += 1
        logger.warning("Ingesta %s: partido %s sin cuotas: %s", sport.value, ref, type(exc).__name__)
        return _error(exc)
    return None


def _fetch_odds(
    db: Session, provider: SportsDataProvider, sport: Sport, event: SportsEvent, now: datetime, report: IngestReport
) -> tuple[bool, str | None]:
    """Pide y guarda las cuotas de un partido. Devuelve si el proveedor respondio, y el error."""
    try:
        odds = provider.odds(event.provider_ref)
    except SportsProviderError as exc:
        report.errors += 1
        logger.warning("Ingesta %s: partido %s sin cuotas: %s", sport.value, event.provider_ref, exc)
        return False, _error(exc)
    return True, _store_odds(db, sport, event, odds, now, report)


def refresh_event_odds(
    db: Session, provider: SportsDataProvider, sport: Sport, event: SportsEvent, now: datetime
) -> bool:
    """Vuelve a pedir las cuotas de un partido. Devuelve si quedaron guardadas."""
    answered, error = _fetch_odds(db, provider, sport, event, now, IngestReport())
    return answered and error is None


def _step_odds(
    db: Session,
    provider: SportsDataProvider,
    sport: Sport,
    competitions: dict[uuid.UUID, SportsCompetition],
    now: datetime,
    report: IngestReport,
) -> tuple[int, str | None]:
    """Las cuotas. Devuelve cuantas consultas salieron bien y el ultimo error."""
    until = now + ODDS_WINDOW
    if isinstance(provider, DayOdds):
        # El ultimo dia, entero: la consulta lo trae completo.
        until = datetime.combine(until.astimezone(UTC).date() + timedelta(days=1), time.min, tzinfo=UTC)
    upcoming = (
        db.execute(
            select(SportsEvent)
            .where(
                SportsEvent.competition_id.in_(competitions),
                SportsEvent.status == "scheduled",
                SportsEvent.starts_at > now,
                SportsEvent.starts_at < until,
            )
            .order_by(SportsEvent.starts_at, SportsEvent.id)
        )
        .scalars()
        .all()
    )
    ok = 0
    error: str | None = None

    def due(checked: Sequence[datetime | None], refresh: timedelta) -> bool:
        # Manda la consulta mas vieja: la revision del dia pide sola su vigente en cada
        # corrida, y con la mas nueva el bloque de los demas no se volveria a pedir.
        times = [c for c in checked if c is not None]
        return not times or min(times) <= now - refresh

    in_block = isinstance(provider, DayOdds | LeagueOdds)
    alone = [e for e in upcoming if not in_block or e.starts_at <= now + NEAR_START]
    for event in alone:
        if not due([event.odds_checked_at], NEAR_ODDS_REFRESH if in_block else ODDS_REFRESH):
            continue
        answered, failure = _fetch_odds(db, provider, sport, event, now, report)
        ok += answered
        error = failure or error
    if not isinstance(provider, DayOdds | LeagueOdds):
        return ok, error

    groups: dict[date | uuid.UUID, list[SportsEvent]] = {}
    for event in upcoming:
        if event.starts_at <= now + NEAR_START:
            continue
        by_day = isinstance(provider, DayOdds)
        groups.setdefault(event.starts_at.astimezone(UTC).date() if by_day else event.competition_id, []).append(event)
    for group, events in groups.items():
        refresh = ODDS_REFRESH if isinstance(provider, DayOdds) else LEAGUE_ODDS_REFRESH
        if not due([e.odds_checked_at for e in events], refresh):
            continue
        refs = {e.provider_ref for e in events}
        try:
            if isinstance(provider, DayOdds):
                assert isinstance(group, date)
                block = provider.odds_for_day(group, refs)
            else:
                assert isinstance(group, uuid.UUID)
                league = competitions[group]
                block = provider.odds_for_league(league.provider_ref, league.season, refs)
        except SportsProviderError as exc:
            report.errors += 1
            error = _error(exc)
            logger.warning("Ingesta %s: bloque de cuotas %s sin traer: %s", sport.value, group, exc)
            continue
        ok += 1
        for event in events:
            error = _store_odds(db, sport, event, block.get(event.provider_ref, []), now, report) or error
    return ok, error


def _step_first_half_fouls(
    db: Session,
    provider: FirstHalfFouls,
    enabled: dict[uuid.UUID, SportsCompetition],
    switched_off: dict[uuid.UUID, SportsCompetition],
    now: datetime,
    report: IngestReport,
) -> str | None:
    """Guarda las faltas del primer tiempo de los partidos en juego. Devuelve el ultimo error.

    El proveedor a veces ya no las manda con el resultado, y sin ellas la apuesta se
    devuelve a los 7 dias. Si el resultado las trae, ese es el que queda."""
    half = Period.first_half.value

    def waiting(row: type[SportsBet] | type[SportsParlayLeg] | type[SportsRecommendation]) -> ColumnElement[bool]:
        status = row.settlement if row is SportsRecommendation else row.status
        return exists().where(
            row.event_id == SportsEvent.id, row.market_key == "football.fouls", row.period == half, status == "pending"
        )

    def started(window: tuple[timedelta, timedelta]) -> ColumnElement[bool]:
        return and_(SportsEvent.starts_at <= now - window[0], SportsEvent.starts_at > now - window[1])

    with_stats = [c.id for c in enabled.values() if c.has_statistics is not False]
    pending = waiting(SportsBet) | waiting(SportsParlayLeg) | waiting(SportsRecommendation)
    home, away = aliased(SportsParticipant), aliased(SportsParticipant)
    rows = db.execute(
        select(SportsEvent, home.provider_ref, away.provider_ref)
        .join(home, home.id == SportsEvent.home_id)
        .join(away, away.id == SportsEvent.away_id)
        .where(
            SportsEvent.status.in_(OPEN_STATUSES),
            ~exists().where(
                SportsEventStat.event_id == SportsEvent.id, SportsEventStat.period == half, SportsEventStat.stat == "fouls"
            ),
            or_(
                and_(SportsEvent.competition_id.in_(with_stats), started(FIRST_HALF_ONCE)),
                and_(SportsEvent.competition_id.in_([*enabled, *switched_off]), started(FIRST_HALF_PENDING), pending),
            ),
        )
        .order_by(SportsEvent.starts_at, SportsEvent.id)
    ).all()
    error = None
    for event, home_ref, away_ref in rows:
        sides = {"home": event.home_id, "away": event.away_id}
        ref = event.provider_ref
        try:
            for s in provider.first_half_fouls(ref, home_ref, away_ref):
                db.add(
                    SportsEventStat(
                        event_id=event.id, participant_id=sides[s.side], period=s.period.value, stat=s.stat, value=s.value
                    )
                )
            db.commit()
        except _RECOVERABLE as exc:
            db.rollback()
            report.errors += 1
            error = _error(exc)
            logger.warning("Ingesta: partido %s sin las faltas del primer tiempo: %s", ref, type(exc).__name__)
    return error


def ingest(
    db: Session,
    provider: SportsDataProvider,
    sport: Sport,
    now: datetime,
    fixture_days: int = FIXTURE_DAYS,
) -> IngestReport:
    """Una corrida de la ingesta de un deporte. Quien llama tiene el candado."""
    report = IngestReport()
    competitions = (
        db.execute(
            select(SportsCompetition).where(
                SportsCompetition.sport == sport.value,
                SportsCompetition.provider == provider.name,
                SportsCompetition.enabled.is_(True),
            )
        )
        .scalars()
        .all()
    )
    by_id = {c.id: c for c in competitions}
    # Las ligas apagadas del proveedor: de ellas solo se piden los resultados de
    # lo que quedo pendiente (una recomendacion o una apuesta), para que suspender
    # una liga desde el admin no las deje sin liquidar.
    switched_off = {
        c.id: c
        for c in db.execute(
            select(SportsCompetition).where(
                SportsCompetition.sport == sport.value,
                SportsCompetition.provider == provider.name,
                SportsCompetition.enabled.is_(False),
            )
        ).scalars()
    }
    report.competitions = len(competitions)
    listed_now: set[object] = set()

    counted = getattr(provider, "requests_made", None)

    def note(kind: str, ok: int, error: str | None) -> None:
        """Anota el paso, con las consultas que hizo desde el anterior."""
        nonlocal counted
        made = getattr(provider, "requests_made", None)
        spent = None if made is None or counted is None else made - counted
        counted = made
        sports_sync.record(db, provider.name, sport.value, kind, now, ok=ok, error=error, requests=spent)

    # 1. Calendario: una consulta por dia con todas las ligas, y se quedan las
    # encendidas de su temporada. Un partido que la base rechaza no tumba el dia.
    by_ref = {(c.provider_ref, c.season): c for c in competitions}
    far = sports_sync.get(db, provider.name, sport.value, sports_sync.FIXTURES_FAR)
    far_due = far is None or far.last_success_at is None or far.last_success_at <= now - FAR_REFRESH
    last_offset = fixture_days if far_due else min(fixture_days, NEAR_DAYS)
    days_ok, days_error = 0, None
    for offset in range(last_offset + 1) if by_ref else ():
        if offset == NEAR_DAYS + 1:
            note(sports_sync.FIXTURES, days_ok, days_error)
            days_ok, days_error = 0, None
        day = (now + timedelta(days=offset)).date()
        try:
            listed = provider.fixtures(day)
            days_ok += 1
        except SportsProviderError as exc:
            report.errors += 1
            days_error = _error(exc)
            logger.warning("Ingesta %s: dia %s sin calendario: %s", sport.value, day.isoformat(), exc)
            continue
        for data in listed:
            competition = by_ref.get((data.competition_ref, data.season))
            if competition is None:
                continue
            try:
                event = _upsert_event(db, competition, provider.name, data)
                db.commit()
            except _RECOVERABLE as exc:
                db.rollback()
                report.errors += 1
                logger.warning(
                    "Ingesta %s: partido %s rechazado (la base o un dato que no cuadra): %s",
                    sport.value,
                    data.provider_ref,
                    type(exc).__name__,
                )
                continue
            listed_now.add(event.id)
            report.events += 1
    if last_offset <= NEAR_DAYS:
        note(sports_sync.FIXTURES, days_ok, days_error)
    else:
        # Los lejanos cuentan como traidos solo si estan todos: si falta uno, la
        # corrida siguiente los repite.
        note(sports_sync.FIXTURES_FAR, 0 if days_error else days_ok, days_error)

    # 2. Resultados.
    if by_id or switched_off:
        has_full_stats = exists().where(
            SportsEventStat.event_id == SportsEvent.id, SportsEventStat.period == "full"
        )
        has_pending = (
            exists().where(SportsBet.event_id == SportsEvent.id, SportsBet.status == "pending")
            | exists().where(SportsRecommendation.event_id == SportsEvent.id, SportsRecommendation.settlement == "pending")
            | exists().where(SportsParlayLeg.event_id == SportsEvent.id, SportsParlayLeg.status == "pending")
        )
        # El proveedor dice que no las trae: se piden una vez, al terminar, y no se insiste.
        without_stats = [c.id for c in (*by_id.values(), *switched_off.values()) if c.has_statistics is False]
        finished_to_check = (SportsEvent.status == "finished") & (
            SportsEvent.result_checked_at.is_(None)
            | (
                ~has_full_stats
                & SportsEvent.competition_id.not_in(without_stats)
                & (SportsEvent.result_checked_at <= now - RESULT_RETRY)
            )
        )
        recent = (SportsEvent.starts_at >= now - RESULTS_WINDOW) & (
            SportsEvent.status.in_(OPEN_STATUSES) | finished_to_check
        )
        # Abierto despues de las 48 horas, en cualquier deporte: se sigue pidiendo,
        # como mucho cada hora, hasta los 7 dias en que la liquidacion lo devuelve.
        recent = recent | (
            (SportsEvent.starts_at > now - UNFINISHED_WAIT)
            & SportsEvent.status.in_(OPEN_STATUSES)
            & (SportsEvent.result_checked_at.is_(None) | (SportsEvent.result_checked_at <= now - SUSPENDED_RETRY))
        )
        if sport.value in RESUMES_AFTER_SUSPENSION:
            # Un suspendido que se reanuda vuelve como abierto, y puede terminar
            # despues de 48 horas: se sigue igual hasta los 7 dias.
            suspended_to_check = (SportsEvent.status == "suspended") & (
                SportsEvent.result_checked_at.is_(None) | (SportsEvent.result_checked_at <= now - SUSPENDED_RETRY)
            )
            recent = recent | (
                (SportsEvent.starts_at > now - UNFINISHED_WAIT)
                & (SportsEvent.status.in_(OPEN_STATUSES) | suspended_to_check | finished_to_check)
            )
        pending = (
            db.execute(
                select(SportsEvent).where(
                    SportsEvent.competition_id.in_(by_id)
                    | (SportsEvent.competition_id.in_(switched_off) & has_pending),
                    SportsEvent.starts_at <= now,
                    recent,
                ).order_by(SportsEvent.starts_at, SportsEvent.id)
            )
            .scalars()
            .all()
        )
        listings: dict[date, list[ListedMatch]] = {}
        results_error = None
        for event in pending:
            # Un duplicado que se borro en esta corrida (`_renumber`).
            if inspect(event).was_deleted:
                continue
            if event.status in OPEN_STATUSES | {"suspended"} and event.id in listed_now:
                continue
            try:
                competition = by_id.get(event.competition_id) or switched_off[event.competition_id]
                target = event
                try:
                    data = provider.result(event.provider_ref)
                except SportsEventGone:
                    if event.status not in OPEN_STATUSES or event.starts_at > now - GONE_GRACE:
                        raise
                    if not _withdrawn(db, provider, competition, event, listings):
                        raise
                else:
                    if data.provider_ref != event.provider_ref:
                        kept = _renumber(db, competition, event, data.provider_ref)
                        if kept is None:
                            data = replace(data, provider_ref=event.provider_ref)
                        else:
                            target = kept
                    stale = data.status == "scheduled" and target.starts_at <= now - STALE_AFTER
                    if not (stale and _withdrawn(db, provider, competition, target, listings)):
                        _upsert_event(db, competition, provider.name, data)
                target.result_checked_at = now
                target.stats_version = STATS_VERSION
                db.commit()
                report.results += 1
            except _RECOVERABLE as exc:
                db.rollback()
                report.errors += 1
                results_error = _error(exc)
                logger.warning(
                    "Ingesta %s: partido %s sin resultado: %s", sport.value, event.provider_ref, type(exc).__name__
                )
        if sport is Sport.football and isinstance(provider, FirstHalfFouls):
            results_error = _step_first_half_fouls(db, provider, by_id, switched_off, now, report) or results_error
        note(sports_sync.RESULTS, report.results, results_error)

    # 3. Cuotas.
    if by_id:
        note(sports_sync.ODDS, *_step_odds(db, provider, sport, by_id, now, report))
    return report
