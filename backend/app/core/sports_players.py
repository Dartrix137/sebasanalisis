"""El detalle de los jugadores de la NBA en la base (pedido del usuario el 2026-12-11).

Los partidos, los resultados y las cuotas de la NBA llegan de API-Basketball;
el detalle de cada jugador (minutos, puntos, rebotes y asistencias), de API-NBA
(`sports_data/apisports_nba.py`). Este modulo los une:

- `ingest_players`: tras cada partido terminado de la NBA, pide su detalle y lo
  guarda (`sports_player_stats`). Si todavia no esta, lo vuelve a pedir cada
  hora hasta 7 dias despues del inicio.
- `roster`: los jugadores que jugaron hace poco en alguno de los dos equipos de
  un partido, por su nombre normalizado. Es como la ingesta une una cuota de
  jugador, que llega con el nombre, con el jugador. Un nombre que no esta, o
  que esta dos veces, no se une: la cuota no se guarda.
- `player_games`: el historial que ve el modelo de los mercados de jugador.
- `missing_players` y `load_player_history`: el detalle de los partidos del
  historial que no lo tienen (`core/sports_history.py`).

**La NBA y la NBA Cup son una sola familia** (`NBA_REFS`): API-Basketball pone
los partidos de eliminacion de la copa en otra liga (la 422; los de la NBA son
la 12) y no los repite en la de la NBA (comprobado con la llave el
2026-12-11). Son los mismos equipos y jugadores, asi que cada una usa el
historial de las dos, en todos los mercados (`history_refs`).
"""

from __future__ import annotations

import logging
import uuid
from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta

from sqlalchemy import ColumnElement, Double, Text, cast, exists, or_, select
from sqlalchemy.orm import Session

from app.engine.sports.models.basketball_players import PlayerGame
from app.engine.sports.periods import COMPLETE_TEAM_MINUTES, TEAM_BOX_STATS, team_box
from app.models import (
    SportsBet,
    SportsCompetition,
    SportsEvent,
    SportsParlayLeg,
    SportsParticipant,
    SportsPlayerStat,
    SportsRecommendation,
)
from app.sports_data.apisports_nba import SAME_GAME_TOLERANCE, player_key, same_team
from app.sports_data.base import BoxScore, PlayerStatsProvider

logger = logging.getLogger("app.sports")

#: Ligas de API-Basketball que son la NBA: la temporada y la NBA Cup.
NBA_REFS: tuple[str, ...] = ("12", "422")
#: Cada cuanto se vuelve a pedir un detalle que no estaba, y hasta cuando.
PLAYERS_RETRY = timedelta(hours=1)
PLAYERS_WINDOW = timedelta(days=7)
#: A las cuantas horas del inicio el detalle vale como esta, aunque se vea incompleto.
PLAYERS_FINAL_AFTER = timedelta(hours=24)
#: Hasta cuantos dias atras se busca a los jugadores de un equipo.
ROSTER_DAYS = 120


def is_nba(comp: SportsCompetition) -> bool:
    return comp.sport == "basketball" and comp.provider_ref in NBA_REFS


def history_refs(comp: SportsCompetition) -> tuple[str, ...]:
    """Las ligas cuyo historial usa la liga: la NBA y la copa juntas; las demas, la suya."""
    return NBA_REFS if is_nba(comp) else (comp.provider_ref,)


def _player(db: Session, provider: str, ref: str, name: str) -> SportsParticipant:
    found = db.execute(
        select(SportsParticipant).where(
            SportsParticipant.sport == "basketball",
            SportsParticipant.provider == provider,
            SportsParticipant.provider_ref == ref,
        )
    ).scalar_one_or_none()
    if found is None:
        found = SportsParticipant(sport="basketball", provider=provider, provider_ref=ref, name=name, kind="player")
        db.add(found)
        db.flush()
    elif name and found.name != name:
        found.name = name
    return found


def is_complete(box: BoxScore) -> bool:
    """Si los dos equipos suman sus minutos: un detalle a medias anularia como "no jugo" a
    quien todavia no aparece."""
    for side in ("home", "away"):
        total = sum((p.minutes or 0) for p in box.players if p.side == side)
        if total < COMPLETE_TEAM_MINUTES:
            return False
    return True


