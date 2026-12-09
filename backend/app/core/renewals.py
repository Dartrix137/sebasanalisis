"""Job de renovaciones (docs/PLATAFORMA_COMPLETA.md §3.5 y §3.8).

Lo corre `scripts/run_renewals.py` cada hora. Una corrida:

0. Pagos manuales que siguen pendientes: los reconsulta, por si el aviso de la
   pasarela no llego (decidido el 2026-11-03: no se depende de sus
   reintentos). Es lo primero: un periodo ya pagado no se deja vencer.
1. Suscripciones de renovacion automatica: resuelve los cobros que quedaron sin
   respuesta, avisa por correo antes del primer cobro, hace el intento que
   toque (48 h, 24 h y 0 h antes del vencimiento) y, agotados los tres, la deja
   vencida.
2. Suscripciones de pago manual: avisa que el periodo esta por vencer y, si
   vencio sin pagar, la deja vencida.
3. Suscripciones canceladas cuyo periodo termino: quedan vencidas.

Con una pasarela donde la tarjeta se guarda en su pagina (Tipster Page, paso
5.3b), antes de todo se lee que tarjeta tiene guardada la suscripcion que
espera una (en mora, con la tarjeta bloqueada o pasando de pago manual a
automatico): por si su aviso no llego (`subscriptions.sync_saved_source`).

Cuando toca cada cosa lo decide `billing/schedule.py` (puro). Un cobro y su
suscripcion solo los mueve `core/subscriptions.apply_transaction`.

Idempotencia, en dos capas:

- El job no corre en paralelo consigo mismo: `advisory_lock` toma un candado de
  Postgres y la segunda corrida sale sin hacer nada.
- Cada intento de cobro lleva una `reference` derivada de (suscripcion, periodo,
  numero de intento). `payments.reference` es unica: si dos corridas llegaran a
  intentar lo mismo, la segunda choca con la restriccion en vez de cobrar.

Los avisos previos (el del cobro y, en el pago manual, el de vencimiento) se
envian en la corrida misma, y `notice_sent_for` se anota solo si el envio
salio: un aviso que no llego no cuenta, y sin aviso no se cobra. La siguiente
corrida lo intenta de nuevo. Si el periodo ya termino y el aviso sigue sin salir,
la suscripcion vence. Los demas correos se envian despues de confirmar.

Aqui no se decide el acceso: eso es de `core/access.has_access`.
"""

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from sqlalchemy import Engine, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.billing import pricing, schedule
from app.billing.periods import add_interval
from app.core import billing_emails, price_changes, subscriptions
from app.core.email import EmailMessage, EmailSender
from app.models import Payment, Subscription, User
from app.payments.base import ChargePeriod, PaymentProvider, PaymentProviderError

logger = logging.getLogger(__name__)

# Llave del candado de Postgres del job. Un numero cualquiera, fijo.
ADVISORY_LOCK_KEY = 5_005_202_610

# Un cobro guardado al que nunca se le llego a anotar la transaccion (el proceso
# murio entre guardar el pago y cobrar) se da por perdido pasado este tiempo.
ORPHAN_AFTER = timedelta(hours=1)



@dataclass
class RenewalReport:
    """Lo que hizo una corrida. Va al log."""

    notices: int = 0
    #: Pagos manuales pendientes reconsultados.
    requeried: int = 0
    charges: int = 0
    approved: int = 0
    failed: int = 0
    expired: int = 0
    errors: int = 0
    #: Avisos que no se pudieron enviar: se reintentan en la siguiente corrida.
    notices_failed: int = 0
    #: Los avisos que ya salieron en la corrida.
    sent: list[EmailMessage] = field(default_factory=list)
    #: Los correos que hay que enviar. El job los envia despues de confirmar.
    emails: list[EmailMessage] = field(default_factory=list)

    def summary(self) -> str:
        return (
            f"reconsultas={self.requeried} "
            f"avisos={self.notices} avisos_fallidos={self.notices_failed} "
            f"cobros={self.charges} aprobados={self.approved} "
            f"fallidos={self.failed} vencidas={self.expired} errores={self.errors}"
        )


