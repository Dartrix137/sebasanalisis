"""Regla de producto: en el codigo de deportes, nunca `prediction`, `predict` ni `forecast`."""

from __future__ import annotations

import re
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[3]
ARCHIVOS = sorted((RAIZ / "app" / "engine" / "sports").rglob("*.py")) + [
    RAIZ / "scripts" / "tramo_a_sports.py",
    RAIZ / "scripts" / "backtest_sports.py",
]
PROHIBIDO = re.compile(r"predict|forecast|prediccion|predicción", re.IGNORECASE)


def test_ningun_nombre_predictivo_en_el_codigo_de_deportes() -> None:
    hallados = [
        f"{path.relative_to(RAIZ)}:{n}: {linea.strip()}"
        for path in ARCHIVOS
        for n, linea in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1)
        if PROHIBIDO.search(linea)
    ]
    assert hallados == []
