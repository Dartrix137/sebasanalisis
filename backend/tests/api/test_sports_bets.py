"""Gestion de capital y registro de apuestas de deportes (Fase 6, tarea 9).

Cada test usa su propia cuenta y su propia liga (ver `deportes_util`). Las
apuestas se registran por la API y se liquidan escribiendo la fila, como lo
haria el job de liquidacion.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import select, update

from app.models import SportsBankrollStage, SportsBet, SportsRecommendation
from tests.api.conftest import auth
from tests.api.deportes_util import Liga, _ahora

CAPITAL = {
    "currency": "EUR",
    "initial_cents": 10_000,
    "stake_mode": "fixed",
    "stake_value": "2000",
    "loss_limit_cents": 5_000,
    "max_exposure_cents": None,
}


def _apuesta(ev, **cambios) -> dict:
    return {
        "event_id": str(ev.id),
        "market_key": "football.corners",
        "period": "full",
        "line": "9.5",
        "selection": "over",
        "odds": "2.00",
        "stake_cents": 2000,
        "simulated": False,
        **cambios,
    }


def _liquidar(db, bet_id: str, status: str, ahora, profit: int) -> None:
    db.execute(
        update(SportsBet)
        .where(SportsBet.id == uuid.UUID(bet_id))
        .values(status=status, profit_cents=profit, settled_at=ahora)
    )
    db.commit()


def _capital(client: TestClient, token: str, **cambios) -> dict:
    r = client.put("/sports/bankroll", json={**CAPITAL, **cambios}, headers=auth(token))
    assert r.status_code == 200, r.text
    return r.json()


def test_capital_sin_configurar(client: TestClient, owner: dict, deportes_abierto) -> None:
    r = client.get("/sports/bankroll", headers=auth(owner["token"]))
    assert r.status_code == 200
    assert r.json() == {"settings": None, "real": None, "simulated": None}


def test_configurar_abre_la_etapa_1_de_las_dos_cuentas(
    client: TestClient, owner: dict, db, deportes_abierto
) -> None:
    _capital(client, owner["token"])
    etapas = db.scalars(select(SportsBankrollStage).where(SportsBankrollStage.user_id == uuid.UUID(owner["id"]))).all()
    assert sorted((e.simulated, e.number, e.initial_cents, e.closed_at) for e in etapas) == [
        (False, 1, 10_000, None),
        (True, 1, 10_000, None),
    ]


def test_sin_capital_inicial_la_primera_vez_422(client: TestClient, owner: dict, deportes_abierto) -> None:
    r = client.put("/sports/bankroll", json={**CAPITAL, "initial_cents": None}, headers=auth(owner["token"]))
    assert r.status_code == 422
    assert r.json()["detail"]["code"] == "initial_required"


def test_otro_capital_inicial_despues_409(client: TestClient, owner: dict, deportes_abierto) -> None:
    token = owner["token"]
    _capital(client, token)
    r = client.put("/sports/bankroll", json={**CAPITAL, "initial_cents": 20_000}, headers=auth(token))
    assert r.status_code == 409
    assert r.json()["detail"]["code"] == "initial_locked"
    # Con el mismo valor, o sin el, la configuracion se guarda.
    _capital(client, token, loss_limit_cents=4_000)
    body = _capital(client, token, initial_cents=None, loss_limit_cents=3_000)
    assert (body["settings"]["loss_limit_cents"], body["real"]["balance_cents"]) == (3_000, 10_000)


def test_capital_muestra_el_siguiente_monto_y_el_maximo(
    client: TestClient, owner: dict, deportes_abierto
) -> None:
    body = _capital(client, owner["token"], stake_mode="proportional", stake_value="5")
    assert body["settings"]["stake_mode"] == "proportional"
    real = body["real"]
    assert (real["balance_cents"], real["next_stake_cents"], real["max_stake_cents"]) == (10_000, 500, 5_000)
    assert real["stop_reason"] is None and real["near_loss_limit"] is False


def test_apostar_sin_capital_pide_configurarlo(
    client: TestClient, owner: dict, db, deportes_abierto, monkeypatch
) -> None:
    ahora = _ahora(monkeypatch, 13)
    ev = Liga(db, ahora).partido(ahora + timedelta(hours=5))
    r = client.post("/sports/bets", json=_apuesta(ev), headers=auth(owner["token"]))
    assert r.status_code == 409
    assert r.json()["detail"]["code"] == "bankroll_not_configured"


def test_limite_de_perdida_bloquea_nuevas_apuestas(
    client: TestClient, owner: dict, db, deportes_abierto, monkeypatch
) -> None:
    ahora = _ahora(monkeypatch, 14)
    ev = Liga(db, ahora).partido(ahora + timedelta(hours=5))
    token = owner["token"]
    _capital(client, token)
    for _ in range(2):
        r = client.post("/sports/bets", json=_apuesta(ev), headers=auth(token))
        assert r.status_code == 201, r.text
        _liquidar(db, r.json()["id"], "lost", ahora, -2000)

    # Perdio 4.000 de un limite de 5.000: otra de 2.000 lo pasaria.
    r = client.post("/sports/bets", json=_apuesta(ev), headers=auth(token))
    assert r.status_code == 409
    assert r.json()["detail"]["code"] == "loss_limit"
    estado = client.get("/sports/bankroll", headers=auth(token)).json()
    assert (estado["real"]["next_stake_fits"], estado["real"]["max_stake_cents"]) == (False, 1000)
    # El limite es de las reales: la simulacion lleva su propia cuenta.
    assert estado["simulated"]["stop_reason"] is None
    r = client.post("/sports/bets", json=_apuesta(ev, simulated=True), headers=auth(token))
    assert r.status_code == 201, r.text


def test_aviso_al_80_por_ciento_del_limite(
    client: TestClient, owner: dict, db, deportes_abierto, monkeypatch
) -> None:
    ahora = _ahora(monkeypatch, 15)
    ev = Liga(db, ahora).partido(ahora + timedelta(hours=5))
    token = owner["token"]
    _capital(client, token, stake_value="1000")
    estados = []
    for _ in range(4):
        r = client.post("/sports/bets", json=_apuesta(ev, stake_cents=1000), headers=auth(token))
        assert r.status_code == 201, r.text
        _liquidar(db, r.json()["id"], "lost", ahora, -1000)
        estados.append(client.get("/sports/bankroll", headers=auth(token)).json()["real"]["near_loss_limit"])
    assert estados == [False, False, False, True]


def test_exposicion_maxima_frena(client: TestClient, owner: dict, db, deportes_abierto, monkeypatch) -> None:
    ahora = _ahora(monkeypatch, 16)
    ev = Liga(db, ahora).partido(ahora + timedelta(hours=5))
    token = owner["token"]
    _capital(client, token, max_exposure_cents=3000)
    assert client.post("/sports/bets", json=_apuesta(ev), headers=auth(token)).status_code == 201
    r = client.post("/sports/bets", json=_apuesta(ev), headers=auth(token))
    assert r.status_code == 409
    assert r.json()["detail"]["code"] == "max_exposure"


def test_cuota_distinta_pide_reevaluar(
    client: TestClient, owner: dict, db, deportes_abierto, monkeypatch
) -> None:
    ahora = _ahora(monkeypatch, 17)
    liga = Liga(db, ahora)
    ev = liga.partido(ahora + timedelta(hours=5))
    token = owner["token"]
    _capital(client, token)
    analisis = client.post(
        "/sports/evaluate",
        json={"event_id": str(ev.id), "market_key": "football.corners", "period": "full", "line": "9.5",
              "selection": "over", "odds": "2.35"},  # fmt: skip
        headers=auth(token),
    )
    assert analisis.status_code == 200, analisis.text
    rec_id = analisis.json()["id"]

    # Dentro de 0,05: se registra con la evaluacion que vio.
    r = client.post(
        "/sports/bets", json=_apuesta(ev, odds="2.39", recommendation_id=rec_id), headers=auth(token)
    )
    assert r.status_code == 201, r.text
    assert r.json()["recommendation_id"] == rec_id

    # Mas de 0,05: 409 con la evaluacion nueva, y no se guarda nada.
    cambio = _apuesta(ev, odds="2.10", recommendation_id=rec_id)
    r = client.post("/sports/bets", json=cambio, headers=auth(token))
    assert r.status_code == 409
    detalle = r.json()["detail"]
    assert detalle["code"] == "odds_changed"
    assert detalle["evaluation"]["odds"] == 2.1
    assert detalle["evaluation"]["line"] == 9.5
    assert len(client.get("/sports/bets", headers=auth(token)).json()["bets"]) == 1

    # Confirmada: se guarda con una evaluacion nueva a la cuota real.
    r = client.post("/sports/bets", json={**cambio, "confirm_new_odds": True}, headers=auth(token))
    assert r.status_code == 201, r.text
    nueva = db.get(SportsRecommendation, uuid.UUID(r.json()["recommendation_id"]))
    assert nueva is not None and str(nueva.id) != rec_id
    assert (nueva.mode, str(nueva.odds), str(nueva.user_id)) == ("user_bet", "2.100", owner["id"])


def test_la_apuesta_tiene_que_coincidir_con_su_analisis(
    client: TestClient, owner: dict, db, deportes_abierto, monkeypatch
) -> None:
    ahora = _ahora(monkeypatch, 18)
    ev = Liga(db, ahora).partido(ahora + timedelta(hours=5))
    token = owner["token"]
    _capital(client, token)
    rec_id = client.post(
        "/sports/evaluate",
        json={"event_id": str(ev.id), "market_key": "football.corners", "period": "full", "line": "9.5",
              "selection": "over", "odds": "2.00"},  # fmt: skip
        headers=auth(token),
    ).json()["id"]
    r = client.post(
        "/sports/bets", json=_apuesta(ev, line="10.5", recommendation_id=rec_id), headers=auth(token)
    )
    assert r.status_code == 422
    assert r.json()["detail"]["code"] == "recommendation_mismatch"


def test_el_analisis_de_otra_cuenta_no_sirve(
    client: TestClient, owner: dict, user_token: str, db, deportes_abierto, monkeypatch
) -> None:
    ahora = _ahora(monkeypatch, 19)
    ev = Liga(db, ahora).partido(ahora + timedelta(hours=5))
    _capital(client, owner["token"])
    ajeno = client.post(
        "/sports/evaluate",
        json={"event_id": str(ev.id), "market_key": "football.corners", "period": "full", "line": "9.5",
              "selection": "over", "odds": "2.00"},  # fmt: skip
        headers=auth(user_token),
    ).json()["id"]
    r = client.post("/sports/bets", json=_apuesta(ev, recommendation_id=ajeno), headers=auth(owner["token"]))
    assert r.status_code == 404


def test_apuesta_con_mercado_incompatible_da_422(
    client: TestClient, owner: dict, db, deportes_abierto, monkeypatch
) -> None:
    ahora = _ahora(monkeypatch, 21)
    ev = Liga(db, ahora).partido(ahora + timedelta(hours=5))
    _capital(client, owner["token"])
    r = client.post("/sports/bets", json=_apuesta(ev, selection="draw"), headers=auth(owner["token"]))
    assert r.status_code == 422
    assert r.json()["detail"]["code"] == "invalid_selection"


def test_simuladas_y_reales_separadas(
    client: TestClient, owner: dict, db, deportes_abierto, monkeypatch
) -> None:
    ahora = _ahora(monkeypatch, 22)
    ev = Liga(db, ahora).partido(ahora + timedelta(hours=5))
    token = owner["token"]
    _capital(client, token)
    real = client.post("/sports/bets", json=_apuesta(ev), headers=auth(token)).json()
    simulada = client.post("/sports/bets", json=_apuesta(ev, simulated=True, odds="3.00"), headers=auth(token)).json()
    _liquidar(db, real["id"], "lost", ahora, -2000)
    _liquidar(db, simulada["id"], "won", ahora, 4000)

    reales = client.get("/sports/bets", params={"simulated": False}, headers=auth(token)).json()["bets"]
    simuladas = client.get("/sports/bets", params={"simulated": True}, headers=auth(token)).json()["bets"]
    assert [b["id"] for b in reales] == [real["id"]]
    assert [b["id"] for b in simuladas] == [simulada["id"]]
    assert reales[0]["balance_after_cents"] == 8_000
    assert simuladas[0]["balance_after_cents"] == 14_000

    capital = client.get("/sports/bankroll", headers=auth(token)).json()
    assert (capital["real"]["balance_cents"], capital["simulated"]["balance_cents"]) == (8_000, 14_000)

    stats_real = client.get("/sports/stats", params={"simulated": False, "stage": 1}, headers=auth(token)).json()
    stats_sim = client.get("/sports/stats", params={"simulated": True, "stage": 1}, headers=auth(token)).json()
    assert (stats_real["total"]["lost"], stats_real["total"]["won"], stats_real["total"]["profit_cents"]) == (1, 0, -2000)
    assert (stats_sim["total"]["won"], stats_sim["total"]["profit_cents"], stats_sim["total"]["roi"]) == (1, 4000, 2.0)
    assert stats_real["by_market"][0]["sport"] == "football"
    assert stats_real["by_market"][0]["market_key"] == "football.corners"
    assert [p["balance_cents"] for p in stats_real["evolution"]] == [8_000]
    assert stats_real["currency"] == "EUR"


def test_correccion_pide_motivo(client: TestClient, owner: dict, db, deportes_abierto, monkeypatch) -> None:
    ahora = _ahora(monkeypatch, 23)
    ev = Liga(db, ahora).partido(ahora + timedelta(hours=5))
    token = owner["token"]
    _capital(client, token)
    bet = client.post("/sports/bets", json=_apuesta(ev), headers=auth(token)).json()
    _liquidar(db, bet["id"], "lost", ahora, -2000)

    r = client.patch(f"/sports/bets/{bet['id']}", json={"status": "won"}, headers=auth(token))
    assert r.status_code == 422
    r = client.patch(f"/sports/bets/{bet['id']}", json={"reason": "La casa la pago"}, headers=auth(token))
    assert r.status_code == 422  # sin nada que corregir

    r = client.patch(
        f"/sports/bets/{bet['id']}", json={"status": "won", "odds": "2.10", "reason": "La casa la pago a 2,10"},
        headers=auth(token),
    )  # fmt: skip
    assert r.status_code == 200, r.text
    body = r.json()
    assert (body["status"], body["odds"], body["profit_cents"]) == ("won", 2.1, 2200)
    assert body["correction_reason"] == "La casa la pago a 2,10"
    assert body["corrected_at"] is not None


def test_correccion_de_monto_respeta_los_limites(
    client: TestClient, owner: dict, db, deportes_abierto, monkeypatch
) -> None:
    ahora = _ahora(monkeypatch, 24)
    ev = Liga(db, ahora).partido(ahora + timedelta(hours=5))
    token = owner["token"]
    _capital(client, token)
    bet = client.post("/sports/bets", json=_apuesta(ev), headers=auth(token)).json()
    r = client.patch(
        f"/sports/bets/{bet['id']}", json={"stake_cents": 6000, "reason": "Era mas"}, headers=auth(token)
    )
    assert r.status_code == 409
    assert r.json()["detail"]["code"] == "loss_limit"
    r = client.patch(
        f"/sports/bets/{bet['id']}", json={"stake_cents": 5000, "reason": "Era mas"}, headers=auth(token)
    )
    assert r.status_code == 200, r.text


def test_la_moneda_no_cambia_con_apuestas(
    client: TestClient, owner: dict, db, deportes_abierto, monkeypatch
) -> None:
    ahora = _ahora(monkeypatch, 25)
    ev = Liga(db, ahora).partido(ahora + timedelta(hours=5))
    token = owner["token"]
    _capital(client, token)
    assert client.post("/sports/bets", json=_apuesta(ev), headers=auth(token)).status_code == 201
    r = client.put("/sports/bankroll", json={**CAPITAL, "currency": "COP"}, headers=auth(token))
    assert r.status_code == 409
    assert r.json()["detail"]["code"] == "currency_locked"
    assert Decimal(_capital(client, token, stake_value="1500")["settings"]["stake_value"]) == 1500


def test_el_estado_de_parar_coincide_con_lo_que_acepta_el_registro(
    client: TestClient, owner: dict, db, deportes_abierto, monkeypatch
) -> None:
    """`stop_reason` solo cuando no cabe ninguna apuesta; si la configurada no
    cabe pero una menor si, `next_stake_fits` es falso y el registro la acepta."""
    ahora = _ahora(monkeypatch, 27)
    ev = Liga(db, ahora).partido(ahora + timedelta(hours=5))
    token = owner["token"]
    _capital(client, token)
    # Dos abiertas de 2.000 sin nada perdido: la tercera de 2.000 podria pasar
    # el limite de 5.000, pero no se ha perdido nada: no es "limite alcanzado".
    for _ in range(2):
        assert client.post("/sports/bets", json=_apuesta(ev), headers=auth(token)).status_code == 201
    real = client.get("/sports/bankroll", headers=auth(token)).json()["real"]
    assert (real["stop_reason"], real["next_stake_fits"], real["max_stake_cents"]) == (None, False, 1000)
    assert client.post("/sports/bets", json=_apuesta(ev, stake_cents=1000), headers=auth(token)).status_code == 201
    real = client.get("/sports/bankroll", headers=auth(token)).json()["real"]
    assert (real["stop_reason"], real["max_stake_cents"]) == ("loss_limit", 0)
    r = client.post("/sports/bets", json=_apuesta(ev, stake_cents=1), headers=auth(token))
    assert r.status_code == 409 and r.json()["detail"]["code"] == "loss_limit"


def test_una_apuesta_real_se_anota_aunque_el_partido_haya_empezado(
    client: TestClient, owner: dict, db, deportes_abierto, monkeypatch
) -> None:
    """La real se hizo en la casa antes de anotarla; la simulada, no: anotarla
    tarde inflaria la simulacion."""
    ahora = _ahora(monkeypatch, 28)
    ev = Liga(db, ahora).partido(ahora - timedelta(minutes=10))
    token = owner["token"]
    _capital(client, token)
    r = client.post("/sports/bets", json=_apuesta(ev), headers=auth(token))
    assert r.status_code == 201, r.text
    r = client.post("/sports/bets", json=_apuesta(ev, simulated=True), headers=auth(token))
    assert r.status_code == 409 and r.json()["detail"]["code"] == "event_started"


def test_correcciones_quedan_en_el_historial(
    client: TestClient, owner: dict, db, deportes_abierto, monkeypatch
) -> None:
    """Cada correccion queda con lo que cambio, de que valor a cual, el motivo
    y la hora (decidido por el usuario el 2026-12-11: correcciones auditadas)."""
    ahora = _ahora(monkeypatch, 26)
    ev = Liga(db, ahora).partido(ahora + timedelta(hours=5))
    token = owner["token"]
    _capital(client, token)
    bet = client.post("/sports/bets", json=_apuesta(ev), headers=auth(token)).json()
    url = f"/sports/bets/{bet['id']}"
    assert client.get("/sports/bets", headers=auth(token)).json()["bets"][0]["corrections"] == []

    r = client.patch(url, json={"stake_cents": 2500, "reason": "Era 25"}, headers=auth(token))
    assert r.status_code == 200, r.text
    _liquidar(db, bet["id"], "lost", ahora, -2500)
    r = client.patch(url, json={"status": "won", "odds": "2.10", "reason": "La pago a 2,10"}, headers=auth(token))
    assert r.status_code == 200, r.text

    # Lo mismo que ya tiene no es una correccion.
    r = client.patch(url, json={"odds": "2.100", "reason": "Otra vez"}, headers=auth(token))
    assert r.status_code == 422
    assert r.json()["detail"]["code"] == "nothing_to_correct"

    [item] = client.get("/sports/bets", headers=auth(token)).json()["bets"]
    vistas = [{k: v for k, v in c.items() if k != "at"} for c in item["corrections"]]
    assert vistas == [
        {
            "reason": "Era 25",
            "odds_before": None, "odds_after": None,
            "stake_before_cents": 2000, "stake_after_cents": 2500,
            "status_before": None, "status_after": None,
        },
        {
            "reason": "La pago a 2,10",
            "odds_before": 2.0, "odds_after": 2.1,
            "stake_before_cents": None, "stake_after_cents": None,
            "status_before": "lost", "status_after": "won",
        },
    ]  # fmt: skip
    assert all(c["at"] for c in item["corrections"])


def test_correcciones_en_el_mismo_instante_salen_en_orden(
    client: TestClient, owner: dict, db, deportes_abierto, monkeypatch
) -> None:
    """Con la hora congelada todas caen en el mismo instante: el orden lo da
    el orden en que se hicieron, no el id."""
    ahora = _ahora(monkeypatch, 27)
    ev = Liga(db, ahora).partido(ahora + timedelta(hours=5))
    token = owner["token"]
    _capital(client, token, initial_cents=100_000, loss_limit_cents=None)
    bet = client.post("/sports/bets", json=_apuesta(ev), headers=auth(token)).json()
    montos = [2100, 2200, 2300, 2400, 2500, 2600]
    for monto in montos:
        r = client.patch(
            f"/sports/bets/{bet['id']}", json={"stake_cents": monto, "reason": f"Era {monto}"}, headers=auth(token)
        )
        assert r.status_code == 200, r.text
    [item] = client.get("/sports/bets", headers=auth(token)).json()["bets"]
    assert [c["stake_after_cents"] for c in item["corrections"]] == montos


def test_el_historial_trae_la_hora_y_el_marcador_del_partido(
    client: TestClient, owner: dict, db, deportes_abierto, monkeypatch
) -> None:
    ahora = _ahora(monkeypatch, 28)
    ev = Liga(db, ahora).partido(ahora + timedelta(hours=3))
    assert client.put("/sports/bankroll", json=CAPITAL, headers=auth(owner["token"])).status_code == 200
    assert client.post("/sports/bets", json=_apuesta(ev), headers=auth(owner["token"])).status_code == 201

    def partido() -> dict:
        r = client.get("/sports/bets", params={"simulated": False}, headers=auth(owner["token"]))
        return r.json()["bets"][0]["event"]

    antes = partido()
    assert datetime.fromisoformat(antes["starts_at"]) == ev.starts_at
    assert (antes["status"], antes["home_score"], antes["away_score"]) == ("scheduled", None, None)
    ev.status, ev.home_score, ev.away_score = "finished", 2, 0
    db.commit()
    despues = partido()
    assert (despues["status"], despues["home_score"], despues["away_score"]) == ("finished", 2, 0)
