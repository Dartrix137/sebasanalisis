"""Suscripciones y pagos (docs/PLATAFORMA_COMPLETA.md §3.4 a §3.6 y §3.10).

Operaciones:

- `start_payment`: abre el pago de un periodo, manual (el cliente paga en la
  pagina del proveedor con el medio que elija) o con renovacion automatica (el
  cliente paga el primer periodo en la pagina de la pasarela y la tarjeta
  queda guardada alli; paso 5.3b). El monto sale siempre de `billing/pricing`;
  nunca de lo que mande el cliente.
- `apply_transaction`: la UNICA funcion que mueve un pago y su suscripcion. La
  usan el webhook, la consulta del estado del pago y el job de renovaciones, y
  siempre con una transaccion que salio de la API del proveedor
  (`fetch_transaction` o la respuesta de `charge`), no del cuerpo de un evento.
  Es idempotente: un pago se resuelve una sola vez, asi lleguen el mismo evento
  repetido, dos eventos distintos o el webhook y la consulta a la vez.
- `cancel` y `resume`: detener y reanudar la renovacion automatica.
- Un pago aprobado que el proveedor anula despues pierde su periodo
  (`_reverse_period`), dentro de `apply_transaction`.
- Un pago que se aprueba deja su factura pendiente (`core/invoices`), en la
  misma transaccion. Una anulacion posterior no la toca: que hacer con ella lo
  decide el paso 5.4.
- `start_card_setup` y `sync_saved_source`: cambiar la tarjeta guardada o
  pasar de pago manual a renovacion automatica. La tarjeta se escribe en la
  pagina de la pasarela (paso 5.3b): se abre esa pagina y despues se lee de la
  pasarela que tarjeta quedo guardada. `switch_to_manual`: lo contrario.

Aqui no se decide el acceso: lo decide `core/access.has_access` a partir de
`status` y `current_period_end`.
"""

import logging
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from app.billing import checkout_text, pricing
from app.billing.coupon_codes import normalize_code
from app.billing.periods import next_period
from app.billing.pricing import CouponRejection
from app.billing.schedule import PENDING_PAYMENT_WINDOW, first_charge_at
from app.core import billing_profiles, credit_notes, invoices, legal, price_changes
from app.core.access import has_access
from app.models import Coupon, CouponRedemption, Payment, Plan, Subscription, User
from app.models.user import LIVE_SUBSCRIPTION_STATUSES
from app.payments.base import (
    BUYER_FIELDS,
    BuyerField,
    ChargePeriod,
    CheckoutOrder,
    CheckoutPage,
    CheckoutRejected,
    PaymentMethodOption,
    PaymentProvider,
    PaymentProviderError,
    PaymentSource,
    ProviderTransaction,
    RecurringOrder,
)

logger = logging.getLogger(__name__)

# Con estos estados la suscripcion tiene un periodo pagado que cuenta.
_STATUSES_WITH_PAID_PERIOD = ("active", "canceled", "past_due")
# Accesos que no salen de una suscripcion: a esas cuentas no se les cobra.
_ACCESS_WITHOUT_SUBSCRIPTION = ("admin", "full", "invited")

#: Lo que queda en `failure_reason` cuando el proveedor no contesto al cobrar.
#: Un pago en ese estado todavia se puede resolver si despues llega su evento.
NO_PROVIDER_RESPONSE = "El proveedor no respondió al iniciar el cobro"


class SubscribeError(Exception):
    """Por que no se pudo completar la operacion. `code` viaja al cliente."""

    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        *,
        coupon_reason: CouponRejection | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.coupon_reason = coupon_reason


#: Lo que se le dice al cliente cuando la pasarela no crea la orden.
CHECKOUT_FAILED = "No se pudo crear la orden en la pasarela"

#: El idioma de la pagina de pago de la renovacion automatica.
RECURRING_LANGUAGE = "es"

#: Largo maximo de cada dato del comprador. El manual de Tipster Page no fija
#: uno; estos alcanzan para un nombre, un documento o un telefono.
BUYER_FIELD_MAX = {"firstName": 80, "lastName": 80, "personalId": 40, "phone": 30}


@dataclass(frozen=True)
class CheckoutChoice:
    """El medio de pago que el cliente eligio en la pantalla de pago, con el
    pais y los datos que pide ese medio. Los datos viajan a la pasarela y no
    se guardan (decidido el 2026-11-03)."""

    method: str
    country: str | None
    buyer: dict[BuyerField, str]


@dataclass(frozen=True)
class CheckoutUrls:
    """A donde vuelve el navegador y a donde avisa la pasarela."""

    url_ok: str
    url_ko: str
    notification_url: str


@dataclass(frozen=True)
class Settlement:
    """Lo que paso al aplicar una transaccion a un pago."""

    payment: Payment
    #: Esta llamada resolvio el pago. False si ya estaba resuelto o sigue pendiente.
    changed: bool = False
    #: Esta llamada activo la suscripcion (alta, o volver despues de vencida).
    activated: bool = False
    #: Esta llamada dejo un cobro automatico de renovacion sin aprobar.
    renewal_failed: bool = False
    #: Esta llamada anulo un pago que estaba aprobado y retiro su periodo.
    reversed: bool = False
    #: El cobro sigue pendiente porque el banco pide que el titular se
    #: autentique (3DS): el enlace para hacerlo.
    authentication_url: str | None = None
    #: El cobro de renovacion se rechazo sin admitir otro intento con esa
    #: tarjeta: queda bloqueada hasta que el cliente guarde otra.
    card_blocked: bool = False


@dataclass(frozen=True)
class StartedPayment:
    payment: Payment
    subtotal_cents: int
    #: Solo en el alta con medio de pago guardado: lo que respondio el cobro.
    settlement: Settlement | None = None
    #: Solo en el pago manual: la pagina con la que el navegador sigue a la
    #: pasarela. Se le entrega una sola vez (`core/checkout_pages`).
    checkout: CheckoutPage | None = None
    #: Solo en el alta de la renovacion automatica: la pagina de la pasarela
    #: donde el cliente paga el primer periodo y guarda la tarjeta.
    redirect_url: str | None = None


def live_subscription(db: Session, user_id: uuid.UUID) -> Subscription | None:
    """La suscripcion pendiente, activa o en mora de la cuenta. Hay a lo sumo una."""
    return db.scalar(
        select(Subscription).where(
            Subscription.user_id == user_id,
            Subscription.status.in_(LIVE_SUBSCRIPTION_STATUSES),
        )
    )


def current_subscription(db: Session, user_id: uuid.UUID) -> Subscription | None:
    """La suscripcion que se le muestra a la cuenta: la del periodo pagado mas
    reciente, vigente o no. Una que nunca se pago (`pending`) no cuenta."""
    return db.scalar(
        select(Subscription)
        .where(
            Subscription.user_id == user_id,
            Subscription.status.in_((*_STATUSES_WITH_PAID_PERIOD, "expired")),
            Subscription.current_period_end.is_not(None),
        )
        .order_by(Subscription.current_period_end.desc())
        .limit(1)
    )


