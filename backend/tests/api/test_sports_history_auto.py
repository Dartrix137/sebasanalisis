"""Historial automatico de las ligas encendidas (decidido por el usuario el 2026-12-14).

Corre con los adaptadores reales de api-sports sobre un transporte HTTP
simulado, que cuenta las consultas y descuenta del dia como api-sports.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

import httpx
import pytest
from sqlalchemy import delete, func, select, text, update
from sqlalchemy.orm import Session

from app.core import sports_history as sh
from app.core.sports_ingest import ingest
from app.engine.sports.markets import Sport
from app.models import (
    SportsApiUsage,
    SportsCompetition,
    SportsEvent,
    SportsEventStat,
    SportsHistoryLoad,
    SportsPlayerStat,
)
from app.sports_data.apisports_basketball import ApiSportsBasketball
from app.sports_data.apisports_football import ApiSportsFootball
from app.sports_data.apisports_nba import ApiSportsNba

AHORA = datetime(2026, 12, 14, 12, 0, tzinfo=UTC)
TOPE = 3000


@pytest.fixture(autouse=True)
def _sin_gasto_previo(db) -> None:
    """El gasto es por API y dia, comun a toda la base de tests."""
    db.execute(delete(SportsApiUsage))
    db.commit()


class ApiSports:
    """api-sports simulada. `ligas`: ref -> {temporada: [partidos]}."""

    def __init__(self) -> None:
        self.ligas: dict[str, dict[str, list[dict[str, Any]]]] = {}
        self.quedan = 7000
        self.llamadas: list[tuple[str, dict[str, str]]] = []
        self.fallan: set[str] = set()
        self.sin_estadisticas: set[str] = set()
        self.caida = False
        self.con_tiros = False

    def handler(self, request: httpx.Request) -> httpx.Response:
        ruta, q = request.url.path, dict(request.url.params)
        self.llamadas.append((ruta, q))
        self.quedan -= 1
        errores: Any = []
        if self.caida:
            return httpx.Response(500, headers={"x-ratelimit-requests-remaining": str(self.quedan)})
        if ruta == "/leagues":
            cuerpo: list[Any] = self._liga(q["id"])
        elif ruta in ("/fixtures", "/games"):
            cuerpo = self.ligas[q["league"]][q["season"]]
        else:
            cuerpo = self._estadisticas(q["fixture"])
            if q["fixture"] in self.fallan:
                errores, cuerpo = {"bug": "x"}, []
        return httpx.Response(
            200, json={"errors": errores, "response": cuerpo}, headers={"x-ratelimit-requests-remaining": str(self.quedan)}
        )

    def _liga(self, ref: str) -> list[Any]:
        temporadas = []
        for anio in sorted(self.ligas[ref]):
            y = int(anio[:4])
            fechas = {"start": f"{y}-08-01", "end": f"{y + 1}-07-31"}
            temporadas.append({"year": y, "season": anio, **fechas, "coverage": {"fixtures": {"statistics_fixtures": True}}})
        return [{"id": int(ref), "league": {"id": int(ref)}, "seasons": temporadas}]

    def _estadisticas(self, fixture: str) -> list[Any]:
        if fixture in self.sin_estadisticas:
            return []
        datos = [{"type": "Corner Kicks", "value": 5}]
        if self.con_tiros:
            datos.append({"type": "Total Shots", "value": 12})
        return [{"team": {"id": t}, "statistics": datos, "statistics_1h": datos} for t in (1, 2)]

    def pedidos(self, ruta: str) -> list[str]:
        return [q.get("fixture") or q.get("league") or q.get("id") or "" for r, q in self.llamadas if r == ruta]


def _temporada(dia: datetime) -> int:
    return dia.year if dia.month >= 8 else dia.year - 1


def _futbol(ref: int, liga: int, dia: datetime) -> dict[str, Any]:
    return {
        "fixture": {"id": ref, "date": dia.isoformat(), "status": {"short": "FT"}, "referee": None},
        "league": {"id": liga, "season": _temporada(dia)},
        "teams": {"home": {"id": 1, "name": "Local"}, "away": {"id": 2, "name": "Visita"}},
        "score": {"halftime": {"home": 1, "away": 0}, "fulltime": {"home": 2, "away": 1}},
    }


def _poner_liga(api: ApiSports, liga: int, cuantos: int, desde: int = 1000, ayer: int = 5) -> None:
    """`cuantos` partidos, uno por dia hacia atras: el `desde` es el mas reciente."""
    temporadas: dict[str, list[dict[str, Any]]] = {}
    for i in range(cuantos):
        dia = AHORA - timedelta(days=ayer + i)
        temporadas.setdefault(str(_temporada(dia)), []).append(_futbol(desde + i, liga, dia))
    api.ligas[str(liga)] = temporadas


def _proveedor(api: ApiSports, nombre: str | None = None) -> ApiSportsFootball:
    p = ApiSportsFootball("llave", transport=httpx.MockTransport(api.handler), sleep=lambda _: None)
    p.name = nombre or f"t-{uuid.uuid4().hex[:10]}"
    return p


def _encender(db, p: Any, ref: int, sport: str = "football", season: str = "2026", enabled: bool = True) -> SportsCompetition:
    comp = SportsCompetition(sport=sport, provider=p.name, provider_ref=str(ref), name=f"Liga {ref}", season=season, enabled=enabled)
    db.add(comp)
    db.commit()
    return comp


def _carga(db, p: Any, ref: int) -> SportsHistoryLoad:
    db.expire_all()
    return db.execute(
        select(SportsHistoryLoad).where(SportsHistoryLoad.provider == p.name, SportsHistoryLoad.provider_ref == str(ref))
    ).scalar_one()


def _guardados(db, p: Any) -> list[SportsEvent]:
    return list(
        db.execute(
            select(SportsEvent)
            .join(SportsCompetition, SportsCompetition.id == SportsEvent.competition_id)
            .where(SportsCompetition.provider == p.name)
            .order_by(SportsEvent.starts_at.desc())
        ).scalars()
    )


def _gasto(db, api: str = "football", dia: date = AHORA.date()) -> int:
    return db.scalar(select(SportsApiUsage.requests).where(SportsApiUsage.api == api, SportsApiUsage.day == dia)) or 0


def _correr(db, p: Any, ahora: datetime = AHORA, tope: int = TOPE, **kw: Any) -> sh.HistoryReport:
    return sh.load_pending_history(db, p, Sport.football, ahora, tope, **kw)


# --------------------------------------------------------------------------
# Por partes y sin repetir
# --------------------------------------------------------------------------


def test_carga_por_partes_lo_mas_reciente_primero_y_no_repite(db, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sh, "RUN_LIMIT", 10)
    api = ApiSports()
    _poner_liga(api, 39, 12)  # una temporada: la lista cuesta 2 consultas
    _encender(db, _proveedor(api, "partes"), 39)

    _correr(db, _proveedor(api, "partes"))
    p = _proveedor(api, "partes")
    # Los doce marcadores ya estan; las estadisticas, de los ocho mas recientes.
    assert len(_guardados(db, p)) == 12
    assert api.pedidos("/fixtures/statistics") == [str(1000 + i) for i in range(8)]
    carga = _carga(db, p, 39)
    assert (carga.loaded, carga.total, carga.completed_at) == (8, 12, None)
    assert sh.history_state(carga, AHORA) == "loading"
    assert _gasto(db) == 10

    # La corrida siguiente sigue con lo que falta.
    siguiente = AHORA + timedelta(minutes=15)
    _correr(db, p, siguiente)
    carga = _carga(db, p, 39)
    assert (carga.loaded, carga.total, carga.completed_at) == (12, 12, siguiente)
    assert sh.history_state(carga, AHORA) == "complete"
    pedidos = api.pedidos("/fixtures/statistics")
    assert sorted(pedidos) == sorted(set(pedidos)) and len(pedidos) == 12
    assert _gasto(db) == 16

    # Completa, no se vuelve a pedir nada.
    antes = len(api.llamadas)
    _correr(db, p, AHORA + timedelta(minutes=30))
    assert len(api.llamadas) == antes


def test_guarda_el_partido_con_sus_estadisticas_y_la_temporada_pasada_apagada(db) -> None:
    api = ApiSports()
    api.ligas["39"] = {"2025": [_futbol(1, 39, AHORA - timedelta(days=300))], "2026": [_futbol(2, 39, AHORA - timedelta(days=10))]}
    p = _proveedor(api)
    _encender(db, p, 39)
    _correr(db, p)
    eventos = _guardados(db, p)
    assert [(e.provider_ref, e.home_score, e.status) for e in eventos] == [("2", 2, "finished"), ("1", 2, "finished")]
    stats = db.scalar(select(func.count()).select_from(SportsEventStat).where(SportsEventStat.event_id == eventos[0].id))
    assert stats == 6  # corners de los dos lados en el partido y el primer tiempo, y goles del primer tiempo
    pasada = db.get(SportsCompetition, eventos[1].competition_id)
    assert (pasada.season, pasada.enabled) == ("2025", False)


def test_una_liga_ya_cargada_a_mano_queda_completa_sin_pedir_estadisticas(db) -> None:
    # El caso de produccion: no hay fila de la carga y los partidos ya estan.
    api = ApiSports()
    _poner_liga(api, 39, 5)
    api.sin_estadisticas = {"1003"}  # el proveedor no las tiene: tampoco se vuelve a pedir
    p = _proveedor(api)
    _encender(db, p, 39)
    sh.load_leagues(db, p, Sport.football, sh.HISTORY_DAYS, AHORA - timedelta(days=1))
    db.execute(delete(SportsHistoryLoad).where(SportsHistoryLoad.provider == p.name))
    db.commit()
    api.llamadas.clear()
    _correr(db, p)
    assert api.pedidos("/fixtures/statistics") == []
    assert len(api.llamadas) == 2
    carga = _carga(db, p, 39)
    assert (carga.loaded, carga.total) == (5, 5) and carga.completed_at is not None


def test_un_partido_guardado_sin_estadisticas_si_se_pide(db) -> None:
    api = ApiSports()
    _poner_liga(api, 39, 2)
    api.sin_estadisticas = {"1000"}
    p = _proveedor(api)
    _encender(db, p, 39)
    _correr(db, p)
    # La ingesta lo habia pedido al terminar, antes de que salieran.
    evento = _guardados(db, p)[0]
    evento.result_checked_at = evento.starts_at + timedelta(hours=3)
    db.commit()
    api.sin_estadisticas = set()
    api.llamadas.clear()
    sh.load_leagues(db, p, Sport.football, sh.HISTORY_DAYS, AHORA)
    assert api.pedidos("/fixtures/statistics") == ["1000"]


def test_los_marcadores_de_todas_van_antes_que_las_estadisticas_de_ninguna(db) -> None:
    api = ApiSports()
    _poner_liga(api, 42, 2)
    _poner_liga(api, 39, 2, desde=2000)
    p = _proveedor(api)
    _encender(db, p, 42)
    _encender(db, p, 39)
    _correr(db, p)
    rutas = [r for r, _ in api.llamadas]
    primera = rutas.index("/fixtures/statistics")
    assert rutas[:primera].count("/fixtures") == 2
    assert "/fixtures" not in rutas[primera:] and "/leagues" not in rutas[primera:]
    # Y la 39 antes que la 42, que se encendio primero: manda el orden del catalogo.
    assert api.pedidos("/fixtures/statistics") == ["2000", "2001", "1000", "1001"]


def test_un_marcador_guardado_no_se_pisa_con_el_de_la_lista(db) -> None:
    api = ApiSports()
    _poner_liga(api, 39, 1)
    p = _proveedor(api)
    comp = _encender(db, p, 39)
    _correr(db, p)
    antes = _guardados(db, p)[0].result_checked_at
    sh.reset_history(db, comp)
    db.commit()
    _correr(db, p, AHORA + timedelta(hours=1))
    assert [e.result_checked_at for e in _guardados(db, p)] == [antes]


def _tiros(db, p: Any) -> set[str]:
    return set(
        db.execute(
            select(SportsEvent.provider_ref)
            .join(SportsEventStat, SportsEventStat.event_id == SportsEvent.id)
            .join(SportsCompetition, SportsCompetition.id == SportsEvent.competition_id)
            .where(SportsCompetition.provider == p.name, SportsEventStat.stat == "shots", SportsEventStat.period == "full")
        ).scalars()
    )


def _de_antes(db, p: Any, refs: list[str]) -> None:
    """Partidos guardados antes de que se guardaran los tiros, y su liga por revisar (la migracion)."""
    for e in _guardados(db, p):
        if e.provider_ref in refs:
            e.stats_version = 0
    db.execute(update(SportsHistoryLoad).where(SportsHistoryLoad.provider == p.name).values(completed_at=None))
    db.commit()


def test_los_partidos_guardados_sin_tiros_se_completan_una_sola_vez(db) -> None:
    api = ApiSports()
    _poner_liga(api, 39, 4)
    p = _proveedor(api)
    _encender(db, p, 39)
    _correr(db, p)
    assert _tiros(db, p) == set()
    _de_antes(db, p, ["1000", "1002"])
    api.con_tiros = True
    api.llamadas.clear()
    _correr(db, p)
    assert api.pedidos("/fixtures/statistics") == ["1000", "1002"]
    assert _tiros(db, p) == {"1000", "1002"}
    carga = _carga(db, p, 39)
    assert (carga.loaded, carga.total, carga.completed_at) == (4, 4, AHORA)


def test_un_partido_que_el_proveedor_no_da_con_tiros_no_se_pide_siempre(db) -> None:
    api = ApiSports()
    _poner_liga(api, 39, 2)
    p = _proveedor(api)
    _encender(db, p, 39)
    _correr(db, p)
    _de_antes(db, p, ["1000", "1001"])
    _correr(db, p)
    _de_antes(db, p, [])
    api.llamadas.clear()
    _correr(db, p)
    assert api.pedidos("/fixtures/statistics") == []


def test_los_que_no_tienen_estadisticas_van_antes_que_los_que_solo_les_faltan_los_tiros(db, monkeypatch: pytest.MonkeyPatch) -> None:
    api = ApiSports()
    _poner_liga(api, 39, 3)
    p = _proveedor(api)
    _encender(db, p, 39)
    _correr(db, p)
    _de_antes(db, p, ["1000", "1001", "1002"])
    _poner_liga(api, 39, 5)
    api.llamadas.clear()
    _correr(db, p)
    assert api.pedidos("/fixtures/statistics") == ["1003", "1004", "1000", "1001", "1002"]


def test_si_falla_la_recarga_lo_que_ya_estaba_queda(db) -> None:
    api = ApiSports()
    _poner_liga(api, 39, 2)
    p = _proveedor(api)
    _encender(db, p, 39)
    _correr(db, p)
    _de_antes(db, p, ["1000"])
    api.fallan.add("1000")
    for n in range(sh.MAX_FAILURES):
        _correr(db, p, AHORA + sh.GAMES_RETRY * n + timedelta(minutes=n))
    evento = _guardados(db, p)[0]
    corners = db.scalar(
        select(func.count()).select_from(SportsEventStat)
        .where(SportsEventStat.event_id == evento.id, SportsEventStat.stat == "corners")
    )  # fmt: skip
    assert corners == 4
    assert _carga(db, p, 39).completed_at is not None


def test_solo_las_ligas_encendidas(db) -> None:
    api = ApiSports()
    _poner_liga(api, 39, 2)
    _poner_liga(api, 78, 2, desde=2000)
    p = _proveedor(api)
    _encender(db, p, 39)
    _encender(db, p, 78, enabled=False)
    _correr(db, p)
    assert {e.provider_ref for e in _guardados(db, p)} == {"1000", "1001"}


# --------------------------------------------------------------------------
# Topes
# --------------------------------------------------------------------------


def test_el_tope_del_dia_frena_todas_las_ligas_y_al_dia_siguiente_sigue(db) -> None:
    api = ApiSports()
    _poner_liga(api, 39, 6)
    _poner_liga(api, 78, 2, desde=2000)
    p = _proveedor(api)
    _encender(db, p, 39)
    _encender(db, p, 78)
    _correr(db, p, tope=5)
    _correr(db, p, AHORA + timedelta(minutes=15), tope=5)
    assert len(api.llamadas) == 5 == _gasto(db)
    for ref in (39, 78):
        assert sh.history_state(_carga(db, p, ref), AHORA + timedelta(minutes=16)) == "paused"
    # Cuatro consultas para los marcadores de las dos, y una de estadisticas.
    assert _carga(db, p, 39).loaded == 1
    assert len(_guardados(db, p)) == 8

    manana = AHORA.replace(hour=0, minute=5) + timedelta(days=1)
    assert sh.history_state(_carga(db, p, 39), manana) == "loading"
    _correr(db, p, manana)
    assert _carga(db, p, 39).completed_at == manana
    assert _carga(db, p, 78).completed_at == manana


def test_el_tope_de_la_corrida_no_es_una_pausa(db, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sh, "RUN_LIMIT", 4)
    api = ApiSports()
    _poner_liga(api, 39, 6)
    p = _proveedor(api)
    _encender(db, p, 39)
    _correr(db, p)
    assert sh.history_state(_carga(db, p, 39), AHORA) == "loading"


def test_nunca_toca_la_reserva_de_la_ingesta(db) -> None:
    api = ApiSports()
    _poner_liga(api, 39, 6)
    api.quedan = sh.DAY_RESERVE + 4
    p = _proveedor(api)
    _encender(db, p, 39)
    _correr(db, p)
    assert api.quedan == sh.DAY_RESERVE
    assert sh.history_state(_carga(db, p, 39), AHORA) == "paused"
    assert _carga(db, p, 39).loaded == 2  # lo que alcanzo queda guardado


def test_con_un_plan_que_da_menos_que_la_reserva_no_pide_nada(db) -> None:
    # El plan gratis (100 al dia): la ingesta ya hablo con la API en esta corrida.
    api = ApiSports()
    _poner_liga(api, 39, 6)
    api.quedan = 90
    p = _proveedor(api)
    _encender(db, p, 39)
    p._get("/leagues", {"id": "39"})
    _correr(db, p)
    assert len(api.llamadas) == 1
    assert sh.history_state(_carga(db, p, 39), AHORA) == "paused"


def test_con_tope_cero_la_carga_queda_apagada(db) -> None:
    api = ApiSports()
    _poner_liga(api, 39, 2)
    p = _proveedor(api)
    _encender(db, p, 39)
    assert _correr(db, p, tope=0) == sh.HistoryReport()
    assert api.llamadas == []
    # No queda en pausa: al volver a encenderla, sigue ese mismo dia.
    _correr(db, p, AHORA + timedelta(minutes=15))
    assert _carga(db, p, 39).completed_at is not None


def test_la_carga_a_mano_no_tiene_tope_diario_pero_respeta_la_reserva(db) -> None:
    api = ApiSports()
    _poner_liga(api, 39, 200)
    api.quedan = sh.DAY_RESERVE + 180
    p = _proveedor(api)
    _encender(db, p, 39)
    informe = sh.load_leagues(db, p, Sport.football, sh.HISTORY_DAYS, AHORA)
    assert len(api.llamadas) == 180  # mas que el maximo por corrida de la automatica
    assert informe.stopped == "reserve"
    assert _gasto(db) == 0  # no descuenta del tope de la automatica


# --------------------------------------------------------------------------
# Fallos
# --------------------------------------------------------------------------


def test_un_partido_que_siempre_falla_no_frena_la_liga(db) -> None:
    api = ApiSports()
    _poner_liga(api, 39, 4)
    api.fallan = {"1001"}
    p = _proveedor(api)
    _encender(db, p, 39)
    informe = _correr(db, p)
    assert informe.errors == 1
    carga = _carga(db, p, 39)
    assert (carga.loaded, carga.total, carga.completed_at) == (3, 4, None)
    assert sh.history_state(carga, AHORA) == "waiting"
    assert sh.history_state(carga, AHORA + timedelta(hours=6)) == "loading"

    # No insiste cada 15 minutos.
    antes = len(api.llamadas)
    _correr(db, p, AHORA + timedelta(minutes=15))
    assert len(api.llamadas) == antes

    _correr(db, p, AHORA + timedelta(hours=7))
    assert _carga(db, p, 39).completed_at is None
    # A la tercera pasada se guarda con lo que trae la lista, sin estadisticas.
    _correr(db, p, AHORA + timedelta(hours=14))
    carga = _carga(db, p, 39)
    assert (carga.loaded, carga.completed_at) == (4, AHORA + timedelta(hours=14))
    fallido = next(e for e in _guardados(db, p) if e.provider_ref == "1001")
    assert (fallido.home_score, fallido.away_score) == (2, 1)


def test_cada_partido_tiene_sus_tres_intentos(db) -> None:
    # Uno que falla por primera vez en la tercera pasada de la liga no pierde sus estadisticas.
    api = ApiSports()
    _poner_liga(api, 39, 4)
    api.fallan = {"1001"}
    p = _proveedor(api)
    _encender(db, p, 39)
    _correr(db, p)
    _correr(db, p, AHORA + timedelta(hours=7))
    api.ligas["39"]["2026"].append(_futbol(900, 39, AHORA - timedelta(days=3)))
    api.fallan = {"1001", "900"}
    _correr(db, p, AHORA + timedelta(hours=14))
    assert {e.provider_ref for e in _guardados(db, p)} == {"1000", "1001", "1002", "1003"}
    assert _carga(db, p, 39).completed_at is None
    api.fallan = set()
    _correr(db, p, AHORA + timedelta(hours=21))
    assert _carga(db, p, 39).completed_at is not None
    nuevo = next(e for e in _guardados(db, p) if e.provider_ref == "900")
    assert db.scalar(select(func.count()).select_from(SportsEventStat).where(SportsEventStat.event_id == nuevo.id)) == 6


def test_una_caida_larga_no_gasta_los_intentos_de_los_mismos_partidos(db) -> None:
    api = ApiSports()
    _poner_liga(api, 39, 12)
    api.fallan = {str(1000 + i) for i in range(12)}
    p = _proveedor(api)
    _encender(db, p, 39)
    for n in range(4):
        _correr(db, p, AHORA + timedelta(hours=7 * n))
    assert api.pedidos("/fixtures/statistics") == [str(1000 + i) for i in range(12)]
    assert _carga(db, p, 39).loaded == 0
    assert all(e.result_checked_at is None for e in _guardados(db, p))
    api.fallan = set()
    _correr(db, p, AHORA + timedelta(hours=28))
    assert _carga(db, p, 39).loaded == 12
    assert db.scalar(
        select(func.count(func.distinct(SportsEventStat.event_id)))
        .join(SportsEvent, SportsEvent.id == SportsEventStat.event_id)
        .join(SportsCompetition, SportsCompetition.id == SportsEvent.competition_id)
        .where(SportsCompetition.provider == p.name)
    ) == 12


def test_la_carga_no_bloquea_la_liga_mientras_espera_a_la_api(db) -> None:
    # Suspender o encender una liga desde el panel no espera a que se confirme el lote.
    api = ApiSports()
    _poner_liga(api, 39, 6)
    p = _proveedor(api)
    comp = _encender(db, p, 39)
    comp_id = comp.id
    original, probadas = api._estadisticas, []

    def desde_el_panel(ref: str) -> list[Any]:
        with Session(db.get_bind(), autoflush=False) as otra:
            otra.execute(text("SET LOCAL lock_timeout = '500ms'"))
            liga = otra.get(SportsCompetition, comp_id)
            liga.enabled = not liga.enabled
            otra.flush()
            sh.reset_history(otra, liga)
            probadas.append(ref)
            otra.rollback()
        return original(ref)

    api._estadisticas = desde_el_panel  # type: ignore[method-assign]
    assert _correr(db, p).errors == 0
    assert len(probadas) == 6


def test_unas_estadisticas_que_no_se_entienden_son_el_fallo_de_un_partido(db) -> None:
    api = ApiSports()
    _poner_liga(api, 39, 3)
    original = api._estadisticas
    api._estadisticas = lambda ref: ["basura"] if ref == "1000" else original(ref)  # type: ignore[method-assign]
    p = _proveedor(api)
    _encender(db, p, 39)
    assert _correr(db, p).errors == 1
    assert [e.provider_ref for e in _guardados(db, p) if e.result_checked_at] == ["1001", "1002"]


def test_una_ventana_corta_a_mano_no_toca_el_estado_de_la_liga(db) -> None:
    api = ApiSports()
    _poner_liga(api, 39, 10)
    p = _proveedor(api)
    _encender(db, p, 39)
    informe = sh.load_leagues(db, p, Sport.football, 7, AHORA)
    assert informe.events == 3  # los de hace 5, 6 y 7 dias
    assert db.execute(select(SportsHistoryLoad).where(SportsHistoryLoad.provider == p.name)).first() is None


def test_tres_fallos_seguidos_cortan_la_liga_y_lo_guardado_queda(db) -> None:
    api = ApiSports()
    _poner_liga(api, 39, 10)
    api.fallan = {"1002", "1003", "1004"}
    p = _proveedor(api)
    _encender(db, p, 39)
    _correr(db, p)
    assert api.pedidos("/fixtures/statistics") == ["1000", "1001", "1002", "1003", "1004"]
    assert _carga(db, p, 39).loaded == 2


def test_tres_partidos_seguidos_que_siempre_fallan_tampoco_frenan_la_liga(db) -> None:
    api = ApiSports()
    _poner_liga(api, 39, 10)
    api.fallan = {"1002", "1003", "1004"}
    p = _proveedor(api)
    _encender(db, p, 39)
    for n in range(4):
        _correr(db, p, AHORA + timedelta(hours=7 * n))
    carga = _carga(db, p, 39)
    assert (carga.loaded, carga.total) == (10, 10) and carga.completed_at is not None


def test_con_la_api_caida_la_liga_espera_y_las_demas_siguen(db) -> None:
    api = ApiSports()
    _poner_liga(api, 78, 2, desde=2000)
    p = _proveedor(api)
    _encender(db, p, 39)  # la lista de la 39 no existe: el proveedor revienta
    _encender(db, p, 78)
    informe = _correr(db, p)
    assert informe.errors == 1
    assert _carga(db, p, 39).completed_at is None
    assert _carga(db, p, 78).completed_at == AHORA
    assert _carga(db, p, 39).retry_after == AHORA + timedelta(hours=1)


def test_el_gasto_cuenta_aunque_la_api_falle(db) -> None:
    api = ApiSports()
    api.caida = True
    p = _proveedor(api)
    _encender(db, p, 39)
    assert _correr(db, p).errors == 1
    assert _gasto(db) == len(api.llamadas) == 3


# --------------------------------------------------------------------------
# Apagar, encender, y la ingesta
# --------------------------------------------------------------------------


def test_volver_a_encender_llena_el_hueco(db) -> None:
    api = ApiSports()
    _poner_liga(api, 39, 3, ayer=60)
    p = _proveedor(api)
    comp = _encender(db, p, 39)
    _correr(db, p)
    assert _carga(db, p, 39).completed_at is not None
    # Dos meses apagada: se jugaron otros dos partidos que la ingesta no vio.
    for ref, dias in ((1, 20), (2, 30)):
        api.ligas["39"].setdefault("2026", []).append(_futbol(ref, 39, AHORA - timedelta(days=dias)))
    sh.reset_history(db, comp)
    db.commit()
    assert sh.history_state(_carga(db, p, 39), AHORA) == "loading"
    api.llamadas.clear()
    _correr(db, p)
    assert api.pedidos("/fixtures/statistics") == ["1", "2"]
    assert _carga(db, p, 39).loaded == 5


def test_la_ingesta_no_vuelve_a_pedir_lo_cargado(db) -> None:
    api = ApiSports()
    _poner_liga(api, 39, 3, ayer=1)
    p = _proveedor(api)
    _encender(db, p, 39)
    _correr(db, p)
    p.fixtures = lambda day: []  # type: ignore[method-assign]
    api.llamadas.clear()
    ingest(db, p, Sport.football, AHORA)
    assert api.llamadas == []


def test_una_temporada_nueva_que_ve_primero_el_historial_entra_encendida(db) -> None:
    # El job de ligas es una vez al dia: el historial puede ver antes la temporada nueva,
    # y apagada se quedaria sin ingesta (decision del usuario del 2026-12-09).
    api = ApiSports()
    api.ligas["39"] = {
        "2024": [_futbol(1, 39, AHORA - timedelta(days=600))],
        "2025": [_futbol(2, 39, AHORA - timedelta(days=200))],
        "2026": [_futbol(3, 39, AHORA - timedelta(days=10))],
    }
    p = _proveedor(api)
    _encender(db, p, 39, season="2025")
    _correr(db, p)
    ligas = db.execute(
        select(SportsCompetition.season, SportsCompetition.enabled, SportsCompetition.name)
        .where(SportsCompetition.provider == p.name)
        .order_by(SportsCompetition.season)
    ).all()
    assert [tuple(x) for x in ligas] == [("2024", False, "Liga 39"), ("2025", True, "Liga 39"), ("2026", True, "Liga 39")]


def test_el_tiempo_de_la_corrida_tiene_un_maximo_y_no_es_una_pausa(db, monkeypatch: pytest.MonkeyPatch) -> None:
    # Una API lenta no puede tener el candado de la ingesta media hora.
    reloj = [0.0]
    monkeypatch.setattr("app.sports_data.apisports_client.time.monotonic", lambda: reloj[0])
    api = ApiSports()
    _poner_liga(api, 39, 30)
    original = api.handler

    def lenta(request: httpx.Request) -> httpx.Response:
        reloj[0] += 60
        return original(request)

    api.handler = lenta  # type: ignore[method-assign]
    p = _proveedor(api)
    _encender(db, p, 39)
    # Con el tope del dia tambien cerca: lo que corto fue el tiempo, no el tope.
    _correr(db, p, tope=20)
    assert len(api.llamadas) == sh.RUN_SECONDS // 60 == 5
    assert sh.history_state(_carga(db, p, 39), AHORA) == "loading"
    assert _carga(db, p, 39).loaded == 3


# --------------------------------------------------------------------------
# NBA y NBA Cup
# --------------------------------------------------------------------------

CELTICS, HEAT, BULLS = (10, "Boston Celtics", "Celtics"), (11, "Miami Heat", "Heat"), (12, "Chicago Bulls", "Bulls")


def _nba(ref: int, liga: int, dia: datetime, local: tuple, visita: tuple) -> dict[str, Any]:
    cuartos = {"quarter_1": 25, "quarter_2": 25, "quarter_3": 25, "quarter_4": 25, "over_time": None, "total": 100}
    return {
        "id": ref, "date": dia.isoformat(), "status": {"short": "FT"}, "league": {"id": liga, "season": "2026-2027"},
        "teams": {"home": {"id": local[0], "name": local[1]}, "away": {"id": visita[0], "name": visita[1]}},
        "scores": {"home": cuartos, "away": cuartos},
    }  # fmt: skip


class ApiNba:
    """API-NBA simulada con los mismos partidos."""

    def __init__(self, partidos: list[tuple[int, datetime, tuple, tuple]]) -> None:
        self.partidos = partidos
        self.llamadas: list[tuple[str, dict[str, str]]] = []
        self.quedan = 7000
        self.sin_jugadores: set[int] = set()

    def handler(self, request: httpx.Request) -> httpx.Response:
        q = dict(request.url.params)
        self.llamadas.append((request.url.path, q))
        self.quedan -= 1
        if request.url.path == "/games":
            cuerpo: list[Any] = [
                {"id": ref, "stage": 2, "season": 2026, "status": {"short": 3}, "date": {"start": dia.isoformat()},
                 "teams": {"home": {"id": a[0], "name": a[1], "nickname": a[2]}, "visitors": {"id": b[0], "name": b[1], "nickname": b[2]}}}
                for ref, dia, a, b in self.partidos
            ]  # fmt: skip
        else:
            equipo = int(q["team"])
            cuerpo = [
                {"player": {"id": equipo * 100, "firstname": "J", "lastname": str(equipo)}, "team": {"id": equipo},
                 "game": {"id": ref}, "min": "30", "points": 20, "totReb": 5, "assists": 4}
                for ref, _, a, b in self.partidos if equipo in (a[0], b[0]) and equipo not in self.sin_jugadores
            ]  # fmt: skip
        return httpx.Response(
            200, json={"errors": [], "response": cuerpo}, headers={"x-ratelimit-requests-remaining": str(self.quedan)}
        )

    def cliente(self) -> ApiSportsNba:
        return ApiSportsNba("llave", transport=httpx.MockTransport(self.handler), sleep=lambda _: None)


def _basket(api: ApiSports, nombre: str | None = None) -> ApiSportsBasketball:
    p = ApiSportsBasketball("llave", transport=httpx.MockTransport(api.handler), sleep=lambda _: None)
    p.name = nombre or f"t-{uuid.uuid4().hex[:10]}"
    return p


def _correr_nba(db, p: Any, nba: ApiNba, ahora: datetime = AHORA, tope: int = TOPE) -> sh.HistoryReport:
    return sh.load_pending_history(db, p, Sport.basketball, ahora, tope, players=nba.cliente())


def test_encender_la_copa_carga_tambien_la_nba_con_su_detalle_de_jugadores(db) -> None:
    d1, d2 = AHORA - timedelta(days=20), AHORA - timedelta(days=15)
    api = ApiSports()
    api.ligas["12"] = {"2026-2027": [_nba(1, 12, d1, CELTICS, HEAT)]}
    api.ligas["422"] = {"2026-2027": [_nba(2, 422, d2, HEAT, BULLS)]}
    nba = ApiNba([(901, d1, CELTICS, HEAT), (902, d2, HEAT, BULLS)])
    p = _basket(api)
    _encender(db, p, 422, sport="basketball", season="2026-2027")
    _correr_nba(db, p, nba)
    eventos = _guardados(db, p)
    assert [(e.provider_ref, e.players_loaded_at is not None) for e in eventos] == [("2", True), ("1", True)]
    for e in eventos:
        assert db.scalar(select(func.count()).select_from(SportsPlayerStat).where(SportsPlayerStat.event_id == e.id)) == 2
    assert (_carga(db, p, 12).completed_at, _carga(db, p, 422).completed_at) == (AHORA, AHORA)
    assert _gasto(db, "nba") == len(nba.llamadas) and _gasto(db, "basketball") == len(api.llamadas)

    # Los cuartos quedan guardados, y un partido de antes se completa con la lista, sin
    # pedir de nuevo a sus jugadores.
    assert eventos[0].periods_json == {"quarters": [[25, 25]] * 4, "halves": [[50, 50]] * 2}
    for e in eventos:
        e.periods_json, e.stats_version = None, 0
    db.execute(update(SportsHistoryLoad).where(SportsHistoryLoad.provider == p.name).values(completed_at=None))
    db.commit()
    llamadas_nba = len(nba.llamadas)
    _correr_nba(db, p, nba)
    assert all(e.periods_json for e in _guardados(db, p)) and len(nba.llamadas) == llamadas_nba

    # Volver a revisarla no pide el detalle de nadie.
    sh.load_leagues(db, p, Sport.basketball, sh.HISTORY_DAYS, AHORA, players=nba.cliente())
    assert _gasto(db, "nba") == len(nba.llamadas)


def test_el_tope_de_la_api_nba_pausa_la_nba_y_no_las_demas_ligas(db) -> None:
    dia = AHORA - timedelta(days=20)
    api = ApiSports()
    api.ligas["12"] = {"2026-2027": [_nba(1, 12, dia, CELTICS, HEAT)]}
    api.ligas["422"] = {"2026-2027": []}
    api.ligas["120"] = {"2026-2027": [_nba(5, 120, dia, (20, "Baskonia", ""), (21, "Partizan", ""))]}
    nba = ApiNba([(901, dia, CELTICS, HEAT)])
    nba.quedan = sh.DAY_RESERVE + 1
    p = _basket(api)
    _encender(db, p, 12, sport="basketball", season="2026-2027")
    _encender(db, p, 120, sport="basketball", season="2026-2027")
    _correr_nba(db, p, nba)
    assert nba.quedan == sh.DAY_RESERVE
    carga = _carga(db, p, 12)
    assert (carga.loaded, carga.total, sh.history_state(carga, AHORA)) == (0, 1, "paused")
    assert _carga(db, p, 120).completed_at == AHORA


def test_un_partido_que_la_api_nba_no_tiene_no_se_vuelve_a_pedir(db) -> None:
    dia = AHORA - timedelta(days=20)
    api = ApiSports()
    api.ligas["12"] = {"2026-2027": [_nba(1, 12, dia, CELTICS, HEAT)]}  # pretemporada
    api.ligas["422"] = {"2026-2027": []}
    nba = ApiNba([(900, AHORA - timedelta(days=12), HEAT, BULLS)])
    p = _basket(api)
    _encender(db, p, 12, sport="basketball", season="2026-2027")
    _correr_nba(db, p, nba)
    assert len(nba.llamadas) == 1
    carga = _carga(db, p, 12)
    assert (carga.loaded, carga.completed_at) == (1, AHORA)
    sh.load_leagues(db, p, Sport.basketball, sh.HISTORY_DAYS, AHORA, players=nba.cliente())
    assert len(nba.llamadas) == 1

    # Volver a encender la liga si lo pide otra vez: es la forma de repararlo.
    comp = db.execute(select(SportsCompetition).where(SportsCompetition.provider == p.name)).scalars().first()
    sh.reset_history(db, comp)
    db.commit()
    _correr_nba(db, p, nba)
    assert len(nba.llamadas) == 2


def test_con_la_api_nba_agotada_no_se_insiste_en_cada_corrida(db) -> None:
    dia = AHORA - timedelta(days=20)
    api = ApiSports()
    api.ligas["12"] = {"2026-2027": [_nba(1, 12, dia, CELTICS, HEAT)]}
    api.ligas["422"] = {"2026-2027": []}
    nba = ApiNba([(901, dia, CELTICS, HEAT)])
    nba.quedan = 100  # el plan vencio
    p = _basket(api)
    _encender(db, p, 12, sport="basketball", season="2026-2027")
    for n in range(10):
        _correr_nba(db, p, nba, AHORA + timedelta(minutes=15 * n))
    # La primera consulta es la que dice cuantas quedan; despues, ninguna hasta manana.
    assert len(nba.llamadas) == 1
    assert len(api.llamadas) == 4
    _correr_nba(db, p, nba, AHORA + timedelta(days=1))
    assert len(nba.llamadas) == 2


def test_una_temporada_vacia_de_la_api_nba_se_reintenta(db) -> None:
    dia = AHORA - timedelta(days=20)
    api = ApiSports()
    api.ligas["12"] = {"2026-2027": [_nba(1, 12, dia, CELTICS, HEAT)]}
    api.ligas["422"] = {"2026-2027": []}
    partidos = [(901, dia, CELTICS, HEAT)]
    nba = ApiNba([])
    p = _basket(api)
    _encender(db, p, 12, sport="basketball", season="2026-2027")
    assert _correr_nba(db, p, nba).errors == 1
    assert _carga(db, p, 12).completed_at is None
    nba.partidos = partidos
    _correr_nba(db, p, nba, AHORA + timedelta(hours=2))
    assert _carga(db, p, 12).completed_at is not None
    assert _guardados(db, p)[0].players_loaded_at is not None


def test_un_detalle_a_medias_de_la_api_nba_se_reintenta_y_a_la_tercera_se_deja(db) -> None:
    dia = AHORA - timedelta(days=20)
    api = ApiSports()
    api.ligas["12"] = {"2026-2027": [_nba(1, 12, dia, CELTICS, HEAT), _nba(2, 12, dia, BULLS, HEAT)]}
    api.ligas["422"] = {"2026-2027": []}
    nba = ApiNba([(901, dia, CELTICS, HEAT)])
    nba.sin_jugadores = {CELTICS[0]}
    p = _basket(api)
    _encender(db, p, 12, sport="basketball", season="2026-2027")
    assert _correr_nba(db, p, nba).errors == 1
    carga = _carga(db, p, 12)
    # El que la API-NBA no tiene queda respondido; el que llego a medias, no.
    assert (carga.loaded, carga.total, sh.history_state(carga, AHORA)) == (1, 2, "waiting")
    _correr_nba(db, p, nba, AHORA + timedelta(hours=7))
    assert _carga(db, p, 12).completed_at is None
    _correr_nba(db, p, nba, AHORA + timedelta(hours=14))
    carga = _carga(db, p, 12)
    assert (carga.loaded, carga.completed_at) == (2, AHORA + timedelta(hours=14))
    assert all(e.players_loaded_at is None for e in _guardados(db, p))


def test_un_detalle_a_medias_que_despues_llega_completo_se_guarda(db) -> None:
    dia = AHORA - timedelta(days=20)
    api = ApiSports()
    api.ligas["12"] = {"2026-2027": [_nba(1, 12, dia, CELTICS, HEAT)]}
    api.ligas["422"] = {"2026-2027": []}
    nba = ApiNba([(901, dia, CELTICS, HEAT)])
    nba.sin_jugadores = {HEAT[0]}
    p = _basket(api)
    _encender(db, p, 12, sport="basketball", season="2026-2027")
    _correr_nba(db, p, nba)
    nba.sin_jugadores = set()
    assert _correr_nba(db, p, nba, AHORA + timedelta(hours=7)).players == 1
    assert _carga(db, p, 12).completed_at is not None
    assert _guardados(db, p)[0].players_loaded_at is not None
