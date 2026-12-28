"""Etapas y movimientos del capital de deportes (diseño del 2026-12-22).

Un retiro o una recarga cambia el saldo y nunca el resultado; una etapa nueva
se abre de inmediato, también con el limite alcanzado, y nada de lo pasado se
borra.
"""

from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update

from app.api.v1 import sports as sports_api
from app.models import SportsBankroll, SportsBankrollStage, SportsBet, SportsEvent, SportsParlay
from tests.api.conftest import auth
from tests.api.deportes_util import Liga, _ahora
from tests.api.test_sports_bets import CAPITAL, _apuesta, _capital, _liquidar


class Cuenta:
    """Una cuenta con el capital configurado (10.000, limite de 5.000) y dos partidos por jugar."""

    def __init__(self, client: TestClient, db, token: str, ahora: datetime, monkeypatch) -> None:
        self.client, self.db, self.token, self.ahora = client, db, token, ahora
        self.reloj = monkeypatch
        self.liga = Liga(db, ahora)
        cuando = ahora + timedelta(hours=5)
        self.a: SportsEvent = self.liga.partido(cuando, "A", "B")
        self.b: SportsEvent = self.liga.partido(cuando, "C", "D")
        _capital(client, token)

    def estado(self, simulada: bool = False) -> dict:
        r = self.client.get("/sports/bankroll", headers=auth(self.token))
        assert r.status_code == 200, r.text
        return r.json()["simulated" if simulada else "real"]

    def apuesta(self, monto: int, resultado: str | None = None, **extra) -> str:
        """Registra una apuesta a cuota 2 y, con `resultado`, la liquida."""
        r = self.client.post(
            "/sports/bets", json=_apuesta(self.a, stake_cents=monto, **extra), headers=auth(self.token)
        )
        assert r.status_code == 201, r.text
        if resultado:
            self.liquida(r.json()["id"], resultado, monto)
        return r.json()["id"]

    def liquida(self, bet_id: str, resultado: str, monto: int) -> None:
        _liquidar(self.db, bet_id, resultado, self.ahora, monto if resultado == "won" else -monto)

    def corrige(self, bet_id: str, resultado: str) -> None:
        r = self.client.patch(
            f"/sports/bets/{bet_id}", json={"status": resultado, "reason": "mal liquidada"}, headers=auth(self.token)
        )
        assert r.status_code == 200, r.text

    def combinada(self, monto: int) -> str:
        for ev in (self.a, self.b):
            self.liga.cuotas(ev, {"over": 2.0, "under": 1.8}, cuando=self.ahora - timedelta(hours=1))
        legs = [
            {"event_id": str(ev.id), "market_key": "football.fouls", "period": "full", "line": "9.5",
             "selection": "over", "odds": "2.00"}  # fmt: skip
            for ev in (self.a, self.b)
        ]
        analisis = self.client.post("/sports/parlays/evaluate", json={"legs": legs}, headers=auth(self.token))
        assert analisis.status_code == 200, analisis.text
        r = self.client.post(
            "/sports/parlays",
            json={"analysis_id": analisis.json()["id"], "stake_cents": monto},
            headers=auth(self.token),
        )
        assert r.status_code == 201, r.text
        return r.json()["id"]

    def pasa(self, minutos: int = 1) -> None:
        self.ahora += timedelta(minutes=minutos)
        ahora = self.ahora
        self.reloj.setattr(sports_api, "current_time", lambda: ahora)

    def mueve(self, kind: str, monto: int, simulada: bool = False):
        self.pasa()
        return self.client.post(
            "/sports/bankroll/movements",
            json={"simulated": simulada, "kind": kind, "amount_cents": monto},
            headers=auth(self.token),
        )

    def anula(self, movement_id: str):
        return self.client.post(f"/sports/bankroll/movements/{movement_id}/void", headers=auth(self.token))

    def etapa(self, monto: int, simulada: bool = False, cierra: int | None = None, corrige: bool | None = None):
        """Etapa nueva. `cierra` y `corrige` son lo que se ve en pantalla: la etapa, y
        si esta sin usar (por defecto, como esta de verdad)."""
        e = self.estado(simulada)
        numero = e["stage_number"] if cierra is None else cierra
        sin_usar = e["stage_unused"] if corrige is None else corrige
        return self.client.post(
            "/sports/bankroll/stages",
            json={"simulated": simulada, "stage_number": numero, "stage_unused": sin_usar, "initial_cents": monto},
            headers=auth(self.token),
        )


