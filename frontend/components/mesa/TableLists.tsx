"use client";

/**
 * Las mesas de una cuenta: las abiertas, para retomarlas, y las cerradas. Van en
 * la página de su juego (`/juegos/<slug>`), y las cerradas también en
 * `/historial`. Hasta el 2026-12-24 estaban en el inicio.
 *
 * El motivo visual son los propios números de la mesa: la mesa abierta se
 * reconoce por sus últimos números y no por un texto.
 */

import { useRouter } from "next/navigation";
import { useState } from "react";
import type { ReactNode } from "react";

import { Button, ErrorBox } from "@/components/ui";
import { NumberChip, variantLabel } from "@/components/mesa/VariantChoice";
import { ApiError } from "@/lib/api-client";
import type { GameVariantResponse } from "@/lib/types/games";
import type { SessionResponse } from "@/lib/types/sessions";

const CURRENCY = new Intl.NumberFormat("es-CO", {
  style: "currency",
  currency: "COP",
  maximumFractionDigits: 0,
});

const SIGNED = (n: number) => `${n >= 0 ? "+" : "−"}${CURRENCY.format(Math.abs(n))}`;

/** "Eliminar mesa": falla si el servidor no la quitó. */
type HideTable = (session: SessionResponse) => Promise<void>;

/** Cuántas mesas abiertas traen sus números: más allá, la lista es solo texto. */
export const TABLES_WITH_NUMBERS = 6;

/** Mesas cerradas a la vista; el resto, con "Ver todas". */
const CLOSED_IN_VIEW = 5;

const tablePath = (s: SessionResponse) => `/juegos/${s.game_slug}/mesa/${s.id}`;

/** Las mesas abiertas: la más reciente, destacada, y las demás en una lista. */
export function OpenTables({
  sessions,
  variants,
  numbers,
  onHide,
}: {
  sessions: SessionResponse[];
  variants: GameVariantResponse[];
  /** Los números de cada mesa, en orden cronológico. */
  numbers: Record<string, string[]>;
  onHide: HideTable;
}) {
  const router = useRouter();
  const [main, ...others] = sessions;
  if (!main) return null;
  const variantOf = (s: SessionResponse) => variants.find((v) => v.id === s.game_variant_id);
  return (
    <>
      <OpenTableHero
        session={main}
        variant={variantOf(main)}
        numbers={numbers[main.id] ?? []}
        onContinue={() => router.push(tablePath(main))}
        onHide={onHide}
      />
      {others.length > 0 ? (
        <section className="mt-10" aria-labelledby="otras-mesas">
          <SectionTitle id="otras-mesas">También abiertas</SectionTitle>
          <ul className="mt-3 divide-y divide-edge border-y border-edge">
            {others.map((s) => (
              <OpenTableRow
                key={s.id}
                session={s}
                variant={variantOf(s)}
                numbers={numbers[s.id]}
                onContinue={() => router.push(tablePath(s))}
                onHide={onHide}
              />
            ))}
          </ul>
        </section>
      ) : null}
    </>
  );
}

/** Las mesas cerradas, de la más reciente a la más vieja. Sin `onHide` (el historial) no se eliminan. */
export function ClosedTables({ sessions, onHide }: { sessions: SessionResponse[]; onHide?: HideTable }) {
  const router = useRouter();
  const [all, setAll] = useState(false);
  if (sessions.length === 0) return null;
  const closedAt = (s: SessionResponse) => new Date(s.closed_at ?? s.started_at).getTime();
  const sorted = [...sessions].sort((a, b) => closedAt(b) - closedAt(a));
  return (
    <section className="mt-12" aria-labelledby="mesas-cerradas">
      <SectionTitle id="mesas-cerradas">Mesas cerradas</SectionTitle>
      <ul className="mt-3 divide-y divide-edge border-y border-edge">
        {(all ? sorted : sorted.slice(0, CLOSED_IN_VIEW)).map((s) => (
          <ClosedTableRow key={s.id} session={s} onOpen={() => router.push(tablePath(s))} onHide={onHide} />
        ))}
      </ul>
      {sorted.length > CLOSED_IN_VIEW ? (
        <Button
          variant="ghost"
          className="mt-3 w-full sm:w-auto"
          aria-expanded={all}
          onClick={() => setAll((v) => !v)}
        >
          {all ? "Ver menos" : `Ver todas (${sorted.length})`}
        </Button>
      ) : null}
      <p className="mt-3 max-w-prose text-xs leading-relaxed text-muted">
        Un buen o mal resultado pasado no dice nada sobre la próxima mesa: cada giro es
        independiente y la ventaja de la casa no cambia.
      </p>
    </section>
  );
}

