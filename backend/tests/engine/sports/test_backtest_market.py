"""Tests del tramo A del criterio alterno (§8.5, mercados sin cuotas historicas).

Tramo A: la log-loss media del modelo menos la de la linea base, en los
partidos de prueba, con un intervalo bootstrap entero por debajo de 0, al nivel
1 - 0,05/k, y con al menos 1.000 partidos.
"""

import json
import math
from pathlib import Path

import numpy as np
import pytest

from app.engine.sports.backtest import (
    MIN_TRAMO_A_EVENTS,
    TRAMO_A_K,
    MarketRow,
    baseline_rate,
    tramo_a,
    tramo_a_confidence,
)
from app.engine.sports.markets import Sport
from scripts import backtest_sports as cli


def test_linea_base_con_laplace() -> None:
    # 3 de 4 por encima de 9,5: (3 + 1) / (4 + 2).
    assert baseline_rate([10, 12, 8, 11], 9.5) == pytest.approx(4 / 6)


def test_linea_base_sin_historia_es_un_medio() -> None:
    assert baseline_rate([], 2.5) == 0.5


def test_linea_base_en_linea_entera_no_cuenta_el_empate_como_mas() -> None:
    # 10 exacto no es "mas de 10".
    assert baseline_rate([10, 10, 11], 10) == pytest.approx(2 / 5)


def test_nivel_del_intervalo_por_k() -> None:
    assert tramo_a_confidence(6) == pytest.approx(0.991667, abs=1e-5)
    assert tramo_a_confidence(12) == pytest.approx(0.995833, abs=1e-5)
    assert tramo_a_confidence(3) == pytest.approx(0.983333, abs=1e-5)


def test_k_por_deporte_es_el_de_la_tabla() -> None:
    assert TRAMO_A_K == {Sport.football: 11, Sport.basketball: 12, Sport.tennis: 3}


def _filas(n: int, modelo_sabe: bool, seed: int = 1) -> list[MarketRow]:
    """Partidos simulados de un mercado mas/menos con la probabilidad real `p`.

    La linea base dice siempre 0,5. El modelo dice `p` si sabe, o lo mismo que
    la linea base si no.
    """
    rng = np.random.default_rng(seed)
    filas = []
    for _ in range(n):
        p = float(rng.uniform(0.25, 0.75))
        sale_mas = bool(rng.random() < p)
        modelo = (p, 1 - p) if modelo_sabe else (0.5, 0.5)
        filas.append(MarketRow(model_probs=modelo, baseline_probs=(0.5, 0.5), outcome_index=0 if sale_mas else 1))
    return filas


def test_tramo_a_falla_contra_un_modelo_que_es_la_linea_base() -> None:
    informe = tramo_a(_filas(1500, modelo_sabe=False), k=6)
    assert informe.passed is False
    assert informe.events == 1500
    assert informe.log_loss_diff == pytest.approx(0.0)
    assert informe.ci is not None and informe.ci.high >= 0.0
    assert informe.confidence == pytest.approx(1 - 0.05 / 6)


def test_tramo_a_pasa_con_un_modelo_que_sabe_mas() -> None:
    informe = tramo_a(_filas(1500, modelo_sabe=True), k=6)
    assert informe.passed is True
    assert informe.ci is not None and informe.ci.high < 0.0
    assert informe.model_log_loss < informe.baseline_log_loss
    assert informe.reasons == ()


def test_tramo_a_con_menos_de_1000_partidos_no_pasa() -> None:
    informe = tramo_a(_filas(MIN_TRAMO_A_EVENTS - 1, modelo_sabe=True), k=6)
    assert informe.passed is False
    assert any("1000" in r for r in informe.reasons)


def test_tramo_a_sin_partidos_no_pasa() -> None:
    informe = tramo_a([], k=6)
    assert informe.passed is False
    assert informe.ci is None
    assert math.isnan(informe.log_loss_diff)


def test_fila_con_probabilidades_que_no_suman_1_se_rechaza() -> None:
    with pytest.raises(ValueError):
        MarketRow(model_probs=(0.6, 0.6), baseline_probs=(0.5, 0.5), outcome_index=0)
    with pytest.raises(ValueError):
        MarketRow(model_probs=(0.6, 0.4), baseline_probs=(0.5, 0.5, 0.0), outcome_index=0)
    with pytest.raises(ValueError):
        MarketRow(model_probs=(0.6, 0.4), baseline_probs=(0.5, 0.5), outcome_index=2)


def test_informe_en_json() -> None:
    informe = tramo_a(_filas(1200, modelo_sabe=True), k=6)
    datos = json.loads(json.dumps(informe.to_json()))
    assert datos["criterion"] == "tramo_a"
    # Pasar el tramo A no valida el mercado: sin el tramo B sigue sin medir.
    assert "passed" not in datos
    assert datos["tramo_a_passed"] is True
    assert datos["market_verdict"] == "sin medir"
    assert datos["events"] == 1200
    assert datos["k"] == 6
    assert set(datos["ci"]) == {"low", "high"}


# --------------------------------------------------------------------------
# Subcomando `market` del script
# --------------------------------------------------------------------------


def _csv(path: Path, filas: list[MarketRow]) -> None:
    lineas = ["date,outcome,model_over,model_under,baseline_over,baseline_under"]
    for i, f in enumerate(filas):
        salida = "over" if f.outcome_index == 0 else "under"
        lineas.append(
            f"2024-01-{1 + i % 28:02d},{salida},{f.model_probs[0]},{f.model_probs[1]},"
            f"{f.baseline_probs[0]},{f.baseline_probs[1]}"
        )
    path.write_text("\n".join(lineas) + "\n", encoding="utf-8")