@pytest.fixture
def cuenta(client: TestClient, owner: dict, db, deportes_abierto, monkeypatch) -> Cuenta:
    return Cuenta(client, db, owner["token"], _ahora(monkeypatch, 20), monkeypatch)


def _codigo(r) -> tuple[int, str]:
    return r.status_code, r.json()["detail"]["code"]


# ---------- Movimientos ----------


def test_retirar_y_recargar_no_tocan_la_perdida(cuenta: Cuenta) -> None:
    cuenta.apuesta(2000, "lost")
    assert cuenta.mueve("withdrawal", 3000).status_code == 201
    r = cuenta.mueve("deposit", 1000)
    assert r.status_code == 201, r.text
    e = r.json()["real"]
    assert (e["balance_cents"], e["initial_cents"], e["profit_cents"], e["movements_cents"]) == (
        6000, 10_000, -2000, -2000,
    )  # fmt: skip
    assert e["max_stake_cents"] == 3000  # lo que queda del limite de 5.000
    assert [(m["kind"], m["amount_cents"], m["voided_at"]) for m in e["movements"]] == [
        ("deposit", 1000, None),
        ("withdrawal", 3000, None),
    ]
    assert e["stage_unused"] is False


def test_retiro_mayor_que_lo_disponible_409(cuenta: Cuenta) -> None:
    cuenta.apuesta(2000)
    r = cuenta.mueve("withdrawal", 8001)
    assert _codigo(r) == (409, "exceeds_available")
    assert r.json()["detail"]["available_cents"] == 8000
    r = cuenta.mueve("withdrawal", 8000)
    assert r.status_code == 201
    assert (r.json()["real"]["balance_cents"], r.json()["real"]["max_stake_cents"]) == (2000, 0)


def test_anular(cuenta: Cuenta) -> None:
    retiro = cuenta.mueve("withdrawal", 4000).json()["real"]["movements"][0]["id"]
    r = cuenta.anula(retiro)
    assert r.status_code == 200, r.text
    e = r.json()["real"]
    assert (e["balance_cents"], e["movements_cents"]) == (10_000, 0)
    assert e["movements"][0]["voided_at"] is not None and e["stage_unused"] is False
    assert _codigo(cuenta.anula(retiro)) == (409, "already_voided")

    recarga = cuenta.mueve("deposit", 5000).json()["real"]["movements"][0]["id"]
    cuenta.mueve("withdrawal", 12_000)
    r = cuenta.anula(recarga)
    assert _codigo(r) == (409, "exceeds_available")
    assert cuenta.estado()["balance_cents"] == 3000

    cuenta.etapa(1000)
    assert _codigo(cuenta.anula(recarga)) == (409, "stage_closed")
    assert cuenta.anula(str(uuid.uuid4())).status_code == 404


def test_anular_un_retiro_se_puede_aunque_lo_disponible_sea_negativo(cuenta: Cuenta) -> None:
    ganada = cuenta.apuesta(2000, "won")
    retiro = cuenta.mueve("withdrawal", 12_000).json()["real"]["movements"][0]["id"]
    cuenta.corrige(ganada, "lost")
    assert cuenta.anula(retiro).status_code == 200
    assert cuenta.estado()["balance_cents"] == 8000


def test_sin_capital_no_hay_movimientos_ni_etapas(client: TestClient, owner: dict, deportes_abierto) -> None:
    h = auth(owner["token"])
    mov = {"simulated": False, "kind": "deposit", "amount_cents": 1}
    assert _codigo(client.post("/sports/bankroll/movements", json=mov, headers=h)) == (409, "bankroll_not_configured")
    etapa = {"simulated": False, "stage_number": 1, "stage_unused": True, "initial_cents": 1}
    assert _codigo(client.post("/sports/bankroll/stages", json=etapa, headers=h)) == (409, "bankroll_not_configured")


