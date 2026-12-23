"""El handicap del baloncesto de punta a punta: proveedor, ingesta, analisis y liquidacion.

api-sports manda "Home +2" / "Away +2" con la linea del local; el adaptador
guarda al visitante con -2, el analisis lo agrupa con el local en +2 y la
liquidacion le exige al visitante ganar por 3 o mas. Si una de las tres piezas
cambia de convencion, los handicaps del visitante quedan al reves: este test
lo detecta.
"""

from __future__ import annotations

import random
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from sqlalchemy import select

from app.core.sports_analysis import Analyzer
from app.core.sports_ingest import ingest
from app.engine.sports.markets import Period, Sport, market
from app.engine.sports.settlement import EventResult, Settlement, settle
from app.models import SportsCompetition, SportsEvent, SportsOdds
from app.sports_data.apisports_basketball import ApiSportsBasketball

AHORA = datetime(2026, 12, 10, 18, 0, tzinfo=UTC)


def _envelope(response: list[Any]) -> dict[str, Any]:
    return {"get": "x", "parameters": {}, "errors": [], "results": len(response), "paging": None, "response": response}


def test_el_handicap_del_visitante_se_agrupa_y_se_liquida_con_la_linea_contraria(db) -> None:
    liga_ref = str(random.randint(10**6, 10**7))
    juego_ref = str(random.randint(10**6, 10**7))
    db.add(SportsCompetition(sport="basketball", provider="apisports", provider_ref=liga_ref, name="Liga",
                             season="2026-2027", enabled=True))  # fmt: skip
    db.commit()
    juego = {
        "id": int(juego_ref), "date": (AHORA + timedelta(hours=5)).isoformat(), "status": {"short": "NS"},
        "league": {"id": int(liga_ref), "season": "2026-2027"},
        "teams": {"home": {"id": 1, "name": "Local"}, "away": {"id": 2, "name": "Visitante"}},
        "scores": {"home": {}, "away": {}},
    }  # fmt: skip
    cuotas = [{"game": {"id": int(juego_ref)}, "bookmakers": [{"id": 12, "name": "Pinnacle", "bets": [
        {"id": 3, "name": "Asian Handicap", "values": [{"value": "Home +2", "odd": "2.42"}, {"value": "Away +2", "odd": "1.62"}]},
    ]}]}]  # fmt: skip

    def api(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/games":
            dia = request.url.params.get("date")
            lista = [juego] if dia in (None, AHORA.date().isoformat()) else []
            return httpx.Response(200, json=_envelope(lista))
        if request.url.path == "/odds":
            return httpx.Response(200, json=_envelope(cuotas))
        return httpx.Response(404)

    p = ApiSportsBasketball(api_key="llave-de-test", transport=httpx.MockTransport(api), sleep=lambda _s: None,
                            clock=lambda: AHORA)  # fmt: skip
    ingest(db, p, Sport.basketball, AHORA, fixture_days=0)
    evento = db.execute(select(SportsEvent).where(SportsEvent.provider_ref == juego_ref)).scalar_one()
    guardadas = {(o.selection, float(o.line)) for o in db.execute(
        select(SportsOdds).where(SportsOdds.event_id == evento.id)).scalars()}  # fmt: skip
    assert guardadas == {("home", 2.0), ("away", -2.0)}

    grupos = [g for g in Analyzer(db, AHORA).odds_groups(evento, "basketball") if g.market_key == "basketball.handicap"]
    assert [(g.line, g.odds) for g in grupos] == [(2.0, {"home": 2.42, "away": 1.62})]

    spec = market("basketball.handicap")

    def visitante_gana_por(margen: int) -> Settlement | None:
        resultado = EventResult("finished", 100, 100 + margen, {}, (), None)
        return settle(spec, Period.full, "away", -2.0, resultado)

    assert visitante_gana_por(1) is Settlement.lost
    assert visitante_gana_por(2) is Settlement.void
    assert visitante_gana_por(3) is Settlement.won
    assert settle(spec, Period.full, "home", 2.0, EventResult("finished", 100, 102, {}, (), None)) is Settlement.void
    assert settle(spec, Period.full, "home", 2.0, EventResult("finished", 100, 101, {}, (), None)) is Settlement.won
