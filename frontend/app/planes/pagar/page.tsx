"use client";

/**
 * Pantalla previa al pago de un plan (§3.4 y §3.10 de la Fase 4).
 *
 * Muestra lo que se va a cobrar y deja elegir cómo pagar:
 *
 * - **Pago único** (`manual`): un pago por período. El cliente elige aquí su país y el
 *   medio de pago (`CheckoutMethodPicker`), y paga en la página del procesador
 *   (Redsys o EBANX, detrás de Tipster Page). No se guarda nada.
 * - **Renovación automática** (paso 5.3b): el cliente paga el primer período
 *   con tarjeta en la página del procesador, donde la tarjeta queda guardada, y
 *   se le cobra cada período, con un aviso por correo antes. Solo se ofrece si
 *   la pasarela la tiene (`availability.automatic_renewal`). El país que pide
 *   el procesador sale de los datos de facturación.
 *
 * Ningún modo entra marcado (decidido el 2026-10-13): nadie queda con cobros
 * automáticos sin haberlo escogido.
 *
 * Aquí no se calcula ningún precio: el total viene del servidor, que lo vuelve
 * a calcular al abrir el pago. A nuestro servidor no llega ningún dato de
 * tarjeta: se pagan en la página del procesador. Los datos del comprador que
 * pide un medio local (nombre, documento, teléfono) pasan por la API hacia la
 * pasarela y no se guardan.
 *
 * Al abrir el pago la API devuelve a dónde ir: en el pago único, un enlace de
 * un solo uso a la página de pago (`GET /billing/checkout/:token`), y en la
 * renovación automática, la página del procesador. En los dos casos el
 * navegador vuelve a /pago/:id.
 *
 * La factura electrónica va a nombre del cliente (§3.17, "Paso 5.4"). El nombre,
 * el documento y el país llegan del registro (2026-12-18); aquí se piden solo la
 * dirección y la ciudad, si faltan, y se guardan con el mismo botón de pagar
 * (D4, 2026-12-23): no hay un guardado aparte. La próxima vez solo se muestran,
 * con la opción de cambiarlos.
 *
 * Sin pasarela configurada, `/planes` no deja llegar aquí con el pago encendido.
 */

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useState } from "react";
import type { FormEvent } from "react";

import { VerifyEmailNotice } from "@/components/VerifyEmailNotice";
import {
  BillingProfileForm,
  BillingProfileSummary,
} from "@/components/billing/BillingProfileForm";
import { CurrencyNote } from "@/components/billing/CurrencyNote";
import { CheckoutMethodPicker } from "@/components/billing/CheckoutMethodPicker";
import type { CheckoutChoice } from "@/components/billing/CheckoutMethodPicker";
import { InlineSkeleton } from "@/components/PageSkeleton";
import { AppHeader } from "@/components/AppHeader";
import { Button, Card, ErrorBox, Field } from "@/components/ui";
import { ApiError, billingApi } from "@/lib/api-client";
import { formatLegalDate } from "@/lib/legal";
import { formatMoney, intervalLabel, periodLabel } from "@/lib/money";
import { useSession } from "@/lib/session";
import type {
  BillingAvailabilityResponse,
  PlanResponse,
  QuoteResponse,
  RenewalMode,
  SubscriptionResponse,
} from "@/lib/types/billing";
import type { BillingProfileResponse } from "@/lib/types/billing-profile";

const LINK = "font-bold text-gold hover:text-gold-soft";
const PROFILE_FORM = "datos-factura";

function messageOf(err: unknown, fallback: string): string {
  return err instanceof ApiError ? err.message : fallback;
}

