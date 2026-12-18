"""Admin: suscripciones y pagos (docs/PLATAFORMA_COMPLETA.md §4.3 y §4.8).

Reglas:

- Toda accion pide un motivo y escribe su fila en `admin_audit_log` en la misma
  transaccion que el cambio (`core/audit.record`).
- Un pago y su suscripcion solo los mueve `core/subscriptions.apply_transaction`,
  y solo con una transaccion que salio de reconsultar al proveedor. "Reconsultar"
  es exactamente eso: la misma funcion del webhook.
- Extender y cancelar una suscripcion estan en `core/subscription_admin`. No
  tocan ningun pago.
- Un reembolso se registra, no se ejecuta: se hace en el panel del proveedor
  (§10 n.º 7) y aqui no cambia el estado del pago ni el acceso. Si mueve la
  factura: la cancela si no se emitio y se devolvio todo, o crea su nota
  credito (`core/credit_notes.on_reversal`, en la misma transaccion).
- El acceso lo decide `core/access.has_access`; aqui no se repite.
"""

import logging
from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query, Request, status
from sqlalchemy import and_, func, or_, select

from app.api.deps import AdminUser, DbSession
from app.api.presenters import admin_payment_responses, admin_subscription_response
from app.api.v1.billing import EmailSenderDep, PaymentProviderDep, queue_payment_emails
from app.api.v1.legal import client_ip
from app.billing import places
from app.core import (
    audit,
    billing_emails,
    credit_notes,
    exchange_rates,
    invoices,
    subscription_admin,
    subscriptions,
)
from app.core.email import send_safely
from app.invoicing import base as invoicing
from app.invoicing.base import InvoiceIssuer, IssuerError, IssuerMisconfigured
from app.models import (
    AdminAuditLog,
    CreditNote,
    Invoice,
    Payment,
    PaymentEvent,
    PaymentRefund,
    Subscription,
    User,
)
from app.payments.base import PaymentProviderError
from app.schemas.admin import (
    AdminPaymentDetailResponse,
    AdminPaymentListResponse,
    AdminSubscriptionDetailResponse,
    AdminSubscriptionListResponse,
    AuditLogEntry,
    CreditNoteResponse,
    InvoiceActionRequest,
    InvoiceResponse,
    PaymentEventResponse,
    PaymentRefundResponse,
    RecordRefundRequest,
    RequeryPaymentRequest,
    UpdateSubscriptionRequest,
)
from app.schemas.billing import PaymentKind, PaymentStatus, RenewalMode, SubscriptionStatus

logger = logging.getLogger(__name__)



def _issuer() -> InvoiceIssuer:
    # Se lee del modulo en cada llamada: es el mismo emisor que usa la tarea de
    # fondo del pago, y los tests lo sustituyen en un solo lugar.
    return invoicing.get_invoice_issuer()

router = APIRouter(prefix="/admin", tags=["admin"])

Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0)]

# Cuantos pagos y cuantas filas de bitacora trae un detalle.
_DETAIL_PAYMENT_ROWS = 50
_DETAIL_AUDIT_ROWS = 20


def _pattern(text: str) -> str:
    """Los comodines que escriba el admin se buscan literales."""
    return "%" + text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def _audit_rows(db: DbSession, target_type: str, target_id: object) -> list[AuditLogEntry]:
    rows = db.scalars(
        select(AdminAuditLog)
        .where(AdminAuditLog.target_type == target_type, AdminAuditLog.target_id == str(target_id))
        .order_by(AdminAuditLog.created_at.desc())
        .limit(_DETAIL_AUDIT_ROWS)
    )
    return [AuditLogEntry.model_validate(r) for r in rows]


def _error(exc: subscriptions.SubscribeError) -> HTTPException:
    return HTTPException(
        status_code=exc.status_code, detail={"code": exc.code, "message": exc.message}
    )


# ---------- Suscripciones ----------


