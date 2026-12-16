"use client";

/**
 * Inicio: la mesa abierta para retomar, el menú de juegos y el historial de
 * mesas cerradas (§4). Desde el paso 7 de la Fase 4 (§7) cada juego tiene su
 * página (`/juegos/<slug>`), donde se elige la variante y se abre la mesa, y
 * cada mesa vive en `/juegos/<slug>/mesa/<id>`.
 *
 * Sin mockup de referencia: hereda el sistema de `docs/design/` (azul noche,
 * dorado para la acción principal, rojo/verde de mesa solo para los números).
 * El motivo visual son los propios números de la mesa: la secuencia registrada
 * es la materia prima del producto, así que la mesa abierta se reconoce por
 * sus últimos números y no por un texto.
 */

import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import type { ReactNode } from "react";

import { AppHeader } from "@/components/AppHeader";
import { AccessGate } from "@/components/AccessGate";
import { GameMenu, gamePlayable } from "@/components/GameMenu";
import { SportsSummary } from "@/components/deportes/SportsSummary";
import { GuidesModal } from "@/components/guides/GuidesModal";
import { PageSkeleton } from "@/components/PageSkeleton";
import { STRATEGY_LABEL } from "@/components/mesa/BankrollPanel";
import { NumberChip, variantLabel } from "@/components/mesa/VariantChoice";
import { Button, ErrorBox } from "@/components/ui";
import { VerifyEmailNotice } from "@/components/VerifyEmailNotice";
import { authApi, gamesApi, sessionsApi, sportsApi, spinsApi } from "@/lib/api-client";
import { latestBetAt, type BetLike } from "@/lib/sports";
import { useSession } from "@/lib/session";
import type { GameGuidesResponse, GameMenuItem, GameVariantResponse } from "@/lib/types/games";
import type { SessionResponse } from "@/lib/types/sessions";
import type { SportsBankrollResponse } from "@/lib/types/sports";

const CURRENCY = new Intl.NumberFormat("es-CO", {
  style: "currency",
  currency: "COP",
  maximumFractionDigits: 0,
});

const SIGNED = (n: number) => `${n >= 0 ? "+" : "−"}${CURRENCY.format(Math.abs(n))}`;

/** Cuántas mesas abiertas traen sus números: más allá, la lista es solo texto. */
const MESAS_CON_NUMEROS = 6;

/** Mesas de ruleta cerradas a la vista; el resto, con "Ver todas". */
const CERRADAS_A_LA_VISTA = 5;

export default function DashboardPage() {
  // El menú llama a los endpoints de juego: sin acceso responderían 403, así
  // que primero pasa por la compuerta.
  return (
    <AccessGate>
      <Dashboard />
    </AccessGate>
  );
}

