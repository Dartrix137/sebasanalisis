"""Baja de la API-NBA el detalle de jugadores de temporadas pasadas, para el
tramo A de los mercados de jugador (`scripts/tramo_a_players.py`).

Herramienta interna. Los archivos quedan fuera del repositorio (`data/` esta
ignorado por git). Usa la llave de `APISPORTS_KEY` del entorno; no la imprime.

    python -m scripts.download_nba_players 2022 2023 2024 2025 --out data/sports/nba_players

Una consulta por temporada y una por equipo (unas 31 por temporada). Escribe un
JSON por temporada con los partidos terminados de la temporada regular y los
playoffs (`ApiSportsNba.season_box_scores`).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import get_settings  # noqa: E402
from app.core.monitoring import quiet_http_client_logs  # noqa: E402
from app.sports_data.apisports_nba import ApiSportsNba  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("seasons", type=int, nargs="+")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    quiet_http_client_logs()
    key = get_settings().apisports_key
    if not key:
        print("Falta APISPORTS_KEY", file=sys.stderr)
        return 1
    provider = ApiSportsNba(api_key=key)
    args.out.mkdir(parents=True, exist_ok=True)
    for season in args.seasons:
        games = []
        for box in provider.season_box_scores(season):
            games.append(
                {
                    "game": box.game_ref,
                    "season": box.season,
                    "starts_at": box.starts_at.isoformat(),
                    "home": box.home_name,
                    "away": box.away_name,
                    "players": [
                        {
                            "id": p.player_ref,
                            "name": p.name,
                            "side": p.side,
                            "minutes": None if p.minutes is None else float(p.minutes),
                            "points": p.points,
                            "rebounds": p.rebounds,
                            "assists": p.assists,
                        }
                        for p in box.players
                    ],
                }
            )
        path = args.out / f"nba_players_{season}.json"
        path.write_text(json.dumps(games), encoding="utf-8")
        print(f"temporada {season}: {len(games)} partidos -> {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
