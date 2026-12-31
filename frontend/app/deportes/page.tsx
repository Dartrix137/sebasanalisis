"use client";

/**
 * Deportes (Fase 6, tarea 11): el menú de las tres modalidades y las dos
 * funciones complementarias (§11.3 de los requerimientos del cliente).
 *
 * Las modalidades van arriba, una por fila y con los textos del cliente (ajustes
 * finales, p. 12); capital y estadísticas, debajo y más pequeñas, cada una con un
 * dato de la cuenta a la vista. Si esos datos no cargan, el menú sigue igual, sin
 * el dato.
 */

import Link from "next/link";
import { useEffect, useState, type ReactNode } from "react";

import { AccessGate } from "@/components/AccessGate";
import { SportsMenuIcon, type SportsMenuIconName } from "@/components/deportes/SportsMenuIcon";
import { SportsShell } from "@/components/deportes/SportsShell";
import { SportsHelp } from "@/components/guides/SportsHelp";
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
    texto: "Descubre la mejor apuesta del día en fútbol, baloncesto y tenis, según nuestro análisis estadístico, cuando exista una opción favorable.",
    icono: "dia",
  },
  {
    href: "/deportes/partido",
    titulo: "Analizar un partido",
    texto: "Elige el partido que te interesa y deja que el bot analice sus mercados, estadísticas y probabilidades.",
    icono: "partido",
  },
  {
    href: "/deportes/mi-apuesta",
    titulo: "Analizar mi apuesta",
    texto: "¿Ya tienes una apuesta en mente? Ingresa tu apuesta sencilla o combinada y conoce su probabilidad de acierto y valoración antes de decidir.",
    icono: "mi-apuesta",
  },
];

export default function DeportesPage() {
  return (
    <AccessGate>
      <SportsShell
        title="Deportes"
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
        <ul className="grid gap-3">
          {MODALIDADES.map((o) => (
            <li key={o.href}>
              <Link
                href={o.href}
                className="flex items-center gap-4 rounded-card border border-edge bg-ink-raised p-4 transition-colors hover:border-gold/60 sm:px-5"
              >
                <span className="flex h-12 w-12 shrink-0 items-center justify-center rounded-xl border border-gold/40 text-gold">
                  <SportsMenuIcon name={o.icono} className="h-7 w-7" />
                </span>
                <span className="min-w-0 flex-1">
                  <span className="block font-display text-2xl font-semibold leading-tight text-gold">
                    {o.titulo}
                  </span>
                  <span className="mt-1 block text-sm leading-snug text-white/80">{o.texto}</span>
                </span>
                <span aria-hidden className="shrink-0 text-2xl leading-none text-gold">
                  ›
                </span>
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

      <SportsHelp />
    </div>
  );
}

function datoCapital(b: SportsBankrollResponse | null): string | null {
  if (!b) return null;
  if (!b.settings || !b.real) return "Opcional · sin configurar";
  return `Saldo ${formatMoney(b.real.balance_cents, b.settings.currency)}`;
}

/** Las apuestas reales pendientes y, si hay apuestas, el resultado de la última semana: verde si se ganó, rojo si se perdió. */
function datoApuestas(bets: BetLike[] | null, now: number): ReactNode {
  if (!bets) return null;
  const n = bets.filter((b) => b.status === "pending").length;
  const pendientes =
    n === 0 ? "Sin apuestas pendientes" : n === 1 ? "1 apuesta pendiente" : `${n} apuestas pendientes`;
  // Sin ningún monto no hay resultado en dinero que mostrar.
  const currency = bets.find((b) => b.currency !== null)?.currency;
  if (!currency) return pendientes;
  const semana = recentProfitCents(bets, now);
  const tono = semana > 0 ? "text-signal-strong" : semana < 0 ? "text-table-red" : "text-muted";
  return (
    <>
      {pendientes} · <span className="whitespace-nowrap">Últimos 7 días:</span>{" "}
      <span className={`block font-bold tabular-nums ${tono}`}>
        {semana > 0 ? "+" : ""}
        {formatMoney(semana, currency)}
      </span>
    </>
  );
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
  dato: ReactNode;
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
        <span className="block font-bold text-gold">{titulo}</span>
        <span className="block min-h-5 text-sm text-muted" data-testid={testId}>
          {dato}
        </span>
      </span>
      <span aria-hidden className="shrink-0 text-muted">
        ›
      </span>
    </Link>
  );
}
