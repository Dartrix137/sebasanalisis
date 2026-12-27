"use client";

/**
 * El formulario de corrección del historial, el mismo para una apuesta sencilla
 * (`PATCH /sports/bets/{id}`) y para una combinada (`PATCH /sports/parlays/{id}`):
 * el resultado, el monto y la cuota (la total, en una combinada), con motivo.
 * Lo que cambia es la función que guarda.
 */

import { useState } from "react";

import { parseOdds } from "@/components/deportes/BetForm";
import { Button, ErrorBox, Field } from "@/components/ui";
import { ApiError } from "@/lib/api-client";
import { parseCurrency, parseMoneyToCents } from "@/lib/money";

export interface CorrectionBody {
  reason: string;
  status: "won" | "lost" | "void" | "half_won" | "half_lost" | null;
  odds: string | null;
  stake_cents: number | null;
  /** Solo con el primer monto de una cuenta sin capital. */
  currency: string | null;
}

/** La cuota total de una combinada no tiene el tope de 1.000 de una sola cuota. */
function parseTotalOdds(text: string): string | null {
  const match = /^(\d{1,12})(?:[.,](\d{1,3}))?$/.exec(text.trim());
  if (!match) return null;
  const value = `${match[1]}.${(match[2] ?? "").padEnd(3, "0")}`;
  return Number(value) > 1 ? value : null;
}

export function BetCorrectionForm({
  submit,
  onDone,
  onCancel,
  totalOdds = false,
  hasVoidedLeg = false,
  hasStake,
  quarterLine = false,
  askCurrency,
  failure,
}: {
  submit: (body: CorrectionBody) => Promise<unknown>;
  onDone: () => void;
  onCancel: () => void;
  /** En una combinada, la cuota que se corrige es la total. */
  totalOdds?: boolean;
  /** En una combinada con alguna selección devuelta, la cuota total sigue incluyéndola. */
  hasVoidedLeg?: boolean;
  /** Con una línea de cuarto puede quedar media ganada o media perdida. */
  quarterLine?: boolean;
  /** Se registró con monto; sin él, aquí se puede agregar. */
  hasStake: boolean;
  /** La cuenta todavía no tiene moneda: el primer monto la fija. */
  askCurrency: boolean;
  failure: string;
}) {
  const [status, setStatus] = useState<"" | NonNullable<CorrectionBody["status"]>>("");
  const [odds, setOdds] = useState("");
  const [stake, setStake] = useState("");
  const [currency, setCurrency] = useState("COP");
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  async function corregir(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    const oddsValue = odds.trim() ? (totalOdds ? parseTotalOdds(odds) : parseOdds(odds)) : null;
    const stakeCents = stake.trim() ? parseMoneyToCents(stake) : null;
    if (odds.trim() && !oddsValue) return setError("La cuota no es válida.");
    if (stake.trim() && !stakeCents) return setError("El monto no es válido.");
    const newCurrency = askCurrency && stakeCents ? parseCurrency(currency) : null;
    if (askCurrency && stakeCents && !newCurrency) return setError("La moneda va con su código de tres letras (COP, EUR, USD).");
    if (reason.trim().length < 3) return setError("Escribe el motivo de la corrección.");
    setPending(true);
    try {
      await submit({ reason: reason.trim(), status: status || null, odds: oddsValue, stake_cents: stakeCents, currency: newCurrency });
      onDone();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : failure);
    } finally {
      setPending(false);
    }
  }

  return (
    <form onSubmit={corregir} className="mt-3 space-y-3 rounded-lg border border-edge bg-ink-sunken p-3">
      <div className="grid gap-3 sm:grid-cols-3">
        <label className="block">
          <span className="mb-1.5 block text-sm font-bold text-white">Resultado</span>
          <select
            value={status}
            onChange={(e) => setStatus(e.target.value as typeof status)}
            className="min-h-12 w-full rounded-lg border border-edge bg-ink-raised px-3.5 py-2.5 text-base text-white outline-none focus:border-gold/60 sm:text-sm"
          >
            <option value="">Sin cambio</option>
            <option value="won">Ganada</option>
            <option value="lost">Perdida</option>
            <option value="void">Devuelta</option>
            {quarterLine ? (
              <>
                <option value="half_won">Media ganada</option>
                <option value="half_lost">Media perdida</option>
              </>
            ) : null}
          </select>
        </label>
        <Field
          label={totalOdds ? "Cuota total correcta" : "Cuota correcta"}
          inputMode="decimal"
          value={odds}
          onChange={(e) => setOdds(e.target.value)}
          hint={totalOdds && hasVoidedLeg ? "La cuota total de todas las selecciones, antes de las devueltas." : "Vacío: sin cambio."}
        />
        <Field
          label={hasStake ? "Monto correcto" : "Agregar el monto"}
          inputMode="decimal"
          value={stake}
          onChange={(e) => setStake(e.target.value)}
          hint={hasStake ? "Vacío: sin cambio." : "Vacío: sigue sin monto."}
        />
        {askCurrency && stake.trim() ? (
          <Field
            label="Moneda"
            value={currency}
            maxLength={3}
            onChange={(e) => setCurrency(e.target.value)}
            hint="Código de tres letras."
          />
        ) : null}
      </div>
      <Field label="Motivo" value={reason} onChange={(e) => setReason(e.target.value)} />
      {error ? <ErrorBox message={error} /> : null}
      <div className="flex flex-wrap gap-2">
        <Button type="submit" disabled={pending}>
          {pending ? "Guardando…" : "Guardar la corrección"}
        </Button>
        <Button type="button" variant="ghost" onClick={onCancel}>
          Cancelar
        </Button>
      </div>
    </form>
  );
}
