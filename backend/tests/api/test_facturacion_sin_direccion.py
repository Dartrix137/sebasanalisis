"""Con la emision apagada no se piden la direccion ni la ciudad (decidido por el
usuario el 2026-12-30): la factura lleva la primera ciudad de la lista del pais y una
direccion generica. Al encender la emision se vuelven a pedir."""

import uuid

import pytest
from sqlalchemy import select, text

from app.billing.billing_profile import GENERIC_ADDRESS
from app.core import invoices
from app.core.config import get_settings
from app.models import BillingProfile, Invoice, Payment
from tests.api.conftest import auth
from tests.api.test_billing import _mensual
from tests.api.test_subscriptions import _abrir_pago, _cuenta, _pagos, _suscribir


def _factura(db, pago: Payment) -> Invoice:
    """La factura que nace con el pago aprobado."""
    pago.status = "approved"
    pago.resolved_at = pago.created_at
    factura = invoices.create_pending(db, pago)
    db.commit()
    return factura


def test_se_paga_sin_direccion_y_la_factura_lleva_la_generica(client, db, tipster) -> None:
    token, user_id, _ = _cuenta(client, db, facturacion=False)
    factura = _factura(db, _abrir_pago(client, db, token))
    assert factura.buyer_first_names == "Ana María" and factura.buyer_id_number == "1020304050"
    assert (factura.buyer_country_code, factura.buyer_state_code, factura.buyer_city_code) == ("Co", "91", "91263")
    assert factura.buyer_address == GENERIC_ADDRESS == "Dirección no suministrada"
    # No se le atribuye al cliente: en sus datos sigue sin direccion.
    perfil = db.scalar(select(BillingProfile).where(BillingProfile.user_id == uuid.UUID(user_id)))
    assert (perfil.address, perfil.city_code) == (None, None)


def test_quien_ya_dio_su_direccion_conserva_la_suya(client, db, tipster) -> None:
    token, _, _ = _cuenta(client, db)
    factura = _factura(db, _abrir_pago(client, db, token))
    assert factura.buyer_address and factura.buyer_address != GENERIC_ADDRESS
    assert factura.buyer_city_code != "91263"


def test_sin_identidad_no_se_abre_un_pago(client, db, tipster) -> None:
    token, user_id, _ = _cuenta(client, db, facturacion=False)
    db.execute(text("DELETE FROM billing_profiles WHERE user_id = :id"), {"id": user_id})
    db.commit()
    r = _suscribir(client, token, _mensual(db).id)
    assert r.status_code in (403, 409), r.text
    assert _pagos(db, user_id) == [] and tipster.pedidos == []


def test_con_la_emision_encendida_se_vuelve_a_pedir(client, db, tipster, monkeypatch) -> None:
    assert client.get("/billing/availability").json()["address_required"] is False
    token, user_id, _ = _cuenta(client, db, facturacion=False)
    monkeypatch.setattr(get_settings(), "invoice_issuer", "siigo")
    assert client.get("/billing/availability").json()["address_required"] is True
    r = _suscribir(client, token, _mensual(db).id)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "billing_profile_required"
    assert _pagos(db, user_id) == []


@pytest.mark.parametrize("completa", [False, True])
def test_el_admin_ve_lo_que_va_en_la_factura(client, db, admin_token, completa) -> None:
    _, user_id, _ = _cuenta(client, db, facturacion=completa)
    d = client.get(f"/admin/users/{user_id}", headers=auth(admin_token)).json()
    assert d["billing_profile"]["complete"] is completa
    if completa:
        assert d["generic_address"] is None
    else:
        assert d["generic_address"] == {"city": "El Encanto (Amazonas)", "address": GENERIC_ADDRESS}
