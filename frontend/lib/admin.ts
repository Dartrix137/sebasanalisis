/** Textos y formato compartidos por las páginas de administración. */

import type { AuditLogEntry, CreditNoteStatus, InvoiceStatus } from "./types/admin";
import type { AccessReason, AccessType } from "./types/auth";
import type { GameIcon, GameModule, GameStatus } from "./types/games";

/** El motivo de la decisión de acceso (`core/access.py`), como lo lee el admin. */
export const ACCESS_REASON_LABEL: Record<AccessReason, string> = {
  admin: "Administrador",
  full: "Acceso completo",
  invited: "Invitado",
  subscription: "Suscripción",
  suspended: "Suspendida",
  paused: "En pausa (la pidió la cuenta)",
  consent_required: "Falta aceptar documentos",
  expired: "Acceso vencido",
  no_access: "Sin acceso",
  game_not_in_plan: "Juego fuera del plan",
};

export const ACCESS_TYPE_LABEL: Record<AccessType, string> = {
  none: "Sin acceso manual",
  invited: "Invitado",
  full: "Completo, sin vencimiento",
};

const ACTION_LABEL: Record<string, string> = {
  "user.access.update": "Cambió el acceso",
  "user.status.update": "Suspendió o reactivó la cuenta",
  "user.pause.lift": "Levantó la pausa que pidió la cuenta",
  "user.role.update": "Cambió el rol",
  "legal_document.publish": "Publicó un documento legal",
  "plan.create": "Creó un plan",
  "plan.update": "Editó un plan",
  "coupon.create": "Creó un cupón",
  "coupon.update": "Editó un cupón",
  "subscription.extend": "Extendió la suscripción",
  "subscription.cancel_at_period_end": "Canceló la renovación al final del período",
  "subscription.cancel_now": "Canceló la suscripción de inmediato",
  "payment.requery": "Reconsultó un pago en la pasarela",
  "invoice.retry": "Reintentó la emisión de una factura",
  "invoice.refresh": "Reconsultó una factura en Siigo",
  "invoice.cancel": "Marcó una factura como anulada en Siigo Nube",
  "credit_note.retry": "Reintentó la emisión de una nota crédito",
  "credit_note.refresh": "Reconsultó una nota crédito en Siigo",
  "payment.refund.record": "Registró un reembolso",
  "user.password.force_reset": "Forzó el restablecimiento de la contraseña",
  "user.verification.resend": "Reenvió el correo de confirmación",
  "plan.price.transfer": "Trasladó el precio a las suscripciones vigentes",
  "plan.price.transfer.cancel": "Canceló un traslado de precio",
  "plan.games.update": "Cambió los juegos del plan",
  "game.create": "Creó un juego",
  "game.status.update": "Cambió el estado de un juego",
  "game.delete": "Eliminó un juego",
  "sports.market.update": "Cambió los ajustes de un mercado de deportes",
  "sports.modality.update": "Encendió o apagó un deporte antes del partido o en vivo",
  "sports.competition.update": "Encendió o suspendió una liga de deportes",
};

export function actionLabel(entry: AuditLogEntry): string {
  return ACTION_LABEL[entry.action] ?? entry.action;
}

/**
 * La pasarela de un pago o una suscripción (`provider`). Wompi salió del
 * proyecto el 2026-10-22 sin cobrar dinero real: sus filas son del sandbox
 * (paso 5.1 de la Fase 5).
 */
const PROVIDER_LABEL: Record<string, string> = {
  wompi: "Wompi (sandbox)",
  tipsterpage: "Tipster Page",
  fake: "Pasarela simulada",
};

export function providerLabel(provider: string): string {
  return PROVIDER_LABEL[provider] ?? provider;
}

