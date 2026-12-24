"""Tests de la evaluacion de una opcion, sus bandas y la mejor de varias (Fase 6, tarea 3).

La banda mide cuanto paga la cuota por encima de la estimacion (`edge`), no la
probabilidad de acertar. Bandas por defecto (D6, confirmadas el 2026-12-09):
debil de 0,05 a 0,08, media de 0,08 a 0,12, fuerte desde 0,12.
"""

import pytest

from app.engine.recommendation import Decision
from app.engine.sports.evaluate import (
    DEFAULT_MAX_ODDS,
    VOID,
    Band,
    BandThresholds,
    Evaluation,
    band,
    best_of,
    closest_of,
    evaluate_selection,
    fair_odds,
    min_odds,
)
from app.engine.sports.markets import Period
from app.engine.sports.odds import MarginMethod
from app.engine.sports.recommendation import Policy, recommend

POLITICA = Policy(min_edge=0.05, margin_method=MarginMethod.proportional)
BANDAS = BandThresholds()


def _evaluar(
    probs: dict[str, float] | None,
    odds: dict[str, float],
    selection: str,
    *,
    market_key: str = "football.corners",
    missing: tuple[str, ...] = (),
    policy: Policy = POLITICA,
    bandas: BandThresholds = BANDAS,
) -> Evaluation:
    return evaluate_selection(
        probs,
        odds,
        selection,
        policy,
        bandas,
        missing,
        market_key=market_key,
        period=Period.full,
        line=9.5,
    )


def test_cuota_minima() -> None:
    assert min_odds(0.5, 0.05) == 2.1


def test_cuota_minima_con_devolucion_descuenta_la_masa_devuelta() -> None:
    # 0.4 * o + 0.2 - 1 >= 0.05  <=>  o >= 0.85 / 0.4
    assert min_odds(0.4, 0.05, p_void=0.2) == pytest.approx(2.125)


def test_cuota_justa_es_uno_entre_p_sin_devolucion() -> None:
    assert fair_odds(0.5) == 2.0
    assert fair_odds(0.6) == 1.667
    # Es la cuota minima con umbral cero.
    assert fair_odds(0.4, 0.2) == pytest.approx(min_odds(0.4, 0.0, p_void=0.2), abs=5e-4)


def test_cuota_justa_con_devolucion_descuenta_la_masa_devuelta() -> None:
    # 0.4 * o + 0.2 - 1 = 0  <=>  o = 0.8 / 0.4
    assert fair_odds(0.4, 0.2) == 2.0


def test_cuota_justa_rechaza_probabilidades_fuera_de_rango() -> None:
    for p, p_void in [(0.0, 0.0), (1.2, 0.0), (0.5, -0.1), (0.5, 0.6)]:
        with pytest.raises(ValueError):
            fair_odds(p, p_void)


def test_cuota_minima_rechaza_probabilidad_fuera_de_rango() -> None:
    with pytest.raises(ValueError):
        min_odds(0.0, 0.05)
    with pytest.raises(ValueError):
        min_odds(1.2, 0.05)


def test_bandas_en_sus_bordes() -> None:
    assert band(0.05, BANDAS) is Band.weak
    assert band(0.08, BANDAS) is Band.medium
    assert band(0.12, BANDAS) is Band.strong
    assert band(0.049, BANDAS) is Band.none


def test_bandas_por_defecto_son_las_de_d6() -> None:
    assert (BANDAS.weak, BANDAS.medium, BANDAS.strong) == (0.05, 0.08, 0.12)


def test_bandas_desordenadas_se_rechazan() -> None:
    with pytest.raises(ValueError):
        BandThresholds(weak=0.05, medium=0.12, strong=0.08)
    with pytest.raises(ValueError):
        BandThresholds(weak=0.09, medium=0.08, strong=0.12)


def test_sin_probabilidad_responde_informacion_insuficiente() -> None:
    ev = _evaluar(None, {"over": 1.9, "under": 1.9}, "over", missing=("faltas del primer tiempo",))
    assert ev.missing == ("faltas del primer tiempo",)
    assert ev.decision is Decision.no_bet
    assert ev.band is Band.none
    # Nunca un numero inventado: sin estimacion no hay edge ni cuota minima, y
    # la probabilidad de la cuota no viaja sola (regla de la pareja).
    assert ev.model_probability is None
    assert ev.market_probability is None
    assert ev.edge is None
    assert ev.min_odds is None


def test_sin_probabilidad_y_sin_motivo_es_un_error() -> None:
    with pytest.raises(ValueError):
        _evaluar(None, {"over": 1.9, "under": 1.9}, "over")


