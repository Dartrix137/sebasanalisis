"""Siembra un partido de deportes para los tests de punta a punta (Playwright).

Solo para la base de e2e: se niega a tocar una base cuyo nombre no termine en
`_e2e`, como `prepare_e2e_db.py`. Lo llama `frontend/e2e/helpers.ts`.

Crea una liga de futbol propia (encendida), seis equipos con 60 partidos
terminados y sus faltas, la version del modelo de faltas para esa liga, y un
partido de hoy (en tres horas, o antes si el dia de Bogota se acaba) con cuotas de dos casas para mas o menos de
9,5 faltas. Imprime en JSON el partido, su liga y su dia (de Bogota).

    python scripts/e2e_sports_fixture.py favorable   # la cuota de "mas" paga mucho mas que la estimacion
    python scripts/e2e_sports_fixture.py sin_valor   # las dos cuotas pagan menos que la estimacion
    python scripts/e2e_sports_fixture.py cuota_alta  # paga mucho mas, y pasa de la cuota maxima de la recomendacion del dia (2,50)
    python scripts/e2e_sports_fixture.py sin_cuotas  # con historial y todavia sin cuotas
    python scripts/e2e_sports_fixture.py resultado   # con cuotas de 1X2, doble oportunidad, ambos marcan y empate no valido
                                                     # y handicap asiatico (y de goles por equipo del segundo tiempo, bajas)
    python scripts/e2e_sports_fixture.py tiros       # con tiros y tiros a puerta, del partido y del primer tiempo
    python scripts/e2e_sports_fixture.py vencidas    # con cuotas de hace ocho horas
    python scripts/e2e_sports_fixture.py nba         # una NBA con dos jugadores, sin cuotas
    python scripts/e2e_sports_fixture.py nba_equipo  # la misma, con los minutos completos de cada equipo
    python scripts/e2e_sports_fixture.py tenis       # un circuito con el saque de sus jugadores, sin cuotas
    python scripts/e2e_sports_fixture.py cuartos     # una liga de baloncesto con sus cuartos, sin cuotas
    python scripts/e2e_sports_fixture.py en_vivo     # un partido en el minuto 60, 0-0, con cuotas de goles
    python scripts/e2e_sports_fixture.py mejor_en_vivo # ese partido, con una cuota mejor que la de los demas
    python scripts/e2e_sports_fixture.py por_empezar # ese mismo partido, pero empieza en 20 segundos
    python scripts/e2e_sports_fixture.py gol --event ID        # ese partido pasa a 1-0
    python scripts/e2e_sports_fixture.py suspender --event ID  # y la casa deja de tomar apuestas
    python scripts/e2e_sports_fixture.py aplazar --event ID    # cualquier partido, a aplazado
    python scripts/e2e_sports_fixture.py renovar --event ID    # y sus cuotas, recien consultadas

Borra ademas la ultima revision de la recomendacion del dia, para que la siguiente
consulta la revise con este partido.

"Norte" y la liga tienen escudo; "Sur", no.

El escenario `nba` crea en cambio una liga 12 de baloncesto con dos equipos,
30 partidos terminados con el detalle de un jugador por equipo, la version del
modelo de puntos del jugador y un partido de hoy. Sin cuotas: asi no entra en la
recomendacion del dia del baloncesto, que otro test espera vacia.

Las faltas de la liga salen de una Poisson de media 5 por equipo, asi que "mas
de 9,5" queda entre el 45 y el 70 %: a 2,50 la cuota pasa de largo la cuota minima, y a
1,25 ninguna de las dos opciones llega (pediria una estimacion de mas del 84 %).
"""

import argparse
import io
import json
import random
import sys
import uuid
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402
from sqlalchemy import delete, update  # noqa: E402

from app.core import sports_sync  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.core.sports_analysis import day_bounds, local_day  # noqa: E402
from app.db.session import SessionLocal  # noqa: E402
from app.engine.sports.models.counts import CountModel, CountShare  # noqa: E402
from app.models import (  # noqa: E402
    SportsCompetition,
    SportsEvent,
    SportsEventStat,
    SportsHistoryLoad,
    SportsImage,
    SportsLiveState,
    SportsMarketSetting,
    SportsModelVersion,
    SportsOdds,
    SportsParticipant,
    SportsPlayerStat,
    SportsSyncStatus,
)