@router.get("/subscriptions", response_model=AdminSubscriptionListResponse)
def list_subscriptions(
    db: DbSession,
    admin: AdminUser,
    status_filter: Annotated[SubscriptionStatus | None, Query(alias="status")] = None,
    plan_id: UUID | None = None,
    renewal_mode: RenewalMode | None = None,
    query: Annotated[str | None, Query(max_length=255)] = None,
    limit: Limit = 25,
    offset: Offset = 0,
) -> AdminSubscriptionListResponse:
    """Suscripciones por pagina, las mas recientes primero. Filtra en el servidor.

    Sin filtro de estado no trae las `pending`: son pagos que se abrieron y no se
    completaron, y se ven en Pagos. Con `status=pending` si.

    El estado es la columna tal cual. Lo pone el job de renovaciones cada hora,
    asi que una suscripcion recien vencida puede seguir `active` hasta la
    siguiente corrida; `in_force` de cada fila dice si el periodo sigue vigente.
    """
    filters = []
    if status_filter is not None:
        filters.append(Subscription.status == status_filter.value)
    else:
        filters.append(Subscription.status != "pending")
    if plan_id is not None:
        filters.append(Subscription.plan_id == plan_id)
    if renewal_mode is not None:
        filters.append(Subscription.renewal_mode == renewal_mode.value)
    text = (query or "").strip()
    if text:
        filters.append(User.email.ilike(_pattern(text), escape="\\"))

    base = select(Subscription).join(User, User.id == Subscription.user_id).where(*filters)
    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
    rows = db.scalars(
        base.order_by(Subscription.created_at.desc(), Subscription.id).limit(limit).offset(offset)
    )
    now = datetime.now(UTC)
    return AdminSubscriptionListResponse(
        items=[admin_subscription_response(db, s, now) for s in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


def _subscription_detail(db: DbSession, subscription: Subscription) -> AdminSubscriptionDetailResponse:
    payments = db.scalars(
        select(Payment)
        .where(Payment.subscription_id == subscription.id)
        .order_by(Payment.created_at.desc(), Payment.id)
        .limit(_DETAIL_PAYMENT_ROWS)
    )
    return AdminSubscriptionDetailResponse(
        subscription=admin_subscription_response(db, subscription, datetime.now(UTC)),
        payments=admin_payment_responses(db, payments),
        audit=_audit_rows(db, "subscription", subscription.id),
    )


@router.get("/subscriptions/{subscription_id}", response_model=AdminSubscriptionDetailResponse)
def get_subscription(
    subscription_id: UUID, db: DbSession, admin: AdminUser
) -> AdminSubscriptionDetailResponse:
    subscription = db.get(Subscription, subscription_id)
    if subscription is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Suscripción no encontrada")
    return _subscription_detail(db, subscription)


@router.patch("/subscriptions/{subscription_id}", response_model=AdminSubscriptionDetailResponse)
def update_subscription(
    subscription_id: UUID,
    payload: UpdateSubscriptionRequest,
    db: DbSession,
    admin: AdminUser,
    request: Request,
    background: BackgroundTasks,
    sender: EmailSenderDep,
) -> AdminSubscriptionDetailResponse:
    """Extiende el periodo (`extend`, con `days`), cancela la renovacion al
    final del periodo (`cancel_at_period_end`) o termina la suscripcion ahora
    (`cancel_now`). Pide motivo; al cliente se le avisa por correo."""
    action = payload.action.value
    if (action == "extend") != (payload.days is not None):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Los días solo se indican al extender, y al extender son obligatorios",
        )
    existing = db.get(Subscription, subscription_id)
    had_renewal = (
        existing is not None
        and existing.renewal_mode == "automatic"
        and existing.status in ("active", "past_due")
    )
    try:
        change = subscription_admin.apply(
            db,
            admin=admin,
            subscription_id=subscription_id,
            action=action,  # type: ignore[arg-type]
            days=payload.days,
            reason=payload.reason.strip(),
            ip=client_ip(request),
            now=datetime.now(UTC),
        )
    except subscriptions.SubscribeError as exc:
        db.rollback()
        raise _error(exc) from exc

    subscription = change.subscription
    user = db.get(User, subscription.user_id)
    if user is not None:
        message = billing_emails.admin_change(
            db, user, subscription, action, had_renewal=had_renewal
        )
        background.add_task(send_safely, sender, message)
    return _subscription_detail(db, subscription)


# ---------- Pagos ----------


@router.get("/payments", response_model=AdminPaymentListResponse)
def list_payments(
    db: DbSession,
    admin: AdminUser,
    status_filter: Annotated[PaymentStatus | None, Query(alias="status")] = None,
    kind: PaymentKind | None = None,
    reversed_only: Annotated[bool, Query(alias="reversed")] = False,
    refunded_only: Annotated[bool, Query(alias="refunded")] = False,
    subscription_id: UUID | None = None,
    user_id: UUID | None = None,
    query: Annotated[str | None, Query(max_length=255)] = None,
    limit: Limit = 25,
    offset: Offset = 0,
) -> AdminPaymentListResponse:
    """Cobros por pagina, los mas recientes primero, incluidos los que no se
    completaron. `query` busca por correo, referencia o id de la transaccion."""
    filters = []
    if status_filter is not None:
        filters.append(Payment.status == status_filter.value)
    if kind is not None:
        filters.append(Payment.kind == kind.value)
    if reversed_only:
        filters.append(Payment.reversed_at.is_not(None))
    if refunded_only:
        filters.append(select(PaymentRefund.id).where(PaymentRefund.payment_id == Payment.id).exists())
    if subscription_id is not None:
        filters.append(Payment.subscription_id == subscription_id)
    if user_id is not None:
        filters.append(Payment.user_id == user_id)
    text = (query or "").strip()
    if text:
        pattern = _pattern(text)
        filters.append(
            or_(
                User.email.ilike(pattern, escape="\\"),
                Payment.reference.ilike(pattern, escape="\\"),
                Payment.provider_transaction_id == text,
            )
        )

    base = select(Payment).outerjoin(User, User.id == Payment.user_id).where(*filters)
    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
    rows = db.scalars(
        base.order_by(Payment.created_at.desc(), Payment.id).limit(limit).offset(offset)
    )
    return AdminPaymentListResponse(
        items=admin_payment_responses(db, rows), total=total, limit=limit, offset=offset
    )


def _get_payment(db: DbSession, payment_id: UUID) -> Payment:
    payment = db.get(Payment, payment_id)
    if payment is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pago no encontrado")
    return payment


def _invoice_response(invoice: Invoice) -> InvoiceResponse:
    def text(value: object) -> str | None:
        return format(value.normalize(), "f") if value is not None else None  # type: ignore[attr-defined]

    names = " ".join(n for n in (invoice.buyer_first_names, invoice.buyer_last_names) if n)
    country = places.country(invoice.buyer_country_code) if invoice.buyer_country_code else None
    city = (
        places.find(invoice.buyer_country_code, invoice.buyer_state_code, invoice.buyer_city_code)
        if invoice.buyer_country_code and invoice.buyer_state_code and invoice.buyer_city_code
        else None
    )
    return InvoiceResponse(
        status=invoice.status,  # type: ignore[arg-type]
        operation_date=invoice.operation_date,
        created_at=invoice.created_at,
        waiting_reason=invoice.waiting_reason,
        attempts=invoice.attempts,
        next_attempt_at=invoice.next_attempt_at,
        prepared_at=invoice.prepared_at,
        cop_cents=invoice.cop_cents,
        eur_usd=text(invoice.eur_usd),
        eur_usd_date=invoice.eur_usd_date,
        eur_usd_source=invoice.eur_usd_source,
        usd_cop=text(invoice.usd_cop),
        usd_cop_date=invoice.usd_cop_date,
        usd_cop_source=invoice.usd_cop_source,
        buyer_name=names or None,
        buyer_id_type=invoice.buyer_id_type,
        buyer_id_number=invoice.buyer_id_number,
        buyer_email=invoice.buyer_email,
        buyer_country=country.name if country else invoice.buyer_country_code,
        buyer_city=f"{city.city} ({city.state})" if city else invoice.buyer_city_code,
        buyer_address=invoice.buyer_address,
        issue_date=invoice.issue_date,
        provider_name=invoice.provider_name,
        stamp_status=invoice.stamp_status,
        cufe=invoice.cufe,
        mail_status=invoice.mail_status,
        last_error_codes=invoice.last_error_codes,
        last_error_message=invoice.last_error_message,
        dian_errors=invoice.dian_errors,
        accepted_at=invoice.accepted_at,
        cancelled_at=invoice.cancelled_at,
        cancel_reason=invoice.cancel_reason,
    )


def _credit_note_response(note: CreditNote) -> CreditNoteResponse:
    return CreditNoteResponse(
        id=note.id,
        status=note.status,  # type: ignore[arg-type]
        reason=note.reason,
        amount_cents=note.amount_cents,
        currency=note.currency,
        refund_id=note.refund_id,
        created_at=note.created_at,
        waiting_reason=note.waiting_reason,
        attempts=note.attempts,
        next_attempt_at=note.next_attempt_at,
        cop_cents=note.cop_cents,
        issue_date=note.issue_date,
        provider_name=note.provider_name,
        stamp_status=note.stamp_status,
        cude=note.cude,
        mail_status=note.mail_status,
        last_error_codes=note.last_error_codes,
        last_error_message=note.last_error_message,
        accepted_at=note.accepted_at,
        cancelled_at=note.cancelled_at,
    )


def _payment_detail(db: DbSession, payment: Payment) -> AdminPaymentDetailResponse:
    # Los eventos que quedaron asociados al pago y, ademas, los que no (los de
    # firma invalida nunca se asocian: no se reconsultan) pero nombran en su
    # cuerpo la transaccion o la referencia de este pago. El cuerpo de un evento
    # sin firma valida no es confiable: aqui solo sirve para mostrarlo.
    # Cada pasarela nombra el pago a su manera: Wompi (los eventos que quedaron
    # del sandbox) en `data.transaction`, Tipster Page con `order_id` (que es
    # nuestra referencia) y la pasarela simulada con `transaction_id`.
    payload = PaymentEvent.raw_payload
    transaction = payload["data"]["transaction"]
    mentions = [
        transaction["reference"].astext == payment.reference,
        payload["order_id"].astext == payment.reference,
    ]
    if payment.provider_transaction_id is not None:
        mentions.append(transaction["id"].astext == payment.provider_transaction_id)
        mentions.append(payload["transaction_id"].astext == payment.provider_transaction_id)
    events = db.scalars(
        select(PaymentEvent)
        .where(
            or_(
                PaymentEvent.payment_id == payment.id,
                and_(PaymentEvent.payment_id.is_(None), or_(*mentions)),
            )
        )
        .order_by(PaymentEvent.created_at, PaymentEvent.id)
        .limit(100)
    )
    refunds = db.scalars(
        select(PaymentRefund)
        .where(PaymentRefund.payment_id == payment.id)
        .order_by(PaymentRefund.refunded_at, PaymentRefund.id)
    )
    invoice = db.scalar(select(Invoice).where(Invoice.payment_id == payment.id))
    notes = (
        list(
            db.scalars(
                select(CreditNote)
                .where(CreditNote.invoice_id == invoice.id)
                .order_by(CreditNote.created_at, CreditNote.id)
            )
        )
        if invoice is not None
        else []
    )
    [response] = admin_payment_responses(db, [payment])
    return AdminPaymentDetailResponse(
        payment=response,
        invoice=_invoice_response(invoice) if invoice is not None else None,
        invoice_issuer_enabled=_issuer().enabled,
        credit_notes=[_credit_note_response(n) for n in notes],
        events=[
            PaymentEventResponse(
                id=e.id,
                provider_event_id=e.provider_event_id,
                event_type=e.event_type,
                status=e.status,
                signature_verified=e.signature_verified,
                processed_at=e.processed_at,
                created_at=e.created_at,
                linked=e.payment_id == payment.id,
                raw_payload=e.raw_payload,
            )
            for e in events
        ],
        refunds=[PaymentRefundResponse.model_validate(r) for r in refunds],
        audit=_audit_rows(db, "payment", payment.id),
    )


@router.get("/payments/{payment_id}", response_model=AdminPaymentDetailResponse)
def get_payment(payment_id: UUID, db: DbSession, admin: AdminUser) -> AdminPaymentDetailResponse:
    return _payment_detail(db, _get_payment(db, payment_id))


@router.post("/payments/{payment_id}/requery", response_model=AdminPaymentDetailResponse)
def requery_payment(
    payment_id: UUID,
    payload: RequeryPaymentRequest,
    db: DbSession,
    admin: AdminUser,
    request: Request,
    background: BackgroundTasks,
    sender: EmailSenderDep,
    provider: PaymentProviderDep,
) -> AdminPaymentDetailResponse:
    """Vuelve a preguntarle al proveedor por la transaccion del pago y aplica su
    respuesta con `apply_transaction`, la misma funcion del webhook.

    Un pago resuelto no se vuelve a resolver: reconsultarlo no da otro periodo.
    Lo unico que cambia un pago aprobado es que el proveedor lo reporte anulado.
    """
    payment = _get_payment(db, payment_id)
    if not provider.enabled:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="No hay una pasarela de pagos configurada",
        )
    if payment.provider_transaction_id is None:
        # La documentacion del proveedor no describe una consulta por referencia.
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "Este pago no tiene una transacción en el proveedor: no hay nada que "
                "reconsultar. Si el cliente pagó, el evento del proveedor lo resolverá."
            ),
        )
    try:
        transaction = provider.fetch_transaction(payment.provider_transaction_id)
    except PaymentProviderError as exc:
        logger.warning("No se pudo reconsultar el pago %s desde el admin", payment.id)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="El proveedor no respondió. Intenta de nuevo en unos minutos.",
        ) from exc
    if transaction is None or transaction.reference != payment.reference:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="El proveedor no reporta esa transacción para este pago",
        )

    before = {"status": payment.status}
    reason = payload.reason.strip()
    ip = client_ip(request)

    def record(updated: Payment) -> None:
        audit.record(
            db,
            admin,
            action="payment.requery",
            target_type="payment",
            target_id=updated.id,
            before=before,
            after={"status": updated.status, "provider_status": transaction.status},
            reason=reason,
            ip=ip,
        )

    settlement = subscriptions.apply_transaction(
        db, transaction, datetime.now(UTC), before_commit=record
    )
    if settlement is not None:
        queue_payment_emails(db, settlement, background, sender)
    return _payment_detail(db, _get_payment(db, payment_id))


