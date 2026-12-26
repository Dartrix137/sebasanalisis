"""Las combinadas (Fase 6, combinadas): sus tablas (tarea 2) y analizarlas (tarea 3)."""

import uuid
from datetime import UTC as _UTC
from datetime import datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError

from app.api.v1 import sports as sports_api
from app.models import (
    SportsEvent,
    SportsParlay,
    SportsParlayAnalysis,
    SportsParlayAnalysisLeg,
    SportsParlayLeg,
    SportsRecommendation,
)
from tests.api.conftest import auth
from tests.api.deportes_util import Liga, _ahora, etapa, partido_nuevo
from tests.api.test_sports_bets import _capital as _capital_de


def _capital(client, token: str, **cambios) -> dict:
    return _capital_de(client, token, **cambios)


def _seleccion(parlay: SportsParlay, evento: SportsEvent, position: int) -> SportsParlayLeg:
    return SportsParlayLeg(
        parlay_id=parlay.id, position=position, event_id=evento.id, market_key="football.1x2",
        period="full", selection="home", odds=Decimal("1.500"),
    )  # fmt: skip


def test_una_seleccion_por_partido(db, owner) -> None:
    evento = partido_nuevo(db)
    parlay = SportsParlay(
        user_id=uuid.UUID(owner["id"]), stage_id=etapa(db, owner["id"]), total_odds=Decimal("2.250"), stake_cents=1000, currency="COP"
    )
    db.add(parlay)
    db.flush()
    db.add_all([_seleccion(parlay, evento, 0), _seleccion(parlay, evento, 1)])
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


# ---------- Analizar una combinada (tarea 3) ----------


def _sel(ev, odds: str, **extra) -> dict:
    return {"event_id": str(ev.id), "market_key": "football.corners", "period": "full", "line": "9.5",
            "selection": "over", "odds": odds, **extra}  # fmt: skip


def _filas(db) -> tuple[int, int, int]:
    return (
        db.scalar(select(func.count()).select_from(SportsRecommendation).where(SportsRecommendation.mode == "user_bet")),
        db.scalar(select(func.count()).select_from(SportsParlayAnalysis)),
        db.scalar(select(func.count()).select_from(SportsParlayAnalysisLeg)),
    )  # fmt: skip


def _dos_partidos(client, db, monkeypatch, dia: int, *, hace: int = 0):
    ahora = _ahora(monkeypatch, dia)
    liga = Liga(db, ahora)
    cuando = ahora + timedelta(hours=5)
    a = liga.partido(cuando, "A", "B")
    b = liga.partido(cuando if not hace else ahora - timedelta(hours=hace), "C", "D")
    for ev in (a, b):
        liga.cuotas(ev, {"over": 2.0, "under": 1.8}, cuando=ahora - timedelta(hours=1))
    return ahora, liga, a, b


def test_analizar_combinada_guarda_cada_seleccion(
    client, user_token: str, db, deportes_abierto, monkeypatch
) -> None:
    _, _, a, b = _dos_partidos(client, db, monkeypatch, 20)
    antes = _filas(db)
    r = client.post("/sports/parlays/evaluate", json={"legs": [_sel(a, "2.00"), _sel(b, "1.80")]},
                    headers=auth(user_token))  # fmt: skip
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["total_odds"] == 3.6 and len(body["legs"]) == 2
    evals = [leg["evaluation"] for leg in body["legs"]]
    # El nivel es el del conjunto, y nunca pasa del de su mejor seleccion.
    orden = ["none", "medium", "strong"]
    assert body["edge"] == pytest.approx((1 + evals[0]["edge"]) * (1 + evals[1]["edge"]) - 1)
    propio = "strong" if body["edge"] >= 0.12 else "medium" if body["edge"] >= 0.05 else "none"
    assert body["band"] == min(propio, max((e["band"] for e in evals), key=orden.index), key=orden.index)
    assert (body["decision"] == "RECOMMEND") == (body["band"] != "none")
    assert (body["shortfall"] is None) == (body["band"] != "none")
    assert [leg["event"]["id"] for leg in body["legs"]] == [str(a.id), str(b.id)]
    filas, analisis, selecciones = _filas(db)
    assert (filas - antes[0], analisis - antes[1], selecciones - antes[2]) == (2, 1, 2)
    guardado = db.get(SportsParlayAnalysis, uuid.UUID(body["id"]))
    assert guardado is not None and guardado.decision == body["decision"] and guardado.total_odds == Decimal("3.600")
    patas = db.scalars(
        select(SportsParlayAnalysisLeg).where(SportsParlayAnalysisLeg.analysis_id == guardado.id)
        .order_by(SportsParlayAnalysisLeg.position)
    ).all()  # fmt: skip
    assert [p.position for p in patas] == [0, 1]
    assert [str(p.recommendation_id) for p in patas] == [leg["recommendation_id"] for leg in body["legs"]]


