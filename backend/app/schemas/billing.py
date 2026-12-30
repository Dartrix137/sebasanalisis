"""
Schemas: planes, cotizacion y cupones (§3.2, §3.3, §4.4 y §4.5 de la Fase 4)

Montos siempre en centavos enteros, con la moneda al lado. Ninguna peticion
del cliente lleva un monto: el precio lo calcula el servidor.
"""
from datetime import datetime
from enum import Enum
from typing import Literal
from uuid import UUID

from pydantic import ConfigDict, Field, field_validator

from app.billing.pricing import CouponKind, CouponRejection
from app.schemas.base import ApiModel, Reason
from app.schemas.game_types import GameIcon

# Tope de un INTEGER de Postgres.
_MAX_CENTS = 2_147_483_647

# Euros (Fase 5, paso 5.3; decidido el 2026-11-03): Tipster Page cobra siempre
# en euros. Es la unica moneda de cobro de planes y cupones.
ChargeCurrency = Literal["EUR"]


class PlanInterval(str, Enum):
    month = "month"
    year = "year"


class CouponDuration(str, Enum):
    once = "once"
    repeating = "repeating"
    forever = "forever"


# ---------- Publico y usuario ----------

class PlanGameRef(ApiModel):
    """Un juego incluido en un plan, como lo ve quien va a pagar."""
    id: UUID
    slug: str
    name: str
    status: str

    model_config = ConfigDict(from_attributes=True)


class PublicGameResponse(PlanGameRef):
    """Un juego de la plataforma, como lo ve quien todavia no tiene cuenta."""
    module: str
    icon: GameIcon


class PlanResponse(ApiModel):
    """Un plan que se ofrece."""
    id: UUID
    code: str
    name: str
    description: str
    # Lo que se cobra. Es el unico precio del plan.
    price_cents: int
    currency: str
    interval: PlanInterval
    interval_count: int
    # True = el plan incluye todos los juegos, tambien los que se creen despues
    # (§7.4). Si es False, `games` dice cuales.
    all_games: bool
    # Los juegos incluidos que un cliente puede ver: no trae los ocultos.
    games: list[PlanGameRef]

    model_config = ConfigDict(from_attributes=True)

    @field_validator("games", mode="after")
    @classmethod
    def sin_juegos_ocultos(cls, games: list[PlanGameRef]) -> list[PlanGameRef]:
        return [g for g in games if g.status != "hidden"]


class QuoteRequest(ApiModel):
    """POST /billing/quote. No lleva montos: un monto que mande el cliente se ignora."""
    plan_id: UUID
    coupon_code: str | None = Field(default=None, max_length=80)


class QuoteCoupon(ApiModel):
    """Que paso con el codigo que se mando."""
    code: str
    applied: bool
    # Por que no aplico. Null si aplico.
    reason: CouponRejection | None = None
    message: str | None = None


class QuoteResponse(ApiModel):
    plan_id: UUID
    subtotal_cents: int
    discount_cents: int
    total_cents: int
    currency: str
    # Null si no se mando codigo.
    coupon: QuoteCoupon | None = None


# ---------- Suscripcion y pagos (paso 5) ----------

class SubscriptionStatus(str, Enum):
    pending = "pending"
    active = "active"
    past_due = "past_due"
    canceled = "canceled"
    expired = "expired"


class RenewalMode(str, Enum):
    manual = "manual"
    automatic = "automatic"


class PaymentKind(str, Enum):
    initial = "initial"
    renewal = "renewal"


class PaymentStatus(str, Enum):
    pending = "pending"
    approved = "approved"
    declined = "declined"
    voided = "voided"
    error = "error"


class BillingAvailabilityResponse(ApiModel):
    """Si hay una pasarela configurada. Sin ella, /planes no deja suscribirse."""
    enabled: bool
    # La pasarela ofrece la renovacion automatica: el cliente paga el primer
    # periodo en su pagina y la tarjeta queda guardada alli (paso 5.3b).
    automatic_renewal: bool = False
    # Si para pagar hay que dar la direccion y la ciudad: solo con la emision
    # automatica de facturas encendida.
    address_required: bool = True


class BuyerFieldName(str, Enum):
    """Los datos del comprador que puede pedir un medio de pago."""
    first_name = "first_name"
    last_name = "last_name"
    personal_id = "personal_id"
    phone = "phone"