@router.post(
    "/payments/{payment_id}/refunds",
    response_model=AdminPaymentDetailResponse,
    status_code=status.HTTP_201_CREATED,
)
def record_refund(
    payment_id: UUID,
    payload: RecordRefundRequest,
    db: DbSession,
    admin: AdminUser,
    request: Request,
) -> AdminPaymentDetailResponse:
    """Registra un reembolso ya hecho en el panel del proveedor. No mueve el
    pago ni el acceso: si ademas hay que quitar el acceso, se cancela la
    suscripcion de inmediato.

    Mueve la factura (§3.17, "Paso 5.4", punto 12): si no se emitio y con
    este reembolso se devolvio todo, ya no se emite; si no, el reembolso lleva
    nota credito, que sale cuando la DIAN haya aceptado la factura."""
    payment = db.scalar(select(Payment).where(Payment.id == payment_id).with_for_update())
    if payment is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pago no encontrado")
    if payment.status != "approved":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Solo se registra un reembolso de un pago aprobado",
        )
    refunded_at = payload.refunded_at
    if refunded_at.tzinfo is None:
        refunded_at = refunded_at.replace(tzinfo=UTC)
    if refunded_at > datetime.now(UTC):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="La fecha del reembolso no puede ser futura",
        )
    already = db.scalar(
        select(func.coalesce(func.sum(PaymentRefund.amount_cents), 0)).where(
            PaymentRefund.payment_id == payment.id
        )
    ) or 0
    if already + payload.amount_cents > payment.amount_cents:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Lo reembolsado no puede pasar de lo que se cobró",
        )

    refund = PaymentRefund(
        payment_id=payment.id,
        amount_cents=payload.amount_cents,
        currency=payment.currency,
        refunded_at=refunded_at,
        provider_refund_id=(payload.provider_refund_id or "").strip() or None,
        reason=payload.reason.strip(),
        admin_user_id=admin.id,
        admin_email=admin.email,
    )
    db.add(refund)
    db.flush()
    outcome = credit_notes.on_reversal(db, payment, refund=refund, now=datetime.now(UTC))
    audit.record(
        db,
        admin,
        action="payment.refund.record",
        target_type="payment",
        target_id=payment.id,
        before={"refunded_cents": already},
        after={
            "refunded_cents": already + payload.amount_cents,
            "amount_cents": payload.amount_cents,
            "currency": payment.currency,
            "provider_refund_id": refund.provider_refund_id,
            "invoice": outcome.action,
            "credit_note_id": str(outcome.credit_note_id) if outcome.credit_note_id else None,
        },
        reason=refund.reason,
        ip=client_ip(request),
    )
    db.commit()
    issuer = _issuer()
    if outcome.action == "credit_note" and issuer.enabled:
        # Si la factura ya esta aceptada, la nota sale ahora; si no, la toma
        # el job de cada hora cuando lo este. Un fallo aqui no deshace nada.
        try:
            invoices.run_emission(
                db, issuer, exchange_rates.get_rate_sources(), datetime.now(UTC),
                payment_id=payment.id,
            )
        except Exception:  # noqa: BLE001 - el reembolso ya quedo registrado
            db.rollback()
            logger.exception("No se pudo emitir la nota credito del pago %s", payment.id)
    return _payment_detail(db, _get_payment(db, payment_id))


