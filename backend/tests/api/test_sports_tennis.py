"""El tenis en la API de los tres modos (Fase 6, tarea 6): un circuito propio con
historial de saque, la version de su modelo de Markov y un partido con cuotas."""

from __future__ import annotations

import random
import uuid
from datetime import datetime, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app.models import (
    SportsCompetition,
    SportsEvent,
    SportsEventStat,
    SportsMarketSetting,
    SportsModelVersion,
    SportsOdds,
    SportsParticipant,
)
from tests.api.conftest import auth
from tests.api.deportes_util import _ahora

MERCADOS = {
    "tennis.winner": "full",
    "tennis.set_winner": "set",
    "tennis.games": "full",
    "tennis.games_handicap": "full",
}


class Circuito:
    def __init__(
        self,
        db,
        ahora: datetime,
        *,
        modelo: dict[str, object] | None = None,
        ranking: dict[str, int] | None = None,
    ) -> None:
        self.db = db
        self.ranking = ranking or {}
        sufijo = uuid.uuid4().hex[:8]
        self.comp = SportsCompetition(
            sport="tennis", provider=f"fake-{sufijo}", provider_ref="ATP", name=f"ATP {sufijo}",
            country=None, season="2031", enabled=True,
        )  # fmt: skip
        db.add(self.comp)
        db.flush()
        self.jugadores: dict[str, SportsParticipant] = {}
        for nombre in ("fuerte", "medio", *(f"r{i}" for i in range(12))):
            p = SportsParticipant(
                sport="tennis", provider=self.comp.provider, provider_ref=f"{nombre}-{sufijo}", name=nombre,
                kind="player",
            )  # fmt: skip
            db.add(p)
            self.jugadores[nombre] = p
        db.flush()
        for i in range(12):
            cuando = ahora - timedelta(days=5 + i)
            self._jugado("fuerte", f"r{i}", cuando, ((80, 60), (80, 44)), (2, 0))
            self._jugado("medio", f"r{i}", cuando - timedelta(hours=3), ((80, 50), (80, 48)), (2, 1))
        version = random.randint(1000, 10**9)
        for market_key, periodo in MERCADOS.items():
            params = {
                "by_period": {periodo: modelo or {"model": "tennis_markov", "min_matches": 5}},
                "min_history": 10,
            }
            db.add(SportsModelVersion(market_key=market_key, version=version, params_json=params))
            db.add(
                SportsMarketSetting(
                    market_key=market_key, competition_id=self.comp.id, active_model_version=version
                )
            )
        db.commit()

    def _jugado(
        self,
        local: str,
        visita: str,
        cuando: datetime,
        saque: tuple[tuple[int, int], tuple[int, int]],
        sets: tuple[int, int],
    ) -> None:
        ev = SportsEvent(
            competition_id=self.comp.id, provider_ref=uuid.uuid4().hex[:12], starts_at=cuando,
            status="finished", home_id=self.jugadores[local].id, away_id=self.jugadores[visita].id,
            surface="Hard", best_of=3, home_score=sets[0], away_score=sets[1],
            home_rank=self.ranking.get(local), away_rank=self.ranking.get(visita),
        )  # fmt: skip
        self.db.add(ev)
        self.db.flush()
        for lado, (jugados, ganados) in zip((ev.home_id, ev.away_id), saque, strict=True):
            for stat, valor in (("service_points_played", jugados), ("service_points_won", ganados)):
                self.db.add(
                    SportsEventStat(event_id=ev.id, participant_id=lado, period="full", stat=stat, value=Decimal(valor))
                )

    def partido(self, cuando: datetime, *, surface: str | None = "Hard") -> SportsEvent:
        ev = SportsEvent(
            competition_id=self.comp.id, provider_ref=uuid.uuid4().hex[:12], starts_at=cuando, status="scheduled",
            home_id=self.jugadores["fuerte"].id, away_id=self.jugadores["medio"].id, surface=surface, best_of=3,
        )  # fmt: skip
        self.db.add(ev)
        self.db.commit()
        return ev

    def cuota(
        self,
        ev: SportsEvent,
        market: str,
        selection: str,
        odds: str,
        cuando: datetime,
        *,
        line: str | None = None,
        set_number: int | None = None,
    ) -> None:
        self.db.add(
            SportsOdds(
                event_id=ev.id, market_key=market, period=MERCADOS[market], set_number=set_number,
                line=None if line is None else Decimal(line), selection=selection, bookmaker="pinnacle",
                odds=Decimal(odds), captured_at=cuando,
            )  # fmt: skip
        )
        self.db.commit()


