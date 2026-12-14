"""Proveedores de datos deportivos (Fase 6, tarea 4).

`get_provider(sport)` elige segun `SPORTS_PROVIDER`:

- `none` (por defecto): sin proveedor; la ingesta no corre.
- `fake`: el simulado, uno solo por proceso, para desarrollo, tests y
  Playwright. Con la llave de api-sports puesta igual se usa el simulado.
- `apisports`: los proveedores reales. El futbol y el baloncesto, api-sports.io
  con `APISPORTS_KEY` (una llave, una cuota por deporte); el tenis, Cito
  (TennisAPI.dev) con `CITO_API_KEY` (tarea 6).

`get_player_stats_provider()` da el detalle de los jugadores de la NBA: API-NBA
con la misma `APISPORTS_KEY`, o el simulado con `fake`.
"""

from __future__ import annotations

from app.core.config import get_settings
from app.engine.sports.markets import Sport
from app.sports_data.apisports_basketball import ApiSportsBasketball
from app.sports_data.apisports_football import ApiSportsFootball, live_client
from app.sports_data.apisports_nba import ApiSportsNba
from app.sports_data.base import (
    LiveProvider,
    PlayerStatsProvider,
    SportsDataProvider,
    SportsProviderUnavailable,
)
from app.sports_data.cito_tennis import CitoTennis
from app.sports_data.fake import FakePlayerStats, FakeSportsProvider

#: El proveedor simulado del proceso: lo que se le carga lo ven todos.
FAKE = FakeSportsProvider()
FAKE_PLAYERS = FakePlayerStats()


def get_provider(sport: Sport) -> SportsDataProvider:
    settings = get_settings()
    if settings.sports_provider == "fake":
        return FAKE
    if settings.sports_provider == "apisports" and sport is Sport.tennis:
        if not settings.cito_api_key:
            raise SportsProviderUnavailable("SPORTS_PROVIDER=apisports sin CITO_API_KEY para el tenis")
        return CitoTennis(api_key=settings.cito_api_key)
    if settings.sports_provider == "apisports":
        if not settings.apisports_key:
            raise SportsProviderUnavailable("SPORTS_PROVIDER=apisports sin APISPORTS_KEY")
        if sport is Sport.football:
            return ApiSportsFootball(api_key=settings.apisports_key)
        if sport is Sport.basketball:
            return ApiSportsBasketball(api_key=settings.apisports_key)
        raise SportsProviderUnavailable(f"sin proveedor para {sport.value} todavia")
    raise SportsProviderUnavailable("SPORTS_PROVIDER=none: sin proveedor de datos deportivos")


def get_live_provider() -> LiveProvider | None:
    """El de los partidos de futbol en juego; None si no hay."""
    settings = get_settings()
    if settings.sports_provider == "fake":
        return FAKE
    if settings.sports_provider == "apisports" and settings.apisports_key:
        return live_client(settings.apisports_key)
    return None


def get_player_stats_provider() -> PlayerStatsProvider:
    settings = get_settings()
    if settings.sports_provider == "fake":
        return FAKE_PLAYERS
    if settings.sports_provider == "apisports":
        if not settings.apisports_key:
            raise SportsProviderUnavailable("SPORTS_PROVIDER=apisports sin APISPORTS_KEY")
        return ApiSportsNba(api_key=settings.apisports_key)
    raise SportsProviderUnavailable("SPORTS_PROVIDER=none: sin proveedor de datos deportivos")
