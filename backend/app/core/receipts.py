"""El envio del recibo de un pago, con constancia (correcciones del cliente, 15).

La pantalla del resultado del pago dice "Hemos enviado el comprobante a tu
correo" solo si `payments.receipt_sent_at` esta anotado, y aqui se anota solo
cuando el servidor de correo acepto el recibo. Los demas correos de cobro pasan
por la misma funcion y no anotan nada.
"""

import logging
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import update
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.orm import sessionmaker

from app.core.email import EmailMessage, EmailSender, ReceiptEmail, send_safely
from app.models import Payment

logger = logging.getLogger(__name__)


def send_payment_email(
    bind: Engine | Connection, sender: EmailSender, message: EmailMessage
) -> None:
    """Envia un correo de cobro y, si es un recibo que salio, lo anota con su
    propia sesion. Nunca lanza: va en segundo plano o al final del job."""
    if not send_safely(sender, message) or not isinstance(message, ReceiptEmail):
        return
    try:
        with sessionmaker(bind=bind, future=True)() as db:
            db.execute(
                update(Payment)
                .where(Payment.id == UUID(message.payment_id))
                .values(receipt_sent_at=datetime.now(UTC))
            )
            db.commit()
    except Exception:  # noqa: BLE001 - el recibo ya salio; solo falta la constancia
        logger.exception("No se pudo anotar el envio del recibo del pago %s", message.payment_id)
