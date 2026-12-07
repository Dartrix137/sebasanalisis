"""Las mesas de un usuario vistas por el administrador.

Nacio del caso del 2026-12-07: dos usuarios veian siempre "No apostar" y para
saber por que hubo que consultar la base a mano (abrian mesas nuevas solo con la
carga inicial y repetian la misma lista). Estas rutas son de solo lectura.

Las mesas se insertan directamente en la base, como en `test_sessions.py`: lo
que se prueba aqui es lo que el admin ve de ellas, no como se crean.
"""

import uuid

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from tests.api.conftest import auth


def _mesa(
    db_url: str,
    email: str,
    variant_id: str,
    numeros: list[str],
    source: str = "initial_batch",
    decisiones: list[tuple[str, float]] | None = None,
) -> str:
    """Inserta una mesa con sus giros (`spin_index` 1..n) y una fila de
    `statistical_suggestions` por decision, colgada del ultimo giro."""
    session_id = str(uuid.uuid4())
    engine = create_engine(db_url)
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO game_sessions (id, user_id, game_variant_id, name, status,"
                " window_size, bankroll_start, bankroll_current, base_bet, table_limit,"
                " stage_martingale, stage_two_sector, started_at)"
                " SELECT :sid, u.id, :vid, 'Mesa', 'active', 50, 100000, 100000, 1000, 500000,"
                " 0, 0, now() FROM users u WHERE u.email = :email"
            ),
            {"sid": session_id, "vid": variant_id, "email": email},
        )
        ultimo: str | None = None
        for i, valor in enumerate(numeros, start=1):
            ultimo = str(uuid.uuid4())
            conn.execute(
                text(
                    "INSERT INTO spins (id, session_id, spin_index, result_value, source)"
                    " VALUES (:id, :sid, :i, :v, :src)"
                ),
                {"id": ultimo, "sid": session_id, "i": i, "v": valor, "src": source},
            )
        # Cada decision un milisegundo despues de la anterior: en una misma
        # transaccion now() no avanza.
        for orden, (decision, score) in enumerate(decisiones or []):
            conn.execute(
                text(
                    "INSERT INTO statistical_suggestions (id, session_id, spin_id, decision,"
                    " market_key, category, option_label, signal_score, signal_band,"
                    " theoretical_probability, observed_frequency_shrunk, deviation,"
                    " observed_ci_low, observed_ci_high, ev, stake_cents, currency, outcome,"
                    " window_size_used, created_at)"
                    " VALUES (:id, :sid, :spin, :d, 'x:a', 'x', 'A', :score, :band,"
                    " 0.5, 0.6, 0.1, 0.4, 0.8, 0.02, NULL, 'COP', 'PENDING', 50,"
                    " now() + :orden * interval '1 millisecond')"
                ),
                {
                    "id": str(uuid.uuid4()),
                    "sid": session_id,
                    "spin": ultimo,
                    "d": decision,
                    "score": score,
                    "band": "medium" if decision == "RECOMMEND" else "none",
                    "orden": orden,
                },
            )
    engine.dispose()
    return session_id


def _desligar_recomendaciones(db_url: str, session_id: str) -> None:
    """Lo que deja el `SET NULL` cuando se borra el giro de una recomendacion."""
    engine = create_engine(db_url)
    with engine.begin() as conn:
        conn.execute(
            text("UPDATE statistical_suggestions SET spin_id = NULL WHERE session_id = :sid"),
            {"sid": session_id},
        )
    engine.dispose()


# ---------- Lista de mesas de un usuario ----------


