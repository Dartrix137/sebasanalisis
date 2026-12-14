"""Limites de consultas del cliente de api-sports (historial automatico, 2026-12-14)."""

from __future__ import annotations

import httpx
import pytest

from app.sports_data.apisports_client import ApiSportsClient
from app.sports_data.base import SportsBudgetExceeded, SportsProviderError


class Api:
    """Responde siempre, descontando del dia como api-sports."""

    def __init__(self, quedan: int = 7000, estados: list[int] | None = None) -> None:
        self.quedan = quedan
        self.estados = estados or []
        self.llamadas = 0

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.llamadas += 1
        self.quedan -= 1
        estado = self.estados.pop(0) if self.estados else 200
        return httpx.Response(
            estado, json={"errors": [], "response": [1]}, headers={"x-ratelimit-requests-remaining": str(self.quedan)}
        )


def _cliente(api: Api) -> ApiSportsClient:
    return ApiSportsClient("llave", "https://x.test", transport=httpx.MockTransport(api), sleep=lambda _: None)


def test_cuenta_las_consultas_y_lo_que_queda_del_dia() -> None:
    c = _cliente(Api(quedan=100))
    assert (c.requests_made, c.day_remaining) == (0, None)
    c._get("/x", {})
    c._get("/x", {})
    assert (c.requests_made, c.day_remaining) == (2, 98)


def test_corta_al_llegar_al_maximo_y_vuelve_a_pedir_fuera_del_bloque() -> None:
    api = Api()
    c = _cliente(api)
    c._get("/x", {})  # lo de antes no cuenta
    with c.limited(2, reserve=0):
        c._get("/x", {})
        c._get("/x", {})
        with pytest.raises(SportsBudgetExceeded) as exc:
            c._get("/x", {})
    assert exc.value.reason == "limit"
    assert api.llamadas == 3
    c._get("/x", {})
    assert api.llamadas == 4


def test_los_reintentos_cuentan() -> None:
    api = Api(estados=[500, 500])
    c = _cliente(api)
    with c.limited(2, reserve=0), pytest.raises(SportsBudgetExceeded):
        c._get("/x", {})
    assert api.llamadas == 2


def test_no_baja_de_la_reserva_del_dia() -> None:
    api = Api(quedan=2502)
    c = _cliente(api)
    with c.limited(None, reserve=2500):
        c._get("/x", {})
        c._get("/x", {})
        with pytest.raises(SportsBudgetExceeded) as exc:
            c._get("/x", {})
    assert exc.value.reason == "reserve"
    assert api.quedan == 2500


def test_corta_al_pasar_el_tiempo_aunque_queden_consultas(monkeypatch: pytest.MonkeyPatch) -> None:
    reloj = [100.0]
    monkeypatch.setattr("app.sports_data.apisports_client.time.monotonic", lambda: reloj[0])
    api = Api()
    c = _cliente(api)
    with c.limited(None, reserve=0, seconds=60):
        c._get("/x", {})
        reloj[0] += 61
        with pytest.raises(SportsBudgetExceeded) as exc:
            c._get("/x", {})
    assert exc.value.reason == "time"
    c._get("/x", {})
    assert api.llamadas == 2


def test_sin_consultas_del_dia_es_el_mismo_corte() -> None:
    c = _cliente(Api(quedan=1))
    c._get("/x", {})
    with pytest.raises(SportsBudgetExceeded) as exc:
        c._get("/x", {})
    assert exc.value.reason == "day"
    assert isinstance(exc.value, SportsProviderError)