def coupon_terms(
    db: Session, coupon: Coupon, user: User, now: datetime
) -> pricing.CouponTerms:
    """Lo que `pricing.quote` necesita saber de un cupon para esta cuenta.

    Un pago abierto con el cupon por otra cuenta le reserva un cupo del tope
    hasta que se resuelve o se da por abandonado (decidido por el usuario el
    2026-11-12, auditoria de seguridad): sin la reserva, varias cuentas abrian
    pagos a la vez y todas recibian el descuento al aprobarse. Los pagos
    abiertos de esta misma cuenta no cuentan: reintentar con el cupon reemplaza
    al pago abandonado.
    """
    already_used = (
        db.scalar(
            select(CouponRedemption.id).where(
                CouponRedemption.coupon_id == coupon.id, CouponRedemption.user_id == user.id
            )
        )
        is not None
    )
    redeemed_by = select(CouponRedemption.user_id).where(
        CouponRedemption.coupon_id == coupon.id
    )
    reserved = db.scalar(
        select(func.count(func.distinct(Payment.user_id))).where(
            Payment.coupon_id == coupon.id,
            Payment.status == "pending",
            Payment.created_at > now - PENDING_PAYMENT_WINDOW,
            Payment.user_id.is_not(None),
            Payment.user_id != user.id,
            Payment.user_id.not_in(redeemed_by),
        )
    )
    return pricing.CouponTerms(
        kind=pricing.CouponKind(coupon.kind),
        value=coupon.value,
        currency=coupon.currency,
        active=coupon.active,
        valid_from=coupon.valid_from,
        valid_until=coupon.valid_until,
        max_redemptions=coupon.max_redemptions,
        redemptions_count=coupon.redemptions_count + (reserved or 0),
        plan_ids=frozenset(str(p.id) for p in coupon.plans),
        already_used_by_user=already_used,
    )


def renewal_discount(db: Session, subscription: Subscription) -> pricing.RenewalDiscount | None:
    """El descuento que la suscripcion todavia lleva, para `pricing.renewal_quote`."""
    if subscription.coupon_id is None:
        return None
    coupon = db.get(Coupon, subscription.coupon_id)
    if coupon is None:
        return None
    return pricing.RenewalDiscount(
        kind=pricing.CouponKind(coupon.kind),
        value=coupon.value,
        currency=coupon.currency,
        periods_remaining=subscription.discount_periods_remaining,
    )


def in_force(subscription: Subscription, now: datetime) -> bool:
    """Tiene un periodo pagado que todavia no vence."""
    return (
        subscription.status in _STATUSES_WITH_PAID_PERIOD
        and subscription.current_period_end is not None
        and subscription.current_period_end > now
    )


def _check_can_pay(db: Session, user: User, now: datetime) -> None:
    """Requisitos de la cuenta para pagar (§3.4)."""
    if not user.is_active:
        raise SubscribeError(403, "suspended", "Tu cuenta está suspendida.")
    if not user.email_verified:
        raise SubscribeError(
            403, "email_not_verified", "Confirma tu correo antes de suscribirte."
        )
    if legal.pending_consent(db, user).any:
        raise SubscribeError(
            403,
            "consent_required",
            "Antes de suscribirte debes aceptar la versión vigente de los documentos legales.",
        )
    # Un administrador o una cuenta con acceso manual ya entra a la mesa sin
    # pagar (decidido el 2026-10-13): no se le ofrece suscribirse.
    if has_access(db, user, now).reason in _ACCESS_WITHOUT_SUBSCRIPTION:
        raise SubscribeError(
            409, "already_has_access", "Tu cuenta ya tiene acceso: no necesita una suscripción."
        )
    # La factura va a cada comprador, con su nombre y su documento (§3.17,
    # "Paso 5.4", punto 8): no se abre un pago sin los datos de facturacion. La
    # direccion y la ciudad, solo con la emision automatica encendida.
    if billing_profiles.for_payment(db, user.id) is None:
        raise SubscribeError(
            409,
            "billing_profile_required",
            "Completa tus datos de facturación antes de pagar.",
        )


def checkout_method(
    provider: PaymentProvider, choice: CheckoutChoice | None, amount_cents: int, currency: str
) -> PaymentMethodOption:
    """Valida el medio que eligio el cliente contra el catalogo de la pasarela.

    Se llama antes de escribir nada. El catalogo se vuelve a pedir aqui: lo que
    mando el navegador solo dice que se eligio. Revisa que el medio exista
    para ese pais, que admita el monto (la pasarela rechaza uno fuera de su
    rango) y que vengan los datos que pide, y ninguno mas.
    """
    if choice is None or not choice.method:
        raise SubscribeError(400, "payment_method_required", "Elige un medio de pago.")
    try:
        methods = provider.payment_methods(choice.country)
    except PaymentProviderError as exc:
        raise SubscribeError(
            502,
            "provider_unavailable",
            "No pudimos consultar los medios de pago. Intenta de nuevo en unos minutos.",
        ) from exc
    method = next((m for m in methods if m.key == choice.method), None)
    if method is None or (method.countries and choice.country not in method.countries):
        raise SubscribeError(
            400, "payment_method_unavailable", "Ese medio de pago no está disponible en tu país."
        )
    if method.currency != currency or not method.min_cents <= amount_cents <= method.max_cents:
        raise SubscribeError(
            400, "amount_out_of_range", "Ese medio de pago no admite el monto de este pago."
        )
    for name in BUYER_FIELDS:
        value = choice.buyer.get(name, "").strip()
        if name in method.fields and not value:
            raise SubscribeError(
                400, "buyer_field_required", "Completa los datos que pide el medio de pago."
            )
        if len(value) > BUYER_FIELD_MAX[name]:
            raise SubscribeError(
                400, "buyer_field_too_long", "Uno de los datos del medio de pago es demasiado largo."
            )
    return method


def recurring_method(
    provider: PaymentProvider, choice: CheckoutChoice | None, amount_cents: int, currency: str
) -> tuple[PaymentMethodOption, str]:
    """Valida que la pasarela ofrezca la renovacion automatica en el pais del
    cliente y por ese monto. Se llama antes de escribir nada. Devuelve el medio
    y el pais, que la pasarela exige en el alta."""
    country = choice.country if choice is not None else None
    if not country:
        raise SubscribeError(400, "country_required", "Elige tu país.")
    try:
        method = provider.recurring_method(country)
    except PaymentProviderError as exc:
        raise SubscribeError(
            502,
            "provider_unavailable",
            "No pudimos consultar los medios de pago. Intenta de nuevo en unos minutos.",
        ) from exc
    if method is None:
        raise SubscribeError(
            503, "automatic_unavailable", "La renovación automática todavía no está disponible."
        )
    if method.currency != currency or not method.min_cents <= amount_cents <= method.max_cents:
        raise SubscribeError(
            400, "amount_out_of_range", "La renovación automática no admite el monto de este pago."
        )
    return method, country


def checkout_country(db: Session, user_id: uuid.UUID, choice: CheckoutChoice) -> str:
    """El pais que lleva la orden de un pago unico. Se llama antes de escribir nada.

    La pasarela lo exige en todo pago unico desde el 2026-12-31 (aviso de
    Tipster Page del 2026-12-21), tambien con tarjeta. Es el que eligio el
    cliente en la pantalla de pago; con "Otro pais" no eligio ninguno, y va el
    de sus datos de facturacion, que ya son obligatorios para pagar.
    """
    country = choice.country or _profile_country(db, user_id)
    if not country:
        raise SubscribeError(400, "country_required", "Elige tu país.")
    return country


def _buyer_for(method: PaymentMethodOption, choice: CheckoutChoice) -> dict[BuyerField, str]:
    """Solo los datos que pide el medio: lo demas que mando el navegador no sale."""
    return {name: choice.buyer[name].strip() for name in method.fields}