def test_lista_las_mesas_con_sus_conteos(
    client: TestClient, admin_token: str, test_database: str, owner: dict, variant_id: str
) -> None:
    a = _mesa(
        test_database,
        owner["email"],
        variant_id,
        ["1", "2", "1"],
        decisiones=[("RECOMMEND", 62.0), ("NO_BET", 20.0)],
    )
    b = _mesa(test_database, owner["email"], variant_id, [])
    r = client.get(f"/admin/users/{owner['id']}/sessions", headers=auth(admin_token))
    assert r.status_code == 200
    body = r.json()
    assert body["total"] == 2
    assert [m["id"] for m in body["items"]] == [b, a]  # la mas nueva primero
    ma = body["items"][1]
    assert (ma["spins_count"], ma["initial_batch_count"]) == (3, 3)
    assert (ma["recommendations"], ma["no_bets"], ma["max_signal_score"]) == (1, 1, 62.0)
    assert ma["last_spin_at"] is not None
    assert ma["variant_name"] == "v1"
    mb = body["items"][0]
    assert (mb["spins_count"], mb["last_spin_at"], mb["max_signal_score"]) == (0, None, None)
    assert (mb["recommendations"], mb["no_bets"], mb["repeated_initial_batch"]) == (0, 0, False)


def test_cuenta_la_carga_inicial_aparte_de_los_giros_a_mano(
    client: TestClient, admin_token: str, test_database: str, owner: dict, variant_id: str
) -> None:
    _mesa(test_database, owner["email"], variant_id, ["1", "2"], source="manual")
    m = client.get(
        f"/admin/users/{owner['id']}/sessions", headers=auth(admin_token)
    ).json()["items"][0]
    assert (m["spins_count"], m["initial_batch_count"]) == (2, 0)
    assert m["repeated_initial_batch"] is False


def test_marca_la_carga_inicial_repetida(
    client: TestClient, admin_token: str, test_database: str, owner: dict, variant_id: str
) -> None:
    _mesa(test_database, owner["email"], variant_id, ["1", "2", "2"])
    _mesa(test_database, owner["email"], variant_id, ["1", "2", "2"])
    _mesa(test_database, owner["email"], variant_id, ["2", "2", "1"])
    items = client.get(
        f"/admin/users/{owner['id']}/sessions", headers=auth(admin_token)
    ).json()["items"]
    assert sorted(m["repeated_initial_batch"] for m in items) == [False, True, True]


def test_la_carga_repetida_de_otro_usuario_no_cuenta(
    client: TestClient,
    admin_token: str,
    test_database: str,
    owner: dict,
    variant_id: str,
    user_token: str,
) -> None:
    otro = client.get("/auth/me", headers=auth(user_token)).json()["email"]
    _mesa(test_database, owner["email"], variant_id, ["1", "2", "1", "1"])
    _mesa(test_database, otro, variant_id, ["1", "2", "1", "1"])
    items = client.get(
        f"/admin/users/{owner['id']}/sessions", headers=auth(admin_token)
    ).json()["items"]
    assert [m["repeated_initial_batch"] for m in items] == [False]


def test_trae_como_maximo_50_mesas_y_el_total(
    client: TestClient, admin_token: str, test_database: str, owner: dict, variant_id: str
) -> None:
    for _ in range(52):
        _mesa(test_database, owner["email"], variant_id, ["1"])
    body = client.get(f"/admin/users/{owner['id']}/sessions", headers=auth(admin_token)).json()
    assert (len(body["items"]), body["total"]) == (50, 52)
    # La carga repetida se cuenta sobre todas las mesas, no solo las 50 que vuelven.
    assert all(m["repeated_initial_batch"] for m in body["items"])


def test_cuenta_inexistente_da_404(client: TestClient, admin_token: str) -> None:
    r = client.get(f"/admin/users/{uuid.uuid4()}/sessions", headers=auth(admin_token))
    assert r.status_code == 404


def test_muestra_la_variante_aunque_este_inactiva(
    client: TestClient, admin_token: str, test_database: str, owner: dict, variant_id: str
) -> None:
    _mesa(test_database, owner["email"], variant_id, ["1"])
    engine = create_engine(test_database)
    with engine.begin() as conn:
        conn.execute(
            text("UPDATE game_variants SET active = false WHERE id = :v"), {"v": variant_id}
        )
    engine.dispose()
    items = client.get(
        f"/admin/users/{owner['id']}/sessions", headers=auth(admin_token)
    ).json()["items"]
    assert [m["variant_name"] for m in items] == ["v1"]
    assert items[0]["game_slug"].startswith("tipo-")