/** "Eliminar mesa", con su confirmación: qué pasa con la mesa y dónde queda. */
function HideTableButton({ session, onHide }: { session: SessionResponse; onHide: HideTable }) {
  const [asking, setAsking] = useState(false);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const name = session.name ?? "Mesa sin nombre";

  if (!asking) {
    return (
      <button
        type="button"
        aria-label={`Eliminar mesa: ${name}`}
        onClick={() => setAsking(true)}
        className="min-h-11 text-xs font-bold text-gold hover:text-gold-soft"
      >
        Eliminar mesa
      </button>
    );
  }

  async function confirm() {
    setPending(true);
    setError(null);
    try {
      await onHide(session);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "No se pudo eliminar la mesa");
      setPending(false);
    }
  }

  return (
    <div role="group" aria-label={`Confirmar: eliminar ${name}`} className="my-2 rounded-lg border border-edge bg-ink-sunken p-3.5 text-left">
      <p className="text-sm text-white">
        {session.status === "active"
          ? "La mesa se cierra y deja de salir en esta lista. Si tiene una apuesta sin resolver, se cancela."
          : "La mesa deja de salir en esta lista."}{" "}
        Sus giros y sus apuestas no se borran: quedan en «Mi historial».
      </p>
      {error ? (
        <div className="mt-2">
          <ErrorBox message={error} />
        </div>
      ) : null}
      <div className="mt-3 flex flex-wrap gap-2">
        <Button onClick={() => void confirm()} disabled={pending}>
          Sí, eliminar
        </Button>
        <Button variant="ghost" onClick={() => setAsking(false)} disabled={pending}>
          Cancelar
        </Button>
      </div>
    </div>
  );
}

function SectionTitle({ id, children }: { id: string; children: ReactNode }) {
  return (
    <h2 id={id} className="font-display text-2xl font-semibold leading-tight">
      {children}
    </h2>
  );
}

/**
 * "Europea, martingala en el escalón 2": variante y progresiones en una frase.
 *
 * Desde la Fase 3 la sesión no elige una progresión — corren las tres a la vez
 * (§2.10)—, así que se nombran las que tienen una serie abierta. Si ninguna la
 * tiene, no hay nada que contar más allá de la variante.
 */
function tableDescription(s: SessionResponse, v: GameVariantResponse | undefined): string {
  const abiertas: string[] = [];
  if (s.stage_martingale > 0) {
    abiertas.push(`martingala en el escalón ${s.stage_martingale + 1}`);
  }
  if (s.stage_two_sector > 0) {
    abiertas.push(`2 sectores en el escalón ${s.stage_two_sector + 1}`);
  }
  return abiertas.length === 0
    ? `${variantLabel(v)}, sin serie abierta`
    : `${variantLabel(v)}, ${abiertas.join(" y ")}`;
}

/** La mesa abierta más reciente: lo primero que se busca al entrar. */
function OpenTableHero({
  session,
  variant,
  numbers,
  onContinue,
  onHide,
}: {
  session: SessionResponse;
  variant: GameVariantResponse | undefined;
  numbers: string[];
  onContinue: () => void;
  onHide: HideTable;
}) {
  const neto = session.bankroll_current - session.bankroll_start;
  const recientes = [...numbers].reverse().slice(0, 14);

  return (
    <section
      aria-label="Tu mesa abierta"
      className="relative mt-8 overflow-hidden rounded-card border border-edge bg-ink-raised"
    >
      {/* Filo dorado: la única mesa que se destaca en la página. */}
      <div className="absolute inset-y-0 left-0 w-1 bg-gold" aria-hidden="true" />

      <div className="grid gap-6 p-5 pl-6 sm:grid-cols-[1fr_auto] sm:p-7 sm:pl-8">
        <div className="min-w-0">
          <p className="text-sm text-muted">
            {tableDescription(session, variant)}
          </p>
          <h2 className="mt-1 truncate font-display text-3xl font-semibold leading-tight sm:text-4xl">
            {session.name ?? "Mesa sin nombre"}
          </h2>

          {recientes.length > 0 ? (
            <div className="mt-5">
              <div className="relative">
                <ol
                  className="flex gap-1.5 overflow-x-auto pb-1"
                  aria-label="Últimos números, el más reciente primero"
                >
                  {recientes.map((n, i) => (
                    <NumberChip key={`${i}-${n}`} value={n} variant={variant} large index={i} />
                  ))}
                </ol>
                {/* En el celular la fila no cabe: el desvanecido dice que sigue. */}
                <div
                  aria-hidden
                  className="pointer-events-none absolute inset-y-0 right-0 w-8 bg-gradient-to-l from-ink-raised to-transparent sm:hidden"
                />
              </div>
              <p className="mt-2 text-xs text-muted">
                {numbers.length} {numbers.length === 1 ? "número registrado" : "números registrados"}
                , el más reciente a la izquierda
              </p>
            </div>
          ) : (
            <p className="mt-5 text-sm text-muted">
              Todavía no has registrado números en esta mesa.
            </p>
          )}
        </div>

        <div className="flex flex-col justify-between gap-5 sm:items-end sm:text-right">
          <div>
            <p className="text-xs text-muted">Banca</p>
            <p className="font-display text-4xl font-semibold leading-none tabular-nums sm:text-5xl">
              {CURRENCY.format(session.bankroll_current)}
            </p>
            <p
              className={`mt-1.5 text-sm font-bold tabular-nums ${
                neto > 0 ? "text-signal-strong" : neto < 0 ? "text-table-red" : "text-muted"
              }`}
            >
              {neto === 0 ? "Igual que al empezar" : `${SIGNED(neto)} desde el inicio`}
            </p>
          </div>
          <Button onClick={onContinue} className="px-6">
            Volver a la mesa
          </Button>
        </div>
      </div>
      <div className="px-5 pb-3 pl-6 sm:px-7 sm:pl-8">
        <HideTableButton session={session} onHide={onHide} />
      </div>
    </section>
  );
}

