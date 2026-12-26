"use client";

/**
 * El monto de una apuesta que se registra, el mismo para una sencilla
 * (`BetForm`) y una combinada (`ParlayCard`). Es **opcional**, y nunca viene
 * escrito ni sugerido (requerimientos del cliente, p. 10; 2026-12-26):
 *
 * - Sin monto, la apuesta cuenta para la efectividad y no para el ROI.
 * - Con capital, se dice hasta cuánto permiten los límites. En estado de parar no
 *   hay campo, y la apuesta se puede guardar sin monto.
 * - Sin capital, el primer monto pide la moneda; después la cuenta sigue en ella.
 * - Si el servidor rechaza el monto por un límite, se ofrece guardarla sin él
 *   (`LimitRejected`).
 */

import { useState } from "react";

import { StopNotice } from "@/components/deportes/StopNotice";
import { Button, Field } from "@/components/ui";
import { ApiError } from "@/lib/api-client";
import { formatMoney, parseCurrency, parseMoneyToCents } from "@/lib/money";
import type { SportsBankrollResponse, SportsBankrollState } from "@/lib/types/sports";

const LIMITS = new Set(["loss_limit", "bankroll_exhausted", "max_exposure"]);

/** El monto no cabe en los límites del capital. */
export function isLimitError(e: unknown): e is ApiError {
  return e instanceof ApiError && e.code !== null && e.code !== undefined && LIMITS.has(e.code);
}

export type Stake = { stake_cents: number | null; currency: string | null };

export function useStake(bankroll: SportsBankrollResponse | null, simulated: boolean) {
  const [text, setText] = useState("");
  const [currencyText, setCurrencyText] = useState("COP");
  const state: SportsBankrollState | null = (simulated ? bankroll?.simulated : bankroll?.real) ?? null;
  const currency = bankroll?.currency ?? null;
  const stopped = Boolean(state?.stop_reason);

  /** Lo que se manda, o por qué no se puede. */
  function read(): Stake | { error: string } {
    if (stopped || !text.trim()) return { stake_cents: null, currency: null };
    const cents = parseMoneyToCents(text);
    if (!cents) return { error: "El monto no es válido: escríbelo sin puntos de miles, o déjalo vacío." };
    if (currency) return { stake_cents: cents, currency: null };
    const own = parseCurrency(currencyText);
    if (!own) return { error: "La moneda va con su código de tres letras (COP, EUR, USD)." };
    return { stake_cents: cents, currency: own };
  }

  return { text, setText, currencyText, setCurrencyText, state, currency, stopped, simulated, read };
}

export function StakeFields({ stake, onChange }: { stake: ReturnType<typeof useStake>; onChange?: () => void }) {
  if (stake.stopped) {
    return (
      <StopNotice state={stake.state}>
        Puedes registrar la apuesta sin monto.
      </StopNotice>
    );
  }
  const limite = stake.state && stake.currency ? ` Tus límites permiten hasta ${formatMoney(stake.state.max_stake_cents, stake.currency)}.` : "";
  return (
    <>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field
          label="Monto (opcional)"
          inputMode="decimal"
          value={stake.text}
          onChange={(e) => {
            stake.setText(e.target.value);
            onChange?.();
          }}
          hint={`${stake.currency ? `En ${stake.currency}.` : ""}${limite} Sin monto, cuenta para tu efectividad y no para tu ROI.`.trim()}
        />
        {!stake.currency && stake.text.trim() ? (
          <Field
            label="Moneda"
            value={stake.currencyText}
            maxLength={3}
            onChange={(e) => stake.setCurrencyText(e.target.value)}
            hint="Código de tres letras. Todos tus montos irán en esta moneda."
          />
        ) : null}
      </div>
      {stake.state?.near_loss_limit ? (
        <p className="text-xs font-bold text-gold">
          Ya perdiste el 80 % de tu límite de pérdida en {stake.simulated ? "simulación" : "dinero real"}.
        </p>
      ) : null}
    </>
  );
}

/** El monto pasa un límite: guardarla sin él, o cambiarlo. */
export function LimitRejected({
  message,
  pending,
  onWithout,
  onChange,
}: {
  message: string;
  pending: boolean;
  onWithout: () => void;
  onChange: () => void;
}) {
  return (
    <div role="alert" className="rounded-lg border border-gold/50 bg-gold/10 px-3.5 py-3 text-sm text-white">
      <p className="font-bold">{message}.</p>
      <p className="mt-1 text-muted">No se guardó. Puedes registrar la apuesta sin el monto, o escribir uno menor.</p>
      <div className="mt-3 flex flex-wrap gap-2">
        <Button type="button" disabled={pending} onClick={onWithout}>
          Registrar sin monto
        </Button>
        <Button type="button" variant="ghost" onClick={onChange}>
          Cambiar el monto
        </Button>
      </div>
    </div>
  );
}
