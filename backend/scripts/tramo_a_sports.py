"""Filas del tramo A de cada mercado (Fase 6, tarea 5; PLATAFORMA_COMPLETA.md §8.5).

Herramienta interna. Arma, walk-forward y sin ver el futuro, las estimaciones
del modelo y de la linea base de cada partido de prueba, y las escribe en un
CSV por mercado que despues lee `backtest_sports.py market`, que corre el
tramo A una sola vez y escribe el informe.

    python -m scripts.tramo_a_sports football --data data/sports/football --out data/sports/tramo_a
    python -m scripts.tramo_a_sports basketball --data data/sports/basketball --out data/sports/tramo_a
    python -m scripts.backtest_sports market --market football.corners --period full \\
        --data data/sports/tramo_a/football.corners__full.csv --report data/sports/tramo_a/football.corners__full.json

Lo que se fijo antes de correr (registro de la tarea 5):

- Particion: por liga, las dos ultimas temporadas son de prueba; ajuste
  semanal con lo anterior a la fecha (`walk_forward_market`).
- Linea de cada partido: `main_line`, la mediana del historial de la liga en
  la ventana del modelo, al medio punto. En el handicap del baloncesto, la de
  la diferencia, con el signo para el local.
- Linea base: el promedio de la liga con la misma distribucion
  (`LeagueAverageCount`, `LeagueAveragePoints`); en el ganador del
  baloncesto, la frecuencia de victorias del local con Laplace.
- Doble oportunidad, ambos marcan y empate no valido (registro del 2026-12-24,
  §8.5): el Dixon-Coles de los goles; la linea base, la frecuencia de cada
  resultado en la liga con Laplace. La doble oportunidad se escribe con los
  tres resultados y `backtest_sports.py market` la mide opcion por opcion. El
  ganador (1X2) no va aqui: se midio con sus cuotas historicas.
- Sin historial suficiente (menos de `MIN_HISTORY` partidos con el dato), no
  se estima: el partido no entra.
- football-data: el primer tiempo solo trae goles; el arbitro solo en las
  ligas inglesas. Faltas, corners y amarillas del primer tiempo no se miden.
- Goles y corners por equipo, segundo tiempo, y puntos por mitad y cuarto
  (registro del 2026-12-26, §8.5): los mismos modelos y parametros de cada dato,
  con un ajuste por tramo. En los puntos por tramo el modelo es el de la version 2
  (`xi` 0,01) y la linea base lleva el mismo `xi`.
- Tiros, y faltas, amarillas y tiros por equipo (registro del 2026-12-26, bloque O2,
  §8.5): el modelo de conteos de los corners, sin ajustar nada, y solo el partido
  completo, que es lo que trae football-data.
- Rebotes y asistencias por equipo de la NBA (registro del 2026-12-26, segunda parte del
  bloque O2, `--o2` con los archivos de `nba_players`): la suma de los jugadores de cada
  equipo, con el modelo de conteos, el `xi` de los puntos y la distribucion hasta 100.
- NBA (api-sports, opcion (a)): sin pretemporada (antes del inicio de la
  temporada regular, `NBA_REGULAR_SEASON_START`) y sin partidos de exhibicion
  (equipos con menos de 20 partidos en la temporada).
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter
from collections.abc import Callable, Sequence
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.engine.sports.evaluate import VOID  # noqa: E402
from app.engine.sports.events import AWAY, DRAW, HOME, Event  # noqa: E402
from app.engine.sports.markets import MarketKind, Period, market  # noqa: E402
from app.engine.sports.models.basketball_points import (  # noqa: E402
    LeagueAveragePoints,
    PointsModel,
)
from app.engine.sports.models.counts import (  # noqa: E402
    CountModel,
    LeagueAverageCount,
    StatRow,
    over_under,
    rows_before,
)
from app.engine.sports.models.dixon_coles import DixonColes  # noqa: E402
from app.engine.sports.models.elo import Elo  # noqa: E402
from app.engine.sports.periods import (  # noqa: E402
    HALVES,
    QUARTERS,
    TEAM_BOX_STATS,
    team_box,
    with_periods,
)
from app.engine.sports.probabilities import EventContext, Fitted, probabilities  # noqa: E402
from app.engine.sports.walk_forward_market import (  # noqa: E402
    Estimator,
    Fit,
    MarketObservation,
    holdout_seasons_by_competition,
    main_line,
    walk_forward_market,
)
from app.sports_data.apisports_basketball import _periods  # noqa: E402
from scripts.backtest_sports import _football_data_date, _football_data_season, _int  # noqa: E402

#: Partidos minimos de la liga con el dato antes de estimar.
MIN_HISTORY = 100
#: Ventana del historial para la linea, la misma de los modelos de conteo.
LINE_WINDOW_DAYS = 2 * 365

#: Primer dia de la temporada regular (calendario oficial de la NBA).
NBA_REGULAR_SEASON_START = {
    "2022-2023": date(2022, 10, 18),
    "2023-2024": date(2023, 10, 24),
    "2024-2025": date(2024, 10, 22),
    "2025-2026": date(2025, 10, 21),
}
NBA_MIN_TEAM_GAMES = 20
#: El `xi` de la version 2 de los puntos, con el que se miden los tramos nuevos.
NBA_PERIOD_XI = 0.01

#: football-data: (tramo, dato) -> columnas del local y del visitante.
FOOTBALL_DATA_STATS = {
    (Period.full, "goals"): ("FTHG", "FTAG"),
    (Period.first_half, "goals"): ("HTHG", "HTAG"),
    (Period.full, "corners"): ("HC", "AC"),
    (Period.full, "fouls"): ("HF", "AF"),
    (Period.full, "yellow_cards"): ("HY", "AY"),
    (Period.full, "shots"): ("HS", "AS"),
    (Period.full, "shots_on_target"): ("HST", "AST"),
}


# --------------------------------------------------------------------------
# Datos
# --------------------------------------------------------------------------


def load_football_rows(paths: Sequence[Path]) -> list[StatRow]:
    rows: list[StatRow] = []
    for path in paths:
        season = _football_data_season(path)
        with path.open(newline="", encoding="utf-8-sig", errors="replace") as fh:
            for n, raw in enumerate(csv.DictReader(fh)):
                if not raw.get("Date") or not raw.get("HomeTeam") or not raw.get("AwayTeam"):
                    continue
                stats = {
                    key: (_float_or_none(raw.get(h)), _float_or_none(raw.get(a)))
                    for key, (h, a) in FOOTBALL_DATA_STATS.items()
                }
                rows.append(
                    StatRow(
                        event_id=f"{path.stem}:{n}",
                        competition=raw.get("Div") or path.stem.rsplit("_", 1)[0],
                        season=season,
                        date=_football_data_date(raw["Date"]),
                        home=raw["HomeTeam"].strip(),
                        away=raw["AwayTeam"].strip(),
                        referee=(raw.get("Referee") or "").strip() or None,
                        stats=with_periods(stats, None),
                    )
                )
    return rows


def _float_or_none(value: str | None) -> float | None:
    parsed = _int(value)
    return None if parsed is None else float(parsed)


def load_nba_rows(paths: Sequence[Path]) -> list[StatRow]:
    rows: list[StatRow] = []
    for path in paths:
        games = json.loads(path.read_text(encoding="utf-8"))["response"]
        season = path.stem.split("_", 1)[1]
        start = NBA_REGULAR_SEASON_START[season]
        teams = Counter([g["teams"]["home"]["name"] for g in games] + [g["teams"]["away"]["name"] for g in games])
        for g in games:
            if g["status"]["short"] not in ("FT", "AOT"):
                continue
            day = datetime.fromisoformat(g["date"]).date()
            home, away = g["teams"]["home"]["name"], g["teams"]["away"]["name"]
            if day < start or teams[home] < NBA_MIN_TEAM_GAMES or teams[away] < NBA_MIN_TEAM_GAMES:
                continue
            sh, sa = g["scores"]["home"], g["scores"]["away"]
            stats: dict[tuple[Period, str], tuple[float | None, float | None]] = {
                (Period.full, "points"): (float(sh["total"]), float(sa["total"]))
            }
            if None not in (sh["quarter_1"], sh["quarter_2"], sa["quarter_1"], sa["quarter_2"]):
                stats[(Period.first_half, "points")] = (
                    float(sh["quarter_1"] + sh["quarter_2"]), float(sa["quarter_1"] + sa["quarter_2"])
                )  # fmt: skip
            rows.append(
                StatRow(
                    event_id=f"nba:{g['id']}", competition="NBA", season=season, date=day, home=home, away=away,
                    referee=None,
                    stats=with_periods(stats, _periods(g["scores"], {"home": sh["total"], "away": sa["total"]})),
                )  # fmt: skip
            )
    return rows


def load_nba_team_rows(paths: Sequence[Path]) -> list[StatRow]:
    """Los rebotes y las asistencias de cada equipo: la suma de sus jugadores."""
    rows: list[StatRow] = []
    for path in paths:
        for g in json.loads(path.read_text(encoding="utf-8")):
            season = f"{g['season']}-{int(g['season']) + 1}"
            day = datetime.fromisoformat(g["starts_at"]).date()
            if day < NBA_REGULAR_SEASON_START[season]:
                continue
            stats = {(Period.full, k): v for k, v in team_box(
                [(p["side"], p["minutes"], {stat: p[stat] for stat in TEAM_BOX_STATS}) for p in g["players"]]
            ).items()}  # fmt: skip
            rows.append(
                StatRow(
                    event_id=f"nba:{g['game']}", competition="NBA", season=season, date=day, home=g["home"],
                    away=g["away"], referee=None, stats=stats,
                )  # fmt: skip
            )
    return rows


def _events(past: Sequence[StatRow], period: Period, stat: str) -> list[Event]:
    events: list[Event] = []
    for r in past:
        pair = r.pair(period, stat)
        if pair is not None:
            events.append(
                Event(r.event_id, r.competition, r.season, r.date, r.home, r.away, int(pair[0]), int(pair[1]))
            )
    return events


def _history(past: Sequence[StatRow], period: Period, stat: str, as_of: date) -> list[tuple[float, float]]:
    return [pair for _, pair in rows_before(past, stat, period, as_of, LINE_WINDOW_DAYS)]


# --------------------------------------------------------------------------
# Ajustes por mercado
# --------------------------------------------------------------------------


def _observation(
    row: StatRow, line: float | None, outcome: str, model: dict[str, float] | None, base: dict[str, float] | None
) -> MarketObservation | None:
    if model is None or base is None:
        return None
    return MarketObservation(row.event_id, row.date, row.competition, line, outcome, model, base)


def _over_under_outcome(value: float, line: float, prefix: str = "") -> str:
    return f"{prefix}over" if value > line else f"{prefix}under"


def football_total_fit(
    key: str,
    period: Period,
    stat: str,
    side: str | None = None,
    counts: CountModel = CountModel(),  # noqa: B008 - inmutable
) -> Fit:
    spec = market(key)
    prefix = f"{side}_" if side else ""

    def value(pair: tuple[float, float]) -> float:
        return sum(pair) if side is None else pair[0 if side == "home" else 1]

    def fit(past: Sequence[StatRow], as_of: date) -> Estimator:
        history = _history(past, period, stat, as_of)
        if len(history) < MIN_HISTORY:
            return lambda row: None
        line = main_line([value(pair) for pair in history])
        base = LeagueAverageCount(xi=counts.xi, max_count=counts.max_count).fit(past, stat, period, as_of)
        model: Fitted
        if stat == "goals":
            model = DixonColes().fit(_events(past, period, stat), as_of)
        else:
            model = counts.fit(past, stat, period, as_of)

        def estimate(row: StatRow) -> MarketObservation | None:
            pair = row.pair(period, stat)
            if pair is None or base is None:
                return None
            ctx = EventContext(row.home, row.away, row.referee, {(key, period): model})
            dist = (
                base.total_distribution(row.home, row.away, row.referee)
                if side is None
                else base.side_distribution(row.home, row.away, row.referee, side)
            )
            base_probs = None if dist is None else {prefix + k: p for k, p in over_under(dist, line).items()}
            return _observation(
                row, line, _over_under_outcome(value(pair), line, prefix),
                probabilities(spec, period, line, ctx, side=side), base_probs,
            )  # fmt: skip

        return estimate

    return fit


def _rates(outcomes: Sequence[str], options: Sequence[str]) -> dict[str, float]:
    """La frecuencia de cada opcion en el historial, con Laplace (+1 por opcion)."""
    seen = Counter(outcomes)
    return {o: (seen[o] + 1) / (len(outcomes) + len(options)) for o in options}


def football_score_fit(key: str) -> Fit:
    """Los mercados que se deciden con el marcador y no tienen cuotas historicas."""
    spec = market(key)
    # La doble oportunidad se estima con los tres resultados, que son excluyentes.
    estimated = market("football.result") if spec.kind is MarketKind.double_chance else spec
    options = (HOME, AWAY, VOID) if spec.kind is MarketKind.winner else estimated.selections

    def outcome_of(pair: tuple[float, float]) -> str:
        if spec.kind is MarketKind.both_score:
            return "yes" if min(pair) > 0 else "no"
        if pair[0] == pair[1]:
            return VOID if spec.kind is MarketKind.winner else DRAW
        return HOME if pair[0] > pair[1] else AWAY

    def fit(past: Sequence[StatRow], as_of: date) -> Estimator:
        history = _history(past, Period.full, "goals", as_of)
        if len(history) < MIN_HISTORY:
            return lambda row: None
        base = _rates([outcome_of(pair) for pair in history], options)
        model = DixonColes().fit(_events(past, Period.full, "goals"), as_of)

        def estimate(row: StatRow) -> MarketObservation | None:
            pair = row.pair(Period.full, "goals")
            if pair is None:
                return None
            ctx = EventContext(row.home, row.away, None, {(estimated.key, Period.full): model})
            return _observation(row, None, outcome_of(pair), probabilities(estimated, Period.full, None, ctx), base)

        return estimate

    return fit


def basketball_fit(key: str, period: Period, side: str | None = None, xi: float = PointsModel.xi) -> Fit:
    spec = market(key)

    def fit(past: Sequence[StatRow], as_of: date) -> Estimator:
        history = _history(past, period, "points", as_of)
        if len(history) < MIN_HISTORY:
            return lambda row: None
        if spec.kind is MarketKind.winner:
            elo = Elo().fit(_events(past, period, "points"), as_of)
            wins = sum(1 for h, a in history if h > a)
            p_home = (wins + 1) / (len(history) + 2)

            def estimate_winner(row: StatRow) -> MarketObservation | None:
                pair = row.pair(period, "points")
                if pair is None or pair[0] == pair[1]:
                    return None
                ctx = EventContext(row.home, row.away, None, {(key, period): elo})
                outcome = HOME if pair[0] > pair[1] else AWAY
                base = {HOME: p_home, AWAY: 1.0 - p_home}
                return _observation(row, None, outcome, probabilities(spec, period, None, ctx), base)

            return estimate_winner

        model = PointsModel(xi=xi).fit(past, period, as_of)
        base_fit = LeagueAveragePoints(xi=xi).fit(past, period, as_of)
        if spec.kind is MarketKind.total:
            line = main_line([h + a for h, a in history])
        elif spec.kind is MarketKind.team_total:
            line = main_line([h if side == "home" else a for h, a in history])
        else:
            line = -main_line([h - a for h, a in history])

        def estimate(row: StatRow) -> MarketObservation | None:
            pair = row.pair(period, "points")
            if pair is None or base_fit is None:
                return None
            ctx = EventContext(row.home, row.away, None, {(key, period): model})
            probs = probabilities(spec, period, line, ctx, side=side)
            if spec.kind is MarketKind.total:
                outcome = _over_under_outcome(pair[0] + pair[1], line)
                base = base_fit.total(row.home, row.away, line)
            elif spec.kind is MarketKind.team_total:
                assert side is not None
                value = pair[0] if side == "home" else pair[1]
                outcome = _over_under_outcome(value, line, f"{side}_")
                base = base_fit.team_total(row.home, row.away, side, line)
            else:
                outcome = HOME if pair[0] - pair[1] + line > 0 else AWAY
                base = base_fit.handicap(row.home, row.away, line)
            return _observation(row, line, outcome, probs, base)

        return estimate

    return fit


FOOTBALL_MARKETS: list[tuple[str, Period, str | None, Fit]] = [
    ("football.goals", Period.full, None, football_total_fit("football.goals", Period.full, "goals")),
    ("football.goals", Period.first_half, None, football_total_fit("football.goals", Period.first_half, "goals")),
    ("football.corners", Period.full, None, football_total_fit("football.corners", Period.full, "corners")),
    ("football.fouls", Period.full, None, football_total_fit("football.fouls", Period.full, "fouls")),
    (
        "football.yellow_cards",
        Period.full,
        None,
        football_total_fit("football.yellow_cards", Period.full, "yellow_cards"),
    ),
    ("football.double_chance", Period.full, None, football_score_fit("football.double_chance")),
    ("football.both_score", Period.full, None, football_score_fit("football.both_score")),
    ("football.draw_no_bet", Period.full, None, football_score_fit("football.draw_no_bet")),
]
SIDES = (HOME, AWAY)
#: Los del registro del 2026-12-26 (bloque O1): 9 filas del futbol y 17 del baloncesto.
FOOTBALL_O1: list[tuple[str, Period, str | None, Fit]] = [
    ("football.goals", Period.second_half, None, football_total_fit("football.goals", Period.second_half, "goals")),
    *(
        ("football.team_goals", period, side, football_total_fit("football.team_goals", period, "goals", side))
        for period in (Period.full, *HALVES)
        for side in SIDES
    ),
    *(
        ("football.team_corners", Period.full, side,
         football_total_fit("football.team_corners", Period.full, "corners", side))
        for side in SIDES
    ),
]  # fmt: skip
#: Los del registro del 2026-12-26 (bloque O2): 10 filas del futbol, solo el partido completo.
FOOTBALL_O2: list[tuple[str, Period, str | None, Fit]] = [
    *(
        (f"football.{stat}", Period.full, None, football_total_fit(f"football.{stat}", Period.full, stat))
        for stat in ("shots", "shots_on_target")
    ),
    *(
        (f"football.team_{stat}", Period.full, side, football_total_fit(f"football.team_{stat}", Period.full, stat, side))
        for stat in ("shots", "shots_on_target", "fouls", "yellow_cards")
        for side in SIDES
    ),
]

BASKETBALL_MARKETS: list[tuple[str, Period, str | None, Fit]] = [
    ("basketball.winner", Period.full, None, basketball_fit("basketball.winner", Period.full)),
    ("basketball.points", Period.full, None, basketball_fit("basketball.points", Period.full)),
    ("basketball.points", Period.first_half, None, basketball_fit("basketball.points", Period.first_half)),
    ("basketball.team_points", Period.full, "home", basketball_fit("basketball.team_points", Period.full, "home")),
    ("basketball.team_points", Period.full, "away", basketball_fit("basketball.team_points", Period.full, "away")),
    ("basketball.handicap", Period.full, None, basketball_fit("basketball.handicap", Period.full)),
]
BASKETBALL_O1: list[tuple[str, Period, str | None, Fit]] = [
    *(
        ("basketball.points", period, None, basketball_fit("basketball.points", period, xi=NBA_PERIOD_XI))
        for period in (Period.second_half, *QUARTERS)
    ),
    *(
        ("basketball.team_points", period, side, basketball_fit("basketball.team_points", period, side, NBA_PERIOD_XI))
        for period in (*HALVES, *QUARTERS)
        for side in SIDES
    ),
]
#: Los del registro del 2026-12-26 (segunda parte del bloque O2): la NBA, 4 filas.
NBA_TEAM_COUNTS = CountModel(xi=NBA_PERIOD_XI, min_matches=10, max_count=100)
BASKETBALL_O2: list[tuple[str, Period, str | None, Fit]] = [
    (f"basketball.team_{stat}", Period.full, side,
     football_total_fit(f"basketball.team_{stat}", Period.full, stat, side, NBA_TEAM_COUNTS))
    for stat in TEAM_BOX_STATS
    for side in SIDES
]  # fmt: skip

# --------------------------------------------------------------------------
# Salida
# --------------------------------------------------------------------------


def file_stem(key: str, period: Period, side: str | None) -> str:
    return f"{key}__{period.value}" + (f"__{side}" if side else "")


def write_rows(path: Path, observations: Sequence[MarketObservation]) -> None:
    options = sorted({o for obs in observations for o in obs.model})
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(
            ["date", "competition", "event_id", "line", "outcome"]
            + [f"model_{o}" for o in options]
            + [f"baseline_{o}" for o in options]
        )
        for obs in observations:
            writer.writerow(
                [obs.date.isoformat(), obs.competition, obs.event_id, "" if obs.line is None else obs.line, obs.outcome]
                + [repr(obs.model[o]) for o in options]
                + [repr(obs.baseline[o]) for o in options]
            )


def run(rows: Sequence[StatRow], markets: Sequence[tuple[str, Period, str | None, Fit]], out: Path) -> int:
    out.mkdir(parents=True, exist_ok=True)
    seasons = holdout_seasons_by_competition(rows)
    print("Temporadas de prueba:", seasons)
    for key, period, side, fit in markets:
        observations = walk_forward_market(rows, seasons, fit)
        path = out / f"{file_stem(key, period, side)}.csv"
        write_rows(path, observations)
        print(f"{file_stem(key, period, side)}: {len(observations)} partidos -> {path}")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("sport", choices=("football", "basketball"))
    parser.add_argument("--data", required=True, help="carpeta con los archivos de la fuente")
    parser.add_argument("--out", required=True, help="carpeta donde van los CSV por mercado")
    parser.add_argument("--markets", nargs="*", help="solo estos mercados; por defecto, todos los del deporte")
    parser.add_argument("--o1", action="store_true", help="solo las filas del registro del 2026-12-26 (bloque O1)")
    parser.add_argument("--o2", action="store_true", help="solo las filas del bloque O2")
    args = parser.parse_args(argv)
    data = Path(args.data)
    loader: Callable[[Sequence[Path]], list[StatRow]]
    if args.sport == "football":
        football = FOOTBALL_O2 if args.o2 else FOOTBALL_O1 if args.o1 else FOOTBALL_MARKETS
        loader, markets, pattern = load_football_rows, football, "*_*.csv"
    elif args.o2:
        loader, markets, pattern = load_nba_team_rows, BASKETBALL_O2, "nba_players_*.json"
    else:
        loader, markets, pattern = load_nba_rows, BASKETBALL_O1 if args.o1 else BASKETBALL_MARKETS, "nba_*.json"
    if args.markets:
        unknown = set(args.markets) - {m[0] for m in markets}
        if unknown:
            print(f"Mercados que no se miden aqui: {', '.join(sorted(unknown))}")
            return 1
        markets = [m for m in markets if m[0] in args.markets]
    paths = sorted(data.glob(pattern))
    if not paths:
        print(f"No hay archivos {pattern} en {data}")
        return 1
    return run(loader(paths), markets, Path(args.out))


if __name__ == "__main__":
    sys.exit(main())