def test_moneda_fija_con_movimientos(cuenta: Cuenta) -> None:
    cuenta.mueve("deposit", 1000, simulada=True)
    r = cuenta.client.put("/sports/bankroll", json={**CAPITAL, "currency": "COP"}, headers=auth(cuenta.token))
    assert _codigo(r) == (409, "currency_locked")


# ---------- Etapas ----------


def test_etapa_nueva_de_inmediato_con_el_limite_alcanzado(cuenta: Cuenta) -> None:
    cuenta.apuesta(3000, "lost")
    cuenta.apuesta(2000, "lost")
    assert cuenta.estado()["stop_reason"] == "loss_limit"
    r = cuenta.etapa(4000)
    assert r.status_code == 201, r.text
    e = r.json()["real"]
    assert (e["stage_number"], e["balance_cents"], e["profit_cents"], e["stop_reason"]) == (2, 4000, 0, None)
    [anterior] = e["previous_stages"]
    assert (anterior["number"], anterior["initial_cents"], anterior["final_cents"], anterior["profit_cents"]) == (
        1, 10_000, 5000, -5000,
    )  # fmt: skip
    assert anterior["closed_at"] is not None
    assert e["all_stages_profit_cents"] == -5000
    cuenta.apuesta(2000)


def test_las_pendientes_pasan_a_la_etapa_nueva(cuenta: Cuenta) -> None:
    cuenta.apuesta(500, "lost")
    sencilla = cuenta.apuesta(1000)
    combinada = cuenta.combinada(1000)
    e = cuenta.etapa(6000).json()["real"]
    assert (e["stage_number"], e["open_exposure_cents"], e["balance_cents"]) == (2, 2000, 6000)
    cuenta.liquida(sencilla, "won", 1000)
    cuenta.db.execute(
        update(SportsParlay)
        .where(SportsParlay.id == uuid.UUID(combinada))
        .values(status="lost", profit_cents=-1000, settled_at=cuenta.ahora)
    )
    cuenta.db.commit()
    e = cuenta.estado()
    assert (e["balance_cents"], e["profit_cents"], e["open_exposure_cents"]) == (6000, 0, 0)
    assert e["previous_stages"][0]["profit_cents"] == -500


def test_etapa_menor_que_lo_que_esta_en_juego_409(cuenta: Cuenta) -> None:
    cuenta.apuesta(2000)
    r = cuenta.etapa(1999)
    assert _codigo(r) == (409, "initial_below_exposure")
    assert r.json()["detail"]["open_exposure_cents"] == 2000
    assert cuenta.estado()["stage_number"] == 1
    assert cuenta.etapa(2000).status_code == 201


def test_repetir_etapa_nueva_no_abre_dos(cuenta: Cuenta) -> None:
    # Con una pendiente que pasa a la nueva, que asi ya nace usada.
    cuenta.apuesta(1000)
    assert cuenta.etapa(5000, cierra=1).status_code == 201
    assert _codigo(cuenta.etapa(5000, cierra=1)) == (409, "stage_changed")
    e = cuenta.estado()
    assert (e["stage_number"], len(e["previous_stages"])) == (2, 1)


def test_etapa_sin_usar_cambia_su_monto(cuenta: Cuenta) -> None:
    assert cuenta.estado()["stage_unused"] is True
    e = cuenta.etapa(7000).json()["real"]
    assert (e["stage_number"], e["initial_cents"], e["previous_stages"]) == (1, 7000, [])


def test_corregir_el_capital_inicial_no_cierra_una_etapa_que_ya_se_uso(cuenta: Cuenta) -> None:
    # La pantalla se abrio con la etapa sin usar; despues se aposto en otra pestaña.
    cuenta.apuesta(1000)
    assert _codigo(cuenta.etapa(7000, corrige=True)) == (409, "stage_changed")
    e = cuenta.estado()
    assert (e["stage_number"], e["initial_cents"], e["open_exposure_cents"]) == (1, 10_000, 1000)