def _open_checkout(
    db: Session,
    provider: PaymentProvider,
    payment: Payment,
    plan: Plan,
    method: PaymentMethodOption,
    choice: CheckoutChoice,
    country: str,
    urls: CheckoutUrls,
    now: datetime,
) -> CheckoutPage:
    """Crea la orden en la pasarela, una sola vez por pago (decidido el
    2026-11-03). El pago ya esta confirmado en la base.

    Si la pasarela no la crea, el pago queda en `error` sin transaccion: no se
    cobro nada, y si del lado de ella si quedo una orden (EBANX sin redireccion,
    manual V2 §7.2), su aviso todavia lo puede resolver.
    """
    order = CheckoutOrder(
        reference=payment.reference,
        amount_cents=payment.amount_cents,
        currency=payment.currency,
        product_code=plan.code,
        product_name=checkout_text.product_name(plan.name),
        product_description=checkout_text.product_description(plan.interval, plan.interval_count),
        method=method.key,
        country=country,
        url_ok=urls.url_ok,
        url_ko=urls.url_ko,
        notification_url=urls.notification_url,
        buyer=_buyer_for(method, choice),
    )
    try:
        page = provider.start_checkout(order)
    except PaymentProviderError as exc:
        payment.status = "error"
        payment.failure_reason = CHECKOUT_FAILED
        payment.resolved_at = now
        db.commit()
        if isinstance(exc, CheckoutRejected):
            raise SubscribeError(
                400,
                "checkout_rejected",
                "La pasarela no aceptó el pago con esos datos. Revísalos o elige otro medio.",
            ) from None
        raise SubscribeError(
            502,
            "provider_unavailable",
            "No pudimos abrir el pago. Intenta de nuevo en unos minutos.",
        ) from None
    if provider.lookup_by_reference:
        # La orden ya existe en la pasarela, con nuestra referencia como id: es
        # lo que se reconsulta (tambien desde el admin), y el pago cuenta como
        # un cobro en proceso mientras siga pendiente.
        payment.provider_transaction_id = payment.reference
        db.commit()
    return page


def start_payment(
    db: Session,
    *,
    user: User,
    plan_id: uuid.UUID,
    coupon_code: str | None,
    provider: PaymentProvider,
    now: datetime,
    renewal_mode: str = "manual",
    choice: CheckoutChoice | None = None,
    urls: Callable[[Payment], CheckoutUrls] | None = None,
) -> StartedPayment:
    """Abre el pago de un periodo y lo confirma en la base.

    Sin una suscripcion vigente es el alta: precio del plan menos el cupon, si
    aplica. Con `renewal_mode="automatic"` crea el alta en la pasarela y
    devuelve su pagina (`redirect_url`), donde el cliente paga el primer
    periodo y guarda la tarjeta (paso 5.3b); de `choice` solo cuenta el pais.
    Con `manual`, crea la orden en la pasarela con el medio que eligio el
    cliente (`choice`) y devuelve la pagina con la que el navegador sigue a
    pagar. `urls` dice, para el pago ya creado, a donde vuelve el navegador y
    a donde avisa la pasarela.

    Con una suscripcion vigente de pago manual, es el pago del periodo
    siguiente del mismo plan: precio congelado, con el descuento que todavia
    lleve la suscripcion.
    """
    if not provider.enabled:
        raise SubscribeError(503, "payments_unavailable", "El pago todavía no está disponible.")
    _check_can_pay(db, user, now)
    automatic = renewal_mode == "automatic"
    if urls is None:
        raise ValueError("El pago necesita las URL de regreso y de aviso")

    # Serializa los intentos simultaneos de la misma cuenta.
    db.execute(select(User.id).where(User.id == user.id).with_for_update())
    subscription = live_subscription(db, user.id)
    code = normalize_code(coupon_code or "")

    if (
        subscription is not None
        and subscription.status != "pending"
        and not in_force(subscription, now)
    ):
        # Su periodo ya termino: es lo mismo que haria el job de renovaciones.
        # Lo que sigue es un alta nueva.
        subscription.status = "expired"
        subscription.next_charge_at = None
        db.flush()
        subscription = None

    recurring_country: str | None = None
    if subscription is not None and subscription.status != "pending":
        # Periodo siguiente de una suscripcion pagada y todavia vigente.
        if subscription.renewal_mode == "automatic":
            raise SubscribeError(
                409,
                "renews_automatically",
                "Tu suscripción se renueva sola: no hace falta pagar el siguiente período.",
            )
        if automatic:
            # Con un periodo ya pagado no hay nada que cobrar ahora: el cambio de
            # modo es `start_card_setup`, sin pago.
            raise SubscribeError(
                409,
                "mode_change_in_account",
                "Ya tienes un período pagado. Para que se renueve sola, activa la "
                "renovación automática desde tu cuenta.",
            )
        if subscription.plan_id != plan_id:
            raise SubscribeError(
                409,
                "other_plan",
                "Ya tienes una suscripción a otro plan. Para cambiar de plan, espera a que "
                "termine el período que ya pagaste.",
            )
        if code:
            raise SubscribeError(
                400,
                "coupon_only_on_first_payment",
                "Los cupones solo aplican al primer pago de una suscripción.",
            )
        plan = subscription.plan
        kind = "renewal"
        # Un precio nuevo trasladado cuya fecha ya llego (§4.10).
        price_changes.apply_due(db, now, subscription.id)
        quote = pricing.renewal_quote(
            subscription.price_cents, subscription.currency, renewal_discount(db, subscription)
        )
        coupon_id = subscription.coupon_id if quote.discount_cents > 0 else None
        method = checkout_method(provider, choice, quote.total_cents, quote.currency)
    else:
        found = db.get(Plan, plan_id)
        # Un plan desactivado ya no se ofrece: para quien paga, no existe.
        if found is None or not found.active:
            raise SubscribeError(404, "plan_not_found", "Plan no encontrado")
        plan = found
        kind = "initial"
        # Bloqueado: dos cuentas no pueden tomar a la vez el ultimo cupo del
        # tope (la reserva de `coupon_terms` cuenta los pagos abiertos).
        coupon = (
            db.scalar(select(Coupon).where(Coupon.code == code).with_for_update())
            if code
            else None
        )
        if code and coupon is None:
            raise _coupon_rejected(CouponRejection.not_found)
        quote = pricing.quote(
            pricing.PlanPrice(id=str(plan.id), price_cents=plan.price_cents, currency=plan.currency),
            coupon_terms(db, coupon, user, now) if coupon is not None else None,
            now,
        )
        # Al cotizar, un cupon que no aplica no es un error. Al pagar si: cobrar
        # el precio completo a quien escribio un codigo seria una sorpresa.
        if quote.coupon_rejection is not None:
            raise _coupon_rejected(quote.coupon_rejection)
        coupon_id = coupon.id if coupon is not None else None
        if automatic:
            # Antes de escribir nada: que la pasarela la ofrezca por ese monto.
            method = None
            _, recurring_country = recurring_method(
                provider, choice, quote.total_cents, quote.currency
            )
        else:
            method = checkout_method(provider, choice, quote.total_cents, quote.currency)

        if subscription is None:
            subscription = Subscription(user_id=user.id, status="pending")
            db.add(subscription)
        # Una suscripcion que nunca se pago se reutiliza con lo que se eligio ahora.
        subscription.plan_id = plan.id
        subscription.provider = provider.name
        subscription.price_cents = quote.subtotal_cents
        subscription.currency = quote.currency
        subscription.coupon_id = coupon_id
        subscription.renewal_mode = "automatic" if automatic else "manual"
        # La tarjeta llega con el primer pago aprobado (`_note_saved_source`).
        subscription.payment_source_id = None
        subscription.payment_source_type = None
        subscription.provider_subscription_id = None
        subscription.card_brand = None
        subscription.card_last4 = None
        db.flush()

    order_country = (
        checkout_country(db, user.id, choice)
        if method is not None and choice is not None
        else None
    )

    payment = Payment(
        subscription_id=subscription.id,
        user_id=user.id,
        plan_id=plan.id,
        coupon_id=coupon_id,
        provider=provider.name,
        # Una referencia nueva por intento: una pasarela puede rechazar una repetida.
        reference=f"SA-{uuid.uuid4().hex}",
        kind=kind,
        amount_cents=quote.total_cents,
        currency=quote.currency,
        discount_cents=quote.discount_cents,
        status="pending",
    )
    db.add(payment)
    db.commit()
    db.refresh(payment)

    checkout: CheckoutPage | None = None
    redirect_url: str | None = None
    if recurring_country is not None:
        redirect_url = _open_recurring(
            db, provider, payment, plan, user, recurring_country, urls(payment), now
        )
    elif method is not None and choice is not None and order_country is not None:
        checkout = _open_checkout(
            db, provider, payment, plan, method, choice, order_country, urls(payment), now
        )
    return StartedPayment(
        payment=payment,
        subtotal_cents=quote.subtotal_cents,
        checkout=checkout,
        redirect_url=redirect_url,
    )