def test_subcomando_market_escribe_el_informe_una_sola_vez(tmp_path: Path) -> None:
    datos = tmp_path / "corners.csv"
    _csv(datos, _filas(1100, modelo_sabe=True))
    informe = tmp_path / "corners.report.json"
    argv = ["market", "--market", "football.corners", "--data", str(datos), "--report", str(informe)]
    assert cli.main(argv) == 0
    escrito = json.loads(informe.read_text(encoding="utf-8"))
    assert escrito["market_key"] == "football.corners"
    assert escrito["k"] == 11
    assert escrito["tramo_a_passed"] is True
    assert escrito["market_verdict"] == "sin medir"
    assert escrito["data_fingerprint"]
    # La prueba se corre una sola vez: no se sobrescribe un informe.
    assert cli.main(argv) != 0


def test_subcomando_market_rechaza_un_mercado_desconocido(tmp_path: Path) -> None:
    datos = tmp_path / "x.csv"
    _csv(datos, _filas(10, modelo_sabe=True))
    argv = ["market", "--market", "football.offsides", "--data", str(datos), "--report", str(tmp_path / "r.json")]
    assert cli.main(argv) != 0


def test_subcomando_market_rechaza_una_salida_que_no_es_del_mercado(tmp_path: Path) -> None:
    datos = tmp_path / "x.csv"
    datos.write_text(
        "date,outcome,model_over,model_under,baseline_over,baseline_under\n2024-01-01,home,0.5,0.5,0.5,0.5\n",
        encoding="utf-8",
    )
    argv = ["market", "--market", "football.corners", "--data", str(datos), "--report", str(tmp_path / "r.json")]
    assert cli.main(argv) != 0


def test_fila_con_probabilidad_cero_en_lo_que_salio_se_rechaza() -> None:
    # Un cero en la opcion que salio suma 34,5 nats a esa estimacion y puede
    # firmar un "pasa" falso: es un dato mal armado, no una estimacion.
    with pytest.raises(ValueError):
        MarketRow(model_probs=(0.5, 0.4, 0.1), baseline_probs=(0.5, 0.5, 0.0), outcome_index=2)
    with pytest.raises(ValueError):
        MarketRow(model_probs=(0.0, 1.0), baseline_probs=(0.5, 0.5), outcome_index=0)


def _csv_crudo(path: Path, encabezado: str, filas: list[str]) -> None:
    path.write_text(encabezado + "\n" + "\n".join(filas) + "\n", encoding="utf-8")


def test_subcomando_market_exige_la_devolucion_en_las_dos_estimaciones(tmp_path: Path) -> None:
    datos = tmp_path / "x.csv"
    _csv_crudo(
        datos,
        "date,outcome,model_over,model_under,model_void,baseline_over,baseline_under",
        ["2024-01-01,void,0.45,0.45,0.10,0.5,0.5"],
    )
    argv = ["market", "--market", "football.corners", "--data", str(datos), "--report", str(tmp_path / "r.json")]
    assert cli.main(argv) != 0
    assert not (tmp_path / "r.json").exists()


def test_subcomando_market_no_rellena_un_valor_vacio_con_cero(tmp_path: Path) -> None:
    datos = tmp_path / "x.csv"
    _csv_crudo(
        datos,
        "date,outcome,model_over,model_under,model_void,baseline_over,baseline_under,baseline_void",
        ["2024-01-01,over,0.45,0.45,0.10,0.5,0.5,"],
    )
    argv = ["market", "--market", "football.corners", "--data", str(datos), "--report", str(tmp_path / "r.json")]
    assert cli.main(argv) != 0


def test_tramo_a_por_partido_cuenta_partidos_y_no_filas() -> None:
    from app.engine.sports.backtest import MarketRow, tramo_a_by_event

    mejor = MarketRow((0.8, 0.2), (0.5, 0.5), 0)
    # Muchas filas de un solo partido no hacen 1.000 partidos ni un intervalo.
    informe = tramo_a_by_event([("p1", mejor)] * 2_000, k=12, samples=200)
    assert informe.events == 1
    assert informe.ci is None
    assert not informe.passed


def test_tramo_a_por_partido_pesa_igual_cada_partido() -> None:
    from app.engine.sports.backtest import MarketRow, log_loss, tramo_a_by_event

    bueno = MarketRow((0.8, 0.2), (0.5, 0.5), 0)
    malo = MarketRow((0.2, 0.8), (0.5, 0.5), 0)
    filas = [("a", bueno)] * 9 + [("b", malo)]
    informe = tramo_a_by_event(filas, k=12, samples=200)
    d_bueno = log_loss(bueno.model_probs, 0) - log_loss(bueno.baseline_probs, 0)
    d_malo = log_loss(malo.model_probs, 0) - log_loss(malo.baseline_probs, 0)
    assert informe.events == 2
    assert abs(informe.log_loss_diff - (d_bueno + d_malo) / 2) < 1e-12


def test_tramo_a_por_partido_pasa_con_mil_partidos_claros() -> None:
    from app.engine.sports.backtest import MarketRow, tramo_a_by_event

    filas = [(f"p{i}", MarketRow((0.8, 0.2), (0.5, 0.5), 0 if i % 10 else 1)) for i in range(1_200)]
    filas += [(f"p{i}", MarketRow((0.7, 0.3), (0.5, 0.5), 0)) for i in range(1_200)]
    informe = tramo_a_by_event(filas, k=12, samples=500)
    assert informe.events == 1_200
    assert informe.passed, informe.reasons