def test_una_cuota_alta_no_rechaza_la_combinada(client, user_token: str, db, deportes_abierto, monkeypatch) -> None:
    _, _, a, b = _dos_partidos(client, db, monkeypatch, 21)
    r = client.post("/sports/parlays/evaluate", json={"legs": [_sel(a, "2.00"), _sel(b, "3.00")]},
                    headers=auth(user_token))  # fmt: skip
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["legs"][1]["evaluation"]["decision"] == "RECOMMEND"
    assert (body["decision"], body["band"]) == ("RECOMMEND", "strong")


def test_una_seleccion_baja_no_rechaza_la_combinada(client, user_token: str, db, deportes_abierto, monkeypatch) -> None:
    ahora, liga, a, b = _dos_partidos(client, db, monkeypatch, 27)
    alta = _sel(b, "6.00")
    baja = _sel(a, "1.01")
    r = client.post("/sports/parlays/evaluate", json={"legs": [baja, alta]}, headers=auth(user_token))
    assert r.status_code == 200, r.text
    body = r.json()
    assert [leg["evaluation"]["decision"] for leg in body["legs"]] == ["NO_BET", "RECOMMEND"]
    assert body["edge"] > 0.12
    assert (body["decision"], body["band"]) == ("RECOMMEND", "strong")
    # Con el umbral del mercado mas alto, el conjunto tampoco llega.
    liga.ajuste.min_edge, liga.ajuste.band_strong = Decimal("0.999"), Decimal("1")
    db.commit()
    body = client.post("/sports/parlays/evaluate", json={"legs": [_sel(a, "2.00"), _sel(b, "2.00")]},
                       headers=auth(user_token)).json()  # fmt: skip
    assert (body["decision"], body["band"]) == ("NO_BET", "none")


def test_partido_repetido_rechaza_todo(client, user_token: str, db, deportes_abierto, monkeypatch) -> None:
    _, _, a, _ = _dos_partidos(client, db, monkeypatch, 22)
    antes = _filas(db)
    r = client.post("/sports/parlays/evaluate", json={"legs": [_sel(a, "2.00"), _sel(a, "1.80")]},
                    headers=auth(user_token))  # fmt: skip
    assert r.status_code == 422
    assert r.json()["detail"]["code"] == "same_event" and r.json()["detail"]["leg"] == 1
    assert _filas(db) == antes


def test_partido_empezado_rechaza_todo(client, user_token: str, db, deportes_abierto, monkeypatch) -> None:
    _, _, a, b = _dos_partidos(client, db, monkeypatch, 23, hace=1)
    antes = _filas(db)
    r = client.post("/sports/parlays/evaluate", json={"legs": [_sel(a, "2.00"), _sel(b, "1.80")]},
                    headers=auth(user_token))  # fmt: skip
    assert r.status_code == 409
    assert r.json()["detail"]["code"] == "event_started" and r.json()["detail"]["leg"] == 1
    assert _filas(db) == antes


def test_un_error_de_texto_lleva_la_seleccion(client, user_token: str, db, deportes_abierto, monkeypatch) -> None:
    _, _, a, _ = _dos_partidos(client, db, monkeypatch, 25)
    fantasma = {**_sel(a, "1.80"), "event_id": str(uuid.uuid4())}
    r = client.post("/sports/parlays/evaluate", json={"legs": [_sel(a, "2.00"), fantasma]},
                    headers=auth(user_token))  # fmt: skip
    assert r.status_code == 404
    assert r.json()["detail"]["code"] == "event_not_found" and r.json()["detail"]["leg"] == 1