EQUIPOS = ("Norte", "Sur", "Este", "Oeste", "Centro", "Puerto")
PRECIOS = {
    "favorable": {"over": "2.50", "under": "1.50"},
    "cuota_alta": {"over": "6.00", "under": "1.05"},
    "sin_valor": {"over": "1.25", "under": "1.25"},
    # Con historial y todavia sin cuotas.
    "sin_cuotas": {},
    # Las de "favorable", pero viejas (`ODDS_MAX_AGE`, 6 horas).
    "vencidas": {"over": "2.50", "under": "1.50"},
    # Sin faltas: sus cuotas van aparte.
    "resultado": {},
    "tiros": {},
}
#: Mas lineas de faltas en "sin_valor", todas con una cuota mala: para la lista de opciones.
LINEAS_EXTRA = ("7.5", "8.5", "10.5", "11.5")
#: "Norte" sin empate paga mas que su minima; lo demas, menos que la estimacion.
RESULTADO = {
    "football.result": {"home": "2.10", "draw": "3.10", "away": "3.30"},
    "football.double_chance": {"home_draw": "1.30", "home_away": "1.28", "draw_away": "1.60"},
    "football.both_score": {"yes": "1.75", "no": "1.95"},
    "football.draw_no_bet": {"home": "1.80", "away": "2.10"},
}
#: Linea del local → cuota de cada lado: con una de cuarto, media apuesta va a cada linea vecina.
HANDICAP = {"-0.5": ("2.02", "1.80"), "-0.25": ("1.80", "2.02")}
ESCENARIOS = [*sorted(PRECIOS), "nba", "nba_equipo", "tenis", "cuartos", "en_vivo", "mejor_en_vivo", "por_empezar"]
CAMBIOS = ["gol", "suspender", "aplazar", "renovar"]


def _escudo(db, sufijo: str, color: str) -> str:
    """Una imagen ya copiada, con la direccion que tendria en el proveedor."""
    out = io.BytesIO()
    Image.new("RGB", (64, 64), color).save(out, "WEBP")
    url = f"https://media.api-sports.io/e2e/{color}-{sufijo}.png"
    db.add(SportsImage(source_url=url, content=out.getvalue(), checked_at=datetime.now(UTC)))
    return url


def _foto(evento: uuid.UUID, ahora: datetime, goles: int, *, suspendido: bool = False, mas: str = "2.00") -> SportsLiveState:
    """El minuto 60 con esos goles del local. "Mas" de uno mas de los que van: 66 % contra la cuota `mas`."""
    linea = f"{goles}.5"
    return SportsLiveState(
        event_id=evento, phase="second_half", minute=60, home_goals=goles, away_goals=0, suspended=suspendido,
        odds_json=[{"period": "full", "line": linea, "over": mas, "under": "1.80"}], fetched_at=ahora,
    )  # fmt: skip


def _en_vivo(sufijo: str, ahora: datetime, inicio: datetime, estado: str, mas: str = "2.00") -> dict[str, str]:
    with SessionLocal() as db:
        comp = SportsCompetition(
            sport="football", provider=f"e2e-{sufijo}", provider_ref="1", name=f"Liga en vivo {sufijo}",
            country="Colombia", season=str(ahora.year), enabled=True,
        )  # fmt: skip
        db.add(comp)
        db.flush()
        equipos = [
            SportsParticipant(sport="football", provider=comp.provider, provider_ref=f"{n}-{sufijo}",
                              name=f"{n} {sufijo[:4]}", kind="team")  # fmt: skip
            for n in ("Local", "Visita")
        ]
        db.add_all(equipos)
        db.flush()
        evento = SportsEvent(
            competition_id=comp.id, provider_ref=uuid.uuid4().hex[:12], starts_at=inicio,
            status=estado, home_id=equipos[0].id, away_id=equipos[1].id,
        )  # fmt: skip
        db.add(evento)
        db.flush()
        for seleccion in ("over", "under"):
            db.add(SportsOdds(
                event_id=evento.id, market_key="football.goals", period="full", line=Decimal("2.5"),
                selection=seleccion, bookmaker="Casa Uno", odds=Decimal("1.90"), captured_at=ahora - timedelta(hours=3),
            ))  # fmt: skip
        db.add(_foto(evento.id, ahora, 0, mas=mas))
        db.commit()
        return {
            "event_id": str(evento.id), "competition_id": str(comp.id), "competition": comp.name,
            "day": local_day(evento.starts_at).isoformat(), "home": equipos[0].name, "away": equipos[1].name,
        }  # fmt: skip


