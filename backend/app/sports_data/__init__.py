"""Proveedores de datos deportivos (Fase 6, tarea 4).

`get_provider(sport)` elige segun `SPORTS_PROVIDER`:

- `none` (por defecto): sin proveedor; la ingesta no corre.
- `fake`: el simulado, uno solo por proceso, para desarrollo, tests y
  Playwright. Con la llave de api-sports puesta igual se usa el simulado.
- `apisports`: api-sports.io con `APISPORTS_KEY`. Por ahora solo el futbol;
  el baloncesto (tarea 5) y el tenis (tarea 6) llegan con su adaptador.
"""

from __future__ import annotations

from app.core.config import get_settings
from app.engine.sports.markets import Sport
from app.sports_data.apisports_football import ApiSportsFootball
from app.sports_data.base import SportsDataProvider, SportsProviderUnavailable
from app.sports_data.fake import FakeSportsProvider

#: El proveedor simulado del proceso: lo que se le carga lo ven todos.
FAKE = FakeSportsProvider()


def get_provider(sport: Sport) -> SportsDataProvider:
    settings = get_settings()
    if settings.sports_provider == "fake":
        return FAKE
    if settings.sports_provider == "apisports":
        if not settings.apisports_key:
            raise SportsProviderUnavailable("SPORTS_PROVIDER=apisports sin APISPORTS_KEY")
        if sport is Sport.football:
            return ApiSportsFootball(api_key=settings.apisports_key)
        raise SportsProviderUnavailable(f"sin proveedor para {sport.value} todavia")
    raise SportsProviderUnavailable("SPORTS_PROVIDER=none: sin proveedor de datos deportivos")