# ---------- Detalle de una mesa, numero por numero ----------


def test_detalle_pone_cada_respuesta_bajo_su_numero(
    client: TestClient, admin_token: str, test_database: str, owner: dict, variant_id: str
) -> None:
    sid = _mesa(
        test_database, owner["email"], variant_id, ["1", "2"], decisiones=[("NO_BET", 25.2)]
    )
    r = client.get(f"/admin/sessions/{sid}", headers=auth(admin_token))
    assert r.status_code == 200
    d = r.json()
    assert [s["result_value"] for s in d["spins"]] == ["1", "2"]
    assert [s["spin_index"] for s in d["spins"]] == [1, 2]
    assert d["spins"][0]["recommendation"] is None
    assert d["spins"][1]["recommendation"]["decision"] == "NO_BET"
    assert d["spins"][1]["recommendation"]["signal_score"] == 25.2
    assert d["spins"][1]["recommendation"]["outcome"] == "PENDING"
    assert d["user_email"] == owner["email"]
    assert d["session"]["id"] == sid
    assert (d["session"]["spins_count"], d["session"]["no_bets"]) == (2, 1)
    assert d["weak_threshold"] <= d["recommendation_threshold"]


def test_detalle_toma_la_recomendacion_mas_reciente_del_giro(
    client: TestClient, admin_token: str, test_database: str, owner: dict, variant_id: str
) -> None:
    sid = _mesa(
        test_database,
        owner["email"],
        variant_id,
        ["1"],
        decisiones=[("NO_BET", 10.0), ("RECOMMEND", 55.0)],
    )
    d = client.get(f"/admin/sessions/{sid}", headers=auth(admin_token)).json()
    assert d["spins"][0]["recommendation"]["decision"] == "RECOMMEND"


def test_mesa_sin_numeros_trae_lista_vacia(
    client: TestClient, admin_token: str, test_database: str, owner: dict, variant_id: str
) -> None:
    sid = _mesa(test_database, owner["email"], variant_id, [])
    d = client.get(f"/admin/sessions/{sid}", headers=auth(admin_token)).json()
    assert d["spins"] == []
    assert d["session"]["spins_count"] == 0


def test_recomendacion_sin_giro_no_se_pinta(
    client: TestClient, admin_token: str, test_database: str, owner: dict, variant_id: str
) -> None:
    # Una fila con spin_id null (su giro se borro, SET NULL) no aparece en ningun numero.
    sid = _mesa(
        test_database, owner["email"], variant_id, ["1"], decisiones=[("RECOMMEND", 70.0)]
    )
    _desligar_recomendaciones(test_database, sid)
    d = client.get(f"/admin/sessions/{sid}", headers=auth(admin_token)).json()
    assert d["spins"][0]["recommendation"] is None


def test_mesa_inexistente_da_404(client: TestClient, admin_token: str) -> None:
    assert client.get(f"/admin/sessions/{uuid.uuid4()}", headers=auth(admin_token)).status_code == 404


def test_los_conteos_solo_recorren_las_mesas_pedidas() -> None:
    """Las subconsultas de giros y recomendaciones se acotan a las mesas de la
    cuenta: sin el filtro, Postgres agrega las tablas enteras de todos los
    usuarios en cada llamada (revision del 2026-12-07)."""
    from sqlalchemy.dialects import postgresql

    from app.api.v1.admin_sessions import _summaries
    from app.models import GameSession

    sql = str(
        _summaries(GameSession.user_id == uuid.uuid4()).compile(dialect=postgresql.dialect())
    )
    for tabla in ("spins", "statistical_suggestions"):
        desde = sql.index(f"FROM {tabla}")
        hasta = sql.index("GROUP BY", desde)
        assert f"{tabla}.session_id IN" in sql[desde:hasta], tabla
