"""Lo que respalda una evaluacion en "Ver analisis detallado" (revision final del cliente,
p. 12): las casas consultadas, los partidos con que se ajusto el modelo y si ese mercado se
midio contra las cuotas. Dias de agosto de 2031."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from app.api.v1 import sports as sports_api
from app.engine.sports.markets import CATALOG, MEASURED_AGAINST_ODDS
from tests.api.conftest import auth
from tests.api.deportes_util import Liga
from tests.api.test_sports_cierre import version  # noqa: F401
from tests.api.test_sports_vigente import dia  # noqa: F401

AHORA = datetime(2031, 8, 5, 17, 0, tzinfo=UTC)


def _analisis(client, token: str, ev) -> list[dict]:
    r = client.get(f"/sports/events/{ev.id}/analysis", headers=auth(token))
    assert r.status_code == 200, r.text
    return r.json()["evaluations"]


def test_dice_cuantas_casas_y_cuantos_partidos(client, user_token, db, deportes_abierto, monkeypatch) -> None:
    monkeypatch.setattr(sports_api, "current_time", lambda: AHORA)
    liga = Liga(db, AHORA)
    ev = liga.partido(AHORA + timedelta(hours=5))
    for casa, cuota in (("Casa A", 2.5), ("Casa B", 2.4)):
        liga.cuotas(ev, {"over": cuota, "under": 1.5}, casa=casa, cuando=AHORA, visto=AHORA)
    opciones = _analisis(client, user_token, ev)
    assert len(opciones) == 2
    # 20 fechas de tres partidos.
    assert {(o["bookmakers"], o["history_matches"], o["measured"]) for o in opciones} == {(2, 60, False)}


def test_con_la_cuota_del_usuario_no_hay_casas(client, user_token, db, deportes_abierto, monkeypatch) -> None:
    monkeypatch.setattr(sports_api, "current_time", lambda: AHORA)
    liga = Liga(db, AHORA)
    ev = liga.partido(AHORA + timedelta(hours=5))
    cuerpo = {"event_id": str(ev.id), "market_key": "football.fouls", "selection": "over", "line": "9.5", "odds": "2"}
    r = client.post("/sports/evaluate", json=cuerpo, headers=auth(user_token)).json()["evaluation"]
    assert (r["bookmakers"], r["history_matches"]) == (None, 60)


def test_la_del_dia_lo_guarda_y_una_de_antes_va_sin_ese_dato(dia) -> None:  # noqa: F811
    d = dia(20)
    d.partido(8, {"over": "2.40", "under": "1.50"})
    assert d.job()
    evaluacion = d.ver()["recommendation"]["evaluation"]
    assert evaluacion["bookmakers"] == 1 and evaluacion["history_matches"] == 60
    fila = d.filas()[0]
    fila.review_json = {k: v for k, v in fila.review_json.items() if k not in ("bookmakers", "history_matches")}
    d.db.commit()
    evaluacion = d.ver()["recommendation"]["evaluation"]
    assert (evaluacion["bookmakers"], evaluacion["history_matches"]) == (None, None)


def test_un_mercado_medido_que_no_supero_al_mercado_se_dice(
    client, user_token, db, deportes_abierto, monkeypatch, version  # noqa: F811
) -> None:
    monkeypatch.setattr(sports_api, "current_time", lambda: AHORA)
    liga = Liga(db, AHORA)
    version(liga.comp, "football.handicap", full={"model": "dixon_coles"})
    ev = liga.partido(AHORA + timedelta(hours=5))
    cuerpo = {"event_id": str(ev.id), "market_key": "football.handicap", "selection": "home", "line": "-0.75", "odds": "2"}
    assert client.post("/sports/evaluate", json=cuerpo, headers=auth(user_token)).json()["evaluation"]["measured"] is True
    # Los ultimos partidos tambien salen con una linea de cuarto.
    r = client.get(
        f"/sports/events/{ev.id}/facts",
        params={"market_key": "football.handicap", "selection": "home", "line": "-0.75"},
        headers=auth(user_token),
    )
    assert r.status_code == 200 and len(r.json()["teams"]) == 2


def test_solo_dos_mercados_se_midieron_contra_las_cuotas() -> None:
    assert MEASURED_AGAINST_ODDS == {"football.result", "football.handicap"} and MEASURED_AGAINST_ODDS <= set(CATALOG)