@contextmanager
def advisory_lock(engine: Engine, key: int = ADVISORY_LOCK_KEY) -> Iterator[bool]:
    """Candado del job. Entrega False si otra corrida lo tiene.

    Usa su propia conexion durante toda la corrida: el candado de Postgres es
    de la conexion, y la sesion del job cambia de conexion en cada commit.
    """
    with engine.connect() as conn:
        acquired = bool(
            conn.execute(
                text("SELECT pg_try_advisory_lock(:key)"), {"key": key}
            ).scalar()
        )
        conn.commit()
        try:
            yield acquired
        finally:
            if acquired:
                conn.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": key})
                conn.commit()


def renewal_reference(subscription: Subscription, period_end: datetime, attempt: int) -> str:
    """La referencia del intento `attempt` del cobro del periodo que sigue a
    `period_end`. Es la misma en cualquier corrida: de ahi la idempotencia."""
    return f"{_reference_prefix(subscription, period_end)}{attempt}"


def _reference_prefix(subscription: Subscription, period_end: datetime) -> str:
    return f"SA-R-{subscription.id.hex}-{int(period_end.timestamp())}-"


def charge_period(subscription: Subscription, period_end: datetime) -> ChargePeriod:
    """El periodo que paga el cobro que sigue a `period_end`: la misma clave y
    el mismo fin en sus tres intentos, como pide Tipster Page (paso 5.3b). El
    fin sale de `period_end` y no de la hora del cobro, asi que un intento que
    sale tarde no lo cambia."""
    plan = subscription.plan
    return ChargePeriod(
        key=f"p{int(period_end.timestamp())}",
        end=add_interval(period_end, plan.interval, plan.interval_count),  # type: ignore[arg-type]
    )


def run_renewals(
    db: Session, provider: PaymentProvider, sender: EmailSender, now: datetime
) -> RenewalReport:
    """Una corrida del job. Quien llama debe tener el candado (`advisory_lock`).

    `sender` envia los avisos previos; el resto de los correos queda en
    `report.emails` para enviarlos despues.
    """
    report = RenewalReport()
    # Primero los precios nuevos cuya fecha ya llego: ningun cobro de esta
    # corrida sale con un precio que ya no corre (§4.10).
    price_changes.apply_due(db, now)
    db.commit()
    _requery_pending(db, provider, now, report)
    ids = list(
        db.scalars(
            select(Subscription.id)
            .where(
                Subscription.status.in_(("active", "past_due", "canceled")),
                Subscription.current_period_end.is_not(None),
            )
            .order_by(Subscription.current_period_end)
        )
    )
    for subscription_id in ids:
        try:
            _process(db, provider, sender, subscription_id, now, report)
        except Exception:
            # Una suscripcion con problemas no detiene a las demas.
            db.rollback()
            report.errors += 1
            logger.exception("Renovaciones: fallo la suscripcion %s", subscription_id)
    return report


def _requery_pending(
    db: Session, provider: PaymentProvider, now: datetime, report: RenewalReport
) -> None:
    """Reconsulta los pagos manuales de la pasarela que siguen pendientes.

    Solo los de esta pasarela, de la ultima semana y que no son cobros de la
    renovacion automatica (esos los resuelve `_settle_in_flight`). Lo que se
    aplica es la respuesta de la pasarela, con `apply_transaction`.
    """
    if not provider.enabled:
        return
    payments = list(
        db.scalars(
            select(Payment)
            .where(
                Payment.provider == provider.name,
                Payment.status == "pending",
                # Uno mas viejo es una orden abandonada (`schedule.PENDING_PAYMENT_WINDOW`).
                Payment.created_at > now - schedule.PENDING_PAYMENT_WINDOW,
                Payment.reference.not_like("SA-R-%"),
            )
            .order_by(Payment.created_at)
        )
    )
    db.commit()
    for payment in payments:
        # El id que se guardo al abrir el pago; si no hay, la referencia, con
        # una pasarela que se reconsulta con ella.
        key = payment.provider_transaction_id or (
            payment.reference if provider.lookup_by_reference else None
        )
        if key is None:
            continue
        try:
            transaction = provider.fetch_transaction(key)
        except PaymentProviderError:
            logger.warning("Renovaciones: no se pudo reconsultar el pago %s", payment.id)
            report.errors += 1
            continue
        report.requeried += 1
        if transaction is not None and transaction.reference == payment.reference:
            _count(db, subscriptions.apply_transaction(db, transaction, now), report)


