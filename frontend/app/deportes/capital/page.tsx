"use client";

/**
 * Gestión de capital de deportes (`GET`/`PUT /sports/bankroll`). Arriba, cuando
 * ya hay capital, las dos cuentas con su saldo, sus movimientos y sus etapas: la
 * de dinero real y la simulada, que nunca se mezclan. Debajo, la configuración:
 * moneda, apuesta fija o proporcional, y los límites de pérdida y de exposición.
 * El capital inicial se pide solo la primera vez. Sin martingala, dos sectores
 * ni Kelly, y el monto nunca sube después de una pérdida (§8.4 n.º 7).
 */

import { useEffect, useState } from "react";

import { AccessGate } from "@/components/AccessGate";
import { BankrollAccount } from "@/components/deportes/BankrollAccount";
import { SportsShell } from "@/components/deportes/SportsShell";
import { Button, Card, CardHeader, ErrorBox, Field, SuccessBox } from "@/components/ui";
import { ApiError, sportsApi } from "@/lib/api-client";
import { centsToInput, parseMoneyToCents } from "@/lib/money";
import { useSession } from "@/lib/session";
import { TIME_NOTE } from "@/lib/sports";
import type { SportsBankrollResponse, SportsBankrollSettings } from "@/lib/types/sports";

export default function CapitalPage() {
  return (
    <AccessGate>
      <SportsShell
        title="Gestión de capital"
        intro="Define tu capital y tus límites antes de apostar, no durante. Ninguna gestión cambia el margen de las casas."
      >
        <Capital />
      </SportsShell>
    </AccessGate>
  );
}

type Mode = SportsBankrollSettings["stake_mode"];

interface Form {
  currency: string;
  /** Solo la primera vez: después el capital va por etapas y movimientos. */
  initial: string;
  mode: Mode;
  value: string;
  lossLimit: string;
  maxExposure: string;
}

function formOf(s: SportsBankrollSettings | null): Form {
  if (!s) {
    return { currency: "COP", initial: "", mode: "fixed", value: "", lossLimit: "", maxExposure: "" };
  }
  return {
    currency: s.currency,
    initial: "",
    mode: s.stake_mode,
    value: s.stake_mode === "fixed" ? centsToInput(Number(s.stake_value)) : String(Number(s.stake_value)),
    lossLimit: s.loss_limit_cents ? centsToInput(s.loss_limit_cents) : "",
    maxExposure: s.max_exposure_cents ? centsToInput(s.max_exposure_cents) : "",
  };
}

/** Un porcentaje escrito a mano (`2,5`) como lo espera la API; null si no va de 0 a 100. */
function parsePercent(text: string): string | null {
  const match = /^(\d{1,3})(?:[.,](\d{1,2}))?$/.exec(text.trim());
  if (!match) return null;
  const value = match[2] ? `${match[1]}.${match[2]}` : match[1];
  return Number(value) > 0 && Number(value) <= 100 ? value : null;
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
        setForm(formOf(r.settings));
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
    const currency = form.currency.trim().toUpperCase();
    const initial = parseMoneyToCents(form.initial);
    const value = form.mode === "fixed" ? parseMoneyToCents(form.value) : parsePercent(form.value);
    const lossLimit = form.lossLimit.trim() ? parseMoneyToCents(form.lossLimit) : null;
    const maxExposure = form.maxExposure.trim() ? parseMoneyToCents(form.maxExposure) : null;
    if (!/^[A-Z]{3}$/.test(currency)) return setError("La moneda va con su código de tres letras (COP, EUR, USD).");
    if (!bankroll?.settings && !initial) return setError("Escribe tu capital inicial.");
    if (!value) {
      return setError(
        form.mode === "fixed"
          ? "Escribe el monto de cada apuesta."
          : "Escribe el porcentaje del saldo, de 0 a 100 (por ejemplo 2,5).",
      );
    }
    if (form.lossLimit.trim() && !lossLimit) return setError("El límite de pérdida no es un monto válido.");
    if (form.maxExposure.trim() && !maxExposure) return setError("La exposición máxima no es un monto válido.");
    setPending(true);
    try {
      const r = await withToken((t) =>
        sportsApi.saveBankroll(t, {
          currency,
          initial_cents: bankroll?.settings ? null : initial,
          stake_mode: form.mode,
          stake_value: String(value),
          loss_limit_cents: lossLimit,
          max_exposure_cents: maxExposure,
        }),
      );
      setBankroll(r);
      setForm(formOf(r.settings));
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
          title={settings ? "Tu apuesta y tus límites" : "Tu capital"}
          subtitle="Apuesta fija o un porcentaje fijo del saldo. Sin martingala ni progresiones: el monto nunca sube después de una pérdida."
        />
        <form onSubmit={guardar} className="space-y-4">
          <div className="grid gap-3 sm:grid-cols-2">
            <Field
              label="Moneda"
              value={form.currency}
              maxLength={3}
              onChange={(e) => set("currency", e.target.value)}
              hint="Código de tres letras. No se cambia después de registrar apuestas o movimientos."
            />
            {bankroll?.settings ? null : (
              <Field
                label="Capital inicial"
                inputMode="decimal"
                value={form.initial}
                onChange={(e) => set("initial", e.target.value)}
              />
            )}
            <label className="block">
              <span className="mb-1.5 block text-sm font-bold text-white">Tipo de apuesta</span>
              <select
                value={form.mode}
                onChange={(e) => {
                  set("mode", e.target.value as Mode);
                  set("value", "");
                }}
                className="min-h-12 w-full rounded-lg border border-edge bg-ink-sunken px-3.5 py-2.5 text-base text-white outline-none focus:border-gold/60 sm:text-sm"
              >
                <option value="fixed">Monto fijo: el mismo monto siempre</option>
                <option value="proportional">Proporcional: un porcentaje del saldo</option>
              </select>
            </label>
            <Field
              label={form.mode === "fixed" ? "Monto de cada apuesta" : "Porcentaje del saldo"}
              inputMode="decimal"
              value={form.value}
              onChange={(e) => set("value", e.target.value)}
              hint={form.mode === "fixed" ? undefined : "Por ejemplo 2,5 (%)."}
            />
            <Field
              label="Límite de pérdida"
              inputMode="decimal"
              value={form.lossLimit}
              onChange={(e) => set("lossLimit", e.target.value)}
              hint="Opcional. Lo más que puedes perder en una etapa: al llegar, no se ofrecen más montos."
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