def _con_cuotas(circuito: Circuito, ev: SportsEvent, cuando: datetime) -> None:
    circuito.cuota(ev, "tennis.winner", "home", "1.60", cuando)
    circuito.cuota(ev, "tennis.winner", "away", "2.40", cuando)
    circuito.cuota(ev, "tennis.set_winner", "home", "1.70", cuando, set_number=3)
    circuito.cuota(ev, "tennis.set_winner", "away", "2.20", cuando, set_number=3)
    circuito.cuota(ev, "tennis.games", "over", "1.90", cuando, line="22.5")
    circuito.cuota(ev, "tennis.games", "under", "1.90", cuando, line="22.5")
    # Cada opcion del handicap con su propia linea, como llega del proveedor.
    circuito.cuota(ev, "tennis.games_handicap", "home", "1.95", cuando, line="-2.5")
    circuito.cuota(ev, "tennis.games_handicap", "away", "1.85", cuando, line="2.5")


def test_analisis_del_tenis_da_todos_sus_mercados(
    client: TestClient, user_token: str, db, deportes_abierto, monkeypatch
) -> None:
    ahora = _ahora(monkeypatch, 20)
    circuito = Circuito(db, ahora)
    ev = circuito.partido(ahora + timedelta(hours=5))
    _con_cuotas(circuito, ev, ahora - timedelta(hours=1))
    r = client.get(f"/sports/events/{ev.id}/analysis", headers=auth(user_token))
    assert r.status_code == 200, r.text
    por_mercado: dict[str, list[dict]] = {}
    for e in r.json()["evaluations"]:
        por_mercado.setdefault(e["market_key"], []).append(e)
    assert set(por_mercado) == set(MERCADOS)
    for evaluaciones in por_mercado.values():
        assert len(evaluaciones) == 2
        assert all(e["model_probability"] is not None and e["missing"] == [] for e in evaluaciones)
        # Las dos opciones del mercado van juntas: el margen de la casa se quita.
        assert all(e["margin_removed"] for e in evaluaciones)
    assert {e["set_number"] for e in por_mercado["tennis.set_winner"]} == {3}

    ganador = {e["selection"]: e["model_probability"] for e in por_mercado["tennis.winner"]}
    assert ganador["home"] > 0.5
    assert ganador["home"] + ganador["away"] == pytest.approx(1.0)
    # El handicap del visitante (+2,5) es el complemento del local (-2,5).
    handicap = {e["selection"]: (e["line"], e["model_probability"]) for e in por_mercado["tennis.games_handicap"]}
    assert handicap["home"][0] == -2.5 and handicap["away"][0] == 2.5
    assert handicap["home"][1] + handicap["away"][1] == pytest.approx(1.0)
    # El tercer set no siempre se juega: lo que falta es devolucion.
    tercero = {e["selection"]: e["model_probability"] for e in por_mercado["tennis.set_winner"]}
    assert tercero["home"] + tercero["away"] < 0.8


def test_analizar_mi_apuesta_al_handicap_del_visitante(
    client: TestClient, user_token: str, db, deportes_abierto, monkeypatch
) -> None:
    ahora = _ahora(monkeypatch, 21)
    circuito = Circuito(db, ahora)
    ev = circuito.partido(ahora + timedelta(hours=5))
    _con_cuotas(circuito, ev, ahora - timedelta(hours=1))
    analisis = client.get(f"/sports/events/{ev.id}/analysis", headers=auth(user_token)).json()
    local = next(
        e for e in analisis["evaluations"] if e["market_key"] == "tennis.games_handicap" and e["selection"] == "home"
    )
    body = {"event_id": str(ev.id), "market_key": "tennis.games_handicap", "period": "full", "line": "2.5",
            "selection": "away", "odds": "1.85"}  # fmt: skip
    r = client.post("/sports/evaluate", json=body, headers=auth(user_token))
    assert r.status_code == 200, r.text
    evaluacion = r.json()["evaluation"]
    assert evaluacion["line"] == 2.5
    assert evaluacion["model_probability"] == pytest.approx(1.0 - local["model_probability"])


def test_analizar_mi_apuesta_al_ganador_de_un_set(
    client: TestClient, user_token: str, db, deportes_abierto, monkeypatch
) -> None:
    ahora = _ahora(monkeypatch, 22)
    circuito = Circuito(db, ahora)
    ev = circuito.partido(ahora + timedelta(hours=5))
    body = {"event_id": str(ev.id), "market_key": "tennis.set_winner", "period": "set", "set_number": 1,
            "selection": "home", "odds": "1.70"}  # fmt: skip
    r = client.post("/sports/evaluate", json=body, headers=auth(user_token))
    assert r.status_code == 200, r.text
    evaluacion = r.json()["evaluation"]
    assert evaluacion["set_number"] == 1
    assert evaluacion["model_probability"] is not None and evaluacion["model_probability"] > 0.5


