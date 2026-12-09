"""Tests del script de filas del tramo A (`scripts/tramo_a_sports.py`)."""

from __future__ import annotations

import csv
import json
from datetime import date, timedelta
from pathlib import Path

import numpy as np

from scripts import backtest_sports as cli
from scripts import tramo_a_sports as tramo

COLUMNAS = ["Div", "Date", "HomeTeam", "AwayTeam", "FTHG", "FTAG", "HTHG", "HTAG", "HC", "AC", "HF", "AF", "HY", "AY"]


def _temporadas_football_data(carpeta: Path, temporadas: int = 4) -> None:
    rng = np.random.default_rng(5)
    equipos = [f"E{i}" for i in range(8)]
    for t in range(temporadas):
        anio = 2020 + t
        filas = []
        for semana in range(36):
            dia = date(anio, 8, 10) + timedelta(days=7 * semana)
            orden = [str(e) for e in rng.permutation(equipos)]
            for k in range(0, 8, 2):
                ht = rng.poisson(0.7, 2)
                filas.append(
                    {
                        "Div": "X1", "Date": dia.strftime("%d/%m/%Y"), "HomeTeam": orden[k], "AwayTeam": orden[k + 1],
                        "FTHG": ht[0] + rng.poisson(0.8), "FTAG": ht[1] + rng.poisson(0.6), "HTHG": ht[0], "HTAG": ht[1],
                        "HC": rng.poisson(5.5), "AC": rng.poisson(4.5), "HF": rng.poisson(11), "AF": rng.poisson(12),
                        "HY": rng.poisson(1.8), "AY": rng.poisson(2.1),
                    }  # fmt: skip
                )
        with (carpeta / f"X1_{str(anio)[2:]}{str(anio + 1)[2:]}.csv").open("w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=COLUMNAS)
            w.writeheader()
            w.writerows(filas)


def test_filas_del_futbol_y_tramo_a_con_tramo(tmp_path: Path) -> None:
    datos = tmp_path / "fd"
    datos.mkdir()
    _temporadas_football_data(datos)
    salida = tmp_path / "tramo_a"
    assert tramo.main(["football", "--data", str(datos), "--out", str(salida)]) == 0
    corners = salida / "football.corners__full.csv"
    with corners.open(encoding="utf-8") as fh:
        filas = list(csv.DictReader(fh))
    # Dos temporadas de prueba de 144 partidos.
    assert len(filas) == 288
    assert {f["line"] for f in filas} <= {"8.5", "9.5", "10.5", "11.5"}
    assert (salida / "football.goals__first_half.csv").exists()

    informe = salida / "corners.json"
    argv = ["market", "--market", "football.corners", "--period", "full", "--data", str(corners), "--report", str(informe)]
    assert cli.main(argv) == 0
    escrito = json.loads(informe.read_text(encoding="utf-8"))
    assert (escrito["market_key"], escrito["period"], escrito["side"]) == ("football.corners", "full", None)
    assert escrito["events"] == 288


def test_market_pide_el_lado_en_los_puntos_por_equipo(tmp_path: Path) -> None:
    datos = tmp_path / "x.csv"
    datos.write_text("date,outcome,model_home_over,model_home_under,baseline_home_over,baseline_home_under\n")
    base = ["market", "--market", "basketball.team_points", "--data", str(datos)]
    assert cli.main([*base, "--report", str(tmp_path / "a.json")]) == 1
    assert cli.main([*base, "--side", "home", "--report", str(tmp_path / "b.json")]) == 0
    assert cli.main([*base, "--period", "first_half", "--side", "home", "--report", str(tmp_path / "c.json")]) == 1


def test_nba_sin_pretemporada_ni_exhibicion(tmp_path: Path) -> None:
    def juego(n: int, dia: str, local: str, visita: str) -> dict[str, object]:
        puntos = {"quarter_1": 25, "quarter_2": 30, "quarter_3": 28, "quarter_4": 27, "over_time": None, "total": 110}
        return {
            "id": n, "date": f"{dia}T00:00:00+00:00", "status": {"short": "FT"},
            "teams": {"home": {"name": local}, "away": {"name": visita}},
            "scores": {"home": puntos, "away": {**puntos, "total": 100}},
        }  # fmt: skip

    juegos = [juego(i, "2023-11-01", "A", "B") for i in range(25)]
    juegos.append(juego(100, "2023-10-10", "A", "B"))  # pretemporada
    juegos.append(juego(101, "2024-02-18", "East", "West"))  # All-Star
    (tmp_path / "nba_2023-2024.json").write_text(json.dumps({"response": juegos}), encoding="utf-8")
    filas = tramo.load_nba_rows([tmp_path / "nba_2023-2024.json"])
    assert len(filas) == 25
    assert filas[0].pair(tramo.Period.first_half, "points") == (55.0, 55.0)