def test_corregir_una_apuesta_de_una_etapa_cerrada_no_mueve_el_saldo_actual(cuenta: Cuenta) -> None:
    perdida = cuenta.apuesta(2000, "lost")
    cuenta.etapa(6000)
    cuenta.corrige(perdida, "won")
    e = cuenta.estado()
    assert (e["balance_cents"], e["profit_cents"]) == (6000, 0)
    assert (e["previous_stages"][0]["profit_cents"], e["all_stages_profit_cents"]) == (2000, 2000)


def test_corregir_a_perdida_tras_retirar_deja_capital_agotado(cuenta: Cuenta) -> None:
    ganada = cuenta.apuesta(2000, "won")
    assert cuenta.mueve("withdrawal", 12_000).status_code == 201
    cuenta.corrige(ganada, "lost")
    e = cuenta.estado()
    assert (e["balance_cents"], e["stop_reason"], e["max_stake_cents"]) == (-4000, "bankroll_exhausted", 0)
    assert _codigo(cuenta.mueve("withdrawal", 1)) == (409, "exceeds_available")


def test_la_simulada_no_toca_la_real(cuenta: Cuenta) -> None:
    cuenta.apuesta(1000, "lost", simulated=True)
    real = cuenta.estado()
    assert cuenta.mueve("deposit", 500, simulada=True).status_code == 201
    assert cuenta.etapa(3000, simulada=True).status_code == 201
    assert cuenta.estado() == real
    simulada = cuenta.estado(simulada=True)
    assert (simulada["stage_number"], simulada["balance_cents"]) == (2, 3000)
    assert cuenta.db.scalar(select(SportsBet.simulated).where(SportsBet.event_id == cuenta.a.id)) is True


# ---------- Estadisticas e historial por etapa ----------


def _get(cuenta: Cuenta, ruta: str, **params):
    return cuenta.client.get(ruta, params=params, headers=auth(cuenta.token))


@pytest.fixture
def dos_etapas(cuenta: Cuenta) -> Cuenta:
    """Etapa 1: pierde 2.000 y retira 1.000. Etapa 2, de 6.000: gana 1.500."""
    cuenta.apuesta(2000, "lost")
    assert cuenta.mueve("withdrawal", 1000).status_code == 201
    cuenta.pasa()
    assert cuenta.etapa(6000).status_code == 201
    cuenta.pasa()
    cuenta.apuesta(1500, "won")
    return cuenta


def test_estadisticas_de_una_etapa(dos_etapas: Cuenta) -> None:
    s = _get(dos_etapas, "/sports/stats", stage=1).json()
    assert (s["stage"], s["stages"], s["total"]["bets"], s["total"]["profit_cents"]) == (1, [1, 2], 1, -2000)
    assert (s["initial_cents"], s["balance_cents"], s["movements_cents"]) == (10_000, 7000, -1000)
    assert [(p["kind"], p["balance_cents"]) for p in s["evolution"]] == [("bet", 8000), ("withdrawal", 7000)]
    s = _get(dos_etapas, "/sports/stats", stage=2).json()
    assert (s["total"]["bets"], s["balance_cents"], s["movements_cents"]) == (1, 7500, 0)


def test_estadisticas_de_todas(dos_etapas: Cuenta) -> None:
    s = _get(dos_etapas, "/sports/stats").json()
    assert (s["stage"], s["stages"], s["total"]["bets"], s["total"]["profit_cents"]) == (None, [1, 2], 2, -500)
    assert (s["initial_cents"], s["balance_cents"], s["movements_cents"], s["evolution"]) == (None, None, None, [])
    assert [m["bets"] for m in s["by_market"]] == [2]


def test_historial_por_etapa(dos_etapas: Cuenta) -> None:
    todas = _get(dos_etapas, "/sports/bets").json()["bets"]
    assert [(b["stage_number"], b["balance_after_cents"]) for b in todas] == [(2, 7500), (1, 8000)]
    assert [b["stage_number"] for b in _get(dos_etapas, "/sports/bets", stage=1).json()["bets"]] == [1]