def test_partido_sin_superficie_es_informacion_insuficiente(
    client: TestClient, user_token: str, db, deportes_abierto, monkeypatch
) -> None:
    ahora = _ahora(monkeypatch, 23)
    circuito = Circuito(db, ahora)
    ev = circuito.partido(ahora + timedelta(hours=5), surface=None)
    circuito.cuota(ev, "tennis.winner", "home", "1.60", ahora - timedelta(hours=1))
    circuito.cuota(ev, "tennis.winner", "away", "2.40", ahora - timedelta(hours=1))
    analisis = client.get(f"/sports/events/{ev.id}/analysis", headers=auth(user_token)).json()
    assert analisis["evaluations"]
    assert all(e["missing"] == ["partido"] and e["model_probability"] is None for e in analisis["evaluations"])


def test_la_version_2_usa_el_ranking_del_historial(
    client: TestClient, user_token: str, db, deportes_abierto, monkeypatch
) -> None:
    ahora = _ahora(monkeypatch, 24)
    ranking = {"fuerte": 15, "medio": 400, **{f"r{i}": 150 + i for i in range(12)}}
    circuito = Circuito(db, ahora, modelo={"model": "tennis_ranked"}, ranking=ranking)
    ev = circuito.partido(ahora + timedelta(hours=5))
    _con_cuotas(circuito, ev, ahora - timedelta(hours=1))
    analisis = client.get(f"/sports/events/{ev.id}/analysis", headers=auth(user_token)).json()
    ganador = {e["selection"]: e for e in analisis["evaluations"] if e["market_key"] == "tennis.winner"}
    # El partido por jugar no trae ranking: va el ultimo de cada uno en el historial.
    assert ganador["home"]["missing"] == [] and ganador["home"]["model_probability"] > 0.5
    assert all(e["model_probability"] is not None for e in analisis["evaluations"])


def test_la_version_2_sin_ranking_es_informacion_insuficiente(
    client: TestClient, user_token: str, db, deportes_abierto, monkeypatch
) -> None:
    ahora = _ahora(monkeypatch, 25)
    circuito = Circuito(db, ahora, modelo={"model": "tennis_ranked"})
    ev = circuito.partido(ahora + timedelta(hours=5))
    _con_cuotas(circuito, ev, ahora - timedelta(hours=1))
    analisis = client.get(f"/sports/events/{ev.id}/analysis", headers=auth(user_token)).json()
    assert analisis["evaluations"]
    assert all(e["missing"] == ["equipo"] and e["model_probability"] is None for e in analisis["evaluations"])


# --------------------------------------------------------------------------
# Version 1 del tenis, sin backtest (decidido por el usuario el 2026-12-10)
# --------------------------------------------------------------------------


def test_el_tenis_tiene_version_1_sin_medir(db) -> None:
    from sqlalchemy import select

    from app.engine.sports.fitting import model_from_params
    from app.engine.sports.models.tennis import TennisMarkov

    filas = {
        v.market_key: v
        for v in db.execute(
            select(SportsModelVersion).where(
                SportsModelVersion.market_key.in_(MERCADOS), SportsModelVersion.version == 1
            )
        ).scalars()
    }
    assert set(filas) == set(MERCADOS)
    for market_key, periodo in MERCADOS.items():
        params = filas[market_key].params_json
        assert set(params["by_period"]) == {periodo}
        assert isinstance(model_from_params(params["by_period"][periodo]), TennisMarkov)
        assert params["min_history"] == 100
        assert filas[market_key].report_json["market_verdict"] == "sin medir"


# --------------------------------------------------------------------------
# Version 2 del tenis: fuerza del rival y ranking, sin medir (2026-12-15)
# --------------------------------------------------------------------------


def test_el_tenis_tiene_version_2_sin_medir(db) -> None:
    from sqlalchemy import select

    from app.engine.sports.fitting import model_from_params
    from app.engine.sports.models.tennis import TennisRanked

    filas = {
        v.market_key: v
        for v in db.execute(
            select(SportsModelVersion).where(
                SportsModelVersion.market_key.in_(MERCADOS), SportsModelVersion.version == 2
            )
        ).scalars()
    }
    assert set(filas) == set(MERCADOS)
    for market_key, periodo in MERCADOS.items():
        params = filas[market_key].params_json
        assert set(params["by_period"]) == {periodo}
        assert model_from_params(params["by_period"][periodo]) == TennisRanked(ridge=200.0)
        assert params["min_history"] == 100
        informe = filas[market_key].report_json
        assert informe["market_verdict"] == "sin medir"
        assert "no es un backtest" in informe["reason"]
