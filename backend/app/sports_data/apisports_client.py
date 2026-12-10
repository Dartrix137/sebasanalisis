"""Cliente HTTP de api-sports.io, comun a sus deportes (Fase 6, tareas 4 y 5).

Fuente: la documentacion oficial de cada deporte (API-Football v3, leida el
2026-12-09; API-Basketball v1, leida el 2026-12-10, las dos desde un
navegador). Las dos dicen lo mismo de lo que hace este modulo:

- Solo `GET`, con la llave en la cabecera `x-apisports-key` y ninguna otra
  cabecera propia ("If you make non-GET requests or add headers that are not
  in the list, you will receive an error"). La llave es la misma para todos los
  deportes; cada deporte tiene su URL y su cuota diaria.
- Respuesta `{get, parameters, errors, results, paging, response}`. Un
  `errors` no vacio es un error que no se reintenta; 429, 499 y 5xx se
  reintentan con espera creciente (la documentacion no describe un 429).
- Limites: `x-ratelimit-requests-remaining` (consultas del dia) y
  `X-RateLimit-Remaining` (del minuto). Con 0 en el minuto se espera un minuto
  antes de la siguiente; con 0 en el dia no se pide mas.

La llave nunca va en un mensaje de error ni en un log.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping
from typing import Any

import httpx

from app.sports_data.base import SportsProviderError

_TIMEOUT = httpx.Timeout(20.0, connect=10.0)
_RETRY_STATUSES = frozenset({429, 499, 500, 502, 503, 504})
_ATTEMPTS = 3
_BACKOFF_SECONDS = 2.0
_MINUTE_SECONDS = 60.0


class ApiSportsClient:
    """La parte HTTP de un proveedor de api-sports: consultas, reintentos y limites."""

    def __init__(
        self,
        api_key: str,
        base_url: str,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] | None = None,
    ) -> None:
        if not api_key:
            raise ValueError("falta la llave de api-sports")
        self._sleep = sleep if sleep is not None else time.sleep
        self._client = httpx.Client(
            base_url=base_url,
            headers={"x-apisports-key": api_key},
            timeout=_TIMEOUT,
            transport=transport,
        )
        self._day_exhausted = False
        self._minute_exhausted = False

    def _get(self, path: str, params: Mapping[str, str]) -> dict[str, Any]:
        """Una consulta, con reintentos. Nunca pone la llave en un mensaje."""
        if self._day_exhausted:
            raise SportsProviderError("api-sports: no quedan consultas del dia")
        if self._minute_exhausted:
            self._sleep(_MINUTE_SECONDS)
            self._minute_exhausted = False

        last = ""
        for attempt in range(_ATTEMPTS):
            if attempt:
                self._sleep(_BACKOFF_SECONDS * 2 ** (attempt - 1))
            try:
                response = self._client.get(path, params=dict(params))
            except httpx.HTTPError as exc:
                last = f"{type(exc).__name__}"
                continue
            self._read_limits(response)
            if response.status_code == 204:
                return {"response": [], "paging": {"current": 1, "total": 1}}
            if response.status_code in _RETRY_STATUSES:
                last = f"HTTP {response.status_code}"
                continue
            if response.status_code != 200:
                raise SportsProviderError(f"api-sports {path}: HTTP {response.status_code}")
            try:
                body = response.json()
            except ValueError:
                raise SportsProviderError(f"api-sports {path}: respuesta que no es JSON") from None
            if not isinstance(body, dict):
                raise SportsProviderError(f"api-sports {path}: respuesta inesperada")
            errors = body.get("errors")
            if errors:
                keys = sorted(errors) if isinstance(errors, dict) else ["errors"]
                raise SportsProviderError(f"api-sports {path}: error del proveedor ({', '.join(keys)})")
            return body
        raise SportsProviderError(f"api-sports {path}: sin respuesta tras {_ATTEMPTS} intentos ({last})")

    def _read_limits(self, response: httpx.Response) -> None:
        if response.headers.get("x-ratelimit-requests-remaining") == "0":
            self._day_exhausted = True
        if response.headers.get("X-RateLimit-Remaining") == "0":
            self._minute_exhausted = True

    def _get_all(self, path: str, params: Mapping[str, str]) -> list[Any]:
        """Todas las paginas de una consulta paginada."""
        body = self._get(path, params)
        items = list(body.get("response") or [])
        paging = body.get("paging") or {}
        try:
            total = int(paging.get("total") or 1)
        except (TypeError, ValueError):
            raise SportsProviderError(f"api-sports {path}: paginacion que no se entiende") from None
        for page in range(2, total + 1):
            items.extend(self._get(path, {**params, "page": str(page)}).get("response") or [])
        return items

    # ------------------------------------------------------------------
    # SportsDataProvider