class CheckoutMethodResponse(ApiModel):
    """Un medio de pago que ofrece la pasarela en un pais."""
    key: str
    name: str
    # Logo en el CDN de la pasarela. Null si no trae uno por HTTPS.
    logo_url: str | None = None
    # El rango de monto que admite, ambos incluidos.
    min_cents: int
    max_cents: int
    currency: str
    # Los datos del comprador que hay que pedir para este medio.
    fields: list[BuyerFieldName]
    # Fuera de la zona euro cobra en dolares (USD): los medios de Stripe.
    usd_outside_eurozone: bool = False


class BuyerData(ApiModel):
    """Los datos que pide el medio de pago elegido. Se mandan a la pasarela
    y no se guardan: ni en la base, ni en los registros, ni en el monitoreo."""
    first_name: str | None = Field(default=None, max_length=80)
    last_name: str | None = Field(default=None, max_length=80)
    personal_id: str | None = Field(default=None, max_length=40)
    phone: str | None = Field(default=None, max_length=30)


class SubscribeRequest(ApiModel):
    """POST /billing/subscriptions. No lleva montos: un monto que mande el
    cliente se ignora."""
    plan_id: UUID
    coupon_code: str | None = Field(default=None, max_length=80)
    renewal_mode: RenewalMode = RenewalMode.manual
    # Pago manual: el medio elegido (`GET /billing/payment-methods`), el pais
    # del comprador y los datos que pide ese medio. Renovacion automatica: solo
    # el pais, que la pasarela exige.
    payment_method: str | None = Field(default=None, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    country: str | None = Field(default=None, pattern=r"^[A-Z]{2}$")
    buyer: BuyerData | None = None


class CardSetupResponse(ApiModel):
    """POST /billing/payment-method/checkout: la pagina de la pasarela donde el
    cliente guarda la tarjeta. No cobra nada."""
    checkout_url: str


class SubscribeResponse(ApiModel):
    """El pago quedo abierto: falta que el cliente pague en la pasarela."""
    payment_id: UUID
    # A donde va el navegador a pagar: en el pago manual, el enlace de un solo
    # uso de la pagina de pago; en la renovacion automatica, la pagina de la
    # pasarela donde se paga el primer periodo y se guarda la tarjeta.
    checkout_url: str | None = None
    subtotal_cents: int
    discount_cents: int
    total_cents: int
    currency: str


class PaymentResponse(ApiModel):
    id: UUID
    status: PaymentStatus
    kind: PaymentKind
    plan_id: UUID
    plan_name: str
    # Lo que se cobra, ya con el descuento.
    amount_cents: int
    discount_cents: int
    currency: str
    # El periodo que compro. Null mientras el pago no este aprobado.
    period_start: datetime | None = None
    period_end: datetime | None = None
    created_at: datetime
    resolved_at: datetime | None = None
    # Cuando salio el recibo por correo. Null: no consta que haya salido.
    receipt_sent_at: datetime | None = None


class PaymentListResponse(ApiModel):
    """El historial de pagos de la cuenta, lo mas reciente primero."""
    items: list[PaymentResponse]
    total: int
    limit: int
    offset: int


class InvoiceStatus(str, Enum):
    """Los estados de la factura (`core/invoices.py`; §3.17, "Paso 5.4", punto 3)."""
    pending = "pending"
    sending = "sending"
    issued = "issued"
    accepted = "accepted"
    rejected = "rejected"
    failed = "failed"
    #: No se emite: su pago se devolvio entero o se anulo antes (2026-11-11).
    cancelled = "cancelled"


class CreditNoteStatus(str, Enum):
    """Los estados de la nota credito (`core/credit_notes.py`): los de la
    factura, con `cancelled` si su factura no se emitio."""
    pending = "pending"
    sending = "sending"
    issued = "issued"
    accepted = "accepted"
    rejected = "rejected"
    failed = "failed"
    cancelled = "cancelled"


class AdminPaymentResponse(PaymentResponse):
    """Un intento de cobro visto por el administrador."""
    # La pasarela por la que se cobro (`payments.provider`). Las filas de
    # `wompi` son del sandbox, de antes de que saliera (Fase 5, paso 5.1).
    provider: str
    # Lo que une el pago con la transaccion en el panel del proveedor.
    reference: str
    provider_transaction_id: str | None = None
    # Lo que dijo el proveedor si no se aprobo. No se le muestra al cliente.
    failure_reason: str | None = None
    subscription_id: UUID | None = None
    # Null si la cuenta se elimino: el pago se conserva sin ella.
    user_id: UUID | None = None
    user_email: str | None = None
    # Aprobado y anulado despues por el proveedor (§4.3): cuando se supo y que
    # se hizo con el periodo.
    reversed_at: datetime | None = None
    reversal_note: str | None = None
    # Lo reembolsado en el panel del proveedor y registrado en el admin.
    refunded_cents: int
    # El estado de su factura electronica, o null si no tiene (no aprobado).
    invoice_status: InvoiceStatus | None = None


class UpcomingPriceChange(ApiModel):
    """Un precio nuevo que ya se le aviso a la cuenta y todavia no corre (§4.10)."""
    new_price_cents: int
    # Desde cuando corre.
    effective_at: datetime
    # El primer cobro automatico que sale con el precio nuevo: el periodo cuyo
    # primer intento es anterior a `effective_at` todavia se cobra con el viejo.
    # None en el pago manual, donde aplica a los pagos desde `effective_at`.
    first_charge_at: datetime | None = None


class SubscriptionResponse(ApiModel):
    id: UUID
    status: SubscriptionStatus
    renewal_mode: RenewalMode
    plan: PlanResponse
    # Precio congelado al suscribirse: es el que se cobra en cada periodo.
    price_cents: int
    currency: str
    current_period_start: datetime | None = None
    current_period_end: datetime | None = None
    cancel_at_period_end: bool
    # El periodo pagado todavia no vence. Lo dice el servidor, con su reloj.
    in_force: bool
    # El medio de pago guardado, solo para mostrarlo. Nunca el numero completo.
    payment_source_type: str | None = None
    card_brand: str | None = None
    card_last4: str | None = None
    # La pasarela rechazo un cobro sin admitir otro intento con esta tarjeta:
    # hay que cambiarla para renovar (paso 5.3b).
    card_update_required: bool = False
    # Cuando se intenta el proximo cobro automatico. Null si no hay ninguno previsto.
    next_charge_at: datetime | None = None
    # Lo que cuesta el periodo siguiente, con el descuento que todavia lleve la
    # suscripcion: lo que se cobrara solo, o lo que hay que pagar a mano. Null
    # si esta cancelada o vencida.
    next_charge_cents: int | None = None
    # Un precio nuevo ya avisado que todavia no corre. Null si no hay ninguno.
    price_change: UpcomingPriceChange | None = None


# ---------- Admin: planes ----------

class AdminPlanResponse(PlanResponse):
    active: bool
    sort_order: int
    created_at: datetime
    updated_at: datetime
    # Todos los juegos incluidos, tambien los ocultos. Vacio = todos (§7.4).
    game_ids: list[UUID]


class UpdatePlanGamesRequest(ApiModel):
    """PUT /admin/plans/:id/games. Reemplaza la seleccion de juegos del plan.

    Una lista vacia = el plan incluye todos los juegos, tambien los que se creen
    despues. Quitar un juego a un plan con suscripciones vigentes se rechaza.
    """
    game_ids: list[UUID] = Field(max_length=200)
    reason: Reason


class AdminPlanListResponse(ApiModel):
    items: list[AdminPlanResponse]
    total: int
    limit: int
    offset: int


class CreatePlanRequest(ApiModel):
    # Identificador estable; no se puede cambiar despues.
    code: str = Field(pattern=r"^[a-z0-9][a-z0-9_-]{1,49}$")
    name: str = Field(min_length=1, max_length=100)
    description: str = Field(min_length=1, max_length=2000)
    price_cents: int = Field(gt=0, le=_MAX_CENTS)
    currency: ChargeCurrency = "EUR"
    interval: PlanInterval
    interval_count: int = Field(default=1, ge=1, le=36)
    active: bool = True
    sort_order: int = Field(default=0, ge=0, le=10_000)
    reason: Reason


class UpdatePlanRequest(ApiModel):
    """PATCH /admin/plans/:id. Solo cambia los campos que se mandan."""
    name: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = Field(default=None, min_length=1, max_length=2000)
    price_cents: int | None = Field(default=None, gt=0, le=_MAX_CENTS)
    interval: PlanInterval | None = None
    interval_count: int | None = Field(default=None, ge=1, le=36)
    active: bool | None = None
    sort_order: int | None = Field(default=None, ge=0, le=10_000)
    reason: Reason


# ---------- Admin: cupones ----------

class AdminCouponResponse(ApiModel):
    id: UUID
    code: str
    kind: CouponKind
    # 1..99 si es porcentaje; centavos si es monto fijo.
    value: int
    currency: str | None = None
    duration: CouponDuration
    duration_periods: int | None = None
    max_redemptions: int | None = None
    redemptions_count: int
    valid_from: datetime
    valid_until: datetime | None = None
    active: bool
    # Vacio = aplica a todos los planes.
    plan_ids: list[UUID]
    created_at: datetime


class AdminCouponListResponse(ApiModel):
    items: list[AdminCouponResponse]
    total: int
    limit: int
    offset: int


class CreateCouponRequest(ApiModel):
    # Se guarda en mayusculas; no se puede cambiar despues.
    code: str = Field(min_length=1, max_length=80)
    kind: CouponKind
    value: int = Field(gt=0, le=_MAX_CENTS)
    currency: ChargeCurrency | None = None
    duration: CouponDuration
    duration_periods: int | None = Field(default=None, ge=1, le=120)
    max_redemptions: int | None = Field(default=None, ge=1, le=_MAX_CENTS)
    # Null = desde ahora.
    valid_from: datetime | None = None
    valid_until: datetime | None = None
    plan_ids: list[UUID] = Field(default_factory=list, max_length=50)
    active: bool = True
    reason: Reason


class UpdateCouponRequest(ApiModel):
    """PATCH /admin/coupons/:id. Solo cambia los campos que se mandan.

    Con redenciones, el descuento (`kind`, `value`, `currency`, `duration`,
    `duration_periods`) ya no se puede cambiar.
    """
    kind: CouponKind | None = None
    value: int | None = Field(default=None, gt=0, le=_MAX_CENTS)
    currency: ChargeCurrency | None = None
    duration: CouponDuration | None = None
    duration_periods: int | None = Field(default=None, ge=1, le=120)
    max_redemptions: int | None = Field(default=None, ge=1, le=_MAX_CENTS)
    valid_from: datetime | None = None
    valid_until: datetime | None = None
    plan_ids: list[UUID] | None = Field(default=None, max_length=50)
    active: bool | None = None
    reason: Reason


class CouponRedemptionResponse(ApiModel):
    id: UUID
    # Null si la cuenta que lo uso se elimino: el uso sigue contando.
    user_id: UUID | None = None
    user_email: str | None = None
    subscription_id: UUID | None = None
    created_at: datetime


class CouponRedemptionListResponse(ApiModel):
    items: list[CouponRedemptionResponse]
    total: int
    limit: int
    offset: int



# ---------- Admin: traslado de precio (§4.10, paso 6) ----------

class PriceChangeResponse(ApiModel):
    """Un traslado del precio de un plan a sus suscripciones vigentes, con su avance."""
    id: UUID
    plan_id: UUID
    plan_name: str
    new_price_cents: int
    currency: str
    reason: str
    created_by_email: str
    created_at: datetime
    canceled_at: datetime | None = None
    cancel_reason: str | None = None
    # Suscripciones alcanzadas.
    total: int
    # Con el precio nuevo ya aplicado.
    applied: int
    # Con el aviso enviado.
    notified: int
    # Esperando su aviso (una subida no corre hasta que el aviso sale).
    waiting_notice: int
    # Que ya no lo recibiran: traslado cancelado o suscripcion vencida.
    canceled: int


class PriceChangeListResponse(ApiModel):
    items: list[PriceChangeResponse]
    total: int
    limit: int
    offset: int


class PriceTransferPreview(ApiModel):
    """Lo que haria trasladar hoy el precio actual del plan."""
    plan_id: UUID
    price_cents: int
    currency: str
    # Suscripciones vigentes (activas o en mora) con un precio congelado menor
    # o mayor que el actual.
    increases: int
    decreases: int
    # El traslado del plan que todavia tiene suscripciones sin aplicar.
    open_change: PriceChangeResponse | None = None


class PriceTransferRequest(ApiModel):
    """POST /admin/plans/:id/price-transfer y POST /admin/price-changes/:id/cancel."""
    reason: Reason