def test_una_o_siete_selecciones_422(client, user_token: str, db, deportes_abierto, monkeypatch) -> None:
    _, _, a, _ = _dos_partidos(client, db, monkeypatch, 24)
    antes = _filas(db)
    for n in (1, 7):
        r = client.post("/sports/parlays/evaluate", json={"legs": [_sel(a, "2.00")] * n}, headers=auth(user_token))
        assert r.status_code == 422, (n, r.text)
    assert _filas(db) == antes


def test_una_seleccion_sin_informacion_no_apostar_y_se_guarda(
    client, user_token: str, db, deportes_abierto, monkeypatch
) -> None:
    ahora, liga, a, b = _dos_partidos(client, db, monkeypatch, 26)
    # Goles no tiene historial en esta liga: la segunda seleccion es "informacion insuficiente".
    liga.cuotas(b, {"over": 1.9, "under": 1.9}, market="football.goals", line="2.5", cuando=ahora - timedelta(hours=1))
    goles = {"event_id": str(b.id), "market_key": "football.goals", "period": "full", "line": "2.5",
             "selection": "over", "odds": "1.90"}  # fmt: skip
    r = client.post("/sports/parlays/evaluate", json={"legs": [_sel(a, "2.00"), goles]}, headers=auth(user_token))
    assert r.status_code == 200, r.text
    body = r.json()
    assert (body["decision"], body["band"], body["shortfall"]) == ("NO_BET", "none", None)
    assert body["legs"][1]["evaluation"]["missing"] == ["historial"]
    assert body["model_probability"] is None and body["market_probability"] is None and body["edge"] is None
    guardado = db.get(SportsParlayAnalysis, uuid.UUID(body["id"]))
    assert guardado is not None and guardado.decision == "NO_BET" and guardado.edge is None


# ---------- Registrar la combinada y contarla en el capital (tarea 4) ----------


def _analizar(client, token: str, a, b, odds=("2.00", "1.80")) -> dict:
    r = client.post("/sports/parlays/evaluate", json={"legs": [_sel(a, odds[0]), _sel(b, odds[1])]},
                    headers=auth(token))  # fmt: skip
    assert r.status_code == 200, r.text
    return r.json()


def _registrar(client, token: str, analisis: dict, stake: int = 2000, **extra):
    return client.post("/sports/parlays", json={"analysis_id": analisis["id"], "stake_cents": stake, **extra},
                       headers=auth(token))  # fmt: skip


def _liquidar_combinada(db, parlay_id: str, status: str, ahora, profit: int) -> None:
    db.execute(
        update(SportsParlay).where(SportsParlay.id == uuid.UUID(parlay_id))
        .values(status=status, profit_cents=profit, settled_at=ahora)
    )  # fmt: skip
    db.commit()


def test_registrar_cuenta_una_vez_en_lo_que_esta_en_juego(
    client, user_token: str, db, deportes_abierto, monkeypatch
) -> None:
    _, _, a, b = _dos_partidos(client, db, monkeypatch, 3)
    analisis = _analizar(client, user_token, a, b)
    _capital(client, user_token)
    r = _registrar(client, user_token, analisis)
    assert r.status_code == 201, r.text
    body = r.json()
    assert (body["status"], body["stake_cents"], body["currency"], body["simulated"]) == ("pending", 2000, "EUR", False)
    assert body["total_odds"] == 3.6 and body["effective_odds"] is None and body["balance_after_cents"] is None
    assert body["corrections"] == [] and body["profit_cents"] is None
    assert [leg["event"]["id"] for leg in body["legs"]] == [str(a.id), str(b.id)]
    assert [leg["odds"] for leg in body["legs"]] == [2.0, 1.8]
    assert all(leg["status"] == "pending" and leg["market_key"] == "football.corners" for leg in body["legs"])
    guardadas = db.scalars(
        select(SportsParlayLeg).where(SportsParlayLeg.parlay_id == uuid.UUID(body["id"])).order_by(SportsParlayLeg.position)
    ).all()  # fmt: skip
    assert [str(g.recommendation_id) for g in guardadas] == [leg["recommendation_id"] for leg in analisis["legs"]]
    estado = client.get("/sports/bankroll", headers=auth(user_token)).json()
    assert estado["real"]["open_exposure_cents"] == 2000
    assert estado["simulated"]["open_exposure_cents"] == 0