def _invoice_for_action(db: DbSession, payment_id: UUID) -> tuple[Payment, Invoice]:
    payment = _get_payment(db, payment_id)
    invoice = db.scalar(
        select(Invoice).where(Invoice.payment_id == payment.id).with_for_update()
    )
    if invoice is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Este pago no tiene factura"
        )
    return payment, invoice


def _issuer_or_503() -> InvoiceIssuer:
    issuer = _issuer()
    if not issuer.enabled:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="La emisión de facturas está apagada (INVOICE_ISSUER)",
        )
    return issuer


@router.post("/payments/{payment_id}/invoice/retry", response_model=AdminPaymentDetailResponse)
def retry_invoice(
    payment_id: UUID,
    payload: InvoiceActionRequest,
    db: DbSession,
    admin: AdminUser,
    request: Request,
) -> AdminPaymentDetailResponse:
    """Reintenta la emision de una factura pendiente, en envio o fallida
    (§3.17, "Paso 5.4", puntos 3 y 13), y la intenta enseguida.

    Una fallida se vuelve a preparar, para tomar los datos de facturacion
    corregidos, con una llave nueva (`core/invoices.reset_for_retry`). Deja fila en la bitacora, con el motivo,
    en la misma transaccion que la deja lista; el intento va despues.
    """
    issuer = _issuer_or_503()
    payment, invoice = _invoice_for_action(db, payment_id)
    before = {
        "status": invoice.status,
        "errors": invoice.last_error_codes,
        # La factura que habia quedado en Siigo (un total que no cuadro), para
        # encontrarla despues de que el reintento la suelte.
        "provider_id": invoice.provider_id,
        "provider_name": invoice.provider_name,
        "idempotency_key": invoice.idempotency_key,
    }
    try:
        invoices.reset_for_retry(invoice)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from None
    audit.record(
        db,
        admin,
        action="invoice.retry",
        target_type="payment",
        target_id=payment.id,
        before=before,
        after={"status": invoice.status, "idempotency_key": invoice.idempotency_key},
        reason=payload.reason.strip(),
        ip=client_ip(request),
    )
    db.commit()
    report = invoices.run_emission(
        db, issuer, exchange_rates.get_rate_sources(), datetime.now(UTC), payment_id=payment.id
    )
    if report.stopped:
        logger.warning("Reintento de la factura del pago %s: %s", payment.id, report.stopped)
    return _payment_detail(db, _get_payment(db, payment_id))