def _cambiar(cambio: str, evento: uuid.UUID, ahora: datetime) -> None:
    with SessionLocal() as db:
        if cambio == "aplazar":
            db.get_one(SportsEvent, evento).status = "postponed"
            db.commit()
            return
        if cambio == "renovar":
            db.execute(
                update(SportsOdds)
                .where(SportsOdds.event_id == evento)
                .values(captured_at=ahora - timedelta(minutes=1), last_seen_at=ahora)
            )
            db.commit()
            return
        actual = db.get_one(SportsLiveState, evento)
        goles = actual.home_goals + (1 if cambio == "gol" else 0)
        db.merge(_foto(evento, ahora, goles, suspendido=cambio == "suspender"))
        db.commit()


def _inicio_hoy(ahora: datetime) -> datetime:
    """Hoy en Bogota: en tres horas, o antes si el dia se acaba."""
    fin_del_dia = day_bounds(local_day(ahora))[1]
    return max(min(ahora + timedelta(hours=3), fin_del_dia - timedelta(minutes=5)), ahora + timedelta(minutes=5))


def _nba(sufijo: str, ahora: datetime, *, completo: bool) -> dict[str, str]:
    """`completo`: con los suplentes, que completan los minutos de cada equipo. Sin ellos el
    detalle esta a medias y los rebotes y las asistencias del equipo no tienen dato."""
    rng = np.random.default_rng(11)
    with SessionLocal() as db:
        comp = SportsCompetition(
            sport="basketball", provider=f"e2e-{sufijo}", provider_ref="12", name=f"NBA e2e {sufijo}",
            country="USA", season=str(ahora.year), enabled=True,
        )  # fmt: skip
        db.add(comp)
        db.flush()
        local = SportsParticipant(sport="basketball", provider=comp.provider, provider_ref=f"L-{sufijo}",
                                  name=f"Halcones {sufijo[:4]}", kind="team")  # fmt: skip
        visita = SportsParticipant(sport="basketball", provider=comp.provider, provider_ref=f"V-{sufijo}",
                                   name=f"Toros {sufijo[:4]}", kind="team")  # fmt: skip
        jugadores = [
            SportsParticipant(sport="basketball", provider="apisports-nba", provider_ref=f"{n}-{sufijo}",
                              name=f"{n} {sufijo[:4]}", kind="player")  # fmt: skip
            for n in ("Ana Base", "Beto Pivot", *(("Suplente Local", "Suplente Visita") if completo else ()))
        ]
        db.add_all([local, visita, *jugadores])
        db.flush()
        for i in range(30):
            casa, fuera = (local, visita) if i % 2 == 0 else (visita, local)
            ev = SportsEvent(
                competition_id=comp.id, provider_ref=uuid.uuid4().hex[:12],
                starts_at=ahora - timedelta(days=2 * (30 - i)), status="finished",
                home_id=casa.id, away_id=fuera.id, home_score=110, away_score=100, players_loaded_at=ahora,
            )  # fmt: skip
            db.add(ev)
            db.flush()
            for jugador, equipo in ((jugadores[0], local), (jugadores[1], visita)):
                db.add(SportsPlayerStat(
                    event_id=ev.id, player_id=jugador.id, side="home" if equipo.id == casa.id else "away",
                    minutes=Decimal(34), points=int(rng.poisson(24)), rebounds=int(rng.poisson(7)),
                    assists=int(rng.poisson(5)),
                ))  # fmt: skip
            for jugador, equipo in zip(jugadores[2:], (local, visita), strict=False):
                db.add(SportsPlayerStat(
                    event_id=ev.id, player_id=jugador.id, side="home" if equipo.id == casa.id else "away",
                    minutes=Decimal(206), points=80, rebounds=int(rng.poisson(36)), assists=int(rng.poisson(20)),
                ))  # fmt: skip
        conteo = {"model": "count_negbin", **asdict(CountModel(max_count=100))}
        for mercado, modelo in (
            ("basketball.player_points", {"model": "player_props"}),
            ("basketball.team_rebounds", conteo),
            ("basketball.team_assists", conteo),
        ):
            version = random.randint(10**6, 10**9)
            db.add(SportsModelVersion(market_key=mercado, version=version,
                                      params_json={"by_period": {"full": modelo}, "min_history": 20}))  # fmt: skip
            db.add(SportsMarketSetting(market_key=mercado, competition_id=comp.id, active_model_version=version))
        evento = SportsEvent(
            competition_id=comp.id, provider_ref=uuid.uuid4().hex[:12], starts_at=_inicio_hoy(ahora),
            status="scheduled", home_id=local.id, away_id=visita.id,
        )  # fmt: skip
        db.add(evento)
        db.commit()
        return {
            "event_id": str(evento.id), "competition_id": str(comp.id), "competition": comp.name,
            "day": local_day(evento.starts_at).isoformat(), "home": local.name, "away": visita.name,
        }  # fmt: skip