function Dashboard() {
  const { user, loading, withToken, updateUser } = useSession();
  const router = useRouter();

  const [games, setGames] = useState<GameMenuItem[]>([]);
  const [openSessions, setOpenSessions] = useState<SessionResponse[]>([]);
  const [closedSessions, setClosedSessions] = useState<SessionResponse[]>([]);
  // Números de cada mesa abierta, en orden cronológico (el más reciente al final).
  const [numbers, setNumbers] = useState<Record<string, string[]>>({});
  // Cuándo se registró el último número de cada mesa abierta (las que traen sus números).
  const [lastSpinAt, setLastSpinAt] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [ready, setReady] = useState(false);
  const [verTodas, setVerTodas] = useState(false);
  // Las apuestas deportivas reales y el capital: solo si la cuenta entra a
  // deportes. Si fallan, el inicio sigue sin la sección.
  const [sportsBets, setSportsBets] = useState<BetLike[]>([]);
  const [sportsBankroll, setSportsBankroll] = useState<SportsBankrollResponse | null>(null);
  // La ventana de las guías: sale una vez, a la cuenta con acceso que no la ha
  // cerrado, con las guías del primer juego que puede jugar (hoy, la ruleta).
  const [guias, setGuias] = useState<{ game: GameMenuItem; guides: GameGuidesResponse } | null>(
    null,
  );
  const guiasPedidas = useRef(false);
  const guiasAnotadas = useRef(false);

  const load = useCallback(async () => {
    const [g, abiertas, cerradas] = await Promise.all([
      withToken((t) => gamesApi.list(t)),
      withToken((t) => sessionsApi.list(t, "active")),
      withToken((t) => sessionsApi.list(t, "closed")),
    ]);
    const giros = await Promise.all(
      abiertas
        .slice(0, MESAS_CON_NUMEROS)
        .map((s) => withToken((t) => spinsApi.list(t, s.id))),
    );
    setGames(g.items);
    const deportes = g.items.find((juego) => juego.module === "sports");
    if (deportes && gamePlayable(deportes, user?.role === "admin")) {
      // Sin esperar: la mesa abierta no se queda sin pintar por un historial
      // de deportes lento.
      void Promise.all([
        withToken((t) => sportsApi.bets(t, false)).catch(() => null),
        withToken((t) => sportsApi.bankroll(t)).catch(() => null),
      ]).then(([apuestas, capital]) => {
        setSportsBets(apuestas ? [...apuestas.bets, ...apuestas.parlays] : []);
        setSportsBankroll(capital);
      });
    }
    setOpenSessions(abiertas);
    setLastSpinAt(
      Object.fromEntries(
        abiertas.slice(0, MESAS_CON_NUMEROS).flatMap((s, i) => {
          const ultimo = giros[i].reduce<string | null>(
            (max, sp) => (max === null || new Date(sp.created_at) > new Date(max) ? sp.created_at : max),
            null,
          );
          return ultimo ? [[s.id, ultimo]] : [];
        }),
      ),
    );
    setNumbers(
      Object.fromEntries(
        abiertas
          .slice(0, MESAS_CON_NUMEROS)
          .map((s, i) => [s.id, giros[i].map((sp) => sp.result_value)]),
      ),
    );
    // Más recientes primero: lo último que jugaste es lo que quieres revisar.
    setClosedSessions(
      [...cerradas].sort(
        (a, b) =>
          new Date(b.closed_at ?? b.started_at).getTime() -
          new Date(a.closed_at ?? a.started_at).getTime(),
      ),
    );
  }, [withToken, user?.role]);

  useEffect(() => {
    if (loading) return;
    if (!user) {
      router.replace("/login");
      return;
    }
    load()
      .catch((e) => setError(e instanceof Error ? e.message : "Error inesperado"))
      .finally(() => setReady(true));
  }, [loading, user, router, load]);

  const debeVerGuias = Boolean(user && user.access.granted && !user.guides_seen_at);
  useEffect(() => {
    if (!ready || !debeVerGuias || guiasPedidas.current) return;
    const juego = games.find(
      (g) => g.status === "active" && g.access.granted && g.variants.length > 0,
    );
    if (!juego) return;
    guiasPedidas.current = true;
    withToken((t) => gamesApi.guides(t, juego.slug))
      .then((g) => {
        if (g.videos.length > 0) setGuias({ game: juego, guides: g });
      })
      // Sin guías no hay ventana: el inicio sigue igual.
      .catch(() => undefined);
  }, [ready, debeVerGuias, games, withToken]);

  function cerrarGuias() {
    setGuias(null);
    if (guiasAnotadas.current) return;
    guiasAnotadas.current = true;
    withToken((t) => authApi.guidesSeen(t))
      .then(updateUser)
      // Si no se pudo anotar, la ventana vuelve a salir en la próxima visita.
      .catch(() => undefined);
  }

  if (loading || !user) return <PageSkeleton />;

  const variants = new Map(games.flatMap((g) => g.variants).map((v) => [v.id, v]));
  const [principal, ...otras] = openSessions;
  // Arriba va lo último que usó la cuenta: su mesa abierta (por su último
  // número, o por cuándo se abrió si no tiene) o sus apuestas deportivas.
  const ultimaApuesta = latestBetAt(sportsBets);
  const ultimaMesa = principal ? (lastSpinAt[principal.id] ?? principal.started_at) : null;
  const deportesArriba =
    ultimaApuesta !== null &&
    (ultimaMesa === null || new Date(ultimaApuesta).getTime() > new Date(ultimaMesa).getTime());
  const abrir = (s: SessionResponse) => router.push(`/juegos/${s.game_slug}/mesa/${s.id}`);

  return (
    <div className="flex-1">
      <AppHeader />
      {guias ? (
        <GuidesModal
          gameName={guias.game.name}
          guides={guias.guides}
          guidesHref={`/juegos/${guias.game.slug}/guias`}
          onClose={cerrarGuias}
        />
      ) : null}

      <main className="mx-auto max-w-5xl px-4 pb-12 pt-8 sm:px-6">
        <h1 className="font-display text-4xl font-semibold leading-none tracking-tight sm:text-5xl">
          Hola{user.display_name ? `, ${user.display_name}` : ""}
        </h1>
        <p className="mt-2 max-w-prose text-sm text-muted">
          {principal && deportesArriba
            ? "Tus apuestas deportivas y tu mesa te esperan donde las dejaste."
            : principal
              ? "Tu mesa te espera donde la dejaste."
            : sportsBets.length > 0
              ? "Revisa tus apuestas deportivas o abre una mesa."
              : "Abre una mesa y registra los números a medida que salen."}
        </p>

        <VerifyEmailNotice />

        {error ? (
          <div className="mt-6">
            <ErrorBox message={error} />
          </div>
        ) : null}

        {deportesArriba ? <SportsSummary bets={sportsBets} bankroll={sportsBankroll} hero /> : null}

        {principal ? (
          <OpenTableHero
            session={principal}
            variant={variants.get(principal.game_variant_id)}
            numbers={numbers[principal.id] ?? []}
            onContinue={() => abrir(principal)}
          />
        ) : null}

        {otras.length > 0 ? (
          <section className="mt-10" aria-labelledby="otras-mesas">
            <SectionTitle id="otras-mesas">También abiertas</SectionTitle>
            <ul className="mt-3 divide-y divide-edge border-y border-edge">
              {otras.map((s) => (
                <OpenTableRow
                  key={s.id}
                  session={s}
                  variant={variants.get(s.game_variant_id)}
                  numbers={numbers[s.id]}
                  onContinue={() => abrir(s)}
                />
              ))}
            </ul>
          </section>
        ) : null}

        <section className="mt-12" aria-labelledby="juegos">
          <SectionTitle id="juegos">Elige un juego</SectionTitle>
          {ready && games.length === 0 && !error ? (
            <p className="mt-3 text-sm text-muted">
              No hay juegos disponibles todavía.
              {user.role === "admin"
                ? " Crea uno desde el panel de administración."
                : " Vuelve más tarde."}
            </p>
          ) : null}
          <GameMenu games={games} isAdmin={user.role === "admin"} />
        </section>

        {closedSessions.length > 0 ? (
          <section className="mt-12" aria-labelledby="historial">
            <SectionTitle id="historial">Mesas de ruleta cerradas</SectionTitle>
            <ul className="mt-3 divide-y divide-edge border-y border-edge">
              {(verTodas ? closedSessions : closedSessions.slice(0, CERRADAS_A_LA_VISTA)).map(
                (s) => (
                  <ClosedTableRow key={s.id} session={s} onOpen={() => abrir(s)} />
                ),
              )}
            </ul>
            {closedSessions.length > CERRADAS_A_LA_VISTA ? (
              <Button
                variant="ghost"
                className="mt-3 w-full sm:w-auto"
                aria-expanded={verTodas}
                onClick={() => setVerTodas((v) => !v)}
              >
                {verTodas ? "Ver menos" : `Ver todas (${closedSessions.length})`}
              </Button>
            ) : null}
            <p className="mt-3 max-w-prose text-xs leading-relaxed text-muted">
              Un buen o mal resultado pasado no dice nada sobre la próxima mesa: cada giro
              es independiente y la ventaja de la casa no cambia.
            </p>
          </section>
        ) : null}

        {!deportesArriba ? <SportsSummary bets={sportsBets} bankroll={sportsBankroll} hero={false} /> : null}
      </main>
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
}: {
  session: SessionResponse;
  variant: GameVariantResponse | undefined;
  numbers: string[];
  onContinue: () => void;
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
    </section>
  );
}

function OpenTableRow({
  session,
  variant,
  numbers,
  onContinue,
}: {
  session: SessionResponse;
  variant: GameVariantResponse | undefined;
  numbers: string[] | undefined;
  onContinue: () => void;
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
    </li>
  );
}

function ClosedTableRow({ session, onOpen }: { session: SessionResponse; onOpen: () => void }) {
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
    </li>
  );
}