@router.post("/payments/{payment_id}/invoice/refresh", response_model=AdminPaymentDetailResponse)
def refresh_invoice(
    payment_id: UUID,
    payload: InvoiceActionRequest,
    db: DbSession,
    admin: AdminUser,
    request: Request,
) -> AdminPaymentDetailResponse:
    """Vuelve a consultar en Siigo una factura emitida o rechazada: por
    ejemplo, despues de corregirla y reenviarla a la DIAN desde Siigo Nube."""
    issuer = _issuer_or_503()
    payment, invoice = _invoice_for_action(db, payment_id)
    if invoice.status not in invoices.REFRESHABLE or invoice.provider_id is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Solo se reconsulta una factura emitida o rechazada por la DIAN",
        )
    before = {"status": invoice.status, "stamp_status": invoice.stamp_status}
    reason = payload.reason.strip()
    ip = client_ip(request)
    try:
        state = invoices.refresh(db, issuer, invoice, datetime.now(UTC))
    except IssuerMisconfigured as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Siigo no acepta la configuración: {exc}",
        ) from None
    except IssuerError as exc:
        db.rollback()
        logger.warning("No se pudo reconsultar la factura del pago %s", payment.id)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Siigo no respondió. Intenta de nuevo en unos minutos.",
        ) from exc
    audit.record(
        db,
        admin,
        action="invoice.refresh",
        target_type="payment",
        target_id=payment.id,
        before=before,
        after={"status": state, "stamp_status": invoice.stamp_status},
        reason=reason,
        ip=ip,
    )
    db.commit()
    return _payment_detail(db, _get_payment(db, payment_id))