def test_con_probabilidad_no_se_anota_lo_que_falta() -> None:
    with pytest.raises(ValueError):
        _evaluar({"over": 0.6, "under": 0.4}, {"over": 1.9, "under": 1.9}, "over", missing=("arbitro",))


def test_sin_cuota_de_la_opcion_responde_informacion_insuficiente() -> None:
    ev = _evaluar({"over": 0.6, "under": 0.4}, {}, "over")
    assert ev.decision is Decision.no_bet
    assert ev.missing == ("cuota",)
    assert ev.model_probability is None
    assert ev.market_probability is None
    assert ev.edge is None


def test_recomienda_con_su_banda_y_la_pareja_de_probabilidades() -> None:
    # 0.6 * 1.9 - 1 = 0.14 -> fuerte. Sin margen: 1/1.9 / (2/1.9) = 0.5.
    ev = _evaluar({"over": 0.6, "under": 0.4}, {"over": 1.9, "under": 1.9}, "over")
    assert ev.decision is Decision.recommend
    assert ev.band is Band.strong
    assert ev.edge == pytest.approx(0.14)
    assert ev.model_probability == pytest.approx(0.6)
    assert ev.market_probability == pytest.approx(0.5)
    assert ev.margin_removed is True
    assert ev.min_odds == pytest.approx(1.05 / 0.6)
    assert (ev.market_key, ev.period, ev.line, ev.selection, ev.odds) == (
        "football.corners",
        Period.full,
        9.5,
        "over",
        1.9,
    )


def test_el_edge_es_el_de_recommend() -> None:
    probs = {"over": 0.55, "under": 0.45}
    odds = {"over": 2.05, "under": 1.8}
    rec = recommend(probs, odds, ("over", "under"), POLITICA)
    for c in rec.candidates:
        ev = _evaluar(probs, odds, c.outcome)
        assert ev.edge == pytest.approx(c.edge)
        assert ev.market_probability == pytest.approx(c.market_probability)


def test_bajo_el_umbral_no_apuesta_y_su_banda_es_none() -> None:
    # 0.5 * 2.05 - 1 = 0.025
    ev = _evaluar({"over": 0.5, "under": 0.5}, {"over": 2.05, "under": 1.8}, "over")
    assert ev.decision is Decision.no_bet
    assert ev.band is Band.none
    assert ev.edge == pytest.approx(0.025)
    assert ev.missing == ()


def test_cuota_por_encima_del_tope_no_apuesta() -> None:
    politica = Policy(min_edge=0.05, margin_method=MarginMethod.proportional, max_odds=3.0)
    ev = _evaluar({"home": 0.4, "away": 0.6}, {"home": 3.5, "away": 1.3}, "home", policy=politica)
    assert ev.edge == pytest.approx(0.4)
    assert ev.decision is Decision.no_bet
    assert ev.band is Band.none
    # El tope viaja con la evaluacion: la pantalla tiene que poder decir por que.
    assert ev.max_odds == 3.0


def test_el_tope_es_inclusivo_y_por_defecto_es_2_50() -> None:
    assert DEFAULT_MAX_ODDS == 2.5
    politica = Policy(min_edge=0.05, margin_method=MarginMethod.proportional, max_odds=DEFAULT_MAX_ODDS)
    en_el_tope = _evaluar({"home": 0.5, "away": 0.5}, {"home": 2.5, "away": 1.6}, "home", policy=politica)
    assert en_el_tope.decision is Decision.recommend
    pasada = _evaluar({"home": 0.5, "away": 0.5}, {"home": 2.501, "away": 1.6}, "home", policy=politica)
    assert pasada.decision is Decision.no_bet


def test_umbral_del_mercado_mas_alto_que_la_banda_debil_se_rechaza() -> None:
    # La banda debil empieza en el umbral del mercado: si no coinciden, una
    # opcion podria salir "debil" y "No apostar" a la vez.
    politica = Policy(min_edge=0.07, margin_method=MarginMethod.proportional)
    with pytest.raises(ValueError):
        _evaluar({"over": 0.6, "under": 0.4}, {"over": 1.9, "under": 1.9}, "over", policy=politica)