def _open_recurring(
    db: Session,
    provider: PaymentProvider,
    payment: Payment,
    plan: Plan,
    user: User,
    country: str,
    urls: CheckoutUrls,
    now: datetime,
) -> str:
    """Crea el alta de la renovacion automatica en la pasarela, una sola vez
    por pago, y devuelve su pagina. El pago ya esta confirmado en la base.

    Como en `_open_checkout`: si la pasarela no la crea, el pago queda en
    `error` y no se cobro nada. Si la crea, el pago queda pendiente con el id
    con que se reconsulta hasta que el cliente pague en esa pagina.
    """
    order = RecurringOrder(
        reference=payment.reference,
        amount_cents=payment.amount_cents,
        currency=payment.currency,
        product_code=plan.code,
        product_name=checkout_text.product_name(plan.name),
        interval=plan.interval,
        interval_count=plan.interval_count,
        email=user.email,
        country=country,
        language=RECURRING_LANGUAGE,
        url_ok=urls.url_ok,
        url_ko=urls.url_ko,
        notification_url=urls.notification_url,
    )
    try:
        started = provider.start_recurring(order)
    except PaymentProviderError as exc:
        payment.status = "error"
        payment.failure_reason = CHECKOUT_FAILED
        payment.resolved_at = now
        db.commit()
        if isinstance(exc, CheckoutRejected):
            raise SubscribeError(
                400,
                "checkout_rejected",
                "La pasarela no aceptó la renovación automática con esos datos.",
            ) from None
        raise SubscribeError(
            502,
            "provider_unavailable",
            "No pudimos abrir el pago. Intenta de nuevo en unos minutos.",
        ) from None
    payment.provider_transaction_id = started.transaction_id
    db.commit()
    return started.checkout_url


def source_of(subscription: Subscription) -> PaymentSource | None:
    """El medio de pago guardado de la suscripcion, como lo espera el proveedor."""
    if subscription.payment_source_id is None or subscription.payment_source_type is None:
        return None
    return PaymentSource(
        id=subscription.payment_source_id,
        type=subscription.payment_source_type,
        brand=subscription.card_brand,
        last4=subscription.card_last4,
        agreement_id=subscription.provider_subscription_id,
    )


def charge_payment(
    db: Session,
    provider: PaymentProvider,
    payment: Payment,
    source: PaymentSource,
    customer_email: str,
    period: ChargePeriod,
    now: datetime,
) -> Settlement | None:
    """Cobra un pago ya guardado a un medio de pago y aplica lo que responda el
    proveedor. Devuelve None si el proveedor no contesto: el pago queda en
    `error`, sin transaccion, y todavia lo puede resolver un evento posterior.
    """
    try:
        transaction = provider.charge(
            reference=payment.reference,
            amount_cents=payment.amount_cents,
            currency=payment.currency,
            customer_email=customer_email,
            source=source,
            period=period,
        )
    except PaymentProviderError:
        logger.warning("El proveedor no respondio al cobrar el pago %s", payment.id)
        payment.status = "error"
        payment.failure_reason = NO_PROVIDER_RESPONSE
        payment.resolved_at = now
        db.commit()
        return None
    return apply_transaction(db, transaction, now)


def _coupon_rejected(reason: CouponRejection) -> SubscribeError:
    return SubscribeError(
        400, "coupon_rejected", COUPON_MESSAGES[reason], coupon_reason=reason
    )


# Lo que se le dice al cliente por cada motivo. Ninguno promete nada.
COUPON_MESSAGES: dict[CouponRejection, str] = {
    CouponRejection.not_found: "Ese código no existe.",
    CouponRejection.inactive: "Ese cupón ya no está disponible.",
    CouponRejection.not_started: "Ese cupón todavía no está vigente.",
    CouponRejection.expired: "Ese cupón ya venció.",
    CouponRejection.exhausted: "Ese cupón ya no tiene cupos.",
    CouponRejection.other_plan: "Ese cupón no aplica a este plan.",
    CouponRejection.currency_mismatch: "Ese cupón no aplica a la moneda de este plan.",
    CouponRejection.already_used: "Ya usaste ese cupón.",
    CouponRejection.covers_total: "Ese cupón no se puede usar con este plan.",
}


def _resolvable(payment: Payment, transaction: ProviderTransaction) -> bool:
    """Un pago que todavia admite la respuesta del proveedor.

    - El pendiente.
    - El que quedo en `error` porque el proveedor no contesto al cobrar o al
      crear la orden: si el cobro si llego a hacerse, su evento lo dira despues.
    - El rechazado, solo para aprobarlo: en Tipster Page un pago en `error`
      pasa a `paid` si el comprador reintenta la misma operacion (manual V2
      §10). La reconsulta es la fuente de verdad: si dice aprobado, el dinero
      salio y el periodo se concede. Un rechazo no se vuelve a rechazar.
    """
    return (
        payment.status == "pending"
        or (payment.status == "error" and payment.provider_transaction_id is None)
        or (payment.status == "declined" and transaction.status == "approved")
    )


def _reversible(payment: Payment, transaction: ProviderTransaction) -> bool:
    """Un pago aprobado que el proveedor reporta anulado despues (§4.3).

    Es lo unico que mueve un pago ya resuelto, y solo una vez: anulado, deja de
    ser reversible. Tiene que ser la misma transaccion que lo aprobo.
    """
    return (
        payment.status == "approved"
        and transaction.status == "voided"
        and payment.provider_transaction_id == transaction.id
    )


