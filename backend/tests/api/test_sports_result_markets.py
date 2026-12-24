"""Ganador (1X2), doble oportunidad, ambos marcan y empate no valido en la API.

La liga de `deportes_util` trae los marcadores de 60 partidos: con eso y el
Dixon-Coles se estiman los cuatro.
"""

from __future__ import annotations

import random
import uuid
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.api.v1 import sports as sports_api
from app.core import sports_analysis
from app.core.sports_settlement import settle_pending
from app.core.sports_snapshots import capture
from app.engine.sports.markets import Sport
from app.models import SportsBet, SportsMarketSetting, SportsMarketSnapshot, SportsModelVersion
from tests.api.conftest import auth
from tests.api.deportes_util import Liga
from tests.api.test_sports_bets import _capital

CUOTAS = {
    "football.result": {"home": 2.2, "draw": 3.4, "away": 3.3},
    "football.double_chance": {"home_draw": 1.35, "home_away": 1.32, "draw_away": 1.7},
    "football.both_score": {"yes": 1.9, "no": 1.9},
    "football.draw_no_bet": {"home": 1.6, "away": 2.3},
}
MERCADOS = (*CUOTAS, "football.goals")


def _ahora(monkeypatch, dia: int) -> datetime:
    """Las 12:00 de Bogota de un dia de un mes que no usa ninguna otra prueba: la del dia mira todas las ligas."""
    ahora = datetime(2033, 2, dia, 17, 0, tzinfo=UTC)
    monkeypatch.setattr(sports_api, "current_time", lambda: ahora)
    return ahora


@pytest.fixture
def nueva_liga(db) -> Iterator[Callable[[datetime], Liga]]:
    """La liga de siempre, con el Dixon-Coles de la version 1 y un minimo de historial que si cumple.

    Al terminar borra las versiones: una liga sin version fijada usa la mas alta
    del mercado, y las de aqui cambiarian las pruebas de los otros archivos.
    """
    creadas: list[object] = []

    def crear(ahora: datetime) -> Liga:
        liga = Liga(db, ahora)
        for clave in MERCADOS:
            version = random.randint(1000, 10**9)
            params = {"by_period": {"full": {"model": "dixon_coles"}}, "min_history": 30}
            creadas.extend(
                [
                    SportsModelVersion(market_key=clave, version=version, params_json=params),
                    SportsMarketSetting(market_key=clave, competition_id=liga.comp.id, active_model_version=version),
                ]
            )
        db.add_all(creadas)
        db.commit()
        return liga

    yield crear
    db.rollback()
    for fila in creadas:
        db.delete(fila)
    db.commit()


def _con_cuotas(liga: Liga, ev, ahora) -> None:
    for clave, precios in CUOTAS.items():
        liga.cuotas(ev, precios, market=clave, line=None, cuando=ahora - timedelta(hours=1), visto=ahora)


def _analisis(client: TestClient, token: str, ev) -> dict:
    r = client.get(f"/sports/events/{ev.id}/analysis", headers=auth(token))
    assert r.status_code == 200, r.text
    return r.json()


def test_la_version_1_y_su_informe_estan_en_el_admin(client: TestClient, admin_token: str) -> None:
    mercados = client.get("/admin/sports/markets", headers=auth(admin_token)).json()["markets"]
    generales = {m["market_key"]: m for m in mercados if m["competition"] is None}
    assert generales["football.result"]["verdict"] == "no supera al mercado"
    for clave in ("football.double_chance", "football.both_score", "football.draw_no_bet"):
        assert (generales[clave]["enabled"], generales[clave]["verdict"]) == (True, "sin medir")


def test_el_analisis_trae_los_cuatro_mercados(
    client: TestClient, user_token: str, nueva_liga, deportes_abierto, monkeypatch
) -> None:
    ahora = _ahora(monkeypatch, 2)
    liga = nueva_liga(ahora)
    ev = liga.partido(ahora + timedelta(hours=5))
    _con_cuotas(liga, ev, ahora)
    cuerpo = _analisis(client, user_token, ev)
    por_mercado: dict[str, dict[str, dict]] = {}
    for e in cuerpo["evaluations"]:
        assert e["missing"] == [] and e["line"] is None and e["margin_removed"] is True
        por_mercado.setdefault(e["market_key"], {})[e["selection"]] = e
    assert {k: set(v) for k, v in por_mercado.items()} == {k: set(v) for k, v in CUOTAS.items()}
    assert cuerpo["markets_reviewed"] == 4

    def suma(clave: str, campo: str) -> float:
        return sum(e[campo] for e in por_mercado[clave].values())

    # La doble oportunidad suma dos ganadoras, en la estimacion y en la cuota.
    for clave, total in (("football.result", 1), ("football.double_chance", 2), ("football.both_score", 1)):
        assert suma(clave, "model_probability") == pytest.approx(total)
        assert suma(clave, "market_probability") == pytest.approx(total)
    # Las tres salen de la misma estimacion.
    ganador, doble, sin_empate = (
        {s: e["model_probability"] for s, e in por_mercado[k].items()}
        for k in ("football.result", "football.double_chance", "football.draw_no_bet")
    )
    assert doble["home_draw"] == pytest.approx(ganador["home"] + ganador["draw"])
    assert sin_empate == pytest.approx({"home": ganador["home"], "away": ganador["away"]})
    local = por_mercado["football.draw_no_bet"]["home"]
    assert local["void_probability"] == pytest.approx(ganador["draw"])
    assert local["edge"] == pytest.approx(ganador["home"] * 1.6 + ganador["draw"] - 1)