def test_mismo_analisis_dos_veces(client, user_token: str, db, deportes_abierto, monkeypatch) -> None:
    _, _, a, b = _dos_partidos(client, db, monkeypatch, 4)
    analisis = _analizar(client, user_token, a, b)
    _capital(client, user_token)
    ids = set()
    for _ in range(2):
        r = _registrar(client, user_token, analisis)
        assert r.status_code == 201, r.text
        ids.add(r.json()["id"])
    assert len(ids) == 2
    estado = client.get("/sports/bankroll", headers=auth(user_token)).json()
    assert estado["real"]["open_exposure_cents"] == 4000


def test_limite_de_perdida_cuenta_las_combinadas(
    client, user_token: str, db, deportes_abierto, monkeypatch
) -> None:
    ahora, _, a, b = _dos_partidos(client, db, monkeypatch, 5)
    analisis = _analizar(client, user_token, a, b)
    _capital(client, user_token)
    for _ in range(2):
        r = _registrar(client, user_token, analisis)
        assert r.status_code == 201, r.text
        _liquidar_combinada(db, r.json()["id"], "lost", ahora, -2000)
    estado = client.get("/sports/bankroll", headers=auth(user_token)).json()["real"]
    assert (estado["balance_cents"], estado["open_exposure_cents"]) == (6000, 0)
    r = _registrar(client, user_token, analisis)
    assert r.status_code == 409
    assert r.json()["detail"]["code"] == "loss_limit" and r.json()["detail"]["max_stake_cents"] == 1000


def test_analisis_de_otra_cuenta_404(
    client, user_token: str, owner: dict, db, deportes_abierto, monkeypatch
) -> None:
    _, _, a, b = _dos_partidos(client, db, monkeypatch, 6)
    analisis = _analizar(client, user_token, a, b)
    _capital(client, owner["token"])
    r = _registrar(client, owner["token"], analisis)
    assert r.status_code == 404
    r = _registrar(client, owner["token"], {"id": str(uuid.uuid4())})
    assert r.status_code == 404


def test_simulada_con_un_partido_empezado_409(
    client, user_token: str, db, deportes_abierto, monkeypatch
) -> None:
    ahora, _, a, b = _dos_partidos(client, db, monkeypatch, 7)
    analisis = _analizar(client, user_token, a, b)
    _capital(client, user_token)
    _ahora(monkeypatch, 7)
    monkeypatch.setattr(sports_api, "current_time", lambda: ahora + timedelta(hours=6))
    r = _registrar(client, user_token, analisis, simulated=True)
    assert r.status_code == 409
    assert r.json()["detail"]["code"] == "event_started" and r.json()["detail"]["leg"] == 0
    assert _registrar(client, user_token, analisis).status_code == 201


def test_si_falta_una_seleccion_del_analisis_409_analysis_changed(
    client, user_token: str, db, deportes_abierto, monkeypatch
) -> None:
    _, _, a, b = _dos_partidos(client, db, monkeypatch, 11)
    analisis = _analizar(client, user_token, a, b)
    _capital(client, user_token)
    db.execute(
        delete(SportsParlayAnalysisLeg).where(
            SportsParlayAnalysisLeg.analysis_id == uuid.UUID(analisis["id"]),
            SportsParlayAnalysisLeg.position == 1,
        )
    )
    db.commit()
    antes = db.scalar(select(func.count()).select_from(SportsParlay))
    r = _registrar(client, user_token, analisis)
    assert r.status_code == 409, r.text
    assert r.json()["detail"] == {
        "code": "analysis_changed",
        "message": "El análisis cambió: analiza la combinada de nuevo",
    }
    assert db.scalar(select(func.count()).select_from(SportsParlay)) == antes


def test_si_se_borra_una_recomendacion_del_analisis_409_analysis_changed(
    client, user_token: str, db, deportes_abierto, monkeypatch
) -> None:
    _, _, a, b = _dos_partidos(client, db, monkeypatch, 12)
    analisis = _analizar(client, user_token, a, b)
    _capital(client, user_token)
    db.execute(delete(SportsRecommendation).where(SportsRecommendation.id == uuid.UUID(analisis["legs"][0]["recommendation_id"])))
    db.commit()
    r = _registrar(client, user_token, analisis)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "analysis_changed"