def apply_transaction(
    db: Session,
    transaction: ProviderTransaction,
    now: datetime,
    *,
    before_commit: Callable[[Payment], None] | None = None,
) -> Settlement | None:
    """Aplica al pago lo que el proveedor reporta de su transaccion. Hace commit.

    `transaction` debe venir de la API del proveedor (`fetch_transaction` o la
    respuesta de `charge`). Devuelve None si la referencia no es de ningun pago
    nuestro.

    `before_commit` recibe el pago ya con lo que se aplico, justo antes de
    confirmar: lo usa el admin para que su fila de bitacora quede en la misma
    transaccion que el cambio. Con el, la llamada confirma aunque no cambie
    nada (la fila dice que se reconsulto).
    """
    payment = db.scalar(
        select(Payment).where(Payment.reference == transaction.reference).with_for_update()
    )
    if payment is None:
        db.rollback()
        return None
    if _reversible(payment, transaction):
        _reverse_period(db, payment, transaction, now)
        # Su factura: si no se emitio, ya no se emite; si la DIAN la acepto,
        # lleva nota credito (la contadora, 2026-11-11; core/credit_notes).
        credit_notes.on_reversal(db, payment, refund=None, now=now)
        _commit(db, payment, before_commit)
        return Settlement(payment=payment, changed=True, reversed=True)
    # Idempotencia: un pago resuelto no se vuelve a tocar.
    if not _resolvable(payment, transaction):
        if before_commit is None:
            db.rollback()
        else:
            _commit(db, payment, before_commit)
        return Settlement(payment=payment)

    payment.provider_transaction_id = transaction.id
    if transaction.status == "pending":
        payment.status = "pending"
        payment.failure_reason = None
        payment.resolved_at = None
        _commit(db, payment, before_commit)
        return Settlement(payment=payment, authentication_url=transaction.authentication_url)

    payment.resolved_at = now
    activated = False
    renewal_failed = False
    card_blocked = False
    if transaction.status != "approved":
        payment.status = transaction.status
        payment.failure_reason = transaction.status_message
        renewal_failed = _note_failed_renewal(db, payment)
        if renewal_failed and transaction.retry_allowed is False:
            card_blocked = _block_source(db, payment)
    elif (transaction.amount_cents, transaction.currency) != (
        payment.amount_cents,
        payment.currency,
    ):
        # Aprobada, pero por un monto que no es el que se pidio cobrar: no se
        # concede nada y alguien tiene que mirarlo.
        payment.status = "error"
        payment.failure_reason = (
            f"El proveedor reporta {transaction.amount_cents} {transaction.currency}; "
            f"se esperaban {payment.amount_cents} {payment.currency}"
        )
        logger.error("Pago %s: monto o moneda no coinciden con la transaccion", payment.id)
    elif transaction.product_code is not None and transaction.product_code != _plan_code(
        db, payment
    ):
        # Aprobada, pero por otro producto: tampoco se concede nada (decidido
        # el 2026-11-03: la reconsulta compara el monto y el plan).
        payment.status = "error"
        payment.failure_reason = (
            f"El proveedor reporta el producto {transaction.product_code[:50]}; "
            "no es el plan de este pago"
        )
        logger.error("Pago %s: el producto no coincide con el plan", payment.id)
    else:
        payment.status = "approved"
        payment.failure_reason = None
        activated = _grant_period(db, payment, now)
        _note_saved_source(db, payment, transaction)
        # Su factura nace aqui, en la misma transaccion (§3.17, paso 5.2).
        invoices.create_pending(db, payment)
    _note_card_brand(db, payment, transaction)
    _commit(db, payment, before_commit)
    return Settlement(
        payment=payment,
        changed=True,
        activated=activated,
        renewal_failed=renewal_failed,
        card_blocked=card_blocked,
    )


def requery_agreement(
    db: Session,
    provider: PaymentProvider,
    *,
    agreement_id: str | None,
    external_reference: str | None,
    now: datetime,
) -> list[Settlement]:
    """Reconsulta los pagos pendientes de una suscripcion de la pasarela.

    Lo pide un aviso de esa suscripcion (paso 5.3b), que solo dice cual
    mirar: el pago del alta (su `external_reference` es nuestra referencia) y
    los cobros pendientes de la suscripcion que la tiene guardada. Lo que se
    aplica es la reconsulta, con `apply_transaction`. Lanza
    `PaymentProviderError` si la pasarela no responde: el aviso se reintenta.
    """
    conditions = []
    if external_reference:
        conditions.append(Payment.reference == external_reference)
    if agreement_id:
        conditions.append(
            Payment.subscription_id.in_(
                select(Subscription.id).where(Subscription.provider_subscription_id == agreement_id)
            )
        )
    if not conditions:
        return []
    payments = list(
        db.scalars(
            select(Payment).where(
                Payment.provider == provider.name,
                Payment.status == "pending",
                Payment.provider_transaction_id.is_not(None),
                or_(*conditions),
            )
        )
    )
    db.rollback()
    settlements: list[Settlement] = []
    for payment in payments:
        assert payment.provider_transaction_id is not None
        transaction = provider.fetch_transaction(payment.provider_transaction_id)
        if transaction is None or transaction.reference != payment.reference:
            continue
        settlement = apply_transaction(db, transaction, now)
        if settlement is not None:
            settlements.append(settlement)
    return settlements


def _plan_code(db: Session, payment: Payment) -> str | None:
    plan = db.get(Plan, payment.plan_id) if payment.plan_id is not None else None
    return plan.code if plan is not None else None


def _commit(db: Session, payment: Payment, before_commit: Callable[[Payment], None] | None) -> None:
    if before_commit is not None:
        before_commit(payment)
    db.commit()
    db.refresh(payment)


def _reverse_period(
    db: Session, payment: Payment, transaction: ProviderTransaction, now: datetime
) -> None:
    """Un pago aprobado quedo anulado: se retira el periodo que habia comprado.

    Decidido el 2026-10-14 (§4.8). Solo se retira solo si ese periodo es el
    ultimo de la suscripcion: entonces el vencimiento vuelve a donde estaba
    antes del pago, y si con eso ya paso, la suscripcion vence y el acceso cae
    en el acto. Si despues ya se pago otro periodo, no se toca nada y queda la
    nota para que un administrador lo revise.

    Si el periodo anterior todavia corre (un cobro de renovacion anticipado que
    se anulo), la renovacion automatica se cancela: volver a cobrar a quien le
    anularon un cobro lo decide una persona, no el job.
    """
    payment.status = "voided"
    payment.reversed_at = now
    payment.failure_reason = transaction.status_message
    subscription = (
        db.scalar(
            select(Subscription)
            .where(Subscription.id == payment.subscription_id)
            .with_for_update()
        )
        if payment.subscription_id is not None
        else None
    )
    if subscription is None or payment.period_start is None or payment.period_end is None:
        payment.reversal_note = (
            "Anulado después de aprobado. No hay una suscripción a la cual retirarle el período."
        )
        logger.error("Pago %s anulado despues de aprobado, sin suscripcion", payment.id)
        return
    if subscription.current_period_end != payment.period_end:
        payment.reversal_note = (
            "Anulado después de aprobado. La suscripción ya tiene un período posterior, así "
            "que no se retiró nada: revisarlo a mano."
        )
        logger.error("Pago %s anulado despues de aprobado, con un periodo posterior", payment.id)
        return

    subscription.current_period_end = payment.period_start
    if (
        payment.kind == "renewal"
        and payment.discount_cents > 0
        and subscription.discount_periods_remaining is not None
    ):
        # Esa renovacion habia gastado un periodo con descuento.
        subscription.discount_periods_remaining += 1
    if payment.period_start <= now:
        subscription.status = "expired"
        subscription.next_charge_at = None
        payment.reversal_note = "Anulado después de aprobado. Se retiró el período y el acceso terminó."
    elif subscription.renewal_mode == "automatic" and subscription.status in ("active", "past_due"):
        stop_renewal(subscription, now)
        payment.reversal_note = (
            "Anulado después de aprobado. Se retiró el período; el anterior sigue vigente y la "
            "renovación automática quedó cancelada."
        )
    else:
        payment.reversal_note = (
            "Anulado después de aprobado. Se retiró el período; el anterior sigue vigente."
        )


