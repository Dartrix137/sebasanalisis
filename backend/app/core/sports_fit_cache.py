"""Los modelos de deportes ya ajustados, guardados en memoria entre consultas.

Leer tres temporadas de una liga y ajustar sus mercados tarda segundos (la NBA,
con el detalle de sus jugadores, unos nueve), y el resultado solo depende del
historial, la fecha y los parametros. `Analyzer` guarda aqui lo que leyo y lo
que ajusto, con una clave que incluye la huella del historial
(`sports_analysis`): cuando llega un resultado o se corrige un dato, la huella
cambia y se vuelve a ajustar. Nunca se sirve un ajuste de un historial viejo.

La memoria es de cada proceso y tiene tope: al pasarlo se suelta lo que lleva
mas tiempo sin usarse. Dos consultas a la vez sobre algo que no esta pueden
ajustarlo las dos: da lo mismo, porque el ajuste es una funcion pura.
"""

from __future__ import annotations

import threading
from collections import OrderedDict
from collections.abc import Hashable
from dataclasses import dataclass, field

from app.engine.sports.fitting import FitResult
from app.engine.sports.models.basketball_players import PlayerGame
from app.engine.sports.models.counts import StatRow

#: Historiales que se guardan, por liga y fecha de partido: los de un dia cargado, con
#: las ligas de fabrica (unos 1.000 partidos cada una).
MAX_LEAGUES = 24
#: Y los del detalle de los jugadores de la NBA, que ocupan unos 70 MB cada uno:
#: alcanza para los partidos de hoy y los de maniana.
MAX_PLAYERS = 2


@dataclass
class LeagueFits:
    """Un historial y lo que se ajusto con el. Solo se llena uno de los dos historiales."""

    rows: list[StatRow] | None = None
    players: list[PlayerGame] | None = None
    fits: dict[Hashable, FitResult] = field(default_factory=dict)


class FitCache:
    def __init__(self, max_entries: int) -> None:
        self._max = max_entries
        self._lock = threading.Lock()
        self._entries: OrderedDict[Hashable, LeagueFits] = OrderedDict()

    def get(self, key: Hashable) -> LeagueFits:
        """Lo guardado con esa clave; si no hay nada, una entrada vacia para llenar."""
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                entry = self._entries[key] = LeagueFits()
                while len(self._entries) > self._max:
                    self._entries.popitem(last=False)
            else:
                self._entries.move_to_end(key)
            return entry


#: Las del proceso.
FITS = FitCache(MAX_LEAGUES)
PLAYER_FITS = FitCache(MAX_PLAYERS)
