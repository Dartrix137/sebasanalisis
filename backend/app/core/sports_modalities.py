"""Antes del partido (`prematch`) y en vivo (`live`): que cubre cada deporte y que tiene
apagado el administrador (bloque E, 2026-12-26).

- **Cubierto** lo dice el codigo (`COVERED`): donde hay datos y un modelo. En vivo, solo
  los goles del futbol. El proveedor de baloncesto no da cuotas en vivo, y el tenis
  pediria un modelo propio (PLATAFORMA_COMPLETA.md 8.5). Lo que no se cubre no se puede
  encender desde el panel.
- **Apagado** lo dice `sports_modalities`. Sin fila, encendido.

Apagar una modalidad quita sus listados, sus analisis y su recomendacion. No detiene la
ingesta, la liquidacion ni la medicion, asi que volver a encenderla es inmediato, y no
toca lo que cada cuenta ya registro.
"""

from __future__ import annotations

from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engine.sports.markets import Sport
from app.models import SportsModality

Modality = Literal["prematch", "live"]
#: `none`: sin cobertura.
ModalityState = Literal["on", "off", "none"]

MODALITIES: tuple[Modality, ...] = ("prematch", "live")
COVERED: frozenset[tuple[str, Modality]] = frozenset(
    {(s.value, "prematch") for s in Sport} | {(Sport.football.value, "live")}
)


def states(db: Session) -> dict[tuple[str, Modality], ModalityState]:
    """Cada deporte y modalidad, en el orden del catalogo."""
    off = {(m.sport, m.modality) for m in db.scalars(select(SportsModality).where(SportsModality.enabled.is_(False)))}

    def state(key: tuple[str, Modality]) -> ModalityState:
        if key not in COVERED:
            return "none"
        return "off" if key in off else "on"

    return {(s.value, m): state((s.value, m)) for s in Sport for m in MODALITIES}


def is_on(db: Session, sport: str, modality: Modality) -> bool:
    if (sport, modality) not in COVERED:
        return False
    enabled = db.scalar(
        select(SportsModality.enabled).where(SportsModality.sport == sport, SportsModality.modality == modality)
    )
    return enabled is not False
