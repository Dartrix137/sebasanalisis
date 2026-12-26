"use client";

/**
 * Gestión de capital de deportes (`GET`/`PUT /sports/bankroll`). Arriba, cuando
 * ya hay capital, las dos cuentas con su saldo, sus movimientos y sus etapas: la
 * de dinero real y la simulada, que nunca se mezclan. Debajo, la configuración:
 * moneda, y los límites de pérdida y de exposición. El capital inicial se pide solo
 * la primera vez. **Es opcional**: el análisis y el registro no lo necesitan, y
 * nunca se sugiere un monto (requerimientos del cliente, p. 10; 2026-12-26).
 */

import { useEffect, useState } from "react";

import { AccessGate } from "@/components/AccessGate";
import { BankrollAccount } from "@/components/deportes/BankrollAccount";
import { SportsShell } from "@/components/deportes/SportsShell";
import { Button, Card, CardHeader, ErrorBox, Field, SuccessBox } from "@/components/ui";
import { ApiError, sportsApi } from "@/lib/api-client";
import { centsToInput, parseCurrency, parseMoneyToCents } from "@/lib/money";
import { useSession } from "@/lib/session";
import { TIME_NOTE } from "@/lib/sports";
import type { SportsBankrollResponse } from "@/lib/types/sports";

export default function CapitalPage() {
  return (
    <AccessGate>
      <SportsShell
        title="Gestión de capital"
        intro="Opcional: sirve para llevar tu saldo y ponerte límites. Puedes analizar y registrar apuestas sin configurarlo. Ninguna gestión cambia el margen de las casas."
      >
        <Capital />
      </SportsShell>
    </AccessGate>
  );
}

interface Form {
  currency: string;
  /** Solo la primera vez: después el capital va por etapas y movimientos. */
  initial: string;
  lossLimit: string;
  maxExposure: string;
}

function formOf(r: SportsBankrollResponse): Form {
  const s = r.settings;
  return {
    currency: r.currency ?? "COP",
    initial: "",
    lossLimit: s?.loss_limit_cents ? centsToInput(s.loss_limit_cents) : "",
    maxExposure: s?.max_exposure_cents ? centsToInput(s.max_exposure_cents) : "",
  };
}

function Capital() {
  const { withToken } = useSession();
  const [bankroll, setBankroll] = useState<SportsBankrollResponse | null>(null);
  const [form, setForm] = useState<Form | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const [pending, setPending] = useState(false);

  useEffect(() => {
    withToken((t) => sportsApi.bankroll(t))
      .then((r) => {
        setBankroll(r);
        setForm(formOf(r));
      })
      .catch((e) => setError(e instanceof ApiError ? e.message : "No se pudo cargar tu capital"));
  }, [withToken]);

  if (!form) return error ? <ErrorBox message={error} /> : <p className="text-sm text-muted">Cargando…</p>;

  function set<K extends keyof Form>(key: K, value: Form[K]) {
    setForm((f) => (f ? { ...f, [key]: value } : f));
    setSaved(false);
  }

  async function guardar(e: React.FormEvent) {
    e.preventDefault();
    if (!form) return;
    setError(null);
    setSaved(false);
    const currency = parseCurrency(form.currency);
    const initial = parseMoneyToCents(form.initial);
    const lossLimit = form.lossLimit.trim() ? parseMoneyToCents(form.lossLimit) : null;
    const maxExposure = form.maxExposure.trim() ? parseMoneyToCents(form.maxExposure) : null;
    if (!currency) return setError("La moneda va con su código de tres letras (COP, EUR, USD).");
    if (!bankroll?.settings && !initial) return setError("Escribe tu capital inicial.");
    if (form.lossLimit.trim() && !lossLimit) return setError("El límite de pérdida no es un monto válido.");
    if (form.maxExposure.trim() && !maxExposure) return setError("La exposición máxima no es un monto válido.");
    setPending(true);
    try {
      const r = await withToken((t) =>
        sportsApi.saveBankroll(t, {
          currency,
          initial_cents: bankroll?.settings ? null : initial,
          loss_limit_cents: lossLimit,
          max_exposure_cents: maxExposure,
        }),
      );
      setBankroll(r);
      setForm(formOf(r));
      setSaved(true);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "No se pudo guardar el capital");
    } finally {
      setPending(false);
    }
  }

  const settings = bankroll?.settings ?? null;

  return (
    <div className="space-y-6">
      {settings && bankroll?.real && bankroll.simulated ? (
        <>
          <p className="text-xs text-muted">{TIME_NOTE}</p>
          <div className="grid items-start gap-4 lg:grid-cols-2">
            <BankrollAccount
              state={bankroll.real}
              currency={settings.currency}
              simulated={false}
              onChange={setBankroll}
            />
            <BankrollAccount
              state={bankroll.simulated}
              currency={settings.currency}
              simulated
              onChange={setBankroll}
            />
          </div>
        </>
      ) : null}
      <Card>
        <CardHeader
          title={settings ? "Tus límites" : "Tu capital"}
          subtitle={
            settings
              ? "Al llegar a un límite no se aceptan más montos. El análisis sigue disponible."
              : `Se abre una cuenta con dinero real y otra de simulación, con el mismo capital inicial.${
                  bankroll?.currency ? " Lo que ya registraste sigue en tus estadísticas y no cuenta en este capital." : ""
                }`
          }
        />
        <form onSubmit={guardar} className="space-y-4">
          <div className="grid gap-3 sm:grid-cols-2">
            <Field
              label="Moneda"
              value={form.currency}
              maxLength={3}
              onChange={(e) => set("currency", e.target.value)}
              hint="Código de tres letras. No se cambia después de registrar montos o movimientos."
            />
            {bankroll?.settings ? null : (
              <Field
                label="Capital inicial"
                inputMode="decimal"
                value={form.initial}
                onChange={(e) => set("initial", e.target.value)}
              />
            )}
            <Field
              label="Límite de pérdida"
              inputMode="decimal"
              value={form.lossLimit}
              onChange={(e) => set("lossLimit", e.target.value)}
              hint="Opcional. Lo más que puedes perder en una etapa: al llegar, no se aceptan más montos."
            />
            <Field
              label="Exposición máxima"
              inputMode="decimal"
              value={form.maxExposure}
              onChange={(e) => set("maxExposure", e.target.value)}
              hint="Opcional. Lo más que puedes tener en juego a la vez."
            />
          </div>
          {error ? <ErrorBox message={error} /> : null}
          {saved ? <SuccessBox message="Capital guardado." /> : null}
          <Button type="submit" disabled={pending}>
            {pending ? "Guardando…" : "Guardar el capital"}
          </Button>
        </form>
      </Card>
    </div>
  );
}