function Checkout() {
  const planId = useSearchParams().get("plan") ?? "";
  const { user, loading, withToken } = useSession();
  const router = useRouter();
  const userId = user?.id ?? null;

  const [plan, setPlan] = useState<PlanResponse | null>(null);
  const [subscription, setSubscription] = useState<SubscriptionResponse | null>(null);
  const [quote, setQuote] = useState<QuoteResponse | null>(null);
  const [availability, setAvailability] = useState<BillingAvailabilityResponse | null>(null);
  const [profile, setProfile] = useState<BillingProfileResponse | null>(null);
  const [editingProfile, setEditingProfile] = useState(false);
  const [savingProfile, setSavingProfile] = useState(false);
  const [ready, setReady] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [code, setCode] = useState("");
  // El código con el que se pidió la última cotización: es el que viaja al pagar.
  const [appliedCode, setAppliedCode] = useState<string | null>(null);
  const [couponError, setCouponError] = useState<string | null>(null);
  const [quoting, setQuoting] = useState(false);
  const [paying, setPaying] = useState(false);

  // Ningún modo entra marcado.
  const [mode, setMode] = useState<RenewalMode | null>(null);
  // País, medio y datos del comprador para el pago único.
  const [choice, setChoice] = useState<CheckoutChoice | null>(null);
  const onChoice = useCallback((next: CheckoutChoice | null) => setChoice(next), []);

  useEffect(() => {
    if (loading) return;
    if (!userId) {
      router.replace("/login");
      return;
    }
    let cancelled = false;
    async function load() {
      const [plans, current, available, billing] = await Promise.all([
        billingApi.plans(),
        withToken((t) => billingApi.subscription(t)),
        billingApi.availability(),
        withToken((t) => billingApi.billingProfile(t)),
      ]);
      // El período siguiente se paga sobre el plan de la suscripción, aunque ese
      // plan ya no se ofrezca: desactivarlo no deja sin renovar a quien lo paga
      // a mano. Si no es el de su suscripción, solo un plan que se ofrece.
      const own = current?.in_force && current.plan.id === planId ? current.plan : null;
      const offered = plans.find((p) => p.id === planId) ?? null;
      // El período siguiente no se cotiza: su precio es el congelado de la suscripción.
      const first =
        own === null && offered !== null
          ? await withToken((t) => billingApi.quote(t, { plan_id: planId }))
          : null;
      if (cancelled) return;
      setProfile(billing);
      setPlan(own ?? offered);
      setSubscription(current);
      setQuote(first);
      setAvailability(available);
      setReady(true);
    }
    load().catch((e) => {
      if (!cancelled) setError(messageOf(e, "No se pudo cargar el plan"));
    });
    return () => {
      cancelled = true;
    };
  }, [loading, userId, planId, router, withToken]);

  if (loading || !user) return <InlineSkeleton cards={2} />;
  if (error && !ready) {
    return (
      <div className="space-y-4">
        <ErrorBox message={error} />
        <Link href="/planes" className={LINK}>
          Volver a los planes
        </Link>
      </div>
    );
  }
  if (!ready) return <InlineSkeleton cards={2} />;

  // Con un período pagado y vigente, lo que se paga es el siguiente del mismo
  // plan, por el precio congelado de la suscripción y sin cupón.
  const current = subscription?.in_force ? subscription : null;
  const renewing = plan !== null && current !== null && current.plan.id === plan.id;

  if (!plan || !availability || (!renewing && !quote)) {
    return (
      <div className="space-y-4">
        <ErrorBox message="Ese plan no está disponible." />
        <Link href="/planes" className={LINK}>
          Volver a los planes
        </Link>
      </div>
    );
  }

  if (current && current.renewal_mode === "automatic" && current.status !== "canceled") {
    // Se renueva sola: no hay nada que pagar a mano.
    return (
      <Card>
        <p role="status" className="text-base font-bold text-white">
          Tu suscripción se renueva sola
        </p>
        <p className="mt-2 text-sm leading-relaxed text-muted">
          No tienes que pagar el siguiente período: se cobra a tu medio de pago guardado, y antes
          te avisamos por correo. Puedes verla o cancelar la renovación desde tu cuenta.
        </p>
        <p className="mt-4">
          <Link href="/cuenta" className={LINK}>
            Ir a mi cuenta
          </Link>
        </p>
      </Card>
    );
  }

  const priced = renewing
    ? {
        subtotal: current.price_cents,
        total: current.next_charge_cents ?? current.price_cents,
        currency: current.currency,
      }
    : quote
      ? { subtotal: quote.subtotal_cents, total: quote.total_cents, currency: quote.currency }
      : null;
  if (!priced) return null;
  const { subtotal, total, currency } = priced;
  const discount = subtotal - total;
  const totalText = formatMoney(total, currency);
  const interval = intervalLabel(plan.interval, plan.interval_count);
  // "un mes de acceso", no "mes de acceso".
  const period = periodLabel(plan.interval, plan.interval_count);

  // La renovación automática solo se ofrece en el alta, y si la pasarela la permite.
  const automaticOffered = !renewing && availability.automatic_renewal;
  const chosen: RenewalMode | null = automaticOffered ? mode : "manual";

  function chooseMode(next: RenewalMode) {
    setMode(next);
    setError(null);
  }

  async function applyCoupon(event: FormEvent) {
    event.preventDefault();
    const typed = code.trim();
    setCouponError(null);
    setQuoting(true);
    try {
      const next = await withToken((t) =>
        billingApi.quote(t, { plan_id: planId, coupon_code: typed || null }),
      );
      setQuote(next);
      if (next.coupon && !next.coupon.applied) {
        setAppliedCode(null);
        setCouponError(next.coupon.message ?? "Ese cupón no aplica.");
      } else {
        setAppliedCode(next.coupon ? next.coupon.code : null);
      }
    } catch (e) {
      setCouponError(messageOf(e, "No se pudo revisar el cupón"));
    } finally {
      setQuoting(false);
    }
  }

  function handleFailure(e: unknown) {
    setPaying(false);
    if (e instanceof ApiError && e.code === "billing_profile_required") {
      setProfile(null);
      setError(e.message);
      return;
    }
    if (e instanceof ApiError && e.code === "coupon_rejected") {
      setAppliedCode(null);
      setCouponError(e.message);
      // El total que se mostraba ya no vale: se vuelve a pedir sin cupón.
      withToken((t) => billingApi.quote(t, { plan_id: planId }))
        .then(setQuote)
        .catch(() => undefined);
      return;
    }
    setError(messageOf(e, "No se pudo abrir el pago"));
  }

  async function payManually() {
    if (!choice) return;
    setError(null);
    setCouponError(null);
    setPaying(true);
    try {
      const started = await withToken((t) =>
        billingApi.subscribe(t, {
          plan_id: planId,
          coupon_code: renewing ? null : appliedCode,
          renewal_mode: "manual",
          payment_method: choice.method,
          country: choice.country,
          buyer: choice.buyer,
        }),
      );
      if (!started.checkout_url) throw new Error("sin página de pago");
      // El enlace de un solo uso: de ahí sigue al procesador y vuelve a /pago/:id.
      window.location.assign(started.checkout_url);
    } catch (e) {
      handleFailure(e);
    }
  }

  /** El primer período, con tarjeta, en la página del procesador, donde queda guardada. */
  async function payAutomatically(country: string | null) {
    setError(null);
    setCouponError(null);
    setPaying(true);
    try {
      const started = await withToken((t) =>
        billingApi.subscribe(t, {
          plan_id: planId,
          coupon_code: appliedCode,
          renewal_mode: "automatic",
          country,
        }),
      );
      if (!started.checkout_url) throw new Error("sin página de pago");
      // De ahí vuelve a /pago/:id, que espera el resultado.
      window.location.assign(started.checkout_url);
    } catch (e) {
      handleFailure(e);
    }
  }

  // La dirección y la ciudad solo hacen falta con la emisión automática encendida.
  const { address_required: addressRequired } = availability;
  const profileReady = profile !== null && (profile.complete || !addressRequired);
  const needsProfile = !profileReady || editingProfile;
  // Lo que falta elegir, en orden: es lo que dice el texto bajo el botón.
  const missing = !user.email_verified
    ? "Confirma tu correo para poder pagar."
    : chosen === null
      ? "Elige cómo quieres pagar para continuar."
      : chosen === "manual" && choice === null
        ? "Elige tu país, el medio de pago y completa los datos que pida para continuar."
        : null;
  const busy = paying || savingProfile;
  const blocked = busy || quoting || missing !== null;

  /** `saved` llega cuando este mismo paso acaba de guardar los datos de factura. */
  function pay(saved: BillingProfileResponse | null) {
    if (chosen === "automatic") void payAutomatically(countryOf(saved));
    else void payManually();
  }

  return (
    <div className="space-y-5">
      <Card>
        <h2 className="font-display text-2xl font-semibold leading-tight text-white">
          {plan.name}
        </h2>
        <p className="mt-1 text-sm text-muted">
          {renewing
            ? `Siguiente período: ${period} de acceso.`
            : `${capitalize(period)} de acceso.`}
        </p>
        {renewing && current.current_period_end ? (
          <p className="mt-3 text-sm text-white">
            Tu acceso actual va hasta el {formatLegalDate(current.current_period_end)}. El período
            nuevo empieza ese día: no pierdes los días que te quedan.
          </p>
        ) : null}
        {renewing && availability.automatic_renewal ? (
          <p className="mt-3 text-sm text-muted">
            Si prefieres que se renueve sola, sin pagar nada hoy,{" "}
            <Link href="/cuenta" className={LINK}>
              activa la renovación automática desde tu cuenta
            </Link>
            .
          </p>
        ) : null}

        <dl className="mt-5 space-y-2 text-sm" data-testid="resumen-pago">
          {discount > 0 ? (
            <>
              <div className="flex justify-between gap-4">
                <dt className="text-muted">Precio del plan</dt>
                <dd className="text-white">{formatMoney(subtotal, currency)}</dd>
              </div>
              <div className="flex justify-between gap-4">
                <dt className="text-muted">Descuento{appliedCode ? ` (${appliedCode})` : ""}</dt>
                <dd className="text-white">− {formatMoney(discount, currency)}</dd>
              </div>
            </>
          ) : null}
          <div className="flex items-baseline justify-between gap-4 border-t border-edge pt-3">
            <dt className="font-bold text-white">Total a pagar</dt>
            <dd
              className="font-display text-3xl font-semibold leading-none text-white"
              data-testid="total-a-pagar"
            >
              {totalText}
            </dd>
          </div>
        </dl>
        {renewing ? null : (
          <form onSubmit={applyCoupon} className="mt-5 flex flex-wrap items-end gap-3">
            <div className="min-w-0 flex-1">
              <Field
                label="Cupón (opcional)"
                name="coupon"
                autoComplete="off"
                value={code}
                maxLength={40}
                onChange={(e) => setCode(e.target.value)}
              />
            </div>
            <Button type="submit" variant="ghost" disabled={quoting || paying}>
              {quoting ? "Revisando…" : "Aplicar"}
            </Button>
          </form>
        )}
        {couponError ? (
          <p role="alert" className="mt-3 text-sm font-bold text-table-red">
            {couponError}
          </p>
        ) : appliedCode ? (
          <p role="status" className="mt-3 text-sm text-white">
            Cupón {appliedCode} aplicado.
          </p>
        ) : null}
        <CurrencyNote className="mt-4" />
      </Card>

      {automaticOffered ? (
        <Card>
          <fieldset>
            <legend className="text-base font-bold text-white">¿Cómo quieres pagar?</legend>
            <div className="mt-3 grid gap-3 sm:grid-cols-2">
              <ModeOption
                value="manual"
                chosen={mode}
                onChoose={chooseMode}
                title="Pago único"
                text={`${capitalize(period)} de acceso. Sin renovación automática.`}
              />
              <ModeOption
                value="automatic"
                chosen={mode}
                onChoose={chooseMode}
                title="Renovación automática"
                text={`Se cobra con tarjeta ahora y cada ${interval}, hasta que canceles. Cancela cuando quieras desde "Mi cuenta".`}
              />
            </div>
            <p className="mt-3 text-xs text-muted">
              Te avisamos por correo antes de cada renovación.
            </p>
          </fieldset>
        </Card>
      ) : null}

      {chosen === "manual" ? (
        <Card>
          <CheckoutMethodPicker
            totalCents={total}
            currency={currency}
            disabled={paying}
            onChange={onChoice}
          />
        </Card>
      ) : null}

      <Card>
        <h2 className="text-base font-bold text-white">Datos de tu factura</h2>
        <div className="mt-3">
          {needsProfile ? (
            <BillingProfileForm
              formId={PROFILE_FORM}
              profile={profile}
              addressRequired={addressRequired}
              onBusy={setSavingProfile}
              onSaved={(saved) => {
                setProfile(saved);
                setEditingProfile(false);
                setError(null);
                pay(saved);
              }}
              onCancel={profileReady ? () => setEditingProfile(false) : undefined}
            />
          ) : profile ? (
            <div className="flex flex-wrap items-start justify-between gap-3">
              <BillingProfileSummary profile={profile} addressRequired={addressRequired} />
              <Button variant="ghost" onClick={() => setEditingProfile(true)} disabled={paying}>
                Cambiar
              </Button>
            </div>
          ) : null}
        </div>
      </Card>

      {user.email_verified ? null : <VerifyEmailNotice />}
      {error ? <ErrorBox message={error} /> : null}

      <div className="space-y-3">
        {/* Con los datos de factura por dar, este mismo botón los guarda y sigue al pago. */}
        <Button
          type={needsProfile ? "submit" : "button"}
          form={needsProfile ? PROFILE_FORM : undefined}
          onClick={needsProfile ? undefined : () => pay(profile)}
          disabled={blocked}
        >
          {busy ? "Abriendo el pago…" : `Ir a pagar ${totalText}`}
        </Button>
        {missing ? <p className="text-sm text-muted">{missing}</p> : null}
        <p className="max-w-prose text-xs leading-relaxed text-muted">
          {chosen === "automatic"
            ? "Al continuar vas a la página del procesador de pagos, donde pagas con tarjeta y la tarjeta queda guardada para las renovaciones. Sebasanálisis no recibe ni guarda los datos de tu tarjeta: solo la referencia del procesador. "
            : "Al continuar vas a la página del procesador de pagos del medio que elegiste, donde completas el pago. Sebasanálisis no recibe ni guarda los datos de tu tarjeta ni de tu cuenta. "}
          Consulta los{" "}
          <Link href="/legal/terminos" className={LINK}>
            Términos y Condiciones
          </Link>
          , que incluyen la cancelación y los reembolsos.
        </p>
      </div>
    </div>
  );
}

