"""Casas cuya linea de un total, o del handicap asiatico, no concuerda con las demas.

Un proveedor puede publicar un tramo o un equipo por otro (BetVictor, el 2026-12-26:
la primera mitad como primer cuarto). Esa linea parece una cuota buenisima y saldria
primera. Aqui se compara cada casa con las otras en el mismo mercado, tramo y lado.
"""

from __future__ import annotations

from collections.abc import Hashable, Mapping
from statistics import median
from typing import TypeVar

Book = TypeVar("Book", bound=Hashable)

#: Diferencia de probabilidad implicita (sin margen) en una misma linea.
MAX_PROBABILITY_GAP = 0.15
#: Diferencia de la linea principal con la mediana: en parte de ella y en unidades del
#: dato. Tienen que pasarse las dos: en los goles, de 1,5 a 2,5 es un salto normal.
MAX_LINE_GAP = 0.25
MIN_LINE_GAP = 1.5
#: Una linea es la principal de la casa si sus dos lados quedan asi de cerca del 50 %.
_BALANCED = 0.10


def _reference(values: Mapping[Book, float], book: Book) -> float:
    """La mediana de todas; con dos casas, la otra."""
    if len(values) == 2:
        return next(v for b, v in values.items() if b != book)
    return median(values.values())


def outlier_books(quotes: Mapping[Book, Mapping[float, tuple[float, float]]]) -> frozenset[Book]:
    """`quotes`: casa -> linea -> (cuota de "mas", cuota de "menos"); en el handicap, la
    linea del local y las cuotas del local y del visitante.

    Con dos casas que no concuerdan salen las dos: no se sabe cual esta mal. Con una
    sola no hay con que comparar, y se queda.
    """
    by_line: dict[float, dict[Book, float]] = {}
    main: dict[Book, float] = {}
    for book, lines in quotes.items():
        over = {line: (1 / o) / (1 / o + 1 / u) for line, (o, u) in lines.items()}
        for line, p in over.items():
            by_line.setdefault(line, {})[book] = p
        if over:
            line = min(over, key=lambda x: (abs(over[x] - 0.5), x))
            if abs(over[line] - 0.5) <= _BALANCED:
                main[book] = line
    bad: set[Book] = set()
    for probs in by_line.values():
        if len(probs) > 1:
            bad.update(b for b, p in probs.items() if abs(p - _reference(probs, b)) > MAX_PROBABILITY_GAP)
    if len(main) > 1:
        for book, line in main.items():
            ref = _reference(main, book)
            if abs(line - ref) > max(MIN_LINE_GAP, MAX_LINE_GAP * abs(ref)):
                bad.add(book)
    return frozenset(bad)