def retry_now(
    db: Session, provider: PaymentProvider, subscription: Subscription, user: User, now: datetime
) -> RenewalReport:
    """El cliente cambio su medio de pago con un cobro sin aprobar: se intenta
    ya con el medio nuevo, sin esperar a la hora del siguiente intento (§3.6).

    Es un intento mas de los tres del periodo, con la misma referencia que
    usaria el job: si el job llegara a hacerlo a la vez, uno de los dos choca
    con la referencia unica. Agotados los tres no se cobra.
    """
    report = RenewalReport()
    price_changes.apply_due(db, now, subscription.id)
    db.commit()
    period_end = subscription.current_period_end
    if (
        period_end is None
        or subscription.status != "past_due"
        or subscription.renewal_mode != "automatic"
        or not provider.enabled
    ):
        return report
    prefix = _reference_prefix(subscription, period_end)
    for payment in _attempts(db, prefix):
        if payment.status == "pending":
            _settle_in_flight(db, provider, payment, now, report)
    db.refresh(subscription)
    if subscription.current_period_end != period_end or subscription.status != "past_due":
        return report
    attempts = _attempts(db, prefix)
    if (
        not attempts
        or any(p.status == "pending" for p in attempts)
        or schedule.attempts_exhausted(len(attempts))
    ):
        return report
    _charge(db, provider, subscription, user, period_end, len(attempts) + 1, now, report)
    return report


def _process(
    db: Session,
    provider: PaymentProvider,
    sender: EmailSender,
    subscription_id: object,
    now: datetime,
    report: RenewalReport,
) -> None:
    subscription = db.get(Subscription, subscription_id)
    if subscription is None or subscription.current_period_end is None:
        return
    user = db.get(User, subscription.user_id)
    if user is None:
        return

    if provider.enabled and _waits_for_card(subscription):
        try:
            change = subscriptions.sync_saved_source(db, provider, subscription, now)
        except PaymentProviderError:
            logger.warning("Renovaciones: no se pudo leer la tarjeta de la suscripcion %s", subscription.id)
            change = None
        if change is not None:
            report.emails.extend(after_source_change(db, provider, change, user, now))
        db.refresh(subscription)

    if subscription.status == "canceled":
        # No se le cobra ni se le avisa: solo vence cuando termina lo que pago.
        if subscription.current_period_end <= now:
            _expire(db, subscription)
            report.expired += 1
        return

    if subscription.renewal_mode == "automatic" and provider.enabled:
        _process_automatic(db, provider, sender, subscription, user, now, report)
    else:
        _process_manual(db, sender, subscription, user, now, report)


def _process_manual(
    db: Session,
    sender: EmailSender,
    subscription: Subscription,
    user: User,
    now: datetime,
    report: RenewalReport,
) -> None:
    period_end = subscription.current_period_end
    assert period_end is not None
    if period_end <= now:
        message = billing_emails.subscription_expired(user, subscription, automatic=False)
        _expire(db, subscription)
        report.expired += 1
        report.emails.append(message)
        return
    if schedule.expiry_notice_due(now, period_end) and subscription.notice_sent_for != period_end:
        # Lo que costara el periodo siguiente cuando haya que pagarlo.
        price = price_changes.price_at(db, subscription, period_end)
        amount = _renewal_quote(db, subscription, price).total_cents
        message = billing_emails.period_ending(user, subscription, amount)
        _send_notice(db, sender, subscription, period_end, message, report)


