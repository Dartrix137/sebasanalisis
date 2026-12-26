"""Registrar sin capital y sin monto (N7, 2026-12-26; requerimientos del cliente, p. 10).

El capital es opcional y el monto tambien. Sin monto, la apuesta cuenta para la
efectividad y no para el dinero. Sin capital, no pertenece a ninguna etapa.
"""

from __future__ import annotations

import uuid
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.sports_settlement import settle_pending
from app.models import SportsBet, SportsParlay
from tests.api.conftest import auth
from tests.api.deportes_util import Liga, _ahora
from tests.api.test_sports_bets import CAPITAL, _apuesta, _capital, _liquidar


class Cuenta:
    def __init__(self, client: TestClient, db, token: str, ahora) -> None:
        self.client, self.db, self.token, self.ahora = client, db, token, ahora
        self.liga = Liga(db, ahora)
        self.a = self.liga.partido(ahora + timedelta(hours=5), "A", "B")
        self.b = self.liga.partido(ahora + timedelta(hours=5), "C", "D")

    def registra(self, **cambios):
        return self.client.post(
            "/sports/bets", json=_apuesta(self.a, **{"stake_cents": None, **cambios}), headers=auth(self.token)
        )

    def ok(self, **cambios) -> dict:
        r = self.registra(**cambios)
        assert r.status_code == 201, r.text
        return r.json()

    def combinada(self, **cambios):
        for ev in (self.a, self.b):
            self.liga.cuotas(ev, {"over": 2.0, "under": 1.8}, cuando=self.ahora - timedelta(hours=1))
        legs = [
            {"event_id": str(ev.id), "market_key": "football.corners", "period": "full", "line": "9.5",
             "selection": "over", "odds": "2.00"}  # fmt: skip
            for ev in (self.a, self.b)
        ]
        analisis = self.client.post("/sports/parlays/evaluate", json={"legs": legs}, headers=auth(self.token))
        assert analisis.status_code == 200, analisis.text
        return self.client.post(
            "/sports/parlays", json={"analysis_id": analisis.json()["id"], **cambios}, headers=auth(self.token)
        )

    def corrige(self, bet_id: str, **cambios):
        return self.client.patch(
            f"/sports/bets/{bet_id}", json={"reason": "correccion", **cambios}, headers=auth(self.token)
        )

    def capital(self) -> dict:
        return self.client.get("/sports/bankroll", headers=auth(self.token)).json()

    def stats(self, **params) -> dict:
        return self.client.get("/sports/stats", params=params, headers=auth(self.token)).json()

    def historial(self, **params) -> dict:
        r = self.client.get("/sports/bets", params=params, headers=auth(self.token))
        assert r.status_code == 200, r.text
        return r.json()


@pytest.fixture
def cuenta(client: TestClient, owner: dict, db, deportes_abierto, monkeypatch) -> Cuenta:
    return Cuenta(client, db, owner["token"], _ahora(monkeypatch, 12))


def _codigo(r) -> tuple[int, str]:
    return r.status_code, r.json()["detail"]["code"]


@pytest.mark.parametrize("simulada", [False, True])
def test_sin_capital_y_sin_monto_cuenta_para_la_efectividad(cuenta: Cuenta, simulada: bool) -> None:
    ganada = cuenta.ok(simulated=simulada)
    assert [ganada[k] for k in ("stake_cents", "currency", "stage_number", "status")] == [None, None, None, "pending"]
    r = cuenta.corrige(ganada["id"], status="won")
    assert r.status_code == 200, r.text
    assert (r.json()["profit_cents"], r.json()["balance_after_cents"]) == (None, None)
    cuenta.corrige(cuenta.ok(simulated=simulada)["id"], status="lost")
    cuenta.ok(simulated=simulada)

    s = cuenta.stats(simulated=simulada)
    t = s["total"]
    assert (t["bets"], t["won"], t["lost"], t["pending"], t["hit_rate"]) == (3, 1, 1, 1, 0.5)
    assert (t["staked_bets"], t["staked_cents"], t["roi"], s["currency"]) == (0, 0, None, None)
    assert (s["stages"], s["has_unstaged"]) == ([], True)
    assert cuenta.capital() == {"settings": None, "real": None, "simulated": None, "currency": None}


def test_un_monto_sin_capital_pide_la_moneda_y_la_fija(cuenta: Cuenta) -> None:
    assert _codigo(cuenta.registra(stake_cents=2000)) == (422, "currency_required")
    bet = cuenta.ok(stake_cents=2000, currency="EUR")
    assert (bet["currency"], bet["stage_number"]) == ("EUR", None)
    assert cuenta.capital()["currency"] == "EUR"
    # La siguiente ya no la necesita, y no puede ser otra: el ROI sumaria monedas distintas.
    assert cuenta.ok(stake_cents=1000)["currency"] == "EUR"
    assert _codigo(cuenta.registra(stake_cents=1000, currency="COP")) == (409, "currency_locked")
    r = cuenta.client.put("/sports/bankroll", json={**CAPITAL, "currency": "COP"}, headers=auth(cuenta.token))
    assert _codigo(r) == (409, "currency_locked")


