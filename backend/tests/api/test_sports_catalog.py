"""Las ligas de fabrica entran encendidas, salvo las que apago un administrador (2026-12-23)."""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Iterator

import pytest
from sqlalchemy import Engine, create_engine, delete, select, text

from app.core.sports_catalog import PROVIDER, load_order
from app.core.sports_ingest import sync_competitions
from app.engine.sports.markets import Sport
from app.models import AdminAuditLog, SportsCompetition
from app.sports_data.base import CompetitionData
from app.sports_data.fake import FakeSportsProvider

ANTES = "a7d2f9c4b586"
DESPUES = "b8e3a5d1c697"
REFS = ("42", "9999")


@pytest.fixture
def proveedor(db) -> Iterator[FakeSportsProvider]:
    """El catalogo es de api-sports: el proveedor simulado lleva su nombre."""

    def limpiar() -> None:
        ligas = select(SportsCompetition.id).where(
            SportsCompetition.provider == PROVIDER, SportsCompetition.provider_ref.in_(REFS)
        )
        ids = [str(i) for i in db.execute(ligas).scalars()]
        db.execute(delete(AdminAuditLog).where(AdminAuditLog.target_id.in_(ids)))
        db.execute(delete(SportsCompetition).where(SportsCompetition.id.in_(ligas)))
        db.commit()

    limpiar()
    p = FakeSportsProvider()
    p.name = PROVIDER
    yield p
    db.rollback()
    limpiar()


def _sincronizar(db, p: FakeSportsProvider, ref: str, temporada: str, sport: Sport = Sport.football) -> bool:
    p.competitions_data[sport] = [CompetitionData(sport, ref, "Liga", "X", temporada)]
    sync_competitions(db, p, sport)
    return db.execute(
        select(SportsCompetition.enabled).where(
            SportsCompetition.provider == p.name, SportsCompetition.provider_ref == ref,
            SportsCompetition.season == temporada, SportsCompetition.sport == sport.value,
        )
    ).scalar_one()  # fmt: skip


def _anotar(db, encendida: bool) -> None:
    comp = db.execute(
        select(SportsCompetition).where(SportsCompetition.provider == PROVIDER, SportsCompetition.provider_ref == "42")
    ).scalars().first()  # fmt: skip
    comp.enabled = encendida
    db.add(AdminAuditLog(
        admin_email="a@ejemplo.com", action="sports.competition.update", target_type="sports_competition",
        target_id=str(comp.id), before={"enabled": not encendida}, after={"enabled": encendida}, reason="x",
    ))  # fmt: skip
    db.commit()


def test_una_del_catalogo_entra_encendida_y_las_demas_no(db, proveedor) -> None:
    assert _sincronizar(db, proveedor, "42", "2026") is True
    assert _sincronizar(db, proveedor, "9999", "2026") is False


def test_el_numero_es_del_deporte(db, proveedor) -> None:
    # La 42 es la League Two en futbol; en baloncesto es otra liga.
    assert _sincronizar(db, proveedor, "42", "2026", Sport.basketball) is False


def test_la_temporada_nueva_de_una_que_apago_el_administrador_entra_apagada(db, proveedor) -> None:
    assert _sincronizar(db, proveedor, "42", "2026") is True
    _anotar(db, encendida=False)
    assert _sincronizar(db, proveedor, "42", "2027") is False


def test_el_orden_de_carga(db) -> None:
    assert load_order("football", "39") < load_order("football", "42") < load_order("football", "240")
    # Una que el administrador eligio fuera del catalogo no espera a las demas.
    assert load_order("football", "9999") < load_order("football", "39")


def _alembic(url: str, *args: str) -> None:
    r = subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        env={**os.environ, "DATABASE_URL": url}, capture_output=True, text=True, errors="replace",
    )  # fmt: skip
    assert r.returncode == 0, r.stderr[-2000:]


@pytest.fixture
def base(test_database: str) -> Iterator[tuple[str, Engine]]:
    servidor, nombre = test_database.rsplit("/", 1)
    nombre += "_ligas"
    admin = create_engine(f"{servidor}/postgres", isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(text(f'DROP DATABASE IF EXISTS "{nombre}" WITH (FORCE)'))
        c.execute(text(f'CREATE DATABASE "{nombre}"'))
    engine = create_engine(f"{servidor}/{nombre}")
    yield f"{servidor}/{nombre}", engine
    engine.dispose()
    with admin.connect() as c:
        c.execute(text(f'DROP DATABASE "{nombre}" WITH (FORCE)'))
    admin.dispose()


def test_la_migracion_enciende_y_se_deshace(base: tuple[str, Engine]) -> None:
    url, engine = base
    _alembic(url, "upgrade", ANTES)
    filas = [
        # deporte, proveedor, numero, temporada, encendida
        ("football", "apisports", "39", "2025", False),  # del historial: se queda apagada
        ("football", "apisports", "39", "2026", False),
        ("football", "apisports", "140", "2026", True),  # ya la habia encendido el administrador
        ("football", "apisports", "135", "2026", False),  # la apago el administrador
        ("football", "apisports", "9999", "2026", False),
        ("football", "otro", "39", "2026", False),
        ("basketball", "apisports", "12", "2026-2027", False),
        ("basketball", "apisports", "39", "2026", False),  # el 39 es de futbol
    ]
    with engine.begin() as c:
        for s, p, r, t, e in filas:
            c.execute(text(
                "INSERT INTO sports_competitions (id, sport, provider, provider_ref, name, season, enabled)"
                " VALUES (gen_random_uuid(), :s, :p, :r, 'L', :t, :e)"
            ), {"s": s, "p": p, "r": r, "t": t, "e": e})  # fmt: skip
        for valor, hace in (("true", "2 days"), ("false", "1 day")):
            c.execute(text(
                "INSERT INTO admin_audit_log (id, admin_email, action, target_type, target_id, after, created_at)"
                " SELECT gen_random_uuid(), 'a@ejemplo.com', 'sports.competition.update', 'sports_competition',"
                " id::text, jsonb_build_object('enabled', CAST(:v AS boolean)), now() - CAST(:h AS interval)"
                " FROM sports_competitions WHERE provider_ref = '135'"
            ), {"v": valor, "h": hace})  # fmt: skip
        c.execute(text(
            "INSERT INTO sports_history_loads (id, sport, provider, provider_ref, loaded, total, completed_at)"
            " SELECT gen_random_uuid(), 'football', 'apisports', r, 5, 5, now() FROM unnest(ARRAY['39', '140']) r"
        ))  # fmt: skip

    def encendidas() -> set[tuple[str, str, str, str]]:
        with engine.connect() as c:
            return {tuple(r) for r in c.execute(text(
                "SELECT sport, provider, provider_ref, season FROM sports_competitions WHERE enabled"
            ))}  # fmt: skip

    ya = {("football", "apisports", "140", "2026")}
    todas = ya | {("football", "apisports", "39", "2026"), ("basketball", "apisports", "12", "2026-2027")}
    _alembic(url, "upgrade", DESPUES)
    assert encendidas() == todas
    with engine.connect() as c:
        cargas = {r[0]: r[1] for r in c.execute(text("SELECT provider_ref, total FROM sports_history_loads"))}
    assert cargas == {"39": None, "140": 5}  # solo la recien encendida revisa su historial
    _alembic(url, "downgrade", ANTES)
    assert encendidas() == ya
    _alembic(url, "upgrade", DESPUES)
    assert encendidas() == todas