def store_box_score(
    db: Session,
    event: SportsEvent,
    box: BoxScore,
    provider: str,
    now: datetime,
    swapped: bool = False,
    final: bool = True,
) -> int:
    """Guarda el detalle de un partido (sin duplicar). `swapped`: local y visitante al reves.
    Solo un detalle `final` marca el partido como cargado, que es lo que deja liquidar."""
    existing = {
        s.player_id: s
        for s in db.execute(select(SportsPlayerStat).where(SportsPlayerStat.event_id == event.id)).scalars()
    }
    flip = {"home": "away", "away": "home"}
    for line in box.players:
        player = _player(db, provider, line.player_ref, line.name)
        row = existing.get(player.id)
        if row is None:
            row = SportsPlayerStat(event_id=event.id, player_id=player.id)
            db.add(row)
            existing[player.id] = row
        row.side = flip[line.side] if swapped else line.side
        row.minutes = line.minutes
        row.points = line.points
        row.rebounds = line.rebounds
        row.assists = line.assists
    if final:
        event.players_loaded_at = now
    return len(box.players)


def ingest_players(db: Session, provider: PlayerStatsProvider, now: datetime) -> tuple[int, int]:
    """El detalle de los partidos terminados de la NBA que todavia no lo tienen.

    Devuelve (partidos cargados, errores). De una liga apagada solo se piden los
    partidos con algo pendiente, como los resultados.
    """
    pending = (
        exists().where(SportsBet.event_id == SportsEvent.id, SportsBet.status == "pending")
        | exists().where(SportsRecommendation.event_id == SportsEvent.id, SportsRecommendation.settlement == "pending")
        | exists().where(SportsParlayLeg.event_id == SportsEvent.id, SportsParlayLeg.status == "pending")
    )
    events = (
        db.execute(
            select(SportsEvent)
            .join(SportsCompetition, SportsCompetition.id == SportsEvent.competition_id)
            .where(
                SportsCompetition.sport == "basketball",
                SportsCompetition.provider_ref.in_(NBA_REFS),
                SportsCompetition.enabled.is_(True) | pending,
                SportsEvent.status == "finished",
                SportsEvent.players_loaded_at.is_(None),
                SportsEvent.starts_at <= now,
                SportsEvent.starts_at >= now - PLAYERS_WINDOW,
                SportsEvent.players_checked_at.is_(None) | (SportsEvent.players_checked_at <= now - PLAYERS_RETRY),
            )
            .order_by(SportsEvent.starts_at)
        )
        .scalars()
        .all()
    )
    loaded = errors = 0
    for event in events:
        home = db.get(SportsParticipant, event.home_id)
        away = db.get(SportsParticipant, event.away_id)
        try:
            box = provider.box_score(event.starts_at, home.name if home else "", away.name if away else "")
            event.players_checked_at = now
            if box is not None:
                final = is_complete(box) or now >= event.starts_at + PLAYERS_FINAL_AFTER
                store_box_score(db, event, box, provider.name, now, final=final)
                loaded += int(final)
            db.commit()
        except Exception as exc:  # noqa: BLE001 - un partido raro no frena la ingesta de los demas deportes
            db.rollback()
            errors += 1
            logger.warning("Ingesta NBA: partido %s sin detalle de jugadores: %s", event.provider_ref, type(exc).__name__)
    return loaded, errors


@dataclass(frozen=True)
class EventPlayer:
    id: uuid.UUID
    name: str
    side: str


def event_players(db: Session, event: SportsEvent) -> list[EventPlayer]:
    """Los jugadores del partido: los que jugaron con alguno de los dos equipos en
    los `ROSTER_DAYS` anteriores y cuyo ultimo partido fue con uno de ellos (un
    traspasado juega con su equipo nuevo). Local primero, luego por nombre."""
    since = event.starts_at - timedelta(days=ROSTER_DAYS)
    teams = (event.home_id, event.away_id)
    window = (SportsEvent.starts_at < event.starts_at) & (SportsEvent.starts_at >= since)
    candidates = (
        select(SportsPlayerStat.player_id)
        .join(SportsEvent, SportsEvent.id == SportsPlayerStat.event_id)
        .where(
            window,
            or_(
                (SportsPlayerStat.side == "home") & SportsEvent.home_id.in_(teams),
                (SportsPlayerStat.side == "away") & SportsEvent.away_id.in_(teams),
            ),
        )
    )
    rows = db.execute(
        select(SportsPlayerStat.player_id, SportsPlayerStat.side, SportsEvent.home_id, SportsEvent.away_id,
               SportsEvent.starts_at, SportsParticipant.name)  # fmt: skip
        .join(SportsEvent, SportsEvent.id == SportsPlayerStat.event_id)
        .join(SportsParticipant, SportsParticipant.id == SportsPlayerStat.player_id)
        .where(window, SportsPlayerStat.player_id.in_(candidates))
        .order_by(SportsEvent.starts_at)
    ).all()
    last: dict[uuid.UUID, tuple[uuid.UUID, str]] = {}
    for player_id, side, home_id, away_id, _, name in rows:
        last[player_id] = (home_id if side == "home" else away_id, name)
    out = [
        EventPlayer(player_id, name, "home" if team == event.home_id else "away")
        for player_id, (team, name) in last.items()
        if team in teams
    ]
    return sorted(out, key=lambda p: (p.side != "home", p.name, str(p.id)))


