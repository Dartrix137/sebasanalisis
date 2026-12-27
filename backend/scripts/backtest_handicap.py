"""Backtest del handicap asiatico del futbol contra el cierre (PLATAFORMA_COMPLETA.md 8.5).

Herramienta interna, de una sola corrida: se niega a pisar un informe.

    python -m scripts.backtest_handicap --data data/sports/football --report data/sports/handicap_2026-12-26.json

Walk-forward como `walk_forward`: el Dixon-Coles de los goles, ajustado cada 7 dias solo con
partidos anteriores de la misma liga. Prueba: las dos ultimas temporadas de cada una. Cuotas
de football-data: `AHCh` (linea del local al cierre) y el promedio de las casas al cierre.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter
from collections.abc import Sequence
from dataclasses import asdict
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.engine.sports.backtest import DEFAULT_REFIT_DAYS  # noqa: E402
from app.engine.sports.events import Event  # noqa: E402
from app.engine.sports.handicap_backtest import HandicapGame, measure  # noqa: E402
from app.engine.sports.markets import Period  # noqa: E402
from app.engine.sports.models.counts import LeagueAverageCount, side_pmf  # noqa: E402
from app.engine.sports.models.dixon_coles import DixonColes  # noqa: E402
from app.engine.sports.probabilities import goal_handicap  # noqa: E402
from scripts.backtest_sports import _float  # noqa: E402
from scripts.tramo_a_sports import load_football_rows  # noqa: E402

TEST_SEASONS = ("2024-2025", "2025-2026")
COLUMNS = ("AHCh", "AvgCAHH", "AvgCAHA")


def read_odds(paths: Sequence[Path]) -> dict[str, tuple[float, float, float]]:
    """Por partido (`event_id` de `load_football_rows`): linea del local y las dos cuotas."""
    out: dict[str, tuple[float, float, float]] = {}
    for path in paths:
        with path.open(newline="", encoding="utf-8-sig", errors="replace") as fh:
            for n, raw in enumerate(csv.DictReader(fh)):
                line, home, away = (_float(raw.get(c)) for c in COLUMNS)
                if line is not None and home is not None and away is not None and min(home, away) > 1.0:
                    out[f"{path.stem}:{n}"] = (line, home, away)
    return out


def build(data: Path) -> tuple[list[HandicapGame], dict[str, str], Counter[str]]:
    paths = sorted(data.glob("*_*.csv"))
    rows, odds = load_football_rows(paths), read_odds(paths)
    games: list[tuple[str, HandicapGame]] = []
    season: dict[str, str] = {}
    skipped: Counter[str] = Counter()
    for league in sorted({r.competition for r in rows}):
        own = sorted((r for r in rows if r.competition == league), key=lambda r: (r.date, r.event_id))
        events = []
        for r in own:
            pair = r.pair(Period.full, "goals")
            if pair is not None:
                events.append(Event(r.event_id, league, r.season, r.date, r.home, r.away, int(pair[0]), int(pair[1])))
        fitted = base = fit_date = None
        for e in events:
            if e.season not in TEST_SEASONS:
                continue
            if e.event_id not in odds:
                skipped["sin cuotas de cierre"] += 1
                continue
            if fit_date is None or (e.date - fit_date).days >= DEFAULT_REFIT_DAYS:
                fitted, fit_date = DixonColes().fit(events, e.date), e.date
                base = LeagueAverageCount().fit(own, "goals", Period.full, e.date)
            matrix = None if fitted is None else fitted.score_matrix(e.home, e.away)
            if matrix is None or base is None:
                skipped["un equipo con pocos partidos"] += 1
                continue
            line, home, away = odds[e.event_id]
            average = np.outer(side_pmf(base.mean_home, base.alpha, 15), side_pmf(base.mean_away, base.alpha, 15))
            games.append((e.date.isoformat(), HandicapGame(
                e.event_id, e.home_score, e.away_score, line, {"home": home, "away": away},
                goal_handicap(matrix, line), goal_handicap(average, line),
            )))  # fmt: skip
            season[e.event_id] = e.season
    games.sort(key=lambda g: (g[0], g[1].group))
    return [g for _, g in games], season, skipped


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.report.exists():
        print(f"El informe {args.report} ya existe: la prueba se corre una sola vez")
        return 1
    games, season, skipped = build(args.data)
    result = measure(games)
    lines = Counter("cuarto" if (g.line * 2) % 1 else "entera" if g.line % 1 == 0 else "media" for g in games)
    report = {
        "market_key": "football.handicap", "period": "full", "criterion": "cuota de cierre",
        "test_seasons": list(TEST_SEASONS), "skipped": dict(skipped), "lines": dict(lines),
        **asdict(result), "primary": result.primary, "secondary": result.secondary, "passed": result.passed,
        "by_season": {
            s: {k: v for k, v in asdict(measure([g for g in games if season[g.group] == s])).items()
                if k in ("decided", "diff", "baseline_diff", "recommendations", "roi")}
            for s in TEST_SEASONS
        },
    }  # fmt: skip
    args.report.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(report, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