def test_simulada_donde_solo_empezo_el_segundo_partido_409_con_leg_1(
    client, user_token: str, db, deportes_abierto, monkeypatch
) -> None:
    ahora, _, a, b = _dos_partidos(client, db, monkeypatch, 13)
    analisis = _analizar(client, user_token, a, b)
    _capital(client, user_token)
    b.starts_at = ahora + timedelta(hours=1)
    db.commit()
    monkeypatch.setattr(sports_api, "current_time", lambda: ahora + timedelta(hours=2))
    r = _registrar(client, user_token, analisis, simulated=True)
    assert r.status_code == 409
    assert r.json()["detail"]["code"] == "event_started" and r.json()["detail"]["leg"] == 1


def test_restricciones_de_la_combinada_a_nivel_de_base(db, owner) -> None:
    uid = uuid.UUID(owner["id"])
    ahora = datetime(2031, 3, 1, 15, 0, tzinfo=_UTC)
    casos = {
        "cuota 1": dict(total_odds=Decimal("1.000"), stake_cents=1000),
        "monto 0": dict(total_odds=Decimal("2.000"), stake_cents=0),
        "liquidada sin fecha": dict(total_odds=Decimal("2.000"), stake_cents=1000, status="lost", profit_cents=-1000),
        "pendiente con fecha": dict(total_odds=Decimal("2.000"), stake_cents=1000, settled_at=ahora),
    }
    for campos in casos.values():
        db.add(SportsParlay(user_id=uid, stage_id=etapa(db, uid), currency="COP", **campos))
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()


def test_sin_capital_409_bankroll_not_configured(
    client, user_token: str, db, deportes_abierto, monkeypatch
) -> None:
    _, _, a, b = _dos_partidos(client, db, monkeypatch, 8)
    r = _registrar(client, user_token, _analizar(client, user_token, a, b))
    assert r.status_code == 409
    assert r.json()["detail"]["code"] == "bankroll_not_configured"


def test_ganancia_posible_que_no_cabe_422(client, user_token: str, db, deportes_abierto, monkeypatch) -> None:
    _, _, a, b = _dos_partidos(client, db, monkeypatch, 9)
    analisis = _analizar(client, user_token, a, b, odds=("1000", "1000"))
    _capital(client, user_token, initial_cents=10**13, loss_limit_cents=None, stake_value="1000")
    r = _registrar(client, user_token, analisis, stake=10**13)
    assert r.status_code == 422
    assert r.json()["detail"]["code"] == "payout_too_large"


def test_una_simulada_cuenta_en_su_propia_cuenta(client, user_token: str, db, deportes_abierto, monkeypatch) -> None:
    _, _, a, b = _dos_partidos(client, db, monkeypatch, 10)
    analisis = _analizar(client, user_token, a, b)
    _capital(client, user_token)
    r = _registrar(client, user_token, analisis, simulated=True)
    assert r.status_code == 201, r.text
    estado = client.get("/sports/bankroll", headers=auth(user_token)).json()
    assert (estado["real"]["open_exposure_cents"], estado["simulated"]["open_exposure_cents"]) == (0, 2000)
    # Las estadisticas ya cuentan la combinada como un "parlay".
    stats = client.get("/sports/stats?simulated=true&stage=1", headers=auth(user_token)).json()
    assert [(m["sport"], m["market_key"]) for m in stats["by_market"]] == [("parlay", "parlay")]


# ---------- Historial, estadisticas y correccion (tarea 6) ----------


def _registrada(client, db, monkeypatch, token: str, dia: int, odds=("2.00", "1.50"), **extra) -> tuple[dict, datetime]:
    ahora, _, a, b = _dos_partidos(client, db, monkeypatch, dia)
    analisis = _analizar(client, token, a, b, odds=odds)
    _capital(client, token)
    r = _registrar(client, token, analisis, stake=1000, **extra)
    assert r.status_code == 201, r.text
    return r.json(), ahora


