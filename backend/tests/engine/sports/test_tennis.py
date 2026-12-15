"""Tests del modelo del tenis (Fase 6, tarea 6): Markov por punto, saque y resto, Elo por superficie."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from app.engine.sports.evaluate import VOID
from app.engine.sports.markets import Period
from app.engine.sports.models.counts import StatRow
from app.engine.sports.models.tennis import (
    SERVE_PLAYED,
    SERVE_WON,
    SurfaceElo,
    TennisMarkov,
    hold_probability,
    match_distribution,
    point_probabilities,
    return_probabilities,
    serve_probabilities,
    tiebreak_probability,
)

HOY = date(2031, 3, 20)


def _fila(
    n: int,
    home: str,
    away: str,
    *,
    sets: tuple[int, int] = (2, 0),
    saque: tuple[tuple[int, int], tuple[int, int]] | None = ((80, 56), (80, 48)),
    superficie: str | None = "Hard",
    dias_antes: int = 10,
) -> StatRow:
    """Un partido: `saque` es (jugados, ganados) del local y del visitante."""
    stats: dict[tuple[Period, str], tuple[float | None, float | None]] = {
        (Period.full, "sets"): (float(sets[0]), float(sets[1])),
    }
    if saque is not None:
        stats[(Period.full, SERVE_PLAYED)] = (float(saque[0][0]), float(saque[1][0]))
        stats[(Period.full, SERVE_WON)] = (float(saque[0][1]), float(saque[1][1]))
    return StatRow(
        f"p{n}", "ATP", "2031", HOY - timedelta(days=dias_antes), home, away, None, stats, surface=superficie
    )


# ---------- Cadena de Markov ----------


def test_juego_al_saque_con_el_valor_conocido() -> None:
    # p = 0,6: p^4 (1 + 4q + 10q^2) + 20 p^3 q^3 p^2 / (1 - 2pq) = 0,7357.
    assert hold_probability(0.6) == pytest.approx(0.73573, abs=1e-5)
    assert hold_probability(0.5) == pytest.approx(0.5)


def test_tiebreak_entre_iguales_es_0_5() -> None:
    assert tiebreak_probability(0.64, 0.64) == pytest.approx(0.5)
    assert tiebreak_probability(0.70, 0.60) > 0.5


def test_jugadores_iguales_dan_0_5() -> None:
    for best_of in (3, 5):
        dist = match_distribution(0.63, 0.63, best_of)
        assert dist.p_match == pytest.approx(0.5)
        assert dist.winner() == pytest.approx({"home": 0.5, "away": 0.5})
        primero = dist.set_winner(1)
        assert primero is not None
        assert primero["home"] == pytest.approx(0.5)


def test_al_mejor_de_5_amplifica_la_ventaja() -> None:
    a3 = match_distribution(0.66, 0.62, 3).p_match
    a5 = match_distribution(0.66, 0.62, 5).p_match
    assert 0.5 < a3 < a5
    # Y el que tiene menos ventaja al saque pierde mas al mejor de 5.
    assert match_distribution(0.62, 0.66, 5).p_match < match_distribution(0.62, 0.66, 3).p_match


def test_distribucion_de_juegos_suma_1() -> None:
    for best_of, minimo, maximo in ((3, 12, 39), (5, 18, 65)):
        dist = match_distribution(0.65, 0.6, best_of)
        totales = dist.games_total()
        assert sum(totales) == pytest.approx(1.0)
        assert sum(dist.games_diff().values()) == pytest.approx(1.0)
        con_masa = [k for k, p in enumerate(totales) if p > 0]
        assert min(con_masa) == minimo  # 6-0 6-0 (6-0 6-0 6-0)
        assert max(con_masa) == maximo  # todos los sets 7-6


def test_el_tercer_set_puede_no_jugarse() -> None:
    dist = match_distribution(0.7, 0.6, 3)
    tercero = dist.set_winner(3)
    assert tercero is not None
    # Se juega solo si van 1-1: el resto es devolucion.
    assert tercero[VOID] > 0.3
    assert sum(tercero.values()) == pytest.approx(1.0)
    assert dist.set_winner(4) is None
    assert VOID not in (dist.set_winner(2) or {})


def test_total_y_handicap_de_juegos() -> None:
    dist = match_distribution(0.68, 0.6, 3)
    entera = dist.total(22)
    assert set(entera) == {"over", "under", VOID}
    assert sum(entera.values()) == pytest.approx(1.0)
    media = dist.total(22.5)
    assert media["over"] + media["under"] == pytest.approx(1.0)
    # La linea va con el signo del local: el local cubre -2,5 si gana por 3 o mas juegos.
    hcp = dist.handicap(-2.5)
    diff = dist.games_diff()
    assert hcp["home"] == pytest.approx(sum(p for d, p in diff.items() if d > 2.5))
    assert hcp["away"] == pytest.approx(sum(p for d, p in diff.items() if d < 2.5))
    assert VOID in dist.handicap(-3)


def test_entradas_invalidas() -> None:
    with pytest.raises(ValueError):
        match_distribution(0.6, 0.6, 4)
    with pytest.raises(ValueError):
        match_distribution(1.2, 0.6, 3)


# ---------- Saque y resto ----------


def test_el_saque_se_encoge_hacia_el_promedio_de_la_superficie() -> None:
    # "a" gana 210 de 300 al saque (0,70) en pista dura; el promedio de la
    # superficie es 0,60. Con k = 300 queda a mitad de camino: 0,65.
    historial = [
        _fila(1, "a", "b", saque=((300, 210), (300, 150))),
        _fila(2, "c", "d", saque=((400, 240), (400, 240))),
    ]
    # Promedio: (210 + 150 + 240 + 240) / 1400 = 0,60.
    assert serve_probabilities(historial, "a", "Hard", HOY) == pytest.approx(0.65)
    # Resto de "a": gano 150 de los 300 que saco "b" (0,5), el promedio es 0,4: 0,45.
    assert return_probabilities(historial, "a", "Hard", HOY) == pytest.approx(0.45)


def test_el_saque_cuenta_solo_la_superficie_y_el_pasado() -> None:
    historial = [
        _fila(1, "a", "b", saque=((300, 210), (300, 150))),
        _fila(2, "a", "b", saque=((300, 90), (300, 210)), superficie="Clay"),
        _fila(3, "a", "b", saque=((300, 90), (300, 210)), dias_antes=0),
        _fila(4, "a", "b", saque=((300, 90), (300, 210)), dias_antes=-3),
    ]
    solo_dura = [historial[0]]
    assert serve_probabilities(historial, "a", "Hard", HOY) == serve_probabilities(solo_dura, "a", "Hard", HOY)


def test_sin_datos_de_saque_no_hay_estimacion() -> None:
    historial = [_fila(1, "a", "b", saque=None)]
    assert serve_probabilities(historial, "a", "Hard", HOY) is None
    con_datos = [_fila(1, "a", "b")]
    assert serve_probabilities(con_datos, "z", "Hard", HOY) is None
    assert serve_probabilities(con_datos, "a", "Grass", HOY) is None


def test_saque_contra_resto_entre_jugadores_promedio() -> None:
    # Dos jugadores en el promedio: cada uno gana al saque lo que el circuito.
    historial = [_fila(1, "a", "b", saque=((300, 180), (300, 180)))]
    par = point_probabilities(historial, "a", "b", "Hard", HOY)
    assert par is not None
    assert par == pytest.approx((0.6, 0.6))


def test_el_mejor_al_resto_le_baja_el_saque_al_rival() -> None:
    historial = [
        _fila(1, "a", "x", saque=((300, 180), (300, 120))),  # "a" resta muy bien
        _fila(2, "b", "y", saque=((300, 180), (300, 180))),
    ]
    par = point_probabilities(historial, "a", "b", "Hard", HOY)
    assert par is not None
    p_a, p_b = par
    assert p_b < 0.6


# ---------- Modelos ajustados ----------


def _circuito(n: int = 12) -> list[StatRow]:
    filas = []
    for i in range(n):
        filas.append(_fila(2 * i, "fuerte", f"r{i}", saque=((80, 60), (80, 44)), dias_antes=5 + i))
        filas.append(_fila(2 * i + 1, "medio", f"s{i}", saque=((80, 50), (80, 48)), dias_antes=5 + i))
    return filas


def test_markov_ajustado_da_todos_los_mercados() -> None:
    fitted = TennisMarkov(min_matches=5).fit(_circuito(), HOY)
    dist = fitted.distribution("fuerte", "medio", "Hard", 3)
    assert dist is not None
    assert dist.p_match > 0.5
    assert fitted.distribution("fuerte", "medio", "Clay", 3) is None
    assert fitted.distribution("fuerte", "nuevo", "Hard", 3) is None
    assert fitted.distribution("fuerte", "medio", None, 3) is None


def test_markov_pide_partidos_minimos() -> None:
    fitted = TennisMarkov(min_matches=20).fit(_circuito(), HOY)
    assert fitted.distribution("fuerte", "medio", "Hard", 3) is None


def test_elo_por_superficie() -> None:
    filas = []
    for i in range(12):
        filas.append(_fila(i, "arcilla", f"r{i}", sets=(2, 0), superficie="Clay", dias_antes=30 - i))
        filas.append(_fila(100 + i, "dura", f"s{i}", sets=(2, 0), superficie="Hard", dias_antes=30 - i))
        filas.append(_fila(200 + i, "arcilla", f"t{i}", sets=(0, 2), superficie="Hard", dias_antes=30 - i))
    fitted = SurfaceElo(min_games=1).fit(filas, HOY)
    en_arcilla = fitted.estimate("arcilla", "r0", "Clay")
    assert en_arcilla is not None and en_arcilla["home"] > 0.5
    en_dura = fitted.estimate("arcilla", "dura", "Hard")
    assert en_dura is not None and en_dura["home"] < 0.5
    assert fitted.estimate("dura", "arcilla", "Clay") is None  # "dura" no jugo en arcilla
    assert fitted.estimate("arcilla", "r0", None) is None


# ---------- Ajuste por version y probabilidades por mercado ----------


def test_cada_mercado_del_tenis_ajusta_su_modelo() -> None:
    from app.engine.sports.fitting import MISSING_HISTORY, fit_market, model_from_params
    from app.engine.sports.markets import market

    assert model_from_params({"model": "tennis_markov", "k": 300.0}) == TennisMarkov(k=300.0)
    assert model_from_params({"model": "tennis_elo", "k": 24.0}) == SurfaceElo(k=24.0)
    params = {"by_period": {"full": {"model": "tennis_markov", "min_matches": 5}}, "min_history": 20}
    # Los juegos no son un dato del historial: el minimo cuenta los partidos con marcador.
    juegos = fit_market(market("tennis.games"), Period.full, params, _circuito(), HOY)
    assert juegos.missing is None and juegos.fitted is not None
    pocos = fit_market(market("tennis.games"), Period.full, {**params, "min_history": 25}, _circuito(), HOY)
    assert pocos.missing == MISSING_HISTORY
    elo = {"by_period": {"full": {"model": "tennis_elo", "min_games": 1}}, "min_history": 1}
    ganador = fit_market(market("tennis.winner"), Period.full, elo, _circuito(), HOY)
    assert ganador.fitted is not None
    sets = {"by_period": {"set": {"model": "tennis_markov", "min_matches": 5}}, "min_history": 1}
    assert fit_market(market("tennis.set_winner"), Period.set, sets, _circuito(), HOY).fitted is not None


def test_probabilidades_del_tenis_por_mercado() -> None:
    from app.engine.sports.markets import market
    from app.engine.sports.probabilities import (
        MISSING_EVENT,
        MISSING_TEAM,
        EventContext,
        probabilities,
    )

    markov = TennisMarkov(min_matches=5).fit(_circuito(), HOY)
    fitted = {
        ("tennis.winner", Period.full): markov,
        ("tennis.set_winner", Period.set): markov,
        ("tennis.games", Period.full): markov,
        ("tennis.games_handicap", Period.full): markov,
    }
    ctx = EventContext("fuerte", "medio", fitted=fitted, surface="Hard", best_of=3)
    dist = markov.distribution("fuerte", "medio", "Hard", 3)
    assert dist is not None
    assert probabilities(market("tennis.winner"), Period.full, None, ctx) == dist.winner()
    assert probabilities(market("tennis.set_winner"), Period.set, None, ctx, set_number=3) == dist.set_winner(3)
    assert probabilities(market("tennis.games"), Period.full, 22.5, ctx) == dist.total(22.5)
    assert probabilities(market("tennis.games_handicap"), Period.full, -2.5, ctx) == dist.handicap(-2.5)
    with pytest.raises(ValueError):
        probabilities(market("tennis.set_winner"), Period.set, None, ctx)

    sin_superficie = EventContext("fuerte", "medio", fitted=fitted, surface=None, best_of=3)
    assert probabilities(market("tennis.winner"), Period.full, None, sin_superficie) is None
    assert sin_superficie.missing == [MISSING_EVENT]
    desconocido = EventContext("fuerte", "nuevo", fitted=fitted, surface="Hard", best_of=3)
    assert probabilities(market("tennis.games"), Period.full, 22.5, desconocido) is None
    assert desconocido.missing == [MISSING_TEAM]

    elo = SurfaceElo(min_games=1).fit(_circuito(), HOY)
    ctx_elo = EventContext("fuerte", "medio", fitted={("tennis.winner", Period.full): elo}, surface="Hard", best_of=3)
    assert probabilities(market("tennis.winner"), Period.full, None, ctx_elo) == elo.estimate("fuerte", "medio", "Hard")
    ctx_mal = EventContext("fuerte", "medio", fitted={("tennis.games", Period.full): elo}, surface="Hard", best_of=3)
    with pytest.raises(TypeError):
        probabilities(market("tennis.games"), Period.full, 22.5, ctx_mal)


# ---------- Version 2: saque y resto contra quien, con el ranking (2026-12-15) ----------


def _con_ranking(fila: StatRow, ranking: tuple[float | None, float | None]) -> StatRow:
    from app.engine.sports.models.tennis import RANK

    return StatRow(
        fila.event_id, fila.competition, fila.season, fila.date, fila.home, fila.away, None,
        {**fila.stats, (Period.full, RANK): ranking}, surface=fila.surface,
    )  # fmt: skip


def _escalera(n: int = 40) -> list[StatRow]:
    """Partidos entre jugadores de relleno donde el de mejor ranking gana mas puntos:
    de ahi sale cuanto pesa el ranking."""
    filas = []
    for i in range(n):
        bueno, malo = f"top{i % 8}", f"bajo{i % 8}"
        fila = _fila(1000 + i, bueno, malo, saque=((80, 58), (80, 44)), dias_antes=3 + i % 30)
        filas.append(_con_ranking(fila, (20.0 + i % 8, 600.0 + i % 8)))
    return filas


def test_ranked_cuenta_la_fuerza_del_rival() -> None:
    """El mismo saque y resto vale mas contra rivales fuertes que contra flojos."""
    from app.engine.sports.models.tennis import TennisRanked

    filas = _escalera()
    for i in range(10):
        contra_fuertes = _fila(i, "a", f"top{i % 8}", saque=((80, 52), (80, 52)), dias_antes=4 + i)
        contra_flojos = _fila(100 + i, "b", f"bajo{i % 8}", saque=((80, 52), (80, 52)), dias_antes=4 + i)
        filas.append(_con_ranking(contra_fuertes, (100.0, 20.0 + i % 8)))
        filas.append(_con_ranking(contra_flojos, (100.0, 600.0 + i % 8)))
    fitted = TennisRanked().fit(filas, HOY)
    dist = fitted.distribution("a", "b", "Hard", 3)
    assert dist is not None
    assert dist.p_match > 0.55
    # La version 1 no lo distingue: los dos ganaron lo mismo al saque y al resto.
    v1 = TennisMarkov(min_matches=5).fit(filas, HOY).distribution("a", "b", "Hard", 3)
    assert v1 is not None and v1.p_match == pytest.approx(0.5, abs=0.01)


def test_ranked_parte_del_ranking_sin_partidos() -> None:
    from app.engine.sports.models.tennis import TennisRanked

    fitted = TennisRanked().fit(_escalera(), HOY)
    # Sin partidos en el historial, con el ranking de la semana del partido.
    dist = fitted.distribution("nuevo1", "nuevo2", "Hard", 3, ranks=(15.0, 900.0))
    assert dist is not None and dist.p_match > 0.6
    # Sin ranking de alguno, ni en el partido ni en el historial: no hay estimacion.
    assert fitted.distribution("nuevo1", "nuevo2", "Hard", 3) is None
    assert fitted.distribution("nuevo1", "nuevo2", "Hard", 3, ranks=(15.0, None)) is None
    # Con el ultimo ranking conocido del historial.
    conocido = fitted.distribution("top0", "bajo0", "Hard", 3)
    assert conocido is not None and conocido.p_match > 0.6


def test_ranked_iguales_dan_0_5_y_mira_solo_el_pasado() -> None:
    from app.engine.sports.models.tennis import TennisRanked

    filas = _escalera()
    fitted = TennisRanked().fit(filas, HOY)
    par = fitted.point_probabilities("x", "y", "Hard", ranks=(50.0, 50.0))
    assert par is not None and par[0] == pytest.approx(par[1])
    dist = fitted.distribution("x", "y", "Hard", 3, ranks=(50.0, 50.0))
    assert dist is not None and dist.p_match == pytest.approx(0.5)
    # Un partido del dia o posterior no entra.
    futuro = _con_ranking(_fila(9999, "x", "y", saque=((80, 75), (80, 20)), dias_antes=0), (50.0, 50.0))
    igual = TennisRanked().fit([*filas, futuro], HOY)
    assert igual.point_probabilities("x", "y", "Hard", ranks=(50.0, 50.0)) == pytest.approx(par)


def test_ranked_superficie_sin_partidos_usa_el_promedio() -> None:
    from app.engine.sports.models.tennis import TennisRanked

    fitted = TennisRanked().fit(_escalera(), HOY)
    en_dura = fitted.point_probabilities("top0", "bajo0", "Hard")
    en_hierba = fitted.point_probabilities("top0", "bajo0", "Grass")
    assert en_dura is not None and en_hierba == pytest.approx(en_dura)
    assert fitted.point_probabilities("top0", "bajo0", None) is None
    assert fitted.point_probabilities("top0", "bajo0", "Arena") is None


def test_ranked_en_el_ajuste_por_version_y_las_probabilidades() -> None:
    from app.engine.sports.fitting import fit_market, model_from_params
    from app.engine.sports.markets import market
    from app.engine.sports.models.tennis import TennisRanked
    from app.engine.sports.probabilities import MISSING_TEAM, EventContext, probabilities

    assert model_from_params({"model": "tennis_ranked", "ridge": 200.0}) == TennisRanked(ridge=200.0)
    params = {"by_period": {"full": {"model": "tennis_ranked"}}, "min_history": 20}
    fit = fit_market(market("tennis.games"), Period.full, params, _escalera(), HOY)
    assert fit.missing is None and fit.fitted is not None
    fitted = {("tennis.winner", Period.full): fit.fitted, ("tennis.games", Period.full): fit.fitted}
    ctx = EventContext("nuevo1", "nuevo2", fitted=fitted, surface="Hard", best_of=3, ranks=(15.0, 900.0))
    ganador = probabilities(market("tennis.winner"), Period.full, None, ctx)
    assert ganador is not None and ganador["home"] > 0.6
    assert probabilities(market("tennis.games"), Period.full, 22.5, ctx) is not None
    sin_ranking = EventContext("nuevo1", "nuevo2", fitted=fitted, surface="Hard", best_of=3)
    assert probabilities(market("tennis.winner"), Period.full, None, sin_ranking) is None
    assert sin_ranking.missing == [MISSING_TEAM]
