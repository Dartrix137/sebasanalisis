"""Los datos del cliente al registrarse (requerimientos del cliente, punto 1;
pedido por el usuario el 2026-12-18): nombres, documento y pais obligatorios,
pedidos tambien a las cuentas anteriores antes de entrar a un juego, y a la
vista del administrador para facturar a mano.

Todos los datos son inventados.
"""

import uuid

from sqlalchemy import text

from tests.api.conftest import IDENTITY, auth, consent_fields


def _email() -> str:
    return f"ident-{uuid.uuid4().hex[:12]}@ejemplo.com"


def _registro(client, **cambios) -> object:
    """Un registro real (sin el atajo del conftest), con cambios en el cuerpo."""
    body = {"email": _email(), "password": "clave-segura-123", **consent_fields(client)}
    body.update(cambios)
    return client.request("POST", "/auth/register", json=body)


def test_el_registro_guarda_la_identidad_sin_direccion(client) -> None:
    r = _registro(client, first_names="  Luis  Fernando ", id_number="98.765.432")
    assert r.status_code == 201, r.text
    token = r.json()["access_token"]
    datos = client.get("/billing/profile", headers=auth(token)).json()
    assert (datos["first_names"], datos["last_names"]) == ("Luis Fernando", "Gómez")
    assert (datos["id_type"], datos["id_number"], datos["country"]) == ("13", "98765432", "Colombia")
    assert datos["complete"] is False and datos["address"] is None
    # Sin nombre visible, la cuenta toma los nombres.
    assert r.json()["user"]["display_name"] == "Luis Fernando"


def test_el_registro_sin_identidad_se_rechaza_campo_por_campo(client, db) -> None:
    email = _email()
    vacios = {k: "" for k in IDENTITY}
    r = _registro(client, email=email, **vacios)
    assert r.status_code == 422
    detalle = r.json()["detail"]
    assert detalle["code"] == "invalid_billing_profile"
    assert {e["field"] for e in detalle["errors"]} >= {"first_names", "last_names", "country_code"}
    # No se creo la cuenta.
    assert db.execute(text("SELECT 1 FROM users WHERE email = :e"), {"e": email}).first() is None


def test_un_documento_que_no_es_del_pais_se_rechaza(client) -> None:
    r = _registro(client, country_code="Es", id_type="13")
    assert r.status_code == 422
    assert {e["field"] for e in r.json()["detail"]["errors"]} == {"id_type"}


def test_la_lista_de_paises_es_publica(client) -> None:
    r = client.get("/billing/places/countries")
    assert r.status_code == 200 and r.json()[0]["code"] == "Co"


def _cuenta_anterior(client, db) -> tuple[str, str]:
    """Una cuenta con acceso y sin identidad, como las de antes del 2026-12-18."""
    r = client.post("/auth/register", json={"email": _email(), "password": "clave-segura-123"})
    token, user_id = r.json()["access_token"], r.json()["user"]["id"]
    db.execute(text("DELETE FROM billing_profiles WHERE user_id = :u"), {"u": user_id})
    db.commit()
    return token, user_id


def test_una_cuenta_anterior_da_su_identidad_antes_de_entrar(client, db) -> None:
    token, _ = _cuenta_anterior(client, db)
    r = client.get("/sessions", headers=auth(token))
    assert r.status_code == 403 and r.json()["detail"]["code"] == "consent_required"
    assert client.get("/legal/pending", headers=auth(token)).json()["identity_required"] is True

    malos = {**IDENTITY, "id_number": "12"}
    r = client.put("/billing/profile/identity", json=malos, headers=auth(token))
    assert r.status_code == 422 and r.json()["detail"]["errors"][0]["field"] == "id_number"
    assert client.get("/sessions", headers=auth(token)).status_code == 403

    r = client.put("/billing/profile/identity", json=IDENTITY, headers=auth(token))
    assert r.status_code == 200, r.text
    assert r.json()["complete"] is False
    assert client.get("/legal/pending", headers=auth(token)).json()["identity_required"] is False
    assert client.get("/sessions", headers=auth(token)).status_code == 200


def test_a_un_administrador_no_se_le_pide_la_identidad(client, db, admin_token) -> None:
    yo = client.get("/auth/me", headers=auth(admin_token)).json()
    db.execute(text("DELETE FROM billing_profiles WHERE user_id = :u"), {"u": yo["id"]})
    db.commit()
    assert client.get("/legal/pending", headers=auth(admin_token)).json()["identity_required"] is False
    assert client.get("/auth/me", headers=auth(admin_token)).json()["access"]["granted"] is True


def test_cambiar_la_identidad_conserva_la_direccion_salvo_si_cambia_el_pais(client, db) -> None:
    token = client.post(
        "/auth/register", json={"email": _email(), "password": "clave-segura-123"}
    ).json()["access_token"]
    completos = {**IDENTITY, "address": "Cra. 10 # 15-20", "state_code": "11", "city_code": "11001"}
    assert client.put("/billing/profile", json=completos, headers=auth(token)).status_code == 200

    r = client.put(
        "/billing/profile/identity", json={**IDENTITY, "last_names": "Gómez Ruiz"},
        headers=auth(token),
    )
    assert r.json()["complete"] is True and r.json()["address"] == "Cra. 10 # 15-20"

    r = client.put(
        "/billing/profile/identity",
        json={**IDENTITY, "country_code": "Es", "id_type": "41", "id_number": "PA123456"},
        headers=auth(token),
    )
    assert r.json()["complete"] is False
    assert (r.json()["address"], r.json()["city_code"]) == (None, None)


def test_el_admin_ve_los_datos_del_cliente(client, db, admin_token) -> None:
    r = client.post("/auth/register", json={"email": _email(), "password": "clave-segura-123"})
    user_id = r.json()["user"]["id"]
    detalle = client.get(f"/admin/users/{user_id}", headers=auth(admin_token)).json()
    datos = detalle["billing_profile"]
    assert (datos["first_names"], datos["last_names"]) == ("Ana María", "Gómez")
    assert (datos["id_type_name"], datos["id_number"]) == ("Cédula de ciudadanía", "1020304050")
    assert datos["country"] == "Colombia" and datos["complete"] is False

    db.execute(text("DELETE FROM billing_profiles WHERE user_id = :u"), {"u": user_id})
    db.commit()
    detalle = client.get(f"/admin/users/{user_id}", headers=auth(admin_token)).json()
    assert detalle["billing_profile"] is None