@router.post("/payments/{payment_id}/invoice/cancel", response_model=AdminPaymentDetailResponse)
def cancel_invoice(
    payment_id: UUID,
    payload: InvoiceActionRequest,
    db: DbSession,
    admin: AdminUser,
    request: Request,
) -> AdminPaymentDetailResponse:
    """Marca anulada en Siigo Nube la factura de un pago que se devolvio entero
    y que la DIAN no acepto (rechazada, o fallida despues de llegar a Siigo):
    la contadora pide nota credito solo sobre una aceptada (2026-11-11). La
    anulacion se hace en Siigo Nube; aqui solo queda constancia, y las notas
    credito pendientes se cancelan con ella."""
    payment, invoice = _invoice_for_action(db, payment_id)
    before = {"status": invoice.status, "provider_name": invoice.provider_name}
    try:
        credit_notes.cancel_in_siigo(db, invoice, datetime.now(UTC))
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from None
    audit.record(
        db,
        admin,
        action="invoice.cancel",
        target_type="payment",
        target_id=payment.id,
        before=before,
        after={"status": invoice.status, "cancel_reason": invoice.cancel_reason},
        reason=payload.reason.strip(),
        ip=client_ip(request),
    )
    db.commit()
    return _payment_detail(db, _get_payment(db, payment_id))