def _tenis(sufijo: str, ahora: datetime) -> dict[str, str]:
    """Doce partidos de cada uno de dos tenistas contra otros doce, con sus puntos al saque y sus sets."""
    with SessionLocal() as db:
        comp = SportsCompetition(
            sport="tennis", provider=f"e2e-{sufijo}", provider_ref="ATP", name=f"Circuito {sufijo}",
            season=str(ahora.year), enabled=True,
        )  # fmt: skip
        db.add(comp)
        db.flush()
        jugadores = [
            SportsParticipant(sport="tennis", provider=comp.provider, provider_ref=f"{i}-{sufijo}",
                              name=f"{nombre} {sufijo[:4]}", kind="player")  # fmt: skip
            for i, nombre in enumerate(("Marta Saque", "Lucia Resto", *(f"Rival {n}" for n in range(12))))
        ]
        db.add_all(jugadores)
        db.flush()

        def partido(casa: int, fuera: int, cuando: datetime, **datos: object) -> SportsEvent:
            ev = SportsEvent(
                competition_id=comp.id, provider_ref=uuid.uuid4().hex[:12], starts_at=cuando, surface="Hard", best_of=3,
                home_id=jugadores[casa].id, away_id=jugadores[fuera].id, **datos,
            )  # fmt: skip
            db.add(ev)
            db.flush()
            return ev

        for i in range(12):
            for quien, saque, sets in ((0, (54, 44), [[6, 4], [6, 3]]), (1, (51, 48), [[6, 4], [4, 6], [7, 5]])):
                ev = partido(
                    quien, 2 + i, ahora - timedelta(days=5 + i, hours=3 * quien), status="finished",
                    home_score=2, away_score=len(sets) - 2, periods_json={"sets": sets},
                )  # fmt: skip
                for lado, ganados in ((ev.home_id, saque[0]), (ev.away_id, saque[1])):
                    for dato, valor in (("service_points_played", 80), ("service_points_won", ganados)):
                        db.add(SportsEventStat(event_id=ev.id, participant_id=lado, period="full", stat=dato,
                                               value=Decimal(valor)))  # fmt: skip
        markov = {"model": "tennis_markov", "min_matches": 5}
        for mercado in ("tennis.games", "tennis.player_games"):
            version = random.randint(10**6, 10**9)
            db.add(SportsModelVersion(market_key=mercado, version=version,
                                      params_json={"by_period": {"full": markov, "set": markov}, "min_history": 10}))  # fmt: skip
            db.add(SportsMarketSetting(market_key=mercado, competition_id=comp.id, active_model_version=version))
        evento = partido(0, 1, _inicio_hoy(ahora), status="scheduled")
        db.commit()
        return {
            "event_id": str(evento.id), "competition_id": str(comp.id), "competition": comp.name,
            "day": local_day(evento.starts_at).isoformat(), "home": jugadores[0].name, "away": jugadores[1].name,
        }  # fmt: skip