def test_un_solo_ajuste_para_todos_los_mercados_de_goles(
    client: TestClient, user_token: str, nueva_liga, deportes_abierto, monkeypatch
) -> None:
    ahora = _ahora(monkeypatch, 3)
    liga = nueva_liga(ahora)
    ev = liga.partido(ahora + timedelta(hours=5))
    _con_cuotas(liga, ev, ahora)
    liga.cuotas(ev, {"over": 1.9, "under": 1.9}, market="football.goals", line="2.5",
                cuando=ahora - timedelta(hours=1), visto=ahora)  # fmt: skip
    ajustes: list[str] = []
    original = sports_analysis.fit_market

    def contado(spec, *args):
        ajustes.append(spec.key)
        return original(spec, *args)

    monkeypatch.setattr(sports_analysis, "fit_market", contado)
    assert _analisis(client, user_token, ev)["markets_reviewed"] == 5
    assert len(ajustes) == 1


def test_sin_cuotas_la_minima_descuenta_el_empate(
    client: TestClient, user_token: str, nueva_liga, deportes_abierto, monkeypatch
) -> None:
    ahora = _ahora(monkeypatch, 4)
    ev = nueva_liga(ahora).partido(ahora + timedelta(hours=5))
    previas = {(p["market_key"], p["selection"]): p for p in _analisis(client, user_token, ev)["preliminary"]}
    assert set(previas) >= {(k, s) for k, v in CUOTAS.items() for s in v}
    empate = previas["football.result", "draw"]["model_probability"]
    local = previas["football.draw_no_bet", "home"]
    assert local["min_odds"] == pytest.approx((1.05 - empate) / local["model_probability"], abs=1.1e-3)
    assert local["fair_odds"] == pytest.approx((1 - empate) / local["model_probability"], abs=1e-3)


def test_analizar_registrar_y_liquidar(
    client: TestClient, owner: dict, db, nueva_liga, deportes_abierto, monkeypatch
) -> None:
    ahora = _ahora(monkeypatch, 5)
    liga = nueva_liga(ahora)
    ev = liga.partido(ahora + timedelta(hours=5))
    token = auth(owner["token"])
    _capital(client, owner["token"], max_exposure_cents=None, loss_limit_cents=9_000)
    ids = {}
    for clave, opcion in (("football.result", "home"), ("football.double_chance", "home_draw"),
                          ("football.both_score", "no"), ("football.draw_no_bet", "away")):  # fmt: skip
        opcion_json = {"event_id": str(ev.id), "market_key": clave, "selection": opcion, "odds": "1.90"}
        r = client.post("/sports/evaluate", json={**opcion_json, "line": "1.5"}, headers=token)
        assert r.json()["detail"]["code"] == "line_not_allowed"
        r = client.post("/sports/evaluate", json=opcion_json, headers=token)
        assert r.status_code == 200 and r.json()["evaluation"]["missing"] == [], r.text
        r = client.post("/sports/bets", json={**opcion_json, "stake_cents": 1000}, headers=token)
        assert r.status_code == 201, r.text
        ids[clave] = r.json()["id"]

    ev.status, ev.home_score, ev.away_score = "finished", 1, 1
    db.commit()
    settle_pending(db, ahora + timedelta(hours=8))
    cierres = {
        clave: (b.status, b.profit_cents)
        for clave, i in ids.items()
        for b in db.execute(select(SportsBet).where(SportsBet.id == uuid.UUID(i))).scalars()
    }
    # Un 1-1: el 1X2 pierde con el local, y el empate no valido se devuelve.
    assert cierres == {
        "football.result": ("lost", -1000),
        "football.double_chance": ("won", 900),
        "football.both_score": ("lost", -1000),
        "football.draw_no_bet": ("void", 0),
    }


def test_la_foto_para_medir_guarda_los_cuatro(db, nueva_liga, monkeypatch) -> None:
    ahora = _ahora(monkeypatch, 6)
    liga = nueva_liga(ahora)
    ev = liga.partido(ahora + timedelta(minutes=30))
    _con_cuotas(liga, ev, ahora)
    assert capture(db, Sport.football, liga.comp.provider, ahora) == (1, 0)
    filas = db.execute(select(SportsMarketSnapshot).where(SportsMarketSnapshot.event_id == ev.id)).scalars().all()
    assert {(f.market_key, f.selection) for f in filas} == {(k, s) for k, v in CUOTAS.items() for s in v}
    assert {float(f.void_probability) > 0 for f in filas if f.market_key == "football.draw_no_bet"} == {True}