def _note_card_brand(db: Session, payment: Payment, transaction: ProviderTransaction) -> None:
    """Anota la marca de la tarjeta guardada con la del primer cobro resuelto.

    El proveedor no la informa al guardar la tarjeta, solo al cobrarle. Si el
    cobro fue a otra tarjeta (la que el cliente tenia antes de cambiarla), su
    marca no es la de la guardada: se comparan los ultimos cuatro digitos.
    """
    if transaction.card_brand is None or payment.subscription_id is None:
        return
    subscription = db.get(Subscription, payment.subscription_id)
    if (
        subscription is not None
        and subscription.payment_source_id is not None
        and subscription.payment_source_type == "CARD"
        and subscription.card_brand is None
        and transaction.card_last4 in (None, subscription.card_last4)
    ):
        subscription.card_brand = transaction.card_brand


def _note_saved_source(db: Session, payment: Payment, transaction: ProviderTransaction) -> None:
    """El alta de la renovacion automatica se aprobo: la suscripcion se renueva
    con la tarjeta que quedo guardada en la pasarela con ese pago (paso 5.3b).

    Se toma de la transaccion aprobada y no de cuando se abrio la pagina: si el
    cliente abrio dos y pago las dos, la tarjeta es la del ultimo pago aprobado.
    """
    source = transaction.saved_source
    if source is None or payment.kind != "initial" or payment.user_id is None:
        return
    subscription = live_subscription(db, payment.user_id)
    if subscription is None or subscription.renewal_mode != "automatic":
        return
    if subscription.provider_subscription_id not in (None, source.agreement_id):
        logger.error(
            "Pago %s: la suscripcion %s ya tenia otra suscripcion en la pasarela; "
            "revisar si corresponde cancelar la anterior",
            payment.id,
            subscription.id,
        )
    subscription.payment_source_id = source.id
    subscription.payment_source_type = source.type
    subscription.provider_subscription_id = source.agreement_id
    subscription.card_brand = source.brand
    subscription.card_last4 = source.last4


def _note_failed_renewal(db: Session, payment: Payment) -> bool:
    """Un cobro automatico de renovacion que no se aprobo deja la suscripcion
    en mora (§3.5). El acceso no cambia: el periodo pagado sigue corriendo."""
    if payment.kind != "renewal" or payment.subscription_id is None:
        return False
    subscription = db.scalar(
        select(Subscription).where(Subscription.id == payment.subscription_id).with_for_update()
    )
    if (
        subscription is None
        or subscription.renewal_mode != "automatic"
        or subscription.status not in ("active", "past_due")
    ):
        return False
    subscription.status = "past_due"
    subscription.retry_count += 1
    return True


def _block_source(db: Session, payment: Payment) -> bool:
    """La pasarela rechazo el cobro sin admitir otro intento con esa tarjeta
    (decidido por el usuario el 2026-11-17): no se le vuelve a cobrar hasta
    que el cliente guarde otra. Si no la cambia, vence en su fecha."""
    subscription = db.get(Subscription, payment.subscription_id) if payment.subscription_id else None
    if subscription is None:
        return False
    subscription.payment_source_blocked = True
    return True


def _grant_period(db: Session, payment: Payment, now: datetime) -> bool:
    """El pago aprobado activa la suscripcion y fija hasta cuando vale.

    Devuelve si la suscripcion se activo (alta, o volver despues de vencida).
    """
    subscription = (
        db.scalar(
            select(Subscription)
            .where(Subscription.id == payment.subscription_id)
            .with_for_update()
        )
        if payment.subscription_id is not None
        else None
    )
    if subscription is None and payment.user_id is not None:
        # Su suscripcion pendiente se descarto (al reanudar o cambiar de modo)
        # con este pago en curso: el periodo va a la que la cuenta tiene viva.
        subscription = db.scalar(
            select(Subscription)
            .where(
                Subscription.user_id == payment.user_id,
                Subscription.status.in_(LIVE_SUBSCRIPTION_STATUSES),
            )
            .with_for_update()
        )
    if subscription is None or payment.user_id is None:
        # La cuenta se elimino con el pago en curso. Queda aprobado, sin a quien
        # darle el periodo.
        logger.error("Pago %s aprobado sin suscripcion a la cual aplicarlo", payment.id)
        return False

    # Un pago viejo de una suscripcion que ya no es la de la cuenta extiende la
    # que si lo es, para no chocar con "una sola suscripcion viva".
    if subscription.status not in LIVE_SUBSCRIPTION_STATUSES:
        subscription = live_subscription(db, payment.user_id) or subscription
    first_activation = subscription.status == "pending" or subscription.current_period_end is None

    paid_until = db.scalar(
        select(Subscription.current_period_end)
        .where(
            Subscription.user_id == payment.user_id,
            Subscription.status.in_(_STATUSES_WITH_PAID_PERIOD),
            Subscription.current_period_end.is_not(None),
        )
        .order_by(Subscription.current_period_end.desc())
        .limit(1)
    )
    plan = payment.plan
    period = next_period(now, paid_until, plan.interval, plan.interval_count)  # type: ignore[arg-type]
    payment.period_start, payment.period_end = period.start, period.end

    coupon = db.get(Coupon, payment.coupon_id) if payment.coupon_id is not None else None
    if first_activation:
        # Lo que se compro lo dice el pago aprobado, no el ultimo boton pulsado.
        subscription.plan_id = payment.plan_id
        subscription.price_cents = payment.amount_cents + payment.discount_cents
        subscription.currency = payment.currency
        subscription.coupon_id = payment.coupon_id
        subscription.discount_periods_remaining = _discount_periods_after_first(coupon)
        subscription.current_period_start = period.start
    else:
        if subscription.current_period_end is None or subscription.current_period_end <= now:
            subscription.current_period_start = period.start
        if payment.kind == "renewal":
            if payment.discount_cents > 0 and subscription.discount_periods_remaining == 0:
                # Dos renovaciones abiertas con el ultimo periodo con descuento:
                # el dinero salio y el periodo se da, pero alguien lo revisa.
                logger.error(
                    "Pago %s: renovacion aprobada con descuento cuando la suscripcion ya "
                    "no tenia periodos con descuento; revisar si corresponde reembolsar "
                    "la diferencia",
                    payment.id,
                )
            # Cada renovacion aprobada gasta un periodo con descuento (§3.5).
            subscription.discount_periods_remaining = pricing.periods_remaining_after_renewal(
                subscription.discount_periods_remaining
            )
    subscription.current_period_end = period.end
    subscription.retry_count = 0
    if subscription.cancel_at_period_end:
        # El cliente cancelo la renovacion con un cobro ya en curso: el periodo
        # que se cobro se le da, pero la cancelacion se respeta.
        subscription.status = "canceled"
        subscription.next_charge_at = None
    else:
        subscription.status = "active"
        subscription.canceled_at = None
        subscription.next_charge_at = (
            first_charge_at(period.end) if subscription.renewal_mode == "automatic" else None
        )

    if coupon is not None and payment.kind == "initial":
        if not first_activation:
            # Otro pago abierto con cupon se aprobo antes (auditoria del
            # 2026-11-12): el dinero salio y el periodo se da, pero el cupon ya
            # no correspondia. Queda registrado para que el admin lo revise.
            logger.error(
                "Pago %s: se aprobo con el cupon %s cuando la cuenta ya tenia un "
                "periodo pagado; revisar si corresponde reembolsar la diferencia",
                payment.id,
                coupon.code,
            )
        _redeem_coupon(db, coupon, payment.user_id, subscription.id, payment.id)
    return first_activation


