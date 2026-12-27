"""Casas cuya linea no concuerda con las demas (`engine/sports/consensus.py`)."""

from __future__ import annotations

from app.engine.sports.consensus import outlier_books

PAREJA = (1.9, 1.9)


def test_una_mitad_publicada_como_cuarto_sale() -> None:
    # Las cuotas de la NBA del 2026-12-26: BetVictor mandaba la primera mitad.
    cuotas = {"Pinnacle": {29.5: (1.91, 1.93)}, "Betano": {27.5: (1.72, 2.0), 28.5: (1.93, 1.78)}, "BetVictor": {56.5: (1.88, 1.75)}}
    assert outlier_books(cuotas) == {"BetVictor"}


def test_un_tiempo_publicado_como_partido_se_nota_en_la_misma_linea() -> None:
    # En los goles las lineas estan juntas: lo que delata a la casa es la cuota.
    cuotas = {"A": {1.5: (1.30, 3.40)}, "B": {1.5: (1.33, 3.25)}, "C": {1.5: (2.60, 1.45)}}
    assert outlier_books(cuotas) == {"C"}


def test_dos_casas_que_no_concuerdan_salen_las_dos() -> None:
    assert outlier_books({"A": {57.5: PAREJA}, "B": {113.5: PAREJA}}) == {"A", "B"}


def test_diferencias_normales_se_quedan() -> None:
    assert outlier_books({"A": {1.5: PAREJA}, "B": {2.5: PAREJA}, "C": {2.5: PAREJA}}) == frozenset()
    assert outlier_books({"A": {220.5: PAREJA}, "B": {224.5: PAREJA}}) == frozenset()
    # Una escalera sin linea pareja no dice cual es la principal.
    assert outlier_books({"A": {28.5: PAREJA}, "B": {38.5: (11.0, 1.02)}}) == frozenset()


def test_una_sola_casa_o_ninguna_no_se_puede_comparar() -> None:
    assert outlier_books({"A": {56.5: PAREJA}}) == frozenset()
    assert outlier_books({}) == frozenset()


def test_un_handicap_con_el_signo_al_reves_sale() -> None:
    bien = {-1.0: (2.10, 1.75), -0.75: (1.95, 1.90)}
    # C publica la linea del visitante como si fuera la del local.
    cuotas = {"A": bien, "B": {**bien, 0.75: (1.22, 4.20)}, "C": {0.75: (1.95, 1.90)}}
    assert outlier_books(cuotas) >= {"C"}