def roster(db: Session, event: SportsEvent) -> dict[str, uuid.UUID]:
    """Los jugadores del partido por `player_key` de su nombre; un nombre repetido no se resuelve."""
    found: dict[str, set[uuid.UUID]] = defaultdict(set)
    for p in event_players(db, event):
        found[player_key(p.name)].add(p.id)
    return {key: next(iter(ids)) for key, ids in found.items() if len(ids) == 1}


def player_games(db: Session, comp: SportsCompetition, as_of: date, window_days: int) -> list[PlayerGame]:
    """El detalle de los jugadores de la familia de la liga, antes de `as_of` y en la ventana."""
    until = datetime.combine(as_of, time.min, tzinfo=UTC)
    where = (
        SportsCompetition.sport == comp.sport,
        SportsCompetition.provider == comp.provider,
        SportsCompetition.provider_ref.in_(history_refs(comp)),
        SportsEvent.status == "finished",
        SportsEvent.starts_at < until,
        SportsEvent.starts_at >= until - timedelta(days=window_days),
    )
    # Columnas y no objetos del ORM, y los ids como texto: son unas cien mil filas.
    events = {
        ev_id: (day.astimezone(UTC).date(), home, away, ref, season)
        for ev_id, day, home, away, ref, season in db.execute(
            select(
                cast(SportsEvent.id, Text), SportsEvent.starts_at, cast(SportsEvent.home_id, Text),
                cast(SportsEvent.away_id, Text), SportsCompetition.provider_ref, SportsCompetition.season,
            )
            .join(SportsCompetition, SportsCompetition.id == SportsEvent.competition_id)
            .where(*where)
        )
    }  # fmt: skip
    rows = db.execute(
        select(
            cast(SportsPlayerStat.event_id, Text), cast(SportsPlayerStat.player_id, Text), SportsPlayerStat.side,
            cast(SportsPlayerStat.minutes, Double), SportsPlayerStat.points, SportsPlayerStat.rebounds,
            SportsPlayerStat.assists,
        )
        .join(SportsEvent, SportsEvent.id == SportsPlayerStat.event_id)
        .join(SportsCompetition, SportsCompetition.id == SportsEvent.competition_id)
        .where(*where, SportsPlayerStat.minutes.is_not(None))
        .order_by(SportsEvent.starts_at, SportsEvent.id)
    )  # fmt: skip
    out: list[PlayerGame] = []
    for event_id, player_id, side, minutes, points, rebounds, assists in rows:
        event = events.get(event_id)
        if event is None:
            continue  # llego entre las dos lecturas: entra en la proxima consulta
        day, home, away, ref, season = event
        team, opponent = (home, away) if side == "home" else (away, home)
        values = {"points": points, "rebounds": rebounds, "assists": assists}
        out.append(
            PlayerGame(
                event_id=event_id, competition=ref, season=season, date=day, player=player_id, team=team,
                opponent=opponent, minutes=minutes, stats={k: float(v) for k, v in values.items() if v is not None},
            )  # fmt: skip
        )
    return out


def team_boxes(db: Session, *where: ColumnElement[bool]) -> dict[uuid.UUID, dict[str, tuple[float, float]]]:
    """Los rebotes y las asistencias de cada equipo (local, visitante) de los partidos con el
    detalle de sus jugadores cargado, por partido (`engine/sports/periods.team_box`)."""
    rows = db.execute(
        select(
            SportsPlayerStat.event_id, SportsPlayerStat.side, cast(SportsPlayerStat.minutes, Double),
            *(getattr(SportsPlayerStat, stat) for stat in TEAM_BOX_STATS),
        )
        .join(SportsEvent, SportsEvent.id == SportsPlayerStat.event_id)
        .join(SportsCompetition, SportsCompetition.id == SportsEvent.competition_id)
        .where(SportsEvent.players_loaded_at.is_not(None), *where)
    )  # fmt: skip
    by_event: dict[uuid.UUID, list[tuple[str, float | None, dict[str, float | None]]]] = defaultdict(list)
    for event_id, side, minutes, *values in rows:
        by_event[event_id].append((side, minutes, dict(zip(TEAM_BOX_STATS, values, strict=True))))
    return {event_id: team_box(players) for event_id, players in by_event.items()}