def test_historial_trae_las_combinadas_con_sus_selecciones(
    client, user_token: str, db, deportes_abierto, monkeypatch
) -> None:
    primera, _ = _registrada(client, db, monkeypatch, user_token, 11)
    ahora, _, a, b = _dos_partidos(client, db, monkeypatch, 12)
    segunda = _registrar(client, user_token, _analizar(client, user_token, a, b), stake=500)
    assert segunda.status_code == 201, segunda.text
    lista = client.get("/sports/bets", headers=auth(user_token)).json()
    assert lista["bets"] == []
    assert [p["id"] for p in lista["parlays"]] == [segunda.json()["id"], primera["id"]]
    ultima = lista["parlays"][1]
    assert ultima["total_odds"] == 3.0 and ultima["corrections"] == []
    assert [leg["odds"] for leg in ultima["legs"]] == [2.0, 1.5]
    assert client.get("/sports/bets?simulated=true", headers=auth(user_token)).json()["parlays"] == []


def test_historial_sin_capital_no_trae_combinadas(client, user_token: str, deportes_abierto) -> None:
    assert client.get("/sports/bets", headers=auth(user_token)).json() == {"bets": [], "parlays": []}


def test_estadisticas_fila_parlay(client, user_token: str, db, deportes_abierto, monkeypatch) -> None:
    creada, ahora = _registrada(client, db, monkeypatch, user_token, 13, odds=("2.00", "1.50"))
    _liquidar_combinada(db, creada["id"], "won", ahora, 2000)
    stats = client.get("/sports/stats?stage=1", headers=auth(user_token)).json()
    fila = [m for m in stats["by_market"] if m["sport"] == "parlay" and m["market_key"] == "parlay"]
    assert len(fila) == 1
    assert fila[0]["won"] == 1 and fila[0]["won_expected_by_odds"] == pytest.approx(1 / 3)
    assert stats["evolution"][-1]["balance_cents"] == stats["balance_cents"]
    assert stats["evolution"][-1]["balance_cents"] == stats["initial_cents"] + 2000


def _corregir(client, token: str, parlay_id: str, **cuerpo):
    return client.patch(f"/sports/parlays/{parlay_id}", json=cuerpo, headers=auth(token))


def test_corregir_resultado_y_cuota(client, user_token: str, db, deportes_abierto, monkeypatch) -> None:
    creada, _ = _registrada(client, db, monkeypatch, user_token, 14, odds=("2.00", "1.50"))
    r = _corregir(client, user_token, creada["id"], reason="resultado", status="won", odds="3.0")
    assert r.status_code == 200, r.text
    assert r.json()["profit_cents"] == 2000 and r.json()["effective_odds"] == 3.0
    r = _corregir(client, user_token, creada["id"], reason="cuota real", odds="4.0")
    assert r.status_code == 200, r.text
    cuerpo = r.json()
    assert (cuerpo["total_odds"], cuerpo["profit_cents"], cuerpo["status"]) == (4.0, 3000, "won")
    assert cuerpo["corrected_at"] is not None and cuerpo["correction_reason"] == "cuota real"
    assert len(cuerpo["corrections"]) == 2
    assert cuerpo["corrections"][0]["status_after"] == "won"
    assert cuerpo["corrections"][1]["odds_before"] == 3.0 and cuerpo["corrections"][1]["odds_after"] == 4.0
    assert cuerpo["corrections"][1]["status_before"] is None
    historial = client.get("/sports/bets", headers=auth(user_token)).json()["parlays"][0]
    assert len(historial["corrections"]) == 2


def test_correccion_con_una_devuelta_divide_la_cuota_corregida(
    client, user_token: str, db, deportes_abierto, monkeypatch
) -> None:
    creada, _ = _registrada(client, db, monkeypatch, user_token, 15, odds=("2.00", "1.50"))
    db.execute(
        update(SportsParlayLeg).where(SportsParlayLeg.parlay_id == uuid.UUID(creada["id"]), SportsParlayLeg.position == 0)
        .values(status="void")
    )  # fmt: skip
    db.commit()
    r = _corregir(client, user_token, creada["id"], reason="cuota real", odds="4.0", status="won")
    assert r.status_code == 200, r.text
    assert r.json()["effective_odds"] == 2.0 and r.json()["profit_cents"] == 1000