def _discount_periods_after_first(coupon: Coupon | None) -> int | None:
    """Periodos con descuento que quedan despues del primero, ya cobrado."""
    if coupon is None or coupon.duration == "forever":
        return None
    if coupon.duration == "repeating":
        return max((coupon.duration_periods or 1) - 1, 0)
    return 0


def _redeem_coupon(
    db: Session,
    coupon: Coupon,
    user_id: uuid.UUID,
    subscription_id: uuid.UUID,
    payment_id: uuid.UUID,
) -> None:
    """Una sola redencion por cuenta, y el contador sube con ella.

    Si el contador pasa el tope (una orden dada por abandonada que la pasarela
    aprueba despues), se cuenta igual: el pago ya se cobro. Queda el error.
    """
    already = db.scalar(
        select(CouponRedemption.id).where(
            CouponRedemption.coupon_id == coupon.id, CouponRedemption.user_id == user_id
        )
    )
    if already is not None:
        return
    db.add(
        CouponRedemption(coupon_id=coupon.id, user_id=user_id, subscription_id=subscription_id)
    )
    # En SQL y no en Python: dos pagos aprobados a la vez no pierden una cuenta.
    count = db.scalar(
        update(Coupon)
        .where(Coupon.id == coupon.id)
        .values(redemptions_count=Coupon.redemptions_count + 1)
        .returning(Coupon.redemptions_count)
    )
    if coupon.max_redemptions is not None and count is not None and count > coupon.max_redemptions:
        logger.error(
            "Pago %s: el cupon %s quedo con %s usos y su tope es %s; revisar si corresponde "
            "reembolsar la diferencia",
            payment_id,
            coupon.code,
            count,
            coupon.max_redemptions,
        )


# ---------- Cancelar y reanudar la renovacion automatica (§3.6) ----------


def cancel(db: Session, user: User, now: datetime) -> Subscription:
    """Detiene la renovacion automatica. Conserva el acceso hasta
    `current_period_end`; el job no vuelve a cobrar. Hace commit."""
    subscription = db.scalar(
        select(Subscription)
        .where(
            Subscription.user_id == user.id, Subscription.status.in_(("active", "past_due"))
        )
        .with_for_update()
    )
    if subscription is None or not in_force(subscription, now):
        raise SubscribeError(
            409, "nothing_to_cancel", "No tienes una suscripción vigente que cancelar."
        )
    if subscription.renewal_mode != "automatic":
        raise SubscribeError(
            409,
            "not_automatic",
            "Tu suscripción es de pago manual: no se renueva sola, así que no hay nada que cancelar.",
        )
    stop_renewal(subscription, now)
    db.commit()
    db.refresh(subscription)
    return subscription


def stop_renewal(subscription: Subscription, now: datetime) -> None:
    """Cancela la renovacion automatica al final del periodo: conserva el
    acceso hasta `current_period_end` y el job ya no la cobra ni le avisa."""
    subscription.status = "canceled"
    subscription.cancel_at_period_end = True
    subscription.canceled_at = now
    subscription.next_charge_at = None


def resume(db: Session, user: User, now: datetime) -> Subscription:
    """Revierte la cancelacion antes del vencimiento. Hace commit."""
    db.execute(select(User.id).where(User.id == user.id).with_for_update())
    subscription = db.scalar(
        select(Subscription)
        .where(Subscription.user_id == user.id, Subscription.status == "canceled")
        .order_by(Subscription.current_period_end.desc())
        .limit(1)
        .with_for_update()
    )
    if subscription is None or not in_force(subscription, now):
        raise SubscribeError(
            409, "nothing_to_resume", "No tienes una suscripción cancelada que reanudar."
        )
    if source_of(subscription) is None:
        raise SubscribeError(
            409, "no_payment_source", "La suscripción no tiene un medio de pago guardado."
        )
    _make_room(db, user.id)
    subscription.status = "active"
    subscription.cancel_at_period_end = False
    subscription.canceled_at = None
    subscription.retry_count = 0
    assert subscription.current_period_end is not None
    subscription.next_charge_at = first_charge_at(subscription.current_period_end)
    db.commit()
    db.refresh(subscription)
    return subscription


def _make_room(db: Session, user_id: uuid.UUID) -> None:
    """Antes de reactivar una suscripcion cancelada: si despues de cancelar la
    cuenta abrio otro pago sin completarlo, esa suscripcion pendiente estorba
    ("una sola viva") y ya no hace falta."""
    other = live_subscription(db, user_id)
    if other is None:
        return
    if other.status != "pending":
        raise SubscribeError(409, "other_subscription", "Ya tienes otra suscripción activa.")
    db.delete(other)
    db.flush()


# ---------- Cambiar el medio de pago y pasar de un modo al otro (§3.6 y §3.10) ----------


@dataclass(frozen=True)
class SourceChange:
    """Lo que paso al guardar un medio de pago en una suscripcion ya pagada."""

    subscription: Subscription
    #: Con este cambio la suscripcion paso a renovarse sola: venia de pago
    #: manual o de una renovacion cancelada.
    activated_renewal: bool
    #: Tiene un cobro sin aprobar: quien llama lo reintenta ya con el medio nuevo.
    retry_due: bool


def _paid_subscription(db: Session, user: User, now: datetime) -> Subscription:
    """La suscripcion de la cuenta con un periodo pagado y vigente, bloqueada."""
    db.execute(select(User.id).where(User.id == user.id).with_for_update())
    subscription = db.scalar(
        select(Subscription)
        .where(
            Subscription.user_id == user.id,
            Subscription.status.in_(_STATUSES_WITH_PAID_PERIOD),
            Subscription.current_period_end > now,
        )
        .order_by(Subscription.current_period_end.desc())
        .limit(1)
        .with_for_update()
    )
    if subscription is None:
        raise SubscribeError(
            409,
            "no_subscription",
            "No tienes una suscripción vigente. Puedes suscribirte desde los planes.",
        )
    return subscription


def _apply_source(db: Session, subscription: Subscription, stored: PaymentSource) -> SourceChange:
    """La suscripcion queda renovandose sola con `stored`. Hace commit."""
    reactivating = subscription.status == "canceled"
    was_manual = subscription.renewal_mode != "automatic"
    subscription.renewal_mode = "automatic"
    subscription.payment_source_id = stored.id
    subscription.payment_source_type = stored.type
    subscription.card_brand = stored.brand
    subscription.card_last4 = stored.last4
    if stored.agreement_id is not None:
        subscription.provider_subscription_id = stored.agreement_id
    # Una tarjeta nueva se puede volver a intentar.
    subscription.payment_source_blocked = False
    if was_manual or reactivating:
        subscription.status = "active"
        subscription.cancel_at_period_end = False
        subscription.canceled_at = None
        subscription.retry_count = 0
    if was_manual:
        # El aviso de vencimiento del pago manual no cuenta como aviso del
        # cobro automatico: ese tiene que salir antes de cobrar (§3.8).
        subscription.notice_sent_for = None
    assert subscription.current_period_end is not None
    subscription.next_charge_at = first_charge_at(subscription.current_period_end)
    db.commit()
    db.refresh(subscription)
    return SourceChange(
        subscription=subscription,
        activated_renewal=was_manual or reactivating,
        retry_due=subscription.status == "past_due",
    )


