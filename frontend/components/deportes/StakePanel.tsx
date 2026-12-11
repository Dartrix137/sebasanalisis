"use client";

/**
 * El monto que permiten los límites de una cuenta de deportes: la de dinero
 * real o la simulada, nunca mezcladas (`GET /sports/bankroll`).
 *
 * - Con `stop_reason` ya no cabe ninguna apuesta: en lugar del monto va el
 *   estado de parar, como la ruleta (§8.4 n.º 7). El servidor rechaza además el
 *   registro de una apuesta real.
 * - Si la apuesta configurada no cabe pero una menor sí, se dice cuál es el
 *   máximo. Nunca se sugiere subir el monto después de una pérdida: la apuesta
 *   es fija o un porcentaje del saldo.
 */

import type { ReactNode } from "react";

import { formatMoney } from "@/lib/money";
import { STOP_LABELS } from "@/lib/sports";
import type { SportsBankrollState } from "@/lib/types/sports";

export function StakePanel({
  state,
  currency,
  simulated,
  compact = false,
}: {
  state: SportsBankrollState;
  currency: string;
  simulated: boolean;
  /** Dentro de la tarjeta de análisis: solo el monto o el estado de parar. */
  compact?: boolean;
}) {
  const cuenta = simulated ? "simulación" : "dinero real";
  if (state.stop_reason) {
    return (
      <div className="rounded-lg border border-table-red/40 bg-table-red/10 px-3.5 py-3">
        <p className="text-xs font-bold uppercase tracking-wider text-table-red">Dejar de apostar</p>
        <p className="mt-1 text-lg font-bold text-white">{STOP_LABELS[state.stop_reason]}</p>
        <p className="mt-1 text-sm text-muted">
          {state.stop_reason === "loss_limit"
            ? "Llegaste al límite de pérdida que fijaste"
            : state.stop_reason === "max_exposure"
              ? "Lo que tienes en juego ya llega a tu exposición máxima"
              : "El capital disponible ya no cubre ninguna apuesta"}{" "}
          en {cuenta}: no se ofrecen más montos. Lo recomendable es parar aquí. Subir el
          límite o reponer el capital para recuperar lo perdido no cambia el margen de las
          casas.
        </p>
        {compact ? null : <Saldos state={state} currency={currency} />}
      </div>
    );
  }

  return (
    <div className="rounded-lg border border-edge bg-ink-sunken px-3.5 py-3">
      <dl className="grid gap-2 sm:grid-cols-2">
        <Dato label="Monto sugerido">
          {state.next_stake_fits
            ? formatMoney(state.next_stake_cents, currency)
            : formatMoney(state.max_stake_cents, currency)}
        </Dato>
        <Dato label="Lo más que permiten tus límites">
          {formatMoney(state.max_stake_cents, currency)}
        </Dato>
      </dl>
      {state.next_stake_fits ? null : (
        <p className="mt-2 text-xs text-muted">
          Tu apuesta configurada ({formatMoney(state.next_stake_cents, currency)}) no cabe en tus
          límites: como mucho {formatMoney(state.max_stake_cents, currency)}.
        </p>
      )}
      {state.near_loss_limit ? (
        <p className="mt-2 text-xs font-bold text-gold">
          Ya perdiste el 80 % de tu límite de pérdida en {cuenta}.
        </p>
      ) : null}
      {compact ? null : <Saldos state={state} currency={currency} />}
    </div>
  );
}

function Saldos({ state, currency }: { state: SportsBankrollState; currency: string }) {
  return (
    <dl className="mt-3 grid gap-2 border-t border-edge pt-3 sm:grid-cols-2">
      <Dato label="Saldo">{formatMoney(state.balance_cents, currency)}</Dato>
      <Dato label="En juego (pendientes)">{formatMoney(state.open_exposure_cents, currency)}</Dato>
    </dl>
  );
}

function Dato({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div>
      <dt className="text-xs text-muted">{label}</dt>
      <dd className="text-sm font-bold tabular-nums text-white">{children}</dd>
    </div>
  );
}