def test_correccion_pide_motivo(client, user_token: str, db, deportes_abierto, monkeypatch) -> None:
    creada, _ = _registrada(client, db, monkeypatch, user_token, 16)
    assert _corregir(client, user_token, creada["id"], status="won").status_code == 422
    assert _corregir(client, user_token, creada["id"], reason="ab", status="won").status_code == 422
    r = _corregir(client, user_token, creada["id"], reason="sin cambios")
    assert (r.status_code, r.json()["detail"]["code"]) == (422, "nothing_to_correct")
    r = _corregir(client, user_token, creada["id"], reason="mismos valores", odds="3.0")
    assert (r.status_code, r.json()["detail"]["code"]) == (422, "nothing_to_correct")
    assert _corregir(client, user_token, creada["id"], reason="cuota rara", odds="1").status_code == 422


def test_correccion_sube_el_monto_dentro_de_los_limites(
    client, user_token: str, db, deportes_abierto, monkeypatch
) -> None:
    creada, _ = _registrada(client, db, monkeypatch, user_token, 17)
    r = _corregir(client, user_token, creada["id"], reason="monto mayor", stake_cents=10**9)
    assert r.status_code == 409, r.text
    ok = _corregir(client, user_token, creada["id"], reason="monto mayor", stake_cents=1500)
    assert ok.status_code == 200 and ok.json()["status"] == "pending" and ok.json()["profit_cents"] is None
    assert ok.json()["stake_cents"] == 1500


def test_correccion_con_ganancia_que_no_cabe_422(client, user_token: str, db, deportes_abierto, monkeypatch) -> None:
    creada, _ = _registrada(client, db, monkeypatch, user_token, 18)
    _capital(client, user_token, initial_cents=None, loss_limit_cents=None, stake_value="1000")
    r = _corregir(client, user_token, creada["id"], reason="cuota enorme", odds="999999999999999999")
    assert r.status_code == 422, r.text
    assert r.json()["detail"]["code"] == "payout_too_large"
    assert client.get("/sports/bets", headers=auth(user_token)).json()["parlays"][0]["total_odds"] == 3.0


def test_corregir_combinada_ajena_404(client, user_token: str, db, deportes_abierto) -> None:
    r = _corregir(client, user_token, str(uuid.uuid4()), reason="no existe", status="won")
    assert r.status_code == 404


def _devolver(db, parlay_id: str, *posiciones: int) -> None:
    db.execute(
        update(SportsParlayLeg)
        .where(SportsParlayLeg.parlay_id == uuid.UUID(parlay_id), SportsParlayLeg.position.in_(posiciones))
        .values(status="void")
    )
    db.commit()


def test_cuota_corregida_baja_y_una_devuelta_no_da_perdida(
    client, user_token: str, db, deportes_abierto, monkeypatch
) -> None:
    creada, _ = _registrada(client, db, monkeypatch, user_token, 19, odds=("2.00", "1.50"))
    _devolver(db, creada["id"], 0)
    r = _corregir(client, user_token, creada["id"], reason="cuota real", odds="1.8", status="won")
    assert r.status_code == 200, r.text
    assert (r.json()["effective_odds"], r.json()["profit_cents"]) == (1.0, 0)


def test_corregir_una_combinada_toda_devuelta_deja_la_cuota_en_uno(
    client, user_token: str, db, deportes_abierto, monkeypatch
) -> None:
    creada, _ = _registrada(client, db, monkeypatch, user_token, 20, odds=("2.00", "1.50"))
    _devolver(db, creada["id"], 0, 1)
    r = _corregir(client, user_token, creada["id"], reason="cuota real", odds="4.0", status="won")
    assert r.status_code == 200, r.text
    assert (r.json()["effective_odds"], r.json()["profit_cents"]) == (1.0, 0)


def test_corregir_monto_y_resultado_de_una_liquidada_recalcula(
    client, user_token: str, db, deportes_abierto, monkeypatch
) -> None:
    creada, ahora = _registrada(client, db, monkeypatch, user_token, 21, odds=("2.00", "1.50"))
    _liquidar_combinada(db, creada["id"], "won", ahora, 2000)
    r = _corregir(client, user_token, creada["id"], reason="monto real", stake_cents=500)
    assert r.status_code == 200, r.text
    assert (r.json()["status"], r.json()["profit_cents"]) == ("won", 1000)
    r = _corregir(client, user_token, creada["id"], reason="perdio", status="lost")
    assert (r.json()["status"], r.json()["profit_cents"]) == ("lost", -500)
    r = _corregir(client, user_token, creada["id"], reason="se devolvio", status="void")
    assert (r.json()["status"], r.json()["profit_cents"]) == ("void", 0)