def test_etapa_inexistente_404(dos_etapas: Cuenta) -> None:
    for ruta in ("/sports/stats", "/sports/bets"):
        assert _get(dos_etapas, ruta, stage=3).status_code == 404
        assert _get(dos_etapas, ruta, stage=2, simulated=True).status_code == 404


def test_configurar_dos_veces_a_la_vez_no_da_error(
    client: TestClient, owner: dict, db, deportes_abierto
) -> None:
    """La segunda pestaña espera a la primera y guarda sobre lo que ella creo."""
    uid = uuid.UUID(owner["id"])
    db.add(SportsBankroll(user_id=uid, currency="EUR", loss_limit_cents=1000))
    db.add_all(SportsBankrollStage(user_id=uid, simulated=s, number=1, initial_cents=10_000) for s in (False, True))
    db.flush()  # la primera, sin confirmar todavia
    with ThreadPoolExecutor(1) as pool:
        segunda = pool.submit(client.put, "/sports/bankroll", json=CAPITAL, headers=auth(owner["token"]))
        with pytest.raises(TimeoutError):
            segunda.result(timeout=1.5)
        db.commit()
        r = segunda.result(timeout=20)
    assert r.status_code == 200, r.text
    assert (r.json()["settings"]["loss_limit_cents"], r.json()["real"]["stage_number"]) == (5_000, 1)


def test_la_descarga_de_la_cuenta_trae_todo_lo_de_deportes(cuenta: Cuenta) -> None:
    """La politica de datos promete una copia completa: tambien el capital, los movimientos
    de las etapas cerradas, las apuestas simuladas y las combinadas analizadas."""
    c = cuenta
    headers = auth(c.token)
    c.apuesta(1000, "won")
    c.apuesta(500, simulated=True)
    c.apuesta(700, "lost")
    assert c.mueve("deposit", 2000).status_code == 201
    c.pasa()
    assert c.etapa(50_000).status_code == 201
    opcion = {"market_key": "football.fouls", "period": "full", "line": "9.5", "selection": "over", "odds": "2.00"}
    legs = [{"event_id": str(ev.id), **opcion} for ev in (c.a, c.b)]
    analisis = c.client.post("/sports/parlays/evaluate", json={"legs": legs}, headers=headers)
    assert analisis.status_code == 200, analisis.text
    combinada = c.client.post(
        "/sports/parlays", json={"analysis_id": analisis.json()["id"], "simulated": False}, headers=headers
    )
    assert combinada.status_code == 201, combinada.text

    datos = c.client.get("/auth/me/export", headers=headers).json()["sports"]
    assert datos["bankroll"]["currency"] == "EUR"
    assert [(e["simulated"], e["number"], e["closed_at"] is None) for e in datos["stages"]] == [
        (False, 1, False), (False, 2, True), (True, 1, True),
    ]  # fmt: skip
    assert [m["amount_cents"] for m in datos["stages"][0]["movements"]] == [2000]
    assert sorted((b["simulated"], b["stake_cents"], b["status"]) for b in datos["bets"]) == [
        (False, 700, "lost"), (False, 1000, "won"), (True, 500, "pending"),
    ]  # fmt: skip
    assert [p["id"] for p in datos["parlays"]] == [combinada.json()["id"]]
    (analizada,) = datos["parlay_analyses"]
    assert analizada["id"] == analisis.json()["id"]
    assert analizada["evaluation_ids"] == [leg["recommendation_id"] for leg in analisis.json()["legs"]]
    assert set(analizada["evaluation_ids"]) <= {e["id"] for e in datos["evaluations"]}


def test_la_descarga_no_trae_deportes_de_otra_cuenta(cuenta: Cuenta, admin_token: str) -> None:
    c = cuenta
    c.apuesta(1000)
    ajena = c.client.get("/auth/me/export", headers=auth(admin_token)).json()["sports"]
    assert c.client.get("/auth/me/export", headers=auth(c.token)).json()["sports"]["bets"]
    assert ajena == {"bankroll": None, "stages": [], "bets": [], "parlays": [], "evaluations": [], "parlay_analyses": []}
