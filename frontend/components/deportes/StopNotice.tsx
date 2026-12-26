"use client";

/**
 * El aviso de que una cuenta de deportes, la real o la simulada, ya no acepta
 * montos. Es opcional tener capital: sin él no sale nunca.
 *
 * **El análisis sigue siempre** (requerimientos del cliente, p. 10; 2026-12-26):
 * lo que se detiene son los montos, y lo recomendable es parar. El motivo lo
 * calcula el servidor, que separa lo ya perdido de lo que está en juego
 * (`stop_by_open_bets`).
 */

import Link from "next/link";

import { stopInfo } from "@/lib/sports";
import type { SportsBankrollState } from "@/lib/types/sports";

export function StopNotice({
  state,
  children,
}: {
  state: SportsBankrollState | null;
  /** Qué se puede hacer todavía, según dónde sale el aviso. */
  children?: React.ReactNode;
}) {
  const info = state ? stopInfo(state) : null;
  if (!info) return null;
  return (
    <div data-testid="aviso-limite" className="rounded-lg border border-table-red/40 bg-table-red/10 px-3.5 py-3">
      <p className="text-base font-bold text-white">{info.title}</p>
      <p className="mt-1 text-sm text-muted">
        {info.text} {children}
      </p>
    </div>
  );
}

/** En la tarjeta de un análisis: el análisis sigue a la vista, sin decir "Apostar". */
export function AnalysisStopNotice({ state }: { state: SportsBankrollState | null }) {
  return (
    <StopNotice state={state}>
      Es por tu cuenta de dinero real; el análisis sigue disponible. Puedes revisar tus límites en{" "}
      <Link href="/deportes/capital" className="font-bold text-gold hover:text-gold-soft">
        Gestión de capital
      </Link>
      .
    </StopNotice>
  );
}
