"""Modelo de datos de deportes y el juego `deportes` (Fase 6, tarea 1).

El juego nace en "Proximamente" (decision del usuario del 2026-12-07): los PR
de deportes se despliegan por etapas, pero el cliente solo ve el aviso y el
administrador es el unico que prueba, hasta que el usuario lo pase a `active`.
"""

import uuid
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from tests.api.conftest import auth


def _todos(client: TestClient, url: str, token: str) -> list[dict]:
    """Todas las paginas de una lista de juegos: los otros tests crean decenas."""
    juegos: list[dict] = []
    while True:
        pagina = client.get(
            url, params={"limit": 100, "offset": len(juegos)}, headers=auth(token)
        ).json()["items"]
        if not pagina:
            return juegos
        juegos += pagina


def test_migracion_crea_el_juego_deportes_proximamente(
    client: TestClient, admin_token: str
) -> None:
    juegos = _todos(client, "/admin/games", admin_token)
    deportes = [g for g in juegos if g["slug"] == "deportes"]
    assert len(deportes) == 1
    assert deportes[0]["module"] == "sports"
    assert deportes[0]["status"] == "coming_soon"
    assert deportes[0]["icon"] == "deportes"


def test_un_cliente_ve_deportes_como_proximamente(client: TestClient, user_token: str) -> None:
    menu = _todos(client, "/games", user_token)
    deportes = [g for g in menu if g["slug"] == "deportes"]
    assert [g["status"] for g in deportes] == ["coming_soon"]


def _evento(db) -> tuple[str, str]:
    sufijo = uuid.uuid4().hex[:8]
    comp = db.execute(
        text(
            "INSERT INTO sports_competitions (id, sport, provider, provider_ref, name, country,"
            " season, enabled) VALUES (gen_random_uuid(), 'football', 'fake', :r, 'Liga',"
            " 'CO', '2026', true) RETURNING id"
        ),
        {"r": f"liga-{sufijo}"},
    ).scalar_one()
    equipos = [
        db.execute(
            text(
                "INSERT INTO sports_participants (id, sport, provider, provider_ref, name, kind)"
                " VALUES (gen_random_uuid(), 'football', 'fake', :r, :n, 'team') RETURNING id"
            ),
            {"r": f"{lado}-{sufijo}", "n": lado},
        ).scalar_one()
        for lado in ("local", "visitante")
    ]
    evento = db.execute(
        text(
            "INSERT INTO sports_events (id, competition_id, provider_ref, starts_at, status,"
            " home_id, away_id) VALUES (gen_random_uuid(), :c, :r, now(), 'scheduled', :h, :a)"
            " RETURNING id"
        ),
        {"c": comp, "r": f"partido-{sufijo}", "h": equipos[0], "a": equipos[1]},
    ).scalar_one()
    db.commit()
    return str(evento), str(equipos[0])


def test_una_estadistica_por_partido_lado_periodo_y_dato(db) -> None:
    evento, local = _evento(db)
    fila = (
        "INSERT INTO sports_event_stats (id, event_id, participant_id, period, stat, value)"
        " VALUES (gen_random_uuid(), :e, :p, 'first_half', 'fouls', 7)"
    )
    db.execute(text(fila), {"e": evento, "p": local})
    db.commit()
    with pytest.raises(IntegrityError):
        db.execute(text(fila), {"e": evento, "p": local})
        db.commit()
    db.rollback()


def test_las_cuotas_se_guardan_como_decimal(db) -> None:
    evento, _ = _evento(db)
    db.execute(
        text(
            "INSERT INTO sports_odds (id, event_id, market_key, period, line, selection,"
            " bookmaker, odds, captured_at) VALUES (gen_random_uuid(), :e, 'football.corners',"
            " 'full', 9.5, 'over', 'casa', 1.855, :t)"
        ),
        {"e": evento, "t": datetime.now(UTC)},
    )
    db.commit()
    odds, line = db.execute(
        text("SELECT odds, line FROM sports_odds WHERE event_id = :e"), {"e": evento}
    ).one()
    assert (odds, line) == (Decimal("1.855"), Decimal("9.5"))


def test_el_estado_de_un_partido_es_uno_de_los_conocidos(db) -> None:
    evento, _ = _evento(db)
    with pytest.raises(IntegrityError):
        db.execute(
            text("UPDATE sports_events SET status = 'jugandose' WHERE id = :e"), {"e": evento}
        )
        db.commit()
    db.rollback()


def test_el_numero_de_set_va_con_el_periodo_set(db) -> None:
    """El ganador de un set necesita saber de que set: sin el no se liquida."""
    evento, _ = _evento(db)
    fila = (
        "INSERT INTO sports_odds (id, event_id, market_key, period, set_number, selection,"
        " bookmaker, odds, captured_at) VALUES (gen_random_uuid(), :e, 'tennis.set_winner',"
        " :p, :n, 'home', 'casa', 1.9, now())"
    )
    db.execute(text(fila), {"e": evento, "p": "set", "n": 2})
    db.commit()
    for periodo, numero in (("set", None), ("full", 1), ("set", 6)):
        with pytest.raises(IntegrityError):
            db.execute(text(fila), {"e": evento, "p": periodo, "n": numero})
            db.commit()
        db.rollback()


def test_un_partido_puede_quedar_suspendido(db) -> None:
    evento, _ = _evento(db)
    db.execute(text("UPDATE sports_events SET status = 'suspended' WHERE id = :e"), {"e": evento})
    db.commit()
