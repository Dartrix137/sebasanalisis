"""Tests de la evaluacion de una opcion, sus bandas y la mejor de varias (Fase 6, tarea 3).

La banda mide cuanto paga la cuota por encima de la estimacion (`edge`), no la
probabilidad de acertar. Desde el 2026-12-24 son dos: media desde el umbral del
mercado (0,05) y fuerte desde 0,12; por debajo, `none`, que en pantalla es "bajo".
"""

import pytest

from app.engine.recommendation import Decision
from app.engine.sports.evaluate import (
    DEFAULT_MAX_ODDS,
    VOID,
    Band,
    BandThresholds,
    Evaluation,
    Shortfall,
    band,
    best_of,
    closest_of,
    evaluate_selection,
    fair_odds,
    min_odds,
    ranked,
    shortfall,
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
    assert band(0.05, BANDAS) is Band.medium
    assert band(0.119, BANDAS) is Band.medium
    assert band(0.12, BANDAS) is Band.strong
    assert band(0.049, BANDAS) is Band.none


def test_bandas_por_defecto() -> None:
    assert (BANDAS.medium, BANDAS.strong) == (0.05, 0.12)
    assert [b.value for b in Band] == ["strong", "medium", "none"]


def test_bandas_desordenadas_se_rechazan() -> None:
    with pytest.raises(ValueError):
        BandThresholds(medium=0.12, strong=0.08)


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


def test_la_banda_media_empieza_en_el_umbral_del_mercado() -> None:
    # Si no coinciden, una opcion podria salir con nivel medio y "No apostar" a la vez.
    politica = Policy(min_edge=0.07, margin_method=MarginMethod.proportional)
    with pytest.raises(ValueError):
        _evaluar({"over": 0.6, "under": 0.4}, {"over": 1.9, "under": 1.9}, "over", policy=politica)


def test_umbral_del_mercado_propio_con_sus_bandas() -> None:
    politica = Policy(min_edge=0.07, margin_method=MarginMethod.proportional)
    bandas = BandThresholds(medium=0.07, strong=0.15)
    # 0.55 * 1.9 - 1 = 0.045 -> no; 0.6 * 1.8 - 1 = 0.08 -> media con estas bandas.
    assert _evaluar({"over": 0.55, "under": 0.45}, {"over": 1.9, "under": 1.9}, "over",
                    policy=politica, bandas=bandas).decision is Decision.no_bet
    ev = _evaluar({"over": 0.6, "under": 0.4}, {"over": 1.8, "under": 2.0}, "over",
                  policy=politica, bandas=bandas)
    assert ev.decision is Decision.recommend
    assert ev.band is Band.medium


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


def test_mejor_de_varios_con_el_mismo_nivel_es_la_de_mayor_diferencia() -> None:
    # Las dos son fuertes. La cuota alta paga mas por encima de la estimacion (0,20
    # contra 0,14), pero se separa 0,04 de lo que implica la cuota, y la otra 0,08.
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


# --------------------------------------------------------------------------
# Ajustes finales del cliente (2026-12-24): las pruebas de aceptacion de la p. 2
# --------------------------------------------------------------------------


def _con_cuota(p: float, cuota: float, market_key: str = "football.goals") -> Evaluation:
    """La opcion tal como la muestra el documento: su probabilidad y su cuota."""
    return _evaluar({"over": 1 - p, "under": p}, {"under": cuota}, "under", market_key=market_key)


@pytest.mark.parametrize(
    ("caso", "p", "cuota", "edge", "nivel", "falta"),
    [
        # Pagina 2: superaba su minima y salia "Nivel bajo" con "Apostar".
        ("Arezzo", 0.785, 1.343, 0.0543, Band.medium, None),
        # Pagina 2: 1,636 contra una minima de 1,637. No es un redondeo: paga un 4,9 %.
        ("Anderlecht", 0.641, 1.636, 0.0487, Band.none, Shortfall.near),
        # Pagina 7: no pueden recibir la misma explicacion.
        ("Coventry", 0.68, 1.52, 0.0336, Band.none, Shortfall.near),
        ("Newcastle", 0.41, 1.40, -0.4260, Band.none, Shortfall.severe),
        # Paginas 5 y 7, las demas cifras del documento.
        ("Sheffield", 0.704, 1.40, -0.0144, Band.none, Shortfall.near),
        ("Fulham", 0.781, 1.393, 0.0879, Band.medium, None),
        ("NBA +206,5", 0.604, 1.876, 0.1331, Band.strong, None),
        ("NBA +208,5", 0.560, 2.021, 0.1318, Band.strong, None),
        ("NBA +213", 0.449, 2.50, 0.1225, Band.strong, None),
    ],
)
def test_los_casos_del_documento(
    caso: str, p: float, cuota: float, edge: float, nivel: Band, falta: Shortfall | None
) -> None:
    ev = _con_cuota(p, cuota)
    assert ev.edge == pytest.approx(edge, abs=5e-5), caso
    assert ev.band is nivel, caso
    # Nivel, titulo y motivo salen de la misma cuenta: nunca se contradicen.
    assert (ev.decision is Decision.recommend) == (nivel is not Band.none), caso
    assert shortfall(ev) is falta, caso


def test_anderlecht_se_compara_con_precision_completa() -> None:
    # La minima que se muestra es la primera cuota que si recomienda: ni una milesima antes.
    ev = _con_cuota(0.641, 1.636)
    assert ev.min_odds == 1.639
    assert _con_cuota(0.641, 1.638).decision is Decision.no_bet
    assert _con_cuota(0.641, 1.639).decision is Decision.recommend


def test_una_fuerte_va_primero_aunque_se_separe_menos() -> None:
    # Media: 0,80 a 1,35 (+8 %) se separa 0,059. Fuerte: 0,24 a 5,00 (+20 %), 0,04.
    media = _sin_margen("football.goals", 0.80, 1.35)
    fuerte = _sin_margen("football.corners", 0.24, 5.0)
    assert (media.band, fuerte.band) == (Band.medium, Band.strong)
    assert media.model_probability is not None and fuerte.model_probability is not None
    assert media.model_probability - 1 / 1.35 > fuerte.model_probability - 1 / 5.0
    assert best_of([media, fuerte]) is fuerte
    assert ranked([media, fuerte]) == [fuerte, media]


def test_solo_opciones_medias_gana_la_de_mayor_diferencia() -> None:
    a = _sin_margen("football.goals", 0.54, 2.0)  # +8 %, 0,04
    b = _sin_margen("football.corners", 0.75, 1.42)  # +6,5 %, 0,046
    assert {a.band, b.band} == {Band.medium}
    assert best_of([a, b]) is b and ranked([a, b]) == [b, a]


def test_solo_opciones_bajas_no_recomienda_y_queda_la_mejor_evaluada() -> None:
    a = _sin_margen("football.goals", 0.50, 1.9)
    b = _sin_margen("football.corners", 0.51, 2.0)
    assert best_of([a, b]) is None
    assert closest_of([a, b]) is b and ranked([a, b]) == [b, a]


def test_sin_cuota_o_sin_historial_no_hay_nivel_ni_motivo_y_van_al_final() -> None:
    con = _sin_margen("football.goals", 0.30, 2.0)
    sin_historial = _evaluar(None, {"over": 1.9, "under": 1.9}, "over", missing=("historial",))
    sin_cuota = _evaluar({"over": 0.6, "under": 0.4}, {}, "over")
    assert ranked([sin_historial, sin_cuota, con]) == [con, sin_historial, sin_cuota]
    for ev in (sin_historial, sin_cuota):
        assert ev.band is Band.none and ev.decision is Decision.no_bet and shortfall(ev) is None


def test_empate_de_nivel_y_de_diferencia_es_determinista() -> None:
    a = _sin_margen("football.fouls", 0.55, 2.0)
    b = _sin_margen("football.corners", 0.55, 2.0)
    assert ranked([a, b]) == ranked([b, a]) == [b, a]


def test_el_motivo_en_sus_bordes() -> None:
    # 0,5 * 2 - 1 = 0: paga justo lo que vale. Con 0,5 a 1,9, un 5 % menos: sigue cerca
    # (2026-12-30). Con 0,5 a 1,5, un 25 % menos.
    assert shortfall(_con_cuota(0.5, 2.0)) is Shortfall.near
    assert shortfall(_con_cuota(0.5, 1.9)) is Shortfall.near
    assert shortfall(_con_cuota(0.5, 1.899)) is Shortfall.low
    assert shortfall(_con_cuota(0.5, 1.5)) is Shortfall.low
    assert shortfall(_con_cuota(0.5, 1.499)) is Shortfall.severe


@pytest.mark.parametrize(
    ("p", "cuota", "falta"),
    [
        # Pedido del cliente (2026-12-30): una cuota baja no baja el nivel por si sola.
        (0.80, 1.22, Shortfall.near),  # -2,4 %
        (0.90, 1.10, Shortfall.near),  # -1 %
        # Con la misma cuota, si la estimacion no la justifica, si es baja.
        (0.70, 1.22, Shortfall.low),  # -14,6 %
        # Y una cuota alta que no paga lo suficiente, tambien.
        (0.20, 4.50, Shortfall.low),  # -10 %
    ],
)
def test_una_cuota_baja_no_es_por_si_sola_un_valor_bajo(p: float, cuota: float, falta: Shortfall) -> None:
    ev = _con_cuota(p, cuota)
    assert shortfall(ev) is falta
    # Cerca de lo justo no es una recomendacion: el umbral no cambia.
    assert ev.band is Band.none and ev.decision is Decision.no_bet