def _cuartos(sufijo: str, ahora: datetime) -> dict[str, str]:
    """60 partidos de cuatro equipos: 22 puntos por cuarto el local y 20 el visitante, mas o menos."""
    rng = np.random.default_rng(5)
    with SessionLocal() as db:
        comp = SportsCompetition(
            sport="basketball", provider=f"e2e-{sufijo}", provider_ref="120", name=f"Liga de cuartos {sufijo}",
            country="Europe", season=str(ahora.year), enabled=True,
        )  # fmt: skip
        db.add(comp)
        db.flush()
        equipos = [
            SportsParticipant(sport="basketball", provider=comp.provider, provider_ref=f"{n}-{sufijo}",
                              name=f"{n} {sufijo[:4]}", kind="team")  # fmt: skip
            for n in ("Lobos", "Tigres", "Leones", "Osos")
        ]
        db.add_all(equipos)
        db.flush()
        for i in range(60):
            casa, fuera = (equipos[int(k)] for k in rng.choice(4, 2, replace=False))
            cuartos = [[int(rng.normal(22, 4)), int(rng.normal(20, 4))] for _ in range(4)]
            mitades = [[a[0] + b[0], a[1] + b[1]] for a, b in (cuartos[:2], cuartos[2:])]
            db.add(SportsEvent(
                competition_id=comp.id, provider_ref=uuid.uuid4().hex[:12], starts_at=ahora - timedelta(days=61 - i),
                status="finished", home_id=casa.id, away_id=fuera.id,
                home_score=sum(q[0] for q in cuartos), away_score=sum(q[1] for q in cuartos),
                periods_json={"halves": mitades, "quarters": cuartos},
            ))  # fmt: skip
        tramos = {p: {"model": "points_normal", "xi": 0.01} for p in ("full", "second_half", "q1", "q2", "q3", "q4")}
        for mercado in ("basketball.points", "basketball.team_points"):
            version = random.randint(10**6, 10**9)
            db.add(SportsModelVersion(market_key=mercado, version=version,
                                      params_json={"by_period": tramos, "min_history": 30}))  # fmt: skip
            db.add(SportsMarketSetting(market_key=mercado, competition_id=comp.id, active_model_version=version))
        evento = SportsEvent(
            competition_id=comp.id, provider_ref=uuid.uuid4().hex[:12], starts_at=_inicio_hoy(ahora),
            status="scheduled", home_id=equipos[0].id, away_id=equipos[1].id,
        )  # fmt: skip
        db.add(evento)
        db.commit()
        return {
            "event_id": str(evento.id), "competition_id": str(comp.id), "competition": comp.name,
            "day": local_day(evento.starts_at).isoformat(), "home": equipos[0].name, "away": equipos[1].name,
        }  # fmt: skip


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("escenario", choices=[*ESCENARIOS, *CAMBIOS])
    parser.add_argument("--event", type=uuid.UUID, help="el partido que cambia (gol, suspender, aplazar, renovar)")
    args = parser.parse_args(argv)

    name = get_settings().database_url.rsplit("/", 1)[1]
    if not name.endswith("_e2e"):
        sys.exit(f"Me niego a sembrar en '{name}': el nombre de la base debe terminar en _e2e.")

    sufijo = uuid.uuid4().hex[:8]
    ahora = datetime.now(UTC)
    if args.escenario in CAMBIOS:
        _cambiar(args.escenario, args.event, ahora)
        print("{}")
        return
    if args.escenario == "en_vivo":
        print(json.dumps(_en_vivo(sufijo, ahora, ahora - timedelta(minutes=75), "live")))
        return
    if args.escenario == "mejor_en_vivo":
        print(json.dumps(_en_vivo(sufijo, ahora, ahora - timedelta(minutes=75), "live", mas="2.40")))
        return
    if args.escenario == "por_empezar":
        print(json.dumps(_en_vivo(sufijo, ahora, ahora + timedelta(seconds=20), "scheduled")))
        return
    if args.escenario in ("nba", "nba_equipo"):
        print(json.dumps(_nba(sufijo, ahora, completo=args.escenario == "nba_equipo")))
        return
    if args.escenario == "tenis":
        print(json.dumps(_tenis(sufijo, ahora)))
        return
    if args.escenario == "cuartos":
        print(json.dumps(_cuartos(sufijo, ahora)))
        return
    with SessionLocal() as db:
        db.execute(delete(SportsSyncStatus).where(SportsSyncStatus.kind == sports_sync.DAILY))
        db.commit()
    capturadas = ahora - (timedelta(hours=8) if args.escenario == "vencidas" else timedelta(minutes=10))
    # La misma semilla en cada liga: el mismo historial y la misma estimacion.
    rng = np.random.default_rng(7)
    with SessionLocal() as db:
        comp = SportsCompetition(
            sport="football", provider=f"e2e-{sufijo}", provider_ref="1", name=f"Liga e2e {sufijo}",
            country="Colombia", season=str(ahora.year), enabled=True, has_statistics=True,
        )  # fmt: skip
        db.add(comp)
        db.flush()
        # Su historial va a medias, para el panel de admin.
        db.add(SportsHistoryLoad(sport="football", provider=comp.provider, provider_ref="1", loaded=320, total=760))
        equipos = {}
        for nombre in EQUIPOS:
            equipo = SportsParticipant(
                sport="football", provider=comp.provider, provider_ref=f"{nombre}-{sufijo}",
                name=f"{nombre} {sufijo[:4]}", kind="team",
            )  # fmt: skip
            db.add(equipo)
            equipos[nombre] = equipo
        # Norte tiene escudo y la liga su logo; Sur no tiene: van sus iniciales.
        equipos["Norte"].image_url = _escudo(db, sufijo, "red")
        comp.image_url = _escudo(db, sufijo, "blue")
        db.flush()

        def partido(local: str, visita: str, cuando: datetime, estado: str) -> SportsEvent:
            ev = SportsEvent(
                competition_id=comp.id, provider_ref=uuid.uuid4().hex[:12], starts_at=cuando, status=estado,
                home_id=equipos[local].id, away_id=equipos[visita].id,
            )  # fmt: skip
            db.add(ev)
            db.flush()
            return ev

        # Los mercados del resultado usan su version 1, que pide 100 partidos de la liga.
        semanas = 40 if args.escenario in ("resultado", "tiros") else 20
        otro_rng = np.random.default_rng(11)
        for semana in range(1, semanas + 1):
            orden = [str(e) for e in rng.permutation(EQUIPOS)]
            for k in range(0, 6, 2):
                ev = partido(orden[k], orden[k + 1], ahora - timedelta(days=7 * semana), "finished")
                ev.home_score, ev.away_score = int(rng.poisson(1.4)), int(rng.poisson(1.1))
                if args.escenario == "resultado":
                    # El primer tiempo, la mitad de los goles: el segundo se calcula de ahi.
                    for lado, goles in ((ev.home_id, ev.home_score), (ev.away_id, ev.away_score)):
                        db.add(SportsEventStat(event_id=ev.id, participant_id=lado, period="first_half", stat="goals",
                                               value=Decimal(goles // 2)))  # fmt: skip
                if args.escenario == "tiros":
                    for lado, extra in ((ev.home_id, 1.5), (ev.away_id, 0.0)):
                        for dato, media in (("shots", 6.0 + extra), ("shots_on_target", 2.0 + extra / 3)):
                            primero, segundo = (int(v) for v in otro_rng.poisson(media, 2))
                            for tramo, valor in (("first_half", primero), ("full", primero + segundo)):
                                db.add(SportsEventStat(event_id=ev.id, participant_id=lado, period=tramo, stat=dato,
                                                       value=Decimal(valor)))  # fmt: skip
                for lado in (ev.home_id, ev.away_id):
                    db.add(SportsEventStat(event_id=ev.id, participant_id=lado, period="full", stat="fouls",
                                           value=Decimal(int(rng.poisson(5.0)))))  # fmt: skip

        version = random.randint(10**6, 10**9)
        params = {
            "by_period": {
                "full": {"model": "count_negbin", **asdict(CountModel())},
                "first_half": {"model": "count_share", **asdict(CountShare())},
            },
            "min_history": 30,
        }
        db.add(
            SportsModelVersion(market_key="football.fouls", version=version, params_json=params)
        )
        db.add(
            SportsMarketSetting(
                market_key="football.fouls", competition_id=comp.id, active_model_version=version
            )
        )

        # Hoy en Bogota, para que entre en la recomendacion del dia: en tres horas, o
        # antes si el dia se acaba (en los ultimos 10 minutos del dia ya no cabe).
        inicio = _inicio_hoy(ahora)
        evento = partido("Norte", "Sur", inicio, "scheduled")
        for casa in ("Casa Uno", "Casa Dos"):
            for seleccion, cuota in PRECIOS[args.escenario].items():
                db.add(
                    SportsOdds(
                        event_id=evento.id,
                        market_key="football.fouls",
                        period="full",
                        line=Decimal("9.5"),
                        selection=seleccion,
                        bookmaker=casa,
                        odds=Decimal(cuota),
                        captured_at=capturadas,
                        last_seen_at=capturadas if args.escenario == "vencidas" else None,
                    )  # fmt: skip
                )
        if args.escenario == "sin_valor":
            for linea in LINEAS_EXTRA:
                for seleccion in ("over", "under"):
                    db.add(
                        SportsOdds(
                            event_id=evento.id, market_key="football.fouls", period="full", line=Decimal(linea),
                            selection=seleccion, bookmaker="Casa Uno", odds=Decimal("1.10"),
                            captured_at=ahora - timedelta(minutes=10),
                        )  # fmt: skip
                    )
        if args.escenario == "tiros":
            for clave, linea in (("football.shots", "25.5"), ("football.shots_on_target", "9.5")):
                for seleccion, cuota in (("over", "2.20"), ("under", "1.65")):
                    db.add(SportsOdds(
                        event_id=evento.id, market_key=clave, period="full", line=Decimal(linea), selection=seleccion,
                        bookmaker="Casa Uno", odds=Decimal(cuota), captured_at=ahora - timedelta(minutes=10),
                    ))  # fmt: skip
        if args.escenario == "resultado":
            for linea, (local, visita) in HANDICAP.items():
                for lado, cuota, signo in (("home", local, 1), ("away", visita, -1)):
                    db.add(SportsOdds(
                        event_id=evento.id, market_key="football.handicap", period="full", line=signo * Decimal(linea),
                        selection=lado, bookmaker="Casa Uno", odds=Decimal(cuota), captured_at=capturadas,
                    ))  # fmt: skip
            for clave, precios in RESULTADO.items():
                for seleccion, cuota in precios.items():
                    db.add(
                        SportsOdds(
                            event_id=evento.id, market_key=clave, period="full", selection=seleccion,
                            bookmaker="Casa Uno", odds=Decimal(cuota), captured_at=ahora - timedelta(minutes=10),
                        )  # fmt: skip
                    )
            for seleccion in ("home_over", "home_under", "away_over", "away_under"):
                db.add(SportsOdds(
                    event_id=evento.id, market_key="football.team_goals", period="second_half", line=Decimal("0.5"),
                    selection=seleccion, bookmaker="Casa Uno", odds=Decimal("1.10"),
                    captured_at=ahora - timedelta(minutes=10),
                ))  # fmt: skip
        db.commit()
        print(
            json.dumps(
                {
                    "event_id": str(evento.id),
                    "competition_id": str(comp.id),
                    "competition": comp.name,
                    "day": local_day(evento.starts_at).isoformat(),
                    "home": equipos["Norte"].name,
                    "away": equipos["Sur"].name,
                }
            )
        )


if __name__ == "__main__":
    main()
