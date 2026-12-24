"""Webhook del proveedor de pagos (docs/PLATAFORMA_COMPLETA.md §3.1 y §3.4).

Sin JWT: lo autentica la firma del evento. Tres reglas, en este orden:

1. TODO evento se guarda en `payment_events`, con firma valida o no.
2. Un evento sin firma valida se rechaza y no mueve nada.
3. Un evento con firma valida tampoco es la fuente de verdad: solo dice que
   transaccion reconsultar. Lo que se aplica es la respuesta de la API del
   proveedor, con `core/subscriptions.apply_transaction`.

Idempotencia por (pasarela, `provider_event_id`): un evento ya procesado no se
repite, y el id de una pasarela no choca con el de otra.

La excepcion es un aviso que no mueve nada (`ProviderEvent.notice_only`, la
devolucion de Tipster Page): se guarda y responde 200, con firma valida o sin
ella, sin reconsultar.

Un aviso de una suscripcion del lado de la pasarela (la renovacion automatica
de Tipster Page, paso 5.3b) no trae una transaccion sino la suscripcion: se
reconsultan los pagos pendientes de ella (`subscriptions.requery_agreement`).
"""

import logging
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.api.deps import DbSession
from app.api.v1.billing import EmailSenderDep, PaymentProviderDep, queue_payment_emails
from app.core import payment_privacy, renewals, subscriptions
from app.core.receipts import send_payment_email
from app.models import PaymentEvent
from app.payments.base import PaymentProviderError, ProviderEvent

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/webhooks", tags=["webhooks"])

# Un evento legitimo pesa unos pocos KB.
MAX_BODY_BYTES = 256 * 1024


async def _raw_body(request: Request) -> bytes:
    """El cuerpo tal como llego: la firma se calcula sobre el, no sobre un modelo."""
    body = await request.body()
    if len(body) > MAX_BODY_BYTES:
        raise HTTPException(status_code=status.HTTP_413_CONTENT_TOO_LARGE)
    return body


def _find_event(db: DbSession, provider: str, event_id: str) -> PaymentEvent | None:
    return db.scalar(
        select(PaymentEvent).where(
            PaymentEvent.provider == provider, PaymentEvent.provider_event_id == event_id
        )
    )


def _store_event(db: DbSession, provider: str, event: ProviderEvent) -> PaymentEvent:
    """Guarda el evento, o devuelve la fila si ya habia llegado."""
    existing = _find_event(db, provider, event.event_id)
    if existing is not None:
        return existing
    row = PaymentEvent(
        provider=provider,
        provider_event_id=event.event_id,
        event_type=event.event_type[:100],
        status=event.status[:50],
        raw_payload=event.payload,
        signature_verified=event.signature_verified,
    )
    db.add(row)
    try:
        db.commit()
    except IntegrityError:
        # Dos entregas del mismo evento a la vez: gana la que guardo primero.
        db.rollback()
        found = _find_event(db, provider, event.event_id)
        assert found is not None
        return found
    return row


@router.post("/payments")
def payments_webhook(
    request: Request,
    body: Annotated[bytes, Depends(_raw_body)],
    db: DbSession,
    background: BackgroundTasks,
    sender: EmailSenderDep,
    provider: PaymentProviderDep,
) -> dict[str, str]:
    """Recibe un evento de la pasarela. Responde 200 cuando quedo procesado;
    cualquier otra respuesta hace que la pasarela lo reintente. Sin pasarela
    configurada, ningun evento tiene firma valida: se guarda y responde 401."""
    event = provider.parse_event(body, request.headers)
    row = _store_event(db, provider.name, event)

    if event.notice_only:
        # Un aviso que no mueve nada (la devolucion de Tipster Page): se guarda
        # y se acepta para que la pasarela no lo reintente. La devolucion la
        # registra el admin a mano.
        logger.warning(
            "Aviso de pagos sin efecto (%s, evento %s): si es una devolucion, registrala en el admin",
            event.status,
            row.id,
        )
        if row.processed_at is None:
            row.processed_at = datetime.now(UTC)
            db.commit()
        return {"status": "acknowledged"}
    if not event.signature_verified:
        # Queda guardado para auditar; el acceso no cambia.
        logger.warning("Webhook de pagos con firma invalida (evento %s)", row.id)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Firma inválida")
    if row.processed_at is not None:
        return {"status": "duplicate"}

    now = datetime.now(UTC)
    settlement = None
    if event.agreement_id is not None or event.external_reference is not None:
        try:
            settlements = subscriptions.requery_agreement(
                db,
                provider,
                agreement_id=event.agreement_id,
                external_reference=event.external_reference,
                now=now,
            )
        except PaymentProviderError as exc:
            logger.warning("No se pudo reconsultar los pagos del evento %s", row.id)
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="No se pudo confirmar el pago con el proveedor",
            ) from exc
        for found in settlements:
            queue_payment_emails(db, found, background, sender)
        if event.agreement_id is not None:
            # Un cambio de tarjeta o una verificacion: lo que tenga guardado
            # la pasarela, leido de ella.
            try:
                changes = subscriptions.sync_agreement(db, provider, event.agreement_id, now)
            except PaymentProviderError as exc:
                logger.warning("No se pudo leer la tarjeta del evento %s", row.id)
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail="No se pudo confirmar la tarjeta con el proveedor",
                ) from exc
            for change, user in changes:
                for message in renewals.after_source_change(db, provider, change, user, now):
                    background.add_task(send_payment_email, db.get_bind(), sender, message)
        settlement = next((s for s in settlements if s.changed), None) or (
            settlements[0] if settlements else None
        )
        row = db.get(PaymentEvent, row.id) or row
        if settlement is not None:
            row.payment_id = settlement.payment.id
            row.subscription_id = settlement.payment.subscription_id
        row.processed_at = now
        db.commit()
        return {"status": "processed"}
    if event.transaction_id is not None:
        try:
            transaction = provider.fetch_transaction(event.transaction_id)
        except PaymentProviderError as exc:
            # Sin reconsulta no se mueve nada. El evento queda sin procesar y el
            # reintento del proveedor lo retoma.
            logger.warning("No se pudo reconsultar la transaccion del evento %s", row.id)
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="No se pudo confirmar la transacción con el proveedor",
            ) from exc
        if transaction is not None:
            settlement = subscriptions.apply_transaction(db, transaction, now)

    row = db.get(PaymentEvent, row.id) or row
    if settlement is not None:
        row.payment_id = settlement.payment.id
        row.subscription_id = settlement.payment.subscription_id
        if settlement.payment.user_id is None:
            # La cuenta se elimino: el evento no conserva sus datos (§5.4).
            row.raw_payload = payment_privacy.scrub_event_payload(row.raw_payload)
        queue_payment_emails(db, settlement, background, sender)
    # Sin pago: la referencia no es nuestra. Se guarda y no mueve nada.
    row.processed_at = now
    db.commit()
    return {"status": "processed" if settlement is not None else "ignored"}