export function formatDateTime(iso: string): string {
  return new Date(iso).toLocaleString("es-CO", {
    day: "numeric",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

/**
 * Una fecha sin hora (`2026-10-23`), como el día de la operación de una factura.
 * `new Date("2026-10-23")` es la medianoche UTC, que en Colombia todavía es el
 * día anterior: se lee y se escribe en UTC para que no se corra.
 */
export function formatCalendarDate(isoDate: string): string {
  return new Date(`${isoDate}T00:00:00Z`).toLocaleDateString("es-CO", {
    day: "numeric",
    month: "long",
    year: "numeric",
    timeZone: "UTC",
  });
}

/** La factura electrónica de un pago (§3.17, "Paso 5.4", punto 3). */
export const INVOICE_STATUS_LABEL: Record<InvoiceStatus, string> = {
  pending: "Pendiente de emitir",
  sending: "Enviándose a Siigo",
  issued: "Emitida: espera a la DIAN",
  accepted: "Aceptada por la DIAN",
  rejected: "Rechazada por la DIAN",
  failed: "Falló la emisión",
  cancelled: "No se emite",
};

export const INVOICE_STATUS_TONE: Record<InvoiceStatus, "ok" | "off" | "neutral"> = {
  pending: "neutral",
  sending: "neutral",
  issued: "neutral",
  accepted: "ok",
  rejected: "off",
  failed: "off",
  cancelled: "neutral",
};

/** Por qué una factura no se emite (`invoices.cancel_reason`). */
export const INVOICE_CANCEL_LABEL: Record<string, string> = {
  refunded: "Se reembolsó todo antes de emitirla",
  voided: "La pasarela anuló el pago antes de emitirla",
  annulled_in_siigo: "Anulada en Siigo Nube: la DIAN no la aceptó",
  // `scripts/cancel_test_invoices.py` (2026-11-13).
  test_payment: "Pago de prueba del sandbox: no se factura",
};

export const CREDIT_NOTE_STATUS_LABEL: Record<CreditNoteStatus, string> = {
  pending: "Pendiente de emitir",
  sending: "Enviándose a Siigo",
  issued: "Emitida: espera a la DIAN",
  accepted: "Aceptada por la DIAN",
  rejected: "Rechazada por la DIAN",
  failed: "Falló la emisión",
  cancelled: "Cancelada con su factura",
};

export const CREDIT_NOTE_STATUS_TONE: Record<CreditNoteStatus, "ok" | "off" | "neutral"> = {
  pending: "neutral",
  sending: "neutral",
  issued: "neutral",
  accepted: "ok",
  rejected: "off",
  failed: "off",
  cancelled: "neutral",
};

/** Los motivos de la DIAN de una nota crédito. */
export const CREDIT_NOTE_REASON_LABEL: Record<number, string> = {
  1: "1 · Devolución parcial",
  2: "2 · Anulación de la factura",
};

/** Por qué una nota crédito todavía no sale (`credit_notes.waiting_reason`). */
export const CREDIT_NOTE_WAITING_LABEL: Record<string, string> = {
  invoice_not_accepted: "Esperando: la DIAN todavía no aceptó la factura",
  credit_note_type_missing: "Falta: SIIGO_CREDIT_NOTE_DOCUMENT_TYPE_ID no está configurado",
};

/** Por qué una factura todavía no sale (`invoices.waiting_reason`). */
export const INVOICE_WAITING_LABEL: Record<string, string> = {
  billing_profile_missing: "Falta: la cuenta no tiene datos de facturación",
  rates_pending: "Esperando: la tasa del día del pago todavía no está publicada",
  rates_unavailable: "Esperando: la fuente de las tasas no respondió",
  payment_not_approved: "No se emite: el pago ya no está aprobado",
  payment_hold: "Esperando: el plazo después del pago (INVOICE_HOLD_HOURS)",
};

/** Los tipos de documento de Siigo (`billing/billing_profile.py`). */
export const ID_TYPE_LABEL: Record<string, string> = {
  "13": "Cédula de ciudadanía",
  "22": "Cédula de extranjería",
  "50": "NIT de otro país",
  "41": "Pasaporte",
  "42": "Documento de identificación extranjero",
};

/** `{a: 1, b: null}` → `a: 1 · b: —`, para leer un antes/después de un vistazo. */
export function describeChange(value: AuditLogEntry["before"]): string {
  if (!value) return "—";
  return Object.entries(value)
    .map(([k, v]) => `${k}: ${v === null ? "—" : String(v)}`)
    .join(" · ");
}

/** Estado de un juego (§7.2), como lo lee el admin. */
export const GAME_STATUS_LABEL: Record<GameStatus, string> = {
  active: "Activo",
  coming_soon: "Próximamente",
  hidden: "Oculto",
};

export const GAME_MODULE_LABEL: Record<GameModule, string> = {
  discrete_outcome: "Resultados discretos",
  sports: "Deportes (reservado)",
};

export const GAME_ICON_LABEL: Record<GameIcon, string> = {
  ruleta: "Ruleta",
  dados: "Dados",
  cartas: "Cartas",
  deportes: "Deportes",
  generico: "Genérico",
};
