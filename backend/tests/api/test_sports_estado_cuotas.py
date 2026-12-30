"""Que se dice de las cuotas de un partido que no se puede evaluar (revision final del
cliente, p. 16). "Actualizando" sale solo si es cierto: la ingesta trae cuotas de ese
deporte y todavia no volvio a pedir las de este partido. Dias de julio de 2031."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from app.api.v1 import sports as sports_api
from app.core import sports_status, sports_sync
from app.core.sports_analysis import DataStatus, OddsState, odds_state
from tests.api.conftest import auth
from tests.api.deportes_util import Liga

AHORA = datetime(2031, 7, 2, 17, 0, tzinfo=UTC)
VISTO = AHORA - timedelta(hours=7)


@pytest.mark.parametrize(
    ("estado", "consultado", "visto", "al_dia", "esperado"),
    [
        (DataStatus.pending_odds, None, None, True, OddsState.pending),
        (DataStatus.pending_odds, AHORA, None, True, OddsState.unavailable),
        (DataStatus.stale_odds, VISTO, VISTO, True, OddsState.updating),
        (DataStatus.stale_odds, None, VISTO, True, OddsState.updating),
        # El proveedor esta caido, o la ingesta no corre.
        (DataStatus.stale_odds, VISTO, VISTO, False, OddsState.unavailable),
        # Se volvieron a pedir y las casas ya no las traen.
        (DataStatus.stale_odds, AHORA, VISTO, True, OddsState.unavailable),
        (DataStatus.ready, AHORA, AHORA, True, None),
        (DataStatus.pending_stats, AHORA, AHORA, True, None),
    ],
)
def test_el_estado_dice_lo_que_pasa(estado, consultado, visto, al_dia, esperado) -> None:
    assert odds_state(estado, consultado, visto, running=al_dia) is esperado


def _estados(client, token: str, ev) -> tuple[str | None, str | None]:
    """El de la lista y el del analisis."""
    dia = ev.starts_at.date().isoformat()
    lista = client.get("/sports/events", params={"sport": "football", "date": dia}, headers=auth(token)).json()
    fila = next(e for e in lista["events"] if e["id"] == str(ev.id))
    analisis = client.get(f"/sports/events/{ev.id}/analysis", headers=auth(token)).json()
    return fila["odds_state"], analisis["odds_state"]


def test_la_lista_y_el_analisis_dicen_lo_mismo(client, user_token, db, deportes_abierto, monkeypatch) -> None:
    monkeypatch.setattr(sports_api, "current_time", lambda: AHORA)
    liga = Liga(db, AHORA)
    ev = liga.partido(AHORA + timedelta(hours=5))
    db.commit()
    assert _estados(client, user_token, ev) == ("pending", "pending")

    liga.cuotas(ev, {"over": 2.5, "under": 1.5}, cuando=VISTO, visto=VISTO)
    ev.odds_checked_at = VISTO
    db.commit()
    # Sin registro de la ingesta no se sabe si se estan pidiendo.
    assert _estados(client, user_token, ev) == ("unavailable", "unavailable")

    proveedor = liga.comp.provider
    sports_sync.record(db, proveedor, "football", "odds", AHORA - timedelta(minutes=10), ok=1, error=None, requests=1)
    assert _estados(client, user_token, ev) == ("updating", "updating")

    sports_sync.record(db, proveedor, "football", "odds", AHORA, ok=0, error="caido", requests=1)
    assert _estados(client, user_token, ev) == ("unavailable", "unavailable")


def test_el_admin_ve_cuantos_partidos_de_hoy_tienen_las_cuotas_vencidas(db) -> None:
    liga = Liga(db, AHORA)
    antes = sports_status.stale_today(db, AHORA).get("football", (0, 0))
    for horas, visto in ((2, VISTO), (3, VISTO), (4, AHORA), (30, VISTO)):
        ev = liga.partido(AHORA + timedelta(hours=horas))
        liga.cuotas(ev, {"over": 2.5, "under": 1.5}, cuando=visto, visto=visto)
    # Uno sin cuotas no cuenta, ni el de manana.
    liga.partido(AHORA + timedelta(hours=3))
    db.commit()
    vencidas, con_cuotas = sports_status.stale_today(db, AHORA)["football"]
    assert (vencidas - antes[0], con_cuotas - antes[1]) == (2, 3)
