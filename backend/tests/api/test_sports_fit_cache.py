"""El ajuste de los modelos se reutiliza entre consultas mientras el historial
no cambie (`core/sports_fit_cache.py`). Con el historial de la NBA, ajustar en
cada consulta tardaba unos 9 segundos."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.api.v1 import sports as sports_api
from app.core import sports_analysis
from app.core.sports_fit_cache import FitCache
from app.models import SportsEvent, SportsEventStat, SportsModelVersion, SportsPlayerStat
from tests.api.conftest import auth
from tests.api.deportes_util import Liga, LigaNba


def _ahora(monkeypatch, dia: int) -> datetime:
    """Un dia de abril de 2032: los de marzo de 2031 son de otros tests de deportes."""
    ahora = datetime(2032, 4, dia, 15, 0, tzinfo=UTC)
    monkeypatch.setattr(sports_api, "current_time", lambda: ahora)
    return ahora


@pytest.fixture
def ajustes(monkeypatch) -> list[str]:
    """Los mercados que se ajustaron, con los ajustes de verdad."""
    hechos: list[str] = []
    for nombre in ("fit_market", "fit_player_market"):
        real = getattr(sports_analysis, nombre)

        def anotado(spec, *args, _real=real):
            hechos.append(spec.key)
            return _real(spec, *args)

        monkeypatch.setattr(sports_analysis, nombre, anotado)
    return hechos


def _analisis(client: TestClient, token: str, ev: SportsEvent) -> dict[str, float]:
    r = client.get(f"/sports/events/{ev.id}/analysis", headers=auth(token))
    assert r.status_code == 200, r.text
    return {e["selection"]: e["model_probability"] for e in r.json()["evaluations"]}


def _faltas(db, ahora) -> tuple[Liga, SportsEvent]:
    liga = Liga(db, ahora)
    ev = liga.partido(ahora + timedelta(hours=5))
    liga.cuotas(ev, {"over": 1.9, "under": 1.9}, cuando=ahora - timedelta(hours=1))
    return liga, ev


def test_la_segunda_consulta_no_vuelve_a_ajustar(
    client: TestClient, user_token: str, db, deportes_abierto, monkeypatch, ajustes
) -> None:
    _, ev = _faltas(db, _ahora(monkeypatch, 3))
    primera = _analisis(client, user_token, ev)
    assert ajustes == ["football.fouls"]
    assert _analisis(client, user_token, ev) == primera
    assert ajustes == ["football.fouls"]


def test_un_dato_corregido_vuelve_a_ajustar(
    client: TestClient, user_token: str, db, deportes_abierto, monkeypatch, ajustes
) -> None:
    liga, ev = _faltas(db, _ahora(monkeypatch, 4))
    primera = _analisis(client, user_token, ev)
    stat = db.execute(
        select(SportsEventStat)
        .join(SportsEvent, SportsEvent.id == SportsEventStat.event_id)
        .where(SportsEventStat.stat == "fouls")
        .where(SportsEvent.competition_id == liga.comp.id)
        .order_by(SportsEvent.starts_at.desc())
        .limit(1)
    ).scalar_one()
    stat.value = Decimal(25)
    db.commit()
    segunda = _analisis(client, user_token, ev)
    assert segunda != primera
    assert len(ajustes) == 2
    # Lo mismo que sin nada guardado.
    monkeypatch.setattr(sports_analysis, "FITS", FitCache(1))
    assert _analisis(client, user_token, ev) == segunda


def test_un_partido_nuevo_vuelve_a_ajustar(
    client: TestClient, user_token: str, db, deportes_abierto, monkeypatch, ajustes
) -> None:
    ahora = _ahora(monkeypatch, 5)
    liga, ev = _faltas(db, ahora)
    _analisis(client, user_token, ev)
    nuevo = liga._evento("A", "B", ahora - timedelta(days=2), "finished")
    nuevo.home_score, nuevo.away_score = 1, 0
    db.commit()
    _analisis(client, user_token, ev)
    assert len(ajustes) == 2


def test_otros_parametros_vuelven_a_ajustar(
    client: TestClient, user_token: str, db, deportes_abierto, monkeypatch, ajustes
) -> None:
    liga, ev = _faltas(db, _ahora(monkeypatch, 6))
    _analisis(client, user_token, ev)
    version = db.execute(select(SportsModelVersion).where(SportsModelVersion.version == liga.version)).scalar_one()
    version.params_json = {**version.params_json, "min_history": 10_000}
    db.commit()
    assert _analisis(client, user_token, ev)["over"] is None
    assert len(ajustes) == 2


def test_jugadores_se_reutilizan_y_cambian_con_su_detalle(
    client: TestClient, user_token: str, db, deportes_abierto, monkeypatch, ajustes
) -> None:
    ahora = _ahora(monkeypatch, 7)
    liga = LigaNba(db, ahora)
    ev = liga.partido(ahora + timedelta(hours=5))
    liga.cuotas(ev, "Jaylen Brown", {"over": 1.9, "under": 1.9}, cuando=ahora - timedelta(hours=1))
    primera = _analisis(client, user_token, ev)
    assert primera["over"] is not None
    assert _analisis(client, user_token, ev) == primera
    assert ajustes == ["basketball.player_points"]
    for st in db.execute(
        select(SportsPlayerStat).where(SportsPlayerStat.player_id == liga.jugadores["Jaylen Brown"].id)
    ).scalars():
        st.points = 40
    db.commit()
    assert _analisis(client, user_token, ev)["over"] > primera["over"]
    assert len(ajustes) == 2


def test_la_memoria_tiene_tope_y_suelta_lo_menos_usado() -> None:
    cache = FitCache(max_entries=2)
    a, b = cache.get("a"), cache.get("b")
    assert cache.get("a") is a
    cache.get("c")
    assert cache.get("a") is a
    assert cache.get("b") is not b