def test_lo_registrado_antes_del_capital_queda_fuera_de_el(cuenta: Cuenta) -> None:
    antes = cuenta.ok(stake_cents=2000, currency="EUR")
    real = _capital(cuenta.client, cuenta.token)["real"]
    assert (real["balance_cents"], real["open_exposure_cents"], real["stage_unused"]) == (10_000, 0, True)
    assert cuenta.corrige(antes["id"], status="lost").json()["profit_cents"] == -2000
    assert cuenta.capital()["real"]["balance_cents"] == 10_000
    # En la etapa no esta; en todas, si.
    assert cuenta.historial(stage=1)["bets"] == []
    assert [b["stage_number"] for b in cuenta.historial()["bets"]] == [None]
    assert (cuenta.stats(stage=1)["has_unstaged"], cuenta.stats()["total"]["profit_cents"]) == (True, -2000)


def test_con_el_limite_alcanzado_se_registra_sin_monto(cuenta: Cuenta) -> None:
    _capital(cuenta.client, cuenta.token)
    perdida = cuenta.ok(stake_cents=5000)
    abierta = cuenta.capital()["real"]
    # Sin perder nada todavia: lo que frena es lo que esta en juego.
    assert (abierta["stop_reason"], abierta["stop_by_open_bets"]) == ("loss_limit", True)
    _liquidar(cuenta.db, perdida["id"], "lost", cuenta.ahora, -5000)
    real = cuenta.capital()["real"]
    assert (real["stop_reason"], real["stop_by_open_bets"]) == ("loss_limit", False)

    assert _codigo(cuenta.registra(stake_cents=1)) == (409, "loss_limit")
    sin = cuenta.ok()
    assert (sin["stake_cents"], sin["stage_number"]) == (None, 1)
    assert cuenta.capital()["real"]["open_exposure_cents"] == 0
    # La combinada, igual.
    assert _codigo(cuenta.combinada(stake_cents=1)) == (409, "loss_limit")
    assert cuenta.combinada().status_code == 201


def test_una_apuesta_sin_monto_no_estrena_la_etapa_y_pasa_a_la_nueva(cuenta: Cuenta) -> None:
    _capital(cuenta.client, cuenta.token)
    sin = cuenta.ok()
    assert cuenta.capital()["real"]["stage_unused"] is True
    cuenta.ok(stake_cents=1000)
    r = cuenta.client.post(
        "/sports/bankroll/stages",
        json={"simulated": False, "stage_number": 1, "stage_unused": False, "initial_cents": 9000},
        headers=auth(cuenta.token),
    )
    assert r.status_code == 201, r.text
    assert {b["id"]: b["stage_number"] for b in cuenta.historial()["bets"]}[sin["id"]] == 2


def test_agregar_el_monto_despues(cuenta: Cuenta) -> None:
    _capital(cuenta.client, cuenta.token)
    bet = cuenta.ok()
    assert _codigo(cuenta.corrige(bet["id"], stake_cents=5001)) == (409, "loss_limit")
    r = cuenta.corrige(bet["id"], stake_cents=3000)
    assert r.status_code == 200, r.text
    assert (r.json()["stake_cents"], r.json()["currency"]) == (3000, "EUR")
    cambio = r.json()["corrections"][0]
    assert (cambio["stake_before_cents"], cambio["stake_after_cents"]) == (None, 3000)
    assert cuenta.capital()["real"]["open_exposure_cents"] == 3000


def test_agregar_el_monto_a_una_liquidada_sin_capital(cuenta: Cuenta) -> None:
    bet = cuenta.ok()
    assert cuenta.corrige(bet["id"], status="won").json()["profit_cents"] is None
    assert _codigo(cuenta.corrige(bet["id"], stake_cents=1000)) == (422, "currency_required")
    r = cuenta.corrige(bet["id"], stake_cents=1000, currency="COP")
    assert r.status_code == 200, r.text
    assert (r.json()["profit_cents"], r.json()["currency"]) == (1000, "COP")


def test_las_apuestas_sin_monto_no_fijan_la_moneda(cuenta: Cuenta) -> None:
    _capital(cuenta.client, cuenta.token)
    cuenta.ok()
    r = cuenta.client.put(
        "/sports/bankroll", json={**CAPITAL, "currency": "COP", "initial_cents": None}, headers=auth(cuenta.token)
    )
    assert r.status_code == 200, r.text


def test_la_liquidacion_cierra_las_que_no_tienen_monto(cuenta: Cuenta) -> None:
    sencilla = cuenta.ok()["id"]
    r = cuenta.combinada()
    assert r.status_code == 201, r.text
    assert (r.json()["stake_cents"], r.json()["currency"], r.json()["stage_number"]) == (None, None, None)
    for ev in (cuenta.a, cuenta.b):
        ev.status = "cancelled"
    cuenta.db.commit()
    settle_pending(cuenta.db, cuenta.ahora)
    cuenta.db.expire_all()
    bet = cuenta.db.get(SportsBet, uuid.UUID(sencilla))
    parlay = cuenta.db.scalars(select(SportsParlay).where(SportsParlay.id == uuid.UUID(r.json()["id"]))).one()
    assert (bet.status, bet.profit_cents, parlay.status, parlay.profit_cents) == ("void", None, "void", None)


def test_agregar_el_monto_a_una_combinada(cuenta: Cuenta) -> None:
    parlay = cuenta.combinada().json()
    ruta = f"/sports/parlays/{parlay['id']}"
    r = cuenta.client.patch(
        ruta, json={"reason": "correccion", "status": "won"}, headers=auth(cuenta.token)
    )
    assert (r.status_code, r.json()["profit_cents"]) == (200, None)
    r = cuenta.client.patch(
        ruta, json={"reason": "correccion", "stake_cents": 1000, "currency": "COP"}, headers=auth(cuenta.token)
    )
    assert r.status_code == 200, r.text
    assert (r.json()["profit_cents"], r.json()["currency"]) == (3000, "COP")