function OpenTableRow({
  session,
  variant,
  numbers,
  onContinue,
  onHide,
}: {
  session: SessionResponse;
  variant: GameVariantResponse | undefined;
  numbers: string[] | undefined;
  onContinue: () => void;
  onHide: HideTable;
}) {
  const recientes = numbers ? [...numbers].reverse().slice(0, 6) : [];
  return (
    <li>
      <button
        type="button"
        onClick={onContinue}
        className="flex min-h-14 w-full items-center gap-x-4 py-3 text-left transition-colors hover:bg-ink-raised/60"
      >
        <span className="min-w-0 flex-1">
          <span className="block truncate font-bold">{session.name ?? "Mesa sin nombre"}</span>
          <span className="block text-xs text-muted">{tableDescription(session, variant)}</span>
        </span>
        {recientes.length > 0 ? (
          <ol className="hidden gap-1 md:flex" aria-label="Últimos números">
            {recientes.map((n, i) => (
              <NumberChip key={`${i}-${n}`} value={n} variant={variant} />
            ))}
          </ol>
        ) : null}
        <span className="shrink-0 text-right font-display text-xl font-semibold tabular-nums">
          {CURRENCY.format(session.bankroll_current)}
        </span>
        <span aria-hidden className="shrink-0 text-muted">
          ›
        </span>
        <span className="sr-only">Continuar</span>
      </button>
      <HideTableButton session={session} onHide={onHide} />
    </li>
  );
}

function ClosedTableRow({
  session,
  onOpen,
  onHide,
}: {
  session: SessionResponse;
  onOpen: () => void;
  onHide?: HideTable;
}) {
  const neto = session.bankroll_current - session.bankroll_start;
  const fecha = session.closed_at
    ? new Date(session.closed_at).toLocaleDateString("es-CO", {
        day: "numeric",
        month: "short",
        year: "numeric",
      })
    : "Sin fecha de cierre";

  return (
    <li>
      <button
        type="button"
        onClick={onOpen}
        className="flex min-h-14 w-full items-center gap-x-4 py-3 text-left transition-colors hover:bg-ink-raised/60"
      >
        <span className="min-w-0 flex-1">
          <span className="block truncate text-sm font-bold">{session.name ?? "Mesa sin nombre"}</span>
          <span className="block text-xs text-muted">
            {fecha} ·{" "}
            {[
              session.stage_martingale > 0
                ? `martingala, escalón ${session.stage_martingale + 1}`
                : null,
              session.stage_two_sector > 0
                ? `2 sectores, escalón ${session.stage_two_sector + 1}`
                : null,
            ]
              .filter(Boolean)
              .join(" · ") || "sin serie abierta"}
          </span>
        </span>
        <span
          className={`shrink-0 text-right font-display text-xl font-semibold tabular-nums ${
            neto > 0 ? "text-signal-strong" : neto < 0 ? "text-table-red" : "text-muted"
          }`}
        >
          {neto === 0 ? "$ 0" : SIGNED(neto)}
        </span>
        <span aria-hidden className="shrink-0 text-muted">
          ›
        </span>
        <span className="sr-only">Ver</span>
      </button>
      {onHide ? <HideTableButton session={session} onHide={onHide} /> : null}
    </li>
  );
}
