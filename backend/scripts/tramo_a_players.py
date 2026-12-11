"""Tramo A de los mercados de jugador de la NBA (PLATAFORMA_COMPLETA.md §8.5,
criterio alterno). Herramienta interna; corre una sola vez por mercado.

    python -m scripts.tramo_a_players --data data/sports/nba_players --out data/sports/tramo_a

Lee los JSON de `scripts/download_nba_players.py` y escribe un informe por
mercado (`<mercado>.json`), que se copia tal cual a la version 1 del mercado.

Lo que se fijo antes de correr (registro del 2026-12-11):

- Datos: API-NBA, temporadas 2022 a 2025 (2022-23 a 2025-26), temporada
  regular y playoffs, partidos terminados. Prueba: las dos ultimas (2024 y
  2025); las anteriores solo alimentan.
- Walk-forward como en produccion (`Analyzer`): para los partidos de cada dia
  UTC se ajustan el modelo (`PlayerPropModel()`, parametros por defecto) y la
  linea base (`PlayerSeasonAverage()`) con los partidos de dias anteriores, en
  la ventana de 730 dias.
- Filas: los jugadores con minutos > 0 en el partido (el que no juega es
  devolucion), que estiman el modelo y la linea base (>= 10 partidos jugados
  en la temporada). Sin una de las dos, la fila no entra.
- Linea: `main_line` de los valores del jugador en la temporada hasta la fecha
  (piso de la mediana + 0,5). Sale "mas" si el valor pasa la linea.
- Condicion: `tramo_a_by_event`, k = 12, 10.000 remuestreos por partido.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import defaultdict
from collections.abc import Sequence
from datetime import UTC, date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.engine.sports.backtest import MarketRow, tramo_a_by_event  # noqa: E402
from app.engine.sports.markets import PLAYER_MARKETS  # noqa: E402
from app.engine.sports.models.basketball_players import (  # noqa: E402
    PlayerGame,
    PlayerPropModel,
    PlayerSeasonAverage,
)
from app.engine.sports.walk_forward_market import main_line  # noqa: E402

TEST_SEASONS = ("2024", "2025")
#: Mercados de jugador del baloncesto en el catalogo del cliente (§8.5).
K = 12


def load_games(paths: Sequence[Path]) -> list[PlayerGame]:
    out: list[PlayerGame] = []
    for path in paths:
        for g in json.loads(path.read_text(encoding="utf-8")):
            day = datetime.fromisoformat(g["starts_at"]).astimezone(UTC).date()
            for p in g["players"]:
                if p["minutes"] is None:
                    continue  # sin minutos no se sabe si jugo: como en `player_games`
                team, opponent = (g["home"], g["away"]) if p["side"] == "home" else (g["away"], g["home"])
                stats = {k: float(p[k]) for k in ("points", "rebounds", "assists") if p[k] is not None}
                out.append(
                    PlayerGame(
                        event_id=str(g["game"]), competition="12", season=str(g["season"]), date=day,
                        player=str(p["id"]), team=team, opponent=opponent, minutes=float(p["minutes"]),
                        stats=stats,
                    )  # fmt: skip
                )
    out.sort(key=lambda r: (r.date, r.event_id, r.player))
    return out


def market_rows(games: Sequence[PlayerGame], components: Sequence[str]) -> tuple[list[tuple[str, MarketRow]], int]:
    """Las filas de prueba de un mercado y cuantos jugadores no entraron."""
    model, baseline = PlayerPropModel(), PlayerSeasonAverage()
    by_day: dict[date, list[PlayerGame]] = defaultdict(list)
    for g in games:
        if g.season in TEST_SEASONS:
            by_day[g.date].append(g)
    teams: dict[str, tuple[str, str]] = {}
    rows: list[tuple[str, MarketRow]] = []
    skipped = 0
    for day in sorted(by_day):
        fitted = model.fit(games, components, day)
        base = baseline.fit(games, components, day)
        for g in by_day[day]:
            value = g.value(components)
            if not g.played or value is None:
                continue
            home, away = teams.setdefault(g.event_id, (g.team, g.opponent))
            history = base.season_values(g.player, g.season)
            if len(history) < baseline.min_games:
                skipped += 1
                continue
            line = main_line(history)
            m, _ = fitted.estimate(g.player, home, away, line)
            b, _ = base.estimate(g.player, g.season, line)
            if m is None or b is None:
                skipped += 1
                continue
            outcome = 0 if value > line else 1
            rows.append((g.event_id, MarketRow((m["over"], m["under"]), (b["over"], b["under"]), outcome)))
    return rows, skipped


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--market", action="append", help="solo estos mercados (por defecto, los siete)")
    args = parser.parse_args(argv)
    games = load_games(sorted(args.data.glob("nba_players_*.json")))
    args.out.mkdir(parents=True, exist_ok=True)
    for key, components in PLAYER_MARKETS.items():
        if args.market and key not in args.market:
            continue
        start = time.monotonic()
        rows, skipped = market_rows(games, components)
        report = tramo_a_by_event(rows, k=K).to_json()
        report.update(
            {
                "player_rows": len(rows),
                "player_rows_skipped": skipped,
                "test_seasons": list(TEST_SEASONS),
                "data": "API-NBA 2022-23 a 2025-26, temporada regular y playoffs",
                "run_at": datetime.now(UTC).date().isoformat(),
            }
        )
        (args.out / f"{key}.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
        print(
            f"{key}: partidos={report['events']} filas={len(rows)} diff={report['log_loss_diff']} "
            f"ci={report['ci']} pasa={report['tramo_a_passed']} ({time.monotonic() - start:.0f} s)"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