def _credit_note_for_action(
    db: DbSession, payment_id: UUID, credit_note_id: UUID
) -> tuple[Payment, CreditNote]:
    payment = _get_payment(db, payment_id)
    note = db.scalar(
        select(CreditNote)
        .join(Invoice, Invoice.id == CreditNote.invoice_id)
        .where(CreditNote.id == credit_note_id, Invoice.payment_id == payment.id)
        .with_for_update(of=CreditNote)
    )
    if note is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Nota crédito no encontrada"
        )
    return payment, note


@router.post(
    "/payments/{payment_id}/credit-notes/{credit_note_id}/retry",
    response_model=AdminPaymentDetailResponse,
)
def retry_credit_note(
    payment_id: UUID,
    credit_note_id: UUID,
    payload: InvoiceActionRequest,
    db: DbSession,
    admin: AdminUser,
    request: Request,
) -> AdminPaymentDetailResponse:
    """Reintenta una nota credito pendiente, en envio o fallida, y la intenta
    enseguida (`core/credit_notes.reset_for_retry`)."""
    issuer = _issuer_or_503()
    payment, note = _credit_note_for_action(db, payment_id, credit_note_id)
    before = {
        "credit_note_id": str(note.id),
        "status": note.status,
        "errors": note.last_error_codes,
        "idempotency_key": note.idempotency_key,
    }
    try:
        credit_notes.reset_for_retry(note)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from None
    audit.record(
        db,
        admin,
        action="credit_note.retry",
        target_type="payment",
        target_id=payment.id,
        before=before,
        after={"status": note.status, "idempotency_key": note.idempotency_key},
        reason=payload.reason.strip(),
        ip=client_ip(request),
    )
    db.commit()
    report = invoices.run_emission(
        db, issuer, exchange_rates.get_rate_sources(), datetime.now(UTC), payment_id=payment.id
    )
    if report.stopped:
        logger.warning("Reintento de la nota credito del pago %s: %s", payment.id, report.stopped)
    return _payment_detail(db, _get_payment(db, payment_id))