def test_umbral_del_mercado_propio_con_sus_bandas() -> None:
    politica = Policy(min_edge=0.07, margin_method=MarginMethod.proportional)
    bandas = BandThresholds(weak=0.07, medium=0.1, strong=0.15)
    # 0.55 * 1.9 - 1 = 0.045 -> no; 0.6 * 1.8 - 1 = 0.08 -> debil con estas bandas.
    assert _evaluar({"over": 0.55, "under": 0.45}, {"over": 1.9, "under": 1.9}, "over",
                    policy=politica, bandas=bandas).decision is Decision.no_bet
    ev = _evaluar({"over": 0.6, "under": 0.4}, {"over": 1.8, "under": 2.0}, "over",
                  policy=politica, bandas=bandas)
    assert ev.decision is Decision.recommend
    assert ev.band is Band.weak


def test_una_sola_cuota_no_le_quita_el_margen() -> None:
    # Modo 3: el usuario escribe solo la cuota de su opcion.
    ev = _evaluar({"over": 0.6, "under": 0.4}, {"over": 1.9}, "over")
    assert ev.margin_removed is False
    assert ev.market_probability == pytest.approx(1 / 1.9)
    assert ev.edge == pytest.approx(0.14)


def test_una_sola_cuota_con_devolucion_va_en_la_base_de_la_estimacion() -> None:
    # Empate no valido con la cuota del usuario: 1/1,80 es condicional a que no haya
    # empate, y la estimacion no. Al recomendar, la estimacion queda por encima.
    ev = _evaluar({"home": 0.45, "away": 0.27, VOID: 0.28}, {"home": 1.8}, "home")
    assert ev.decision is Decision.recommend and ev.margin_removed is False
    assert ev.market_probability == pytest.approx(0.72 / 1.8)
    assert ev.model_probability is not None and ev.model_probability > 0.4


def test_linea_entera_cuenta_la_devolucion_en_el_edge() -> None:
    # Total de 10 corners: 0.45 mas, 0.40 menos, 0.15 exactamente 10 (devolucion).
    probs = {"over": 0.45, "under": 0.40, VOID: 0.15}
    ev = _evaluar(probs, {"over": 2.1, "under": 1.75}, "over")
    # 0.45 * 2.1 + 0.15 - 1 = 0.095
    assert ev.edge == pytest.approx(0.095)
    assert ev.band is Band.medium
    assert ev.min_odds == pytest.approx((1.05 - 0.15) / 0.45)


def test_probabilidades_que_no_suman_1_se_rechazan() -> None:
    with pytest.raises(ValueError):
        _evaluar({"over": 0.6, "under": 0.6}, {"over": 1.9, "under": 1.9}, "over")


def test_opcion_que_no_esta_en_la_estimacion_se_rechaza() -> None:
    with pytest.raises(ValueError):
        _evaluar({"over": 0.6, "under": 0.4}, {"over": 1.9, "under": 1.9}, "home")


def _rec(market_key: str, p: float, odds: float) -> Evaluation:
    return _evaluar({"over": p, "under": 1 - p}, {"over": odds, "under": 1.9},
                    "over", market_key=market_key)


def _sin_margen(market_key: str, p: float, justa: float) -> Evaluation:
    """Dos opciones con cuotas sin margen: la de "over" implica `1 / justa`."""
    return _evaluar({"over": p, "under": 1 - p}, {"over": justa, "under": justa / (justa - 1)},
                    "over", market_key=market_key)  # fmt: skip


def test_mejor_de_varios_es_la_de_mayor_diferencia_de_probabilidad() -> None:
    # La cuota alta paga mas por encima de la estimacion (0,20 contra 0,14), pero
    # solo se separa 0,04 de lo que implica la cuota: la otra se separa 0,08.
    alta = _sin_margen("football.goals", 0.24, 5.0)
    baja = _sin_margen("football.corners", 0.655, 1.74)
    assert alta.edge is not None and baja.edge is not None and alta.edge > baja.edge
    assert best_of([alta, baja]) is baja


def test_el_no_apostar_guarda_el_mas_cercano_dentro_del_tope() -> None:
    politica = Policy(min_edge=0.05, margin_method=MarginMethod.proportional, max_odds=2.5)
    pasada = _evaluar({"over": 0.4, "under": 0.6}, {"over": 5.0, "under": 1.25}, "over", policy=politica)
    dentro = _evaluar({"over": 0.51, "under": 0.49}, {"over": 2.0, "under": 2.0}, "over", policy=politica)
    lejos = _evaluar({"over": 0.45, "under": 0.55}, {"over": 2.0, "under": 2.0}, "over", policy=politica)
    insuficiente = _evaluar(None, {}, "over", missing=("faltas",), policy=politica)
    assert best_of([pasada, dentro, lejos]) is None
    assert closest_of([pasada, lejos, dentro, insuficiente]) is dentro
    # Si todas pasan el tope, queda la mejor de ellas.
    assert closest_of([pasada, insuficiente]) is pasada
    assert closest_of([insuficiente]) is None


