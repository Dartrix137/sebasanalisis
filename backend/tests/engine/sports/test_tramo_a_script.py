"""Tests del script de filas del tramo A (`scripts/tramo_a_sports.py`)."""

from __future__ import annotations

import csv
import json
import random
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import numpy as np
import pytest

from scripts import backtest_sports as cli
from scripts import tramo_a_sports as tramo

COLUMNAS = ["Div", "Date", "HomeTeam", "AwayTeam", "FTHG", "FTAG", "HTHG", "HTAG", "HC", "AC", "HF", "AF", "HY", "AY",
            "HS", "AS", "HST", "AST"]  # fmt: skip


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
                        "HS": 11 + k, "AS": 9 + semana % 4, "HST": 4, "AST": 3 + k % 3,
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


def test_filas_de_los_mercados_del_resultado(tmp_path: Path) -> None:
    datos = tmp_path / "fd"
    datos.mkdir()
    _temporadas_football_data(datos)
    salida = tmp_path / "tramo_a"
    claves = ["football.double_chance", "football.both_score", "football.draw_no_bet"]
    pedido = ["football", "--data", str(datos), "--out", str(salida), "--markets", *claves]
    assert tramo.main(pedido) == 0
    # Solo lo pedido.
    assert sorted(p.stem for p in salida.iterdir()) == sorted(f"{c}__full" for c in claves)

    def filas(clave: str) -> list[dict[str, str]]:
        with (salida / f"{clave}__full.csv").open(encoding="utf-8") as fh:
            return list(csv.DictReader(fh))

    # La doble oportunidad se guarda con los tres resultados; el informe la parte en tres si o no.
    doble, sin_empate = filas("football.double_chance"), filas("football.draw_no_bet")
    assert len(doble) == len(sin_empate) == 288
    for d, s in zip(doble, sin_empate, strict=True):
        assert (d["model_home"], d["model_draw"]) == (s["model_home"], s["model_void"])
        assert (d["outcome"] == "draw") == (s["outcome"] == "void")
    # La linea base es la misma en toda la semana, y ninguna de las dos es un cero.
    assert all(float(d[f"baseline_{o}"]) > 0 for d in doble for o in ("home", "draw", "away"))
    assert {f["outcome"] for f in filas("football.both_score")} == {"yes", "no"}

    for clave in claves:
        informe = salida / f"{clave}.json"
        archivo = str(salida / f"{clave}__full.csv")
        assert cli.main(["market", "--market", clave, "--data", archivo, "--report", str(informe)]) == 0
        escrito = json.loads(informe.read_text(encoding="utf-8"))
        # Un partido cuenta una vez, aunque la doble oportunidad traiga tres opciones.
        assert (escrito["market_key"], escrito["events"], escrito["k"]) == (clave, 288, 30)


def test_filas_del_bloque_o1(tmp_path: Path) -> None:
    datos = tmp_path / "fd"
    datos.mkdir()
    _temporadas_football_data(datos)
    salida = tmp_path / "o1"
    pedido = ["football", "--data", str(datos), "--out", str(salida), "--o1", "--markets"]
    assert tramo.main([*pedido, "football.goals", "football.team_goals"]) == 0
    tramos = [f"football.team_goals__{p}__{s}" for p in ("full", "first_half", "second_half") for s in ("home", "away")]
    assert sorted(p.stem for p in salida.iterdir()) == sorted(["football.goals__second_half", *tramos])

    def filas(nombre: str) -> list[dict[str, str]]:
        with (salida / f"{nombre}.csv").open(encoding="utf-8") as fh:
            return list(csv.DictReader(fh))

    crudos = {}
    for path in datos.iterdir():
        with path.open(encoding="utf-8") as fh:
            crudos.update({f"{path.stem}:{n}": f for n, f in enumerate(csv.DictReader(fh))})
    for f in filas("football.team_goals__second_half__away"):
        crudo = crudos[f["event_id"]]
        goles = int(crudo["FTAG"]) - int(crudo["HTAG"])
        assert f["outcome"] == ("away_over" if goles > float(f["line"]) else "away_under")
        assert float(f["model_away_over"]) + float(f["model_away_under"]) == pytest.approx(1.0)
        assert float(f["baseline_away_over"]) + float(f["baseline_away_under"]) == pytest.approx(1.0)
    # 9 filas del futbol y 17 del baloncesto: lo que suma cada una al k de su deporte.
    assert (len(tramo.FOOTBALL_O1), len(tramo.BASKETBALL_O1)) == (9, 17)


