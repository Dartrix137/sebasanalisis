"use client";

/**
 * Deportes (Fase 6, tarea 11): el menú de las tres modalidades y las dos
 * funciones complementarias (§11.3 de los requerimientos del cliente).
 *
 * Las modalidades van arriba, grandes; capital y estadísticas, debajo y más
 * pequeñas, cada una con un dato de la cuenta a la vista (diseño del
 * 2026-12-15). Si esos datos no cargan, el menú sigue igual, sin el dato.
 */

import Link from "next/link";
import { useEffect, useState } from "react";

import { AccessGate } from "@/components/AccessGate";
import { SportsMenuIcon, type SportsMenuIconName } from "@/components/deportes/SportsMenuIcon";
import { SportsShell } from "@/components/deportes/SportsShell";
import { sportsApi } from "@/lib/api-client";
import { formatMoney } from "@/lib/money";
import { useSession } from "@/lib/session";
import { recentProfitCents, type BetLike } from "@/lib/sports";
import type { SportsBankrollResponse } from "@/lib/types/sports";

type Opcion = { href: string; titulo: string; texto: string; icono: SportsMenuIconName };

const MODALIDADES: Opcion[] = [
  {
    href: "/deportes/dia",
    titulo: "Recomendaciones del día",
    texto: "La mejor apuesta del día, de todos los deportes o de uno.",
    icono: "dia",
  },
  {
    href: "/deportes/partido",
    titulo: "Analizar un partido",
    texto: "Elige un partido y revisa sus mercados.",
    icono: "partido",
  },
  {
    href: "/deportes/mi-apuesta",
    titulo: "Analizar mi apuesta",
    texto: "Compara la cuota de tu casa con la estimación.",
    icono: "mi-apuesta",
  },
];

export default function DeportesPage() {
  return (
    <AccessGate>
      <SportsShell
        title="Deportes"
        intro="Análisis estadístico de partidos de fútbol, baloncesto y tenis a partir de resultados anteriores. La decisión de apostar es siempre tuya."
        back={{ href: "/dashboard", label: "Volver al menú" }}
      >
        <Menu />
      </SportsShell>
    </AccessGate>
  );
}

function Menu() {
  const { withToken } = useSession();
  const [bankroll, setBankroll] = useState<SportsBankrollResponse | null>(null);
  const [bets, setBets] = useState<BetLike[] | null>(null);
  // La hora de referencia de "últimos 7 días": la de cuando se abrió la pantalla.
  const [now] = useState(() => Date.now());

  useEffect(() => {
    // Sin estos datos el menú funciona igual: las tarjetas salen sin su dato.
    withToken((t) => sportsApi.bankroll(t)).then(setBankroll).catch(() => undefined);
    withToken((t) => sportsApi.bets(t, false))
      .then((r) => setBets([...r.bets, ...r.parlays]))
      .catch(() => undefined);
  }, [withToken]);

  return (
    <div className="space-y-10">
      <section aria-label="Modalidades">
        <ul className="grid gap-3 lg:grid-cols-3">
          {MODALIDADES.map((o) => (
            <li key={o.href}>
              <Link
                href={o.href}
                className="group flex h-full flex-col rounded-card border border-edge bg-ink-raised p-6 transition-colors hover:border-gold/60"
              >
                <span className="flex h-14 w-14 items-center justify-center rounded-xl border border-gold/40 text-gold">
                  <SportsMenuIcon name={o.icono} className="h-9 w-9" />
                </span>
                <span className="mt-5 font-display text-2xl font-semibold leading-tight text-white">
                  {o.titulo}
                </span>
                <span className="mt-2 block text-sm leading-relaxed text-muted">{o.texto}</span>
              </Link>
            </li>
          ))}
        </ul>
      </section>

      <section aria-labelledby="tu-cuenta">
        <h2 id="tu-cuenta" className="font-display text-2xl font-semibold leading-tight">
          Tu cuenta
        </h2>
        <ul className="mt-3 grid gap-3 sm:grid-cols-2">
          <li>
            <Secundaria
              href="/deportes/capital"
              titulo="Gestión de capital"
              icono="capital"
              testId="dato-capital"
              dato={datoCapital(bankroll)}
            />
          </li>
          <li>
            <Secundaria
              href="/deportes/estadisticas"
              titulo="Mis estadísticas"
              icono="estadisticas"
              testId="dato-estadisticas"
              dato={datoApuestas(bets, now)}
            />
          </li>
        </ul>
      </section>
    </div>
  );
}

function datoCapital(b: SportsBankrollResponse | null): string | null {
  if (!b) return null;
  if (!b.settings || !b.real) return "Opcional · sin configurar";
  return `Saldo ${formatMoney(b.real.balance_cents, b.settings.currency)}`;
}

/** Las apuestas reales pendientes y, si hay apuestas, el resultado de la última semana. */
function datoApuestas(bets: BetLike[] | null, now: number): string | null {
  if (!bets) return null;
  const n = bets.filter((b) => b.status === "pending").length;
  const pendientes =
    n === 0 ? "Sin apuestas pendientes" : n === 1 ? "1 apuesta pendiente" : `${n} apuestas pendientes`;
  // Sin ningún monto no hay resultado en dinero que mostrar.
  const currency = bets.find((b) => b.currency !== null)?.currency;
  if (!currency) return pendientes;
  const semana = recentProfitCents(bets, now);
  return `${pendientes} · Últimos 7 días: ${semana > 0 ? "+" : ""}${formatMoney(semana, currency)}`;
}

function Secundaria({
  href,
  titulo,
  icono,
  testId,
  dato,
}: {
  href: string;
  titulo: string;
  icono: SportsMenuIconName;
  testId: string;
  dato: string | null;
}) {
  return (
    <Link
      href={href}
      className="flex h-full items-center gap-4 rounded-card border border-edge bg-ink-raised px-5 py-4 transition-colors hover:border-gold/60"
    >
      <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg border border-edge text-gold">
        <SportsMenuIcon name={icono} className="h-6 w-6" />
      </span>
      <span className="min-w-0 flex-1">
        <span className="block font-bold text-white">{titulo}</span>
        <span className="block min-h-5 text-sm text-muted" data-testid={testId}>
          {dato ?? ""}
        </span>
      </span>
      <span aria-hidden className="shrink-0 text-muted">
        ›
      </span>
    </Link>
  );
}