def start_card_setup(
    db: Session, *, user: User, provider: PaymentProvider, now: datetime, urls: CheckoutUrls
) -> str:
    """Abre la pagina de la pasarela donde el cliente guarda una tarjeta para
    la suscripcion vigente, sin cobrar nada (paso 5.3b). Devuelve su URL.

    - Con una tarjeta ya guardada en una suscripcion de la pasarela, es el
      cambio de tarjeta; con un cobro rechazado en el periodo, la recuperacion,
      y la tarjeta nueva paga ese cobro.
    - Sin ella (pago manual), es un alta que solo verifica la tarjeta, por 0,
      con lo que costara cada renovacion.

    Lo que cambie se aplica despues, al leer de la pasarela que tarjeta quedo
    guardada (`sync_saved_source`): el aviso, la pantalla de regreso o el job.
    """
    if not provider.enabled:
        raise SubscribeError(503, "payments_unavailable", "El pago todavía no está disponible.")
    if not user.is_active:
        raise SubscribeError(403, "suspended", "Tu cuenta está suspendida.")
    subscription = _paid_subscription(db, user, now)
    source = source_of(subscription)
    day = now.strftime("%Y%m%d")
    try:
        if source is not None and source.agreement_id is not None:
            recovery = subscription.status == "past_due"
            url = provider.card_change_url(
                source,
                recovery=recovery,
                reference=f"{subscription.id.hex}-{'recovery' if recovery else 'card'}-{day}",
            )
            db.commit()
            return url
        amount = pricing.renewal_quote(
            subscription.price_cents, subscription.currency, renewal_discount(db, subscription)
        ).total_cents
        _, country = recurring_method(
            provider,
            CheckoutChoice(method="", country=_profile_country(db, user.id), buyer={}),
            amount,
            subscription.currency,
        )
        plan = subscription.plan
        started = provider.start_recurring(
            RecurringOrder(
                reference=f"SA-S-{uuid.uuid4().hex}",
                amount_cents=amount,
                currency=subscription.currency,
                product_code=plan.code,
                product_name=checkout_text.product_name(plan.name),
                interval=plan.interval,
                interval_count=plan.interval_count,
                email=user.email,
                country=country,
                language=RECURRING_LANGUAGE,
                url_ok=urls.url_ok,
                url_ko=urls.url_ko,
                notification_url=urls.notification_url,
                setup_only=True,
            )
        )
    except PaymentProviderError as exc:
        db.rollback()
        raise SubscribeError(
            502, "provider_unavailable", "No pudimos abrir la página de pago. Intenta de nuevo."
        ) from exc
    # La suscripcion sigue como esta hasta que la tarjeta quede verificada.
    subscription.provider_subscription_id = started.agreement_id
    db.commit()
    return started.checkout_url


def _profile_country(db: Session, user_id: uuid.UUID) -> str | None:
    """El pais de los datos de facturacion, en el codigo de dos letras que
    pide la pasarela (Siigo lo guarda como `Co`)."""
    profile = billing_profiles.get(db, user_id)
    code = profile.country_code.strip() if profile is not None else ""
    return code.upper() if len(code) == 2 and code.isalpha() else None


def sync_saved_source(
    db: Session, provider: PaymentProvider, subscription: Subscription, now: datetime
) -> SourceChange | None:
    """Lee de la pasarela que tarjeta tiene guardada la suscripcion y, si es
    otra, la suscripcion queda renovandose sola con ella. Hace commit.

    La fuente de verdad es la pasarela, no el aviso ni el navegador. Una
    suscripcion cancelada solo se reactiva si el cliente guardo otra tarjeta.
    None si no hay nada nuevo.
    """
    agreement = subscription.provider_subscription_id
    if agreement is None or subscription.current_period_end is None:
        return None
    if subscription.current_period_end <= now:
        return None
    stored = provider.saved_source(agreement)
    if stored is None or stored.id == subscription.payment_source_id:
        # Nada nuevo. Una tarjeta bloqueada que sigue siendo la misma, sigue
        # bloqueada.
        db.rollback()
        return None
    locked = db.scalar(
        select(Subscription).where(Subscription.id == subscription.id).with_for_update()
    )
    assert locked is not None
    if locked.status == "canceled":
        _make_room(db, locked.user_id)
    return _apply_source(db, locked, stored)


def sync_agreement(
    db: Session, provider: PaymentProvider, agreement_id: str, now: datetime
) -> list[tuple[SourceChange, User]]:
    """`sync_saved_source` de la suscripcion que tiene guardada esa
    suscripcion de la pasarela, si la hay. Para el aviso de la pasarela."""
    subscription = db.scalar(
        select(Subscription).where(
            Subscription.provider_subscription_id == agreement_id,
            Subscription.status.in_(_STATUSES_WITH_PAID_PERIOD),
        )
    )
    if subscription is None:
        return []
    user = db.get(User, subscription.user_id)
    change = sync_saved_source(db, provider, subscription, now)
    return [(change, user)] if change is not None and user is not None else []


def forget_saved_source(provider: PaymentProvider, source: PaymentSource | None, reference: str) -> None:
    """Borra en la pasarela la tarjeta que dejo de usarse (pasar a pago manual,
    eliminar la cuenta). Lo nuestro ya se borro: si la pasarela no responde,
    queda en el log para borrarla a mano, y nunca se le vuelve a cobrar."""
    if source is None or source.agreement_id is None:
        return
    try:
        provider.delete_saved_source(source, reference=reference)
    except PaymentProviderError:
        logger.error(
            "No se pudo borrar en la pasarela la tarjeta de la suscripcion %s; borrarla a mano",
            source.agreement_id,
        )


def switch_to_manual(db: Session, user: User, now: datetime) -> Subscription:
    """Pasa la renovacion automatica a pago manual. Hace commit.

    Deja de guardarse la referencia del medio de pago y no se cobra mas. La
    cuenta conserva el acceso hasta `current_period_end` y, a diferencia de
    cancelar, recibe el aviso de vencimiento para pagar el periodo siguiente.
    """
    subscription = _paid_subscription(db, user, now)
    if subscription.renewal_mode != "automatic":
        raise SubscribeError(409, "not_automatic", "Tu suscripción ya es de pago manual.")
    if subscription.status == "canceled":
        _make_room(db, user.id)
    subscription.renewal_mode = "manual"
    subscription.payment_source_id = None
    subscription.payment_source_type = None
    subscription.provider_subscription_id = None
    subscription.payment_source_blocked = False
    subscription.card_brand = None
    subscription.card_last4 = None
    subscription.next_charge_at = None
    subscription.retry_count = 0
    subscription.status = "active"
    subscription.cancel_at_period_end = False
    subscription.canceled_at = None
    # Para que el aviso de vencimiento del pago manual salga aunque el del
    # cobro automatico de este periodo ya se hubiera enviado.
    subscription.notice_sent_for = None
    db.commit()
    db.refresh(subscription)
    return subscription