def test_mejor_de_varios_desempata_por_probabilidad_y_clave() -> None:
    a = _sin_margen("football.fouls", 0.6, 2.0)  # 0.10 de diferencia
    b = _sin_margen("football.goals", 0.9, 1.25)  # 0.10, mas probable
    assert best_of([a, b]) is b
    c = _rec("football.goals", 0.55, 2.0)
    d = _rec("football.corners", 0.55, 2.0)
    assert best_of([c, d]) is d


def test_mejor_de_varios_ignora_los_no_apostar() -> None:
    no = _rec("football.fouls", 0.5, 2.05)  # 0.025: no
    si = _rec("football.goals", 0.55, 2.0)  # 0.10
    assert best_of([no, si]) is si


def test_ninguno_llega_al_umbral_da_none() -> None:
    a = _rec("football.fouls", 0.5, 2.05)
    b = _rec("football.goals", 0.5, 2.0)
    insuficiente = _evaluar(None, {}, "over", missing=("faltas",))
    assert best_of([a, b, insuficiente]) is None
    assert best_of([]) is None


# --------------------------------------------------------------------------
# Revision final de la rama (2026-12-09)
# --------------------------------------------------------------------------


def test_linea_entera_la_pareja_de_probabilidades_va_en_la_misma_base() -> None:
    # Con devolucion, la del mercado sin margen es condicional a que no haya
    # devolucion; se lleva a la misma base que la estimacion.
    probs = {"over": 0.45, "under": 0.40, VOID: 0.15}
    ev = _evaluar(probs, {"over": 2.1, "under": 1.75}, "over")
    assert ev.decision is Decision.recommend
    assert ev.void_probability == pytest.approx(0.15)
    condicional = (1 / 2.1) / (1 / 2.1 + 1 / 1.75)
    assert ev.market_probability == pytest.approx(condicional * 0.85)
    assert ev.model_probability is not None and ev.market_probability is not None
    assert ev.model_probability > ev.market_probability


def test_sin_devolucion_la_probabilidad_de_devolucion_es_cero() -> None:
    ev = _evaluar({"over": 0.6, "under": 0.4}, {"over": 1.9, "under": 1.9}, "over")
    assert ev.void_probability == 0.0


def test_cuotas_parciales_no_fingen_quitar_el_margen() -> None:
    # Un 1X2 con solo dos de las tres cuotas: quitar el margen entre esas dos
    # daria una probabilidad de mercado falsa.
    probs = {"home": 0.5, "draw": 0.25, "away": 0.25}
    ev = _evaluar(probs, {"home": 2.0, "draw": 3.4}, "home")
    assert ev.margin_removed is False
    assert ev.market_probability == pytest.approx(1 / 2.0)


def test_cuota_de_una_opcion_ajena_al_mercado_se_rechaza() -> None:
    with pytest.raises(ValueError):
        _evaluar({"over": 0.6, "under": 0.4}, {"over": 1.9, "under": 1.9, "home": 2.0}, "over")


@pytest.mark.parametrize("p", [0.35, 0.70, 0.75])
def test_la_cuota_minima_mostrada_recomienda(p: float) -> None:
    # (1 + 0,05) / p da 3,0000000000000004 con p = 0,35: la cuota minima va
    # redondeada hacia arriba a la precision de la cuota, y esa cuota recomienda.
    ev = _evaluar({"over": p, "under": 1 - p}, {"over": 1.01 + 0.0, "under": 50.0}, "over")
    escrita = round(1.05 / p, 3)  # 3.0, 1.5 y 1.4: lo que escribe el usuario
    assert ev.min_odds == escrita
    con_minima = _evaluar({"over": p, "under": 1 - p}, {"over": escrita}, "over")
    assert con_minima.decision is Decision.recommend


def test_cuota_minima_se_redondea_hacia_arriba_a_tres_decimales() -> None:
    ev = _evaluar({"over": 0.61, "under": 0.39}, {"over": 1.5, "under": 2.5}, "over")
    assert ev.min_odds == 1.722


def test_banda_en_el_borde_no_cae_por_el_redondeo() -> None:
    # 0,7 * 1,6 - 1 da 0,11999999999999988 en punto flotante.
    ev = _evaluar({"over": 0.7, "under": 0.3}, {"over": 1.6}, "over")
    assert ev.band is Band.strong