@router.post(
    "/payments/{payment_id}/credit-notes/{credit_note_id}/refresh",
    response_model=AdminPaymentDetailResponse,
)
def refresh_credit_note(
    payment_id: UUID,
    credit_note_id: UUID,
    payload: InvoiceActionRequest,
    db: DbSession,
    admin: AdminUser,
    request: Request,
) -> AdminPaymentDetailResponse:
    """Vuelve a consultar en Siigo una nota credito emitida o rechazada."""
    issuer = _issuer_or_503()
    payment, note = _credit_note_for_action(db, payment_id, credit_note_id)
    if note.status not in credit_notes.REFRESHABLE or note.provider_id is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Solo se reconsulta una nota crédito emitida o rechazada por la DIAN",
        )
    before = {
        "credit_note_id": str(note.id),
        "status": note.status,
        "stamp_status": note.stamp_status,
    }
    try:
        state = credit_notes.refresh(issuer, note, datetime.now(UTC))
    except IssuerMisconfigured as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Siigo no acepta la configuración: {exc}",
        ) from None
    except IssuerError as exc:
        db.rollback()
        logger.warning("No se pudo reconsultar la nota credito del pago %s", payment.id)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Siigo no respondió. Intenta de nuevo en unos minutos.",
        ) from exc
    audit.record(
        db,
        admin,
        action="credit_note.refresh",
        target_type="payment",
        target_id=payment.id,
        before=before,
        after={"status": state, "stamp_status": note.stamp_status},
        reason=payload.reason.strip(),
        ip=client_ip(request),
    )
    db.commit()
    return _payment_detail(db, _get_payment(db, payment_id))
