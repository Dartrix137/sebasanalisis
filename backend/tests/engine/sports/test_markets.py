"""Tests del catalogo de mercados del lanzamiento (Fase 6, tarea 1).

Las claves son contrato: las guardan las recomendaciones, las apuestas y los
ajustes de cada mercado. Cambiar una rompe lo ya guardado.
"""

import pytest

from app.engine.sports.markets import (
    CATALOG,
    MarketKind,
    MarketSpec,
    Period,
    Sport,
    market,
)


def test_catalogo_tiene_los_mercados_del_lanzamiento() -> None:
    assert len(CATALOG) == 36
    assert market("football.fouls").periods == (Period.full, Period.first_half)


def test_claves_exactas_del_catalogo() -> None:
    assert set(CATALOG) == {
        "football.goals",
        "football.team_goals",
        "football.team_corners",
        "football.fouls",
        "football.yellow_cards",
        "football.corners",
        "football.shots",
        "football.shots_on_target",
        "football.team_shots",
        "football.team_shots_on_target",
        "football.team_fouls",
        "football.team_yellow_cards",
        "football.result",
        "football.double_chance",
        "football.both_score",
        "football.draw_no_bet",
        "football.handicap",
        "basketball.winner",
        "basketball.points",
        "basketball.team_points",
        "basketball.handicap",
        "basketball.team_rebounds",
        "basketball.team_assists",
        "basketball.player_points",
        "basketball.player_rebounds",
        "basketball.player_assists",
        "basketball.player_points_rebounds",
        "basketball.player_points_assists",
        "basketball.player_rebounds_assists",
        "basketball.player_pra",
        "tennis.winner",
        "tennis.set_winner",
        "tennis.sets",
        "tennis.games",
        "tennis.games_handicap",
        "tennis.player_games",
    }


def test_cada_clave_coincide_con_su_spec() -> None:
    for key, spec in CATALOG.items():
        assert isinstance(spec, MarketSpec)
        assert spec.key == key
        assert key.startswith(f"{spec.sport.value}.")
        assert spec.periods and spec.selections


@pytest.mark.parametrize(
    "key", ["football.goals", "football.fouls", "football.yellow_cards", "football.corners"]
)
def test_totales_del_futbol(key: str) -> None:
    spec = market(key)
    assert spec.sport is Sport.football
    assert spec.kind is MarketKind.total
    # Las faltas no llegan por tiempo.
    halves = (Period.full, Period.first_half)
    assert spec.periods == (halves if key == "football.fouls" else (*halves, Period.second_half))
    assert spec.selections == ("over", "under")
    assert spec.needs_line


def test_mercados_del_baloncesto() -> None:
    assert market("basketball.winner").kind is MarketKind.winner
    assert market("basketball.winner").selections == ("home", "away")
    assert not market("basketball.winner").needs_line
    assert len(market("basketball.points").periods) == 7
    assert market("basketball.team_points").kind is MarketKind.team_total
    assert market("basketball.team_points").selections == (
        "home_over",
        "home_under",
        "away_over",
        "away_under",
    )
    assert market("basketball.handicap").kind is MarketKind.handicap
    assert market("basketball.handicap").needs_line


def test_mercados_del_tenis() -> None:
    assert market("tennis.winner").selections == ("home", "away")
    assert market("tennis.set_winner").kind is MarketKind.set_winner
    assert market("tennis.set_winner").periods == (Period.set,)
    assert market("tennis.games").kind is MarketKind.total
    assert market("tennis.games_handicap").kind is MarketKind.handicap


def test_las_lineas_las_piden_los_totales_y_los_handicap() -> None:
    for spec in CATALOG.values():
        con_linea = spec.kind in (
            MarketKind.total, MarketKind.team_total, MarketKind.handicap, MarketKind.player_total
        )
        assert spec.needs_line is con_linea, spec.key


def test_clave_desconocida_da_keyerror() -> None:
    with pytest.raises(KeyError, match="football.offsides"):
        market("football.offsides")


def test_mercados_de_jugador_de_la_nba() -> None:
    from app.engine.sports.markets import PLAYER_MARKETS, is_player_market

    componentes = {
        "basketball.player_points": ("points",),
        "basketball.player_rebounds": ("rebounds",),
        "basketball.player_assists": ("assists",),
        "basketball.player_points_rebounds": ("points", "rebounds"),
        "basketball.player_points_assists": ("points", "assists"),
        "basketball.player_rebounds_assists": ("rebounds", "assists"),
        "basketball.player_pra": ("points", "rebounds", "assists"),
    }
    assert PLAYER_MARKETS == componentes
    for key in componentes:
        spec = market(key)
        assert spec.kind is MarketKind.player_total
        assert spec.periods == (Period.full,)
        assert spec.selections == ("over", "under")
        assert spec.needs_line
        assert is_player_market(key)
    assert not is_player_market("basketball.points")
