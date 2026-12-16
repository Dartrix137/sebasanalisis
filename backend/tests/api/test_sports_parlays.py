"""Las combinadas (Fase 6, combinadas): sus tablas (tarea 2) y analizarlas (tarea 3)."""

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError

from app.api.v1 import sports as sports_api
from app.models import (
    SportsCompetition,
    SportsEvent,
    SportsParlay,
    SportsParlayAnalysis,
    SportsParlayAnalysisLeg,
    SportsParlayLeg,
    SportsParticipant,
    SportsRecommendation,
)
from tests.api.conftest import auth
from tests.api.deportes_util import Liga, _ahora
from tests.api.test_sports_bets import _capital as _capital_de


def _capital(client, token: str, **cambios) -> dict:
    return _capital_de(client, token, **cambios)


def _partido(db) -> SportsEvent:
    sufijo = uuid.uuid4().hex[:8]
    liga = SportsCompetition(
        sport="football", provider="fake", provider_ref=f"liga-{sufijo}", name="Liga", season="2026"
    )
    equipos = [
        SportsParticipant(
            sport="football", provider="fake", provider_ref=f"{lado}-{sufijo}", name=lado, kind="team"
        )
        for lado in ("local", "visitante")
    ]
    db.add_all([liga, *equipos])
    db.flush()
    evento = SportsEvent(
        competition_id=liga.id,
        provider_ref=f"partido-{sufijo}",
        starts_at=datetime.now(UTC),
        status="scheduled",
        home_id=equipos[0].id,
        away_id=equipos[1].id,
    )
    db.add(evento)
    db.commit()
    return evento


def _seleccion(parlay: SportsParlay, evento: SportsEvent, position: int) -> SportsParlayLeg:
    return SportsParlayLeg(
        parlay_id=parlay.id, position=position, event_id=evento.id, market_key="football.1x2",
        period="full", selection="home", odds=Decimal("1.500"),
    )  # fmt: skip


def test_una_seleccion_por_partido(db, owner) -> None:
    evento = _partido(db)
    parlay = SportsParlay(
        user_id=uuid.UUID(owner["id"]), total_odds=Decimal("2.250"), stake_cents=1000, currency="COP"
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
    todas = all(e["decision"] == "RECOMMEND" for e in evals)
    assert (body["decision"] == "RECOMMEND") == todas
    assert body["failing_legs"] == [i for i, e in enumerate(evals) if e["decision"] != "RECOMMEND"]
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


def test_una_cuota_sobre_la_maxima_no_apostar(client, user_token: str, db, deportes_abierto, monkeypatch) -> None:
    _, _, a, b = _dos_partidos(client, db, monkeypatch, 21)
    r = client.post("/sports/parlays/evaluate", json={"legs": [_sel(a, "2.00"), _sel(b, "3.00")]},
                    headers=auth(user_token))  # fmt: skip
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["decision"] == "NO_BET" and 1 in body["failing_legs"]
    assert body["legs"][1]["evaluation"]["max_odds"] == 2.5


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
    for n in (1, 7):
        r = client.post("/sports/parlays/evaluate", json={"legs": [_sel(a, "2.00")] * n}, headers=auth(user_token))
        assert r.status_code == 422, (n, r.text)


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
    assert body["decision"] == "NO_BET" and 1 in body["failing_legs"]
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
    stats = client.get("/sports/stats?simulated=true", headers=auth(user_token)).json()
    assert [(m["sport"], m["market_key"]) for m in stats["by_market"]] == [("parlay", "parlay")]
