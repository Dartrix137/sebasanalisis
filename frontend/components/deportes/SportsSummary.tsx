"use client";

/**
 * "Tus apuestas deportivas" en el inicio (diseño del 2026-12-15): las
 * pendientes, el saldo y lo ganado o perdido en los últimos 7 días, con el
 * enlace a deportes. Solo las apuestas reales: las simuladas no entran aquí.
 *
 * Con `hero`, va arriba de todo, con el filo dorado de la mesa abierta: es lo
 * último que usó la cuenta. Sin `hero`, es una sección más del inicio.
 */

import Link from "next/link";
import { useState } from "react";

import { formatMoney } from "@/lib/money";
import { recentProfitCents } from "@/lib/sports";
import type { SportsBankrollResponse, SportsBetItem } from "@/lib/types/sports";

export function SportsSummary({
  bets,
  bankroll,
  hero,
}: {
  bets: SportsBetItem[];
  bankroll: SportsBankrollResponse | null;
  hero: boolean;
}) {
  // La hora de referencia de "Últimos 7 días": la de cuando se abrió el inicio.
  const [now] = useState(() => Date.now());
  if (bets.length === 0) return null;

  const pendientes = bets.filter((b) => b.status === "pending").length;
  const currency = bankroll?.settings?.currency ?? bets[0].currency;
  const semana = recentProfitCents(bets, now);
  // Sin respuesta del capital no se sabe si está configurado: "—", no "Sin capital".
  const saldo =
    bankroll === null ? (
      "—"
    ) : bankroll.settings && bankroll.real ? (
      formatMoney(bankroll.real.balance_cents, currency)
    ) : (
      <span className="text-base text-muted">Sin capital configurado</span>
    );

  const cifras = (
    <dl className="grid grid-cols-3 gap-3">
      <Cifra label="Pendientes">
        {pendientes} {pendientes === 1 ? "pendiente" : "pendientes"}
      </Cifra>
      <Cifra label="Saldo" testId="resumen-saldo">
        {saldo}
      </Cifra>
      <Cifra label="Últimos 7 días">
        <span className={semana > 0 ? "text-signal-strong" : semana < 0 ? "text-table-red" : "text-white"}>
          {semana > 0 ? "+" : ""}
          {formatMoney(semana, currency)}
        </span>
      </Cifra>
    </dl>
  );

  const enlace = (
    <Link
      href="/deportes"
      className="inline-flex min-h-11 items-center justify-center rounded-lg bg-gold px-6 py-2.5 text-sm font-bold text-gold-ink transition-colors hover:bg-gold-soft"
    >
      Ir a deportes
    </Link>
  );

  if (hero) {
    return (
      <section
        data-testid="resumen-deportes"
        aria-labelledby="resumen-deportes-titulo"
        className="relative mt-8 overflow-hidden rounded-card border border-edge bg-ink-raised"
      >
        <div className="absolute inset-y-0 left-0 w-1 bg-gold" aria-hidden="true" />
        <div className="grid gap-6 p-5 pl-6 sm:grid-cols-[1fr_auto] sm:items-end sm:p-7 sm:pl-8">
          <div className="min-w-0">
            <p className="text-sm text-muted">Deportes, apuestas reales</p>
            <h2
              id="resumen-deportes-titulo"
              className="mt-1 font-display text-3xl font-semibold leading-tight sm:text-4xl"
            >
              Tus apuestas deportivas
            </h2>
            <div className="mt-5">{cifras}</div>
          </div>
          {enlace}
        </div>
      </section>
    );
  }

  return (
    <section className="mt-12" data-testid="resumen-deportes" aria-labelledby="resumen-deportes-titulo">
      <h2 id="resumen-deportes-titulo" className="font-display text-2xl font-semibold leading-tight">
        Tus apuestas deportivas
      </h2>
      <div className="mt-3 rounded-card border border-edge bg-ink-raised p-5">
        {cifras}
        <div className="mt-4">{enlace}</div>
      </div>
    </section>
  );
}

function Cifra({ label, testId, children }: { label: string; testId?: string; children: React.ReactNode }) {
  return (
    <div className="min-w-0">
      <dt className="text-xs text-muted">{label}</dt>
      <dd className="mt-1 font-display text-xl font-semibold tabular-nums text-white sm:text-2xl" data-testid={testId}>{children}</dd>
    </div>
  );
}
