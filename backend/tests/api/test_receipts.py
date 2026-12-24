"""La constancia del recibo: "Hemos enviado el comprobante" solo si salio
(correcciones del cliente, 15; `core/receipts.py`)."""

from datetime import timedelta

from app.core.email import EmailMessage, FakeEmailSender, get_email_sender
from app.core.receipts import send_payment_email
from app.main import app
from tests.api.conftest import auth
from tests.api.test_renewals import _correr, _suscriptor_automatico
from tests.api.test_subscriptions import _abrir_pago, _aprobar, _cuenta, _pagos

DIA = timedelta(days=1)


class _CorreoCaido:
    def send(self, message: EmailMessage) -> None:
        raise ConnectionError("sin correo")


def _pago(client, token: str, payment_id) -> dict:
    r = client.get(f"/billing/payments/{payment_id}", headers=auth(token))
    assert r.status_code == 200, r.text
    return r.json()


def test_al_aprobarse_el_pago_queda_anotado_que_el_recibo_salio(client, db, tipster, outbox) -> None:
    token, user_id, correo = _cuenta(client, db)
    pago = _abrir_pago(client, db, token)
    assert _pago(client, token, pago.id)["receipt_sent_at"] is None

    _aprobar(client, tipster, pago)

    assert "Recibo de tu pago en Sebasanálisis" in [m.subject for m in outbox if m.to == correo]
    data = _pago(client, token, pago.id)
    assert data["status"] == "approved"
    assert data["receipt_sent_at"] is not None


def test_si_el_recibo_no_sale_no_se_anota_y_el_pago_queda_aprobado(client, db, tipster) -> None:
    token, _, _ = _cuenta(client, db)
    pago = _abrir_pago(client, db, token)
    app.dependency_overrides[get_email_sender] = _CorreoCaido
    try:
        _aprobar(client, tipster, pago)
    finally:
        app.dependency_overrides.pop(get_email_sender, None)
    data = _pago(client, token, pago.id)
    assert (data["status"], data["receipt_sent_at"]) == ("approved", None)


def test_el_recibo_de_una_renovacion_tambien_queda_anotado(client, db, pasarela) -> None:
    """Lo que hace `scripts/run_renewals.py` con los correos de la corrida."""
    _, user_id, _, suscripcion = _suscriptor_automatico(client, db, pasarela)
    vence = suscripcion.current_period_end
    _correr(db, pasarela, vence - 4 * DIA)
    reporte = _correr(db, pasarela, vence - 2 * DIA)
    assert reporte.approved == 1
    [renovacion] = [p for p in _pagos(db, user_id) if p.kind == "renewal"]
    assert renovacion.receipt_sent_at is None

    for message in reporte.emails:
        send_payment_email(db.get_bind(), FakeEmailSender(), message)
    db.refresh(renovacion)
    assert renovacion.receipt_sent_at is not None