def _matches(name: str, box_name: str, nickname: str) -> bool:
    return same_team(name, {"name": box_name, "nickname": nickname})


def nba_season(day: date) -> int:
    """La temporada de la API-NBA de una fecha: el anio en que empieza, en octubre."""
    return day.year if day.month >= 10 else day.year - 1


def missing_players(
    db: Session, provider: str, refs: tuple[str, ...], since: datetime, until: datetime
) -> dict[int, list[SportsEvent]]:
    """Los partidos terminados de esas ligas sin el detalle de sus jugadores, por temporada.

    Uno que ya se pidio pasados los `PLAYERS_WINDOW` no falta: la API-NBA no lo tiene
    (los de pretemporada, por ejemplo)."""
    events = db.execute(
        select(SportsEvent)
        .join(SportsCompetition, SportsCompetition.id == SportsEvent.competition_id)
        .where(
            SportsCompetition.sport == "basketball",
            SportsCompetition.provider == provider,
            SportsCompetition.provider_ref.in_(refs),
            SportsEvent.status == "finished",
            SportsEvent.starts_at >= since,
            SportsEvent.starts_at < until,
            SportsEvent.players_loaded_at.is_(None),
            SportsEvent.players_checked_at.is_(None)
            | (SportsEvent.players_checked_at < SportsEvent.starts_at + PLAYERS_WINDOW),
        )
        .order_by(SportsEvent.starts_at)
    ).scalars()
    out: dict[int, list[SportsEvent]] = defaultdict(list)
    for ev in events:
        out[nba_season(ev.starts_at.astimezone(UTC).date())].append(ev)
    return dict(out)


def load_player_history(
    db: Session, provider: PlayerStatsProvider, missing: dict[int, list[SportsEvent]], now: datetime
) -> tuple[int, int, list[SportsEvent]]:
    """El detalle de los partidos que faltan (`missing_players`), una temporada a la vez.

    Devuelve (unidos, sin detalle en la API-NBA, a medias). Los dos primeros quedan
    anotados y no se vuelven a pedir; los que llegaron a medias siguen faltando, y
    quien llama decide hasta cuando. No hace commit.
    """
    joined = loose = 0
    partial: list[SportsEvent] = []
    for season, events in missing.items():
        by_day: dict[date, list[tuple[SportsEvent, str, str]]] = defaultdict(list)
        games: list[tuple[datetime, str, str]] = []
        for ev in events:
            home, away = db.get(SportsParticipant, ev.home_id), db.get(SportsParticipant, ev.away_id)
            names = (home.name if home else "", away.name if away else "")
            by_day[ev.starts_at.astimezone(UTC).date()].append((ev, *names))
            games.append((ev.starts_at, *names))
        boxes = list(provider.season_box_scores(season, games))
        used: set[uuid.UUID] = set()
        for box in boxes:
            # Dos partidos de los mismos equipos pueden caer el mismo dia UTC: el de la hora
            # mas cercana, a menos de SAME_GAME_TOLERANCE, y cada partido de la base una vez.
            candidates: list[tuple[timedelta, SportsEvent, bool]] = []
            for ev, home_name, away_name in by_day.get(box.starts_at.astimezone(UTC).date(), []):
                if ev.id in used:
                    continue
                if _matches(home_name, box.home_name, box.home_nickname) and _matches(away_name, box.away_name, box.away_nickname):
                    swapped = False
                elif _matches(home_name, box.away_name, box.away_nickname) and _matches(away_name, box.home_name, box.home_nickname):
                    swapped = True
                else:
                    continue
                gap = abs(ev.starts_at - box.starts_at)
                if gap <= SAME_GAME_TOLERANCE:
                    candidates.append((gap, ev, swapped))
            if not candidates:
                continue
            _, event, swapped = min(candidates, key=lambda c: (c[0], str(c[1].id)))
            used.add(event.id)
            if not box.players:
                partial.append(event)
                continue
            store_box_score(db, event, box, provider.name, now, swapped=swapped)
            # La sesion no hace autoflush: sin esto, otro detalle del mismo partido no veria estas filas.
            db.flush()
            joined += 1
        loose += len(events) - len(used)
        for ev in events:
            if ev not in partial:
                ev.players_checked_at = now
        db.flush()
    return joined, loose, partial