def _process_automatic(
    db: Session,
    provider: PaymentProvider,
    sender: EmailSender,
    subscription: Subscription,
    user: User,
    now: datetime,
    report: RenewalReport,
) -> None:
    period_end = subscription.current_period_end
    assert period_end is not None
    prefix = _reference_prefix(subscription, period_end)

    # 1. Cobros de este periodo que quedaron sin resolver: se reconsultan.
    for payment in _attempts(db, prefix):
        if payment.status == "pending":
            _settle_in_flight(db, provider, payment, now, report)
    db.refresh(subscription)
    if subscription.current_period_end != period_end or subscription.status == "canceled":
        # Uno de esos cobros se aprobo y el periodo ya avanzo.
        return

    attempts = _attempts(db, prefix)
    in_flight = any(p.status == "pending" for p in attempts)

    # 2. El aviso va ANTES del primer intento (§3.8), una vez por periodo. Si
    #    todavia no ha salido, esta corrida avisa y no cobra: el cobro queda
    #    para la siguiente. Si el envio falla, tampoco cobra: la siguiente
    #    corrida vuelve a avisar, y si el periodo ya termino, vence en su
    #    fecha (2026-10-21). Un aviso que si sale tarde (el job estuvo caido, o
    #    paso a automatica a ultima hora) sigue cobrando despues.
    if not attempts and subscription.notice_sent_for != period_end:
        if schedule.renewal_notice_due(now, period_end):
            charge_at = max(schedule.first_charge_at(period_end), now)
            # El monto de los tres intentos del periodo, con un precio nuevo
            # si ya corre en el primero.
            quote = _renewal_quote(db, subscription, _period_price(db, subscription, period_end))
            message = billing_emails.renewal_notice(
                user, subscription, quote.total_cents, charge_at
            )
            if not _send_notice(db, sender, subscription, period_end, message, report):
                if now >= period_end:
                    expired = billing_emails.subscription_expired(
                        user, subscription, automatic=True, notice_failed=True
                    )
                    _expire(db, subscription)
                    report.expired += 1
                    report.emails.append(expired)
        return

    # 3. El intento que toque. Con la tarjeta bloqueada (la pasarela no admite
    #    otro intento con ella), ninguno hasta que el cliente guarde otra.
    blocked = subscription.payment_source_blocked
    attempt = (
        None if in_flight or blocked else schedule.next_attempt(now, period_end, len(attempts))
    )
    if attempt is not None:
        _charge(db, provider, subscription, user, period_end, attempt, now, report)
        db.refresh(subscription)
        if subscription.current_period_end != period_end:
            return
        attempts = _attempts(db, prefix)
        in_flight = any(p.status == "pending" for p in attempts)

    # 4. Agotados los intentos (o bloqueada la tarjeta) y terminado el
    #    periodo: vence, sin gracia.
    made = schedule.MAX_ATTEMPTS if subscription.payment_source_blocked else len(attempts)
    if schedule.should_expire(now, period_end, made, attempt_in_flight=in_flight):
        message = billing_emails.subscription_expired(user, subscription, automatic=True)
        _expire(db, subscription)
        report.expired += 1
        report.emails.append(message)


def _send_notice(
    db: Session,
    sender: EmailSender,
    subscription: Subscription,
    period_end: datetime,
    message: EmailMessage,
    report: RenewalReport,
) -> bool:
    """Envia el aviso del periodo y, solo si salio, lo anota. Dice si salio."""
    try:
        sender.send(message)
    except Exception:
        logger.exception(
            "Renovaciones: no se pudo enviar el aviso de la suscripcion %s; "
            "se reintenta en la siguiente corrida",
            subscription.id,
        )
        report.notices_failed += 1
        return False
    subscription.notice_sent_for = period_end
    db.commit()
    report.notices += 1
    report.sent.append(message)
    return True


def _attempts(db: Session, prefix: str) -> list[Payment]:
    db.expire_all()
    return list(
        db.scalars(
            select(Payment)
            .where(Payment.reference.like(f"{prefix}%"))
            .order_by(Payment.created_at, Payment.reference)
        )
    )


def _period_price(db: Session, subscription: Subscription, period_end: datetime) -> int:
    """El precio del cobro automatico del periodo que sigue a `period_end`: el
    que corre en su primer intento, igual para los tres (2026-10-15). Antes
    cada intento tomaba el de su hora, y un reintento podia salir por un monto
    distinto del que dijo el aviso."""
    return price_changes.charge_price(db, subscription, schedule.first_charge_at(period_end))


def _renewal_quote(db: Session, subscription: Subscription, price: int) -> pricing.Quote:
    """Lo que cuesta el periodo siguiente al precio `price`, con el descuento."""
    return pricing.renewal_quote(
        price,
        subscription.currency,
        subscriptions.renewal_discount(db, subscription),
    )


