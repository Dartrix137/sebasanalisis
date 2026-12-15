"""Version 2 de los puntos de la NBA (2026-12-15): `xi` 0,01, sin medir.

Elegida con la temporada 2024-25 (docs/superpowers/specs/2026-12-15-nba-nivel-de-anotacion-design.md).
"""

from __future__ import annotations

from sqlalchemy import select

from app.engine.sports.fitting import model_from_params
from app.engine.sports.models.basketball_points import PointsModel
from app.models import SportsModelVersion

MERCADOS = {
    "basketball.points": {"full", "first_half"},
    "basketball.team_points": {"full"},
    "basketball.handicap": {"full"},
}


def test_los_puntos_de_la_nba_tienen_version_2_sin_medir(db) -> None:
    versiones = {
        (v.market_key, v.version): v
        for v in db.execute(
            select(SportsModelVersion).where(SportsModelVersion.market_key.in_(MERCADOS))
        ).scalars()
    }
    for market_key, periodos in MERCADOS.items():
        v1, v2 = versiones[(market_key, 1)], versiones[(market_key, 2)]
        params = v2.params_json
        assert set(params["by_period"]) == periodos
        for periodo in periodos:
            assert model_from_params(params["by_period"][periodo]) == PointsModel(xi=0.01)
        # Lo demas, como en la version 1.
        sin_modelo = {k: v for k, v in params.items() if k not in ("by_period", "criterion")}
        assert sin_modelo == {k: v for k, v in v1.params_json.items() if k not in ("by_period", "criterion")}
        assert v2.report_json["market_verdict"] == "sin medir"
        assert "no es un backtest" in v2.report_json["reason"]
