"""El backfill de las etapas conserva el saldo de lo que ya habia (2026-12-22).

Corre las migraciones en su propia base desechable, con datos del esquema de
antes, en las dos direcciones.
"""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Iterator

import pytest
from sqlalchemy import Engine, create_engine, text

ANTES = "a7d2e4c9b310"
DESPUES = "d1f6b3c8e495"

_SALDOS = """
SELECT s.simulated, s.number, s.initial_cents,
       (s.initial_cents
        + coalesce((SELECT sum(profit_cents) FROM sports_bets WHERE stage_id = s.id), 0)
        + coalesce((SELECT sum(profit_cents) FROM sports_parlays WHERE stage_id = s.id), 0))::bigint,
       (SELECT count(*) FROM sports_bets WHERE stage_id = s.id)
       + (SELECT count(*) FROM sports_parlays WHERE stage_id = s.id)
FROM sports_bankroll_stages s ORDER BY s.simulated
"""


def _alembic(url: str, *args: str) -> None:
    r = subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        env={**os.environ, "DATABASE_URL": url}, capture_output=True, text=True, errors="replace",
    )  # fmt: skip
    assert r.returncode == 0, r.stderr[-2000:]


@pytest.fixture
def base(test_database: str) -> Iterator[tuple[str, Engine]]:
    servidor, nombre = test_database.rsplit("/", 1)
    nombre += "_etapas"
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


def _sembrar(engine: Engine) -> None:
    """Una cuenta con 10.000: real, −2.000 y +1.000 (combinada); simulada, +500 y una pendiente."""
    with engine.begin() as c:
        uid = c.scalar(text(
            "INSERT INTO users (id, email, password_hash, email_verified, access_type, role)"
            " VALUES (gen_random_uuid(), 'x@ejemplo.com', 'x', false, 'none', 'user') RETURNING id"
        ))  # fmt: skip
        c.execute(text(
            "INSERT INTO sports_bankrolls (user_id, currency, initial_cents, stake_mode, stake_value)"
            " VALUES (:u, 'COP', 10000, 'fixed', 1000)"
        ), {"u": uid})  # fmt: skip
        liga = c.scalar(text(
            "INSERT INTO sports_competitions (id, sport, provider, provider_ref, name, season)"
            " VALUES (gen_random_uuid(), 'football', 'f', '1', 'L', '2026') RETURNING id"
        ))  # fmt: skip
        a, b = (
            c.scalar(text(
                "INSERT INTO sports_participants (id, sport, provider, provider_ref, name, kind)"
                " VALUES (gen_random_uuid(), 'football', 'f', :r, :r, 'team') RETURNING id"
            ), {"r": r})  # fmt: skip
            for r in "ab"
        )
        partido = c.scalar(text(
            "INSERT INTO sports_events (id, competition_id, provider_ref, starts_at, status, home_id, away_id)"
            " VALUES (gen_random_uuid(), :c, '1', now(), 'scheduled', :a, :b) RETURNING id"
        ), {"c": liga, "a": a, "b": b})  # fmt: skip
        for simulada, estado, ganancia in ((False, "lost", -2000), (True, "won", 500), (True, "pending", None)):
            c.execute(text(
                "INSERT INTO sports_bets (id, user_id, event_id, market_key, period, selection, odds,"
                " stake_cents, currency, simulated, status, profit_cents, settled_at)"
                " VALUES (gen_random_uuid(), :u, :e, 'football.1x2', 'full', 'home', 2, 2000, 'COP', :s, :st, :p,"
                " CASE WHEN CAST(:p AS bigint) IS NULL THEN NULL ELSE now() END)"
            ), {"u": uid, "e": partido, "s": simulada, "st": estado, "p": ganancia})  # fmt: skip
        c.execute(text(
            "INSERT INTO sports_parlays (id, user_id, total_odds, effective_odds, stake_cents, currency, status,"
            " profit_cents, settled_at) VALUES (gen_random_uuid(), :u, 2, 2, 1000, 'COP', 'won', 1000, now())"
        ), {"u": uid})  # fmt: skip


def test_el_backfill_conserva_el_saldo_de_las_dos_cuentas(base: tuple[str, Engine]) -> None:
    url, engine = base

    def filas(q: str) -> list[tuple]:
        with engine.connect() as c:
            return [tuple(r) for r in c.execute(text(q))]

    _alembic(url, "upgrade", ANTES)
    _sembrar(engine)
    esperado = [(False, 1, 10_000, 9_000, 2), (True, 1, 10_000, 10_500, 2)]
    _alembic(url, "upgrade", DESPUES)
    assert filas(_SALDOS) == esperado
    _alembic(url, "downgrade", ANTES)
    assert filas("SELECT initial_cents FROM sports_bankrolls") == [(10_000,)]
    _alembic(url, "upgrade", DESPUES)
    assert filas(_SALDOS) == esperado