def _settle_in_flight(
    db: Session, provider: PaymentProvider, payment: Payment, now: datetime, report: RenewalReport
) -> None:
    if payment.provider_transaction_id is None:
        # Se guardo el pago y nunca se anoto su transaccion. Si de verdad se
        # cobro, el evento del proveedor todavia puede resolverlo.
        if payment.created_at <= now - ORPHAN_AFTER:
            payment.status = "error"
            payment.failure_reason = subscriptions.NO_PROVIDER_RESPONSE
            payment.resolved_at = now
            db.commit()
        return
    try:
        transaction = provider.fetch_transaction(payment.provider_transaction_id)
    except PaymentProviderError:
        logger.warning("Renovaciones: no se pudo reconsultar el pago %s", payment.id)
        return
    if transaction is not None:
        _count(db, subscriptions.apply_transaction(db, transaction, now), report)


def _charge(
    db: Session,
    provider: PaymentProvider,
    subscription: Subscription,
    user: User,
    period_end: datetime,
    attempt: int,
    now: datetime,
    report: RenewalReport,
) -> None:
    source = subscriptions.source_of(subscription)
    if source is None:
        logger.error("Renovaciones: la suscripcion %s no tiene medio de pago", subscription.id)
        return
    quote = _renewal_quote(db, subscription, _period_price(db, subscription, period_end))
    payment = Payment(
        subscription_id=subscription.id,
        user_id=user.id,
        plan_id=subscription.plan_id,
        coupon_id=subscription.coupon_id if quote.discount_cents > 0 else None,
        provider=provider.name,
        reference=renewal_reference(subscription, period_end, attempt),
        kind="renewal",
        amount_cents=quote.total_cents,
        currency=quote.currency,
        discount_cents=quote.discount_cents,
        status="pending",
    )
    db.add(payment)
    try:
        # El pago se confirma ANTES de cobrar: si otra corrida ya creo este
        # intento, aqui choca con la referencia unica y no se cobra dos veces.
        db.commit()
    except IntegrityError:
        db.rollback()
        logger.warning("Renovaciones: el intento %s ya existia", payment.reference)
        return
    report.charges += 1
    settlement = subscriptions.charge_payment(
        db, provider, payment, source, user.email, charge_period(subscription, period_end), now
    )
    if settlement is None:
        # El proveedor no contesto. Cuenta como intento hecho; no como rechazo
        # de la tarjeta, asi que no se le escribe al cliente.
        subscription.status = "past_due"
        subscription.retry_count += 1
        db.commit()
        report.failed += 1
        return
    if settlement.authentication_url and settlement.payment.status == "pending":
        # El banco pide 3D Secure: el cobro espera a que el cliente lo
        # confirme. Si no lo hace, la pasarela lo rechaza y cuenta como intento.
        report.emails.append(
            billing_emails.payment_authentication(
                user, subscription, settlement.payment.amount_cents, settlement.authentication_url
            )
        )
    _count(db, settlement, report)


def _waits_for_card(subscription: Subscription) -> bool:
    """La suscripcion espera una tarjeta guardada en la pagina de la pasarela:
    en mora, con la tarjeta bloqueada, o de pago manual con una verificacion
    abierta."""
    if subscription.provider_subscription_id is None:
        return False
    return (
        subscription.renewal_mode == "manual"
        or subscription.status == "past_due"
        or subscription.payment_source_blocked
    )


def after_source_change(
    db: Session,
    provider: PaymentProvider,
    change: subscriptions.SourceChange,
    user: User,
    now: datetime,
) -> list[EmailMessage]:
    """Lo que sigue a guardar otra tarjeta: el correo que lo confirma y, con un
    cobro sin aprobar en el periodo, su reintento con la tarjeta nueva."""
    subscription = change.subscription
    amount = _renewal_quote(
        db, subscription, _period_price(db, subscription, subscription.current_period_end)
    ).total_cents if subscription.current_period_end is not None else subscription.price_cents
    messages = [
        billing_emails.payment_method_updated(
            user, subscription, amount, activated_renewal=change.activated_renewal
        )
    ]
    if change.retry_due:
        messages.extend(retry_now(db, provider, subscription, user, now).emails)
    return messages


def _count(db: Session, settlement: subscriptions.Settlement | None, report: RenewalReport) -> None:
    if settlement is None or not settlement.changed:
        return
    if settlement.payment.status == "approved":
        report.approved += 1
    else:
        report.failed += 1
    report.emails.extend(billing_emails.payment_emails(db, settlement))


def _expire(db: Session, subscription: Subscription) -> None:
    subscription.status = "expired"
    subscription.next_charge_at = None
    db.commit()