function capitalize(text: string): string {
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/** El país de los datos de facturación, en las dos letras que pide el procesador
 * (`Co` → `CO`). Sin él, la API responde que falta el país. */
function countryOf(profile: BillingProfileResponse | null): string | null {
  const code = profile?.country_code.trim() ?? "";
  return /^[A-Za-z]{2}$/.test(code) ? code.toUpperCase() : null;
}

function ModeOption({
  value,
  chosen,
  onChoose,
  title,
  text,
}: {
  value: RenewalMode;
  chosen: RenewalMode | null;
  onChoose: (mode: RenewalMode) => void;
  title: string;
  text: string;
}) {
  const selected = chosen === value;
  return (
    <label
      className={`block cursor-pointer rounded-lg border p-3.5 transition-colors ${
        selected ? "border-gold bg-gold/10" : "border-edge bg-ink hover:border-gold/50"
      }`}
    >
      <span className="flex items-center gap-2.5">
        <input
          type="radio"
          name="renewal-mode"
          value={value}
          checked={selected}
          onChange={() => onChoose(value)}
          aria-label={title}
          aria-describedby={`modo-${value}`}
          className="h-4 w-4 accent-gold"
        />
        <span className="text-sm font-bold text-white">{title}</span>
      </span>
      <span id={`modo-${value}`} className="mt-2 block text-xs leading-relaxed text-muted">
        {text}
      </span>
    </label>
  );
}

export default function CheckoutPage() {
  return (
    <>
      <AppHeader />
      <main className="mx-auto flex w-full max-w-xl flex-1 flex-col px-4 pb-12 pt-6 sm:px-6">
        <Link href="/planes" className={`inline-flex min-h-11 items-center self-start text-sm ${LINK}`}>
          <span aria-hidden className="mr-1.5">←</span>Volver a los planes
        </Link>
        <h1 className="mt-3 font-display text-4xl font-semibold leading-none tracking-tight">
          Confirma tu pago
        </h1>
        <div className="mt-6">
          {/* useSearchParams necesita un límite de Suspense para el build estático. */}
          <Suspense fallback={null}>
            <Checkout />
          </Suspense>
        </div>
      </main>
    </>
  );
}