def test_filas_del_bloque_o2(tmp_path: Path) -> None:
    datos = tmp_path / "fd"
    datos.mkdir()
    _temporadas_football_data(datos)
    salida = tmp_path / "o2"
    pedido = ["football", "--data", str(datos), "--out", str(salida), "--o2", "--markets"]
    assert tramo.main([*pedido, "football.shots", "football.team_fouls"]) == 0
    assert sorted(p.stem for p in salida.iterdir()) == [
        "football.shots__full", "football.team_fouls__full__away", "football.team_fouls__full__home",
    ]  # fmt: skip
    crudos = {}
    for path in datos.iterdir():
        with path.open(encoding="utf-8") as fh:
            crudos.update({f"{path.stem}:{n}": f for n, f in enumerate(csv.DictReader(fh))})
    with (salida / "football.team_fouls__full__home.csv").open(encoding="utf-8") as fh:
        filas = list(csv.DictReader(fh))
    assert len(filas) == 288
    for f in filas:
        assert f["outcome"] == ("home_over" if int(crudos[f["event_id"]]["HF"]) > float(f["line"]) else "home_under")
    # Las 10 filas que suman al k del futbol, todas del partido completo.
    assert len(tramo.FOOTBALL_O2) == 10 and {str(m[1].value) for m in tramo.FOOTBALL_O2} == {"full"}


def test_filas_de_rebotes_y_asistencias_por_equipo(tmp_path: Path) -> None:
    azar = random.Random(5)
    equipos = [f"Equipo {n}" for n in range(6)]
    for anio in (2022, 2023, 2024):
        juegos = []
        for n in range(90):
            local, visita = azar.sample(equipos, 2)
            jugadores = [
                {"side": lado, "minutes": 60.0, "points": 10, "rebounds": azar.randint(5, 12), "assists": azar.randint(2, 7)}
                for lado in ("home", "away") for _ in range(4)
            ]  # fmt: skip
            jugadores.append({"side": "home", "minutes": 0.0, "points": None, "rebounds": None, "assists": None})
            dia = datetime(anio, 11, 1, 23, tzinfo=UTC) + timedelta(days=n)
            juegos.append({"game": f"{anio}{n}", "season": str(anio), "starts_at": dia.isoformat(), "home": local,
                           "away": visita, "players": jugadores})  # fmt: skip
        (tmp_path / f"nba_players_{anio}.json").write_text(json.dumps(juegos), encoding="utf-8")
    salida = tmp_path / "salida"
    assert tramo.main(["basketball", "--data", str(tmp_path), "--out", str(salida), "--o2"]) == 0
    assert sorted(p.stem for p in salida.iterdir()) == [
        f"basketball.team_{dato}__full__{lado}" for dato in ("assists", "rebounds") for lado in ("away", "home")
    ]
    crudos = {j["game"]: j for anio in (2023, 2024) for j in json.loads((tmp_path / f"nba_players_{anio}.json").read_text())}
    with (salida / "basketball.team_rebounds__full__home.csv").open(encoding="utf-8") as fh:
        filas = list(csv.DictReader(fh))
    assert filas
    for f in filas:
        suma = sum(p["rebounds"] or 0 for p in crudos[f["event_id"].split(":")[1]]["players"] if p["side"] == "home")
        assert f["outcome"] == ("home_over" if suma > float(f["line"]) else "home_under")


def test_doble_oportunidad_mide_cada_opcion_como_un_si_o_no() -> None:
    fila = cli.MarketRow((0.5, 0.3, 0.2), (0.4, 0.3, 0.3), 1)  # salio empate
    partes = cli.double_chance_rows(fila)
    assert [p.model_probs for p in partes] == [
        pytest.approx((0.8, 0.2)), pytest.approx((0.7, 0.3)), pytest.approx((0.5, 0.5))
    ]  # fmt: skip
    # Con empate ganan "local o empate" y "empate o visitante"; "gana cualquiera" no.
    assert [p.outcome_index for p in partes] == [0, 1, 0]


def test_market_pide_el_lado_en_los_puntos_por_equipo(tmp_path: Path) -> None:
    datos = tmp_path / "x.csv"
    datos.write_text("date,outcome,model_home_over,model_home_under,baseline_home_over,baseline_home_under\n")
    base = ["market", "--market", "basketball.team_points", "--data", str(datos)]
    assert cli.main([*base, "--report", str(tmp_path / "a.json")]) == 1
    assert cli.main([*base, "--side", "home", "--report", str(tmp_path / "b.json")]) == 0
    assert cli.main([*base, "--period", "set", "--side", "home", "--report", str(tmp_path / "c.json")]) == 1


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
    # El visitante suma 110 en los cuartos y 100 en el marcador: no cuadra, y no hay cuartos.
    assert filas[0].pair(tramo.Period.q3, "points") is None
