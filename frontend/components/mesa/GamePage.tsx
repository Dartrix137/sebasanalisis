"use client";

/**
 * La página de un juego, `/juegos/<slug>` (§7.2 de la Fase 4): las mesas
 * abiertas para retomarlas, sus variantes con el formulario para abrir otra, y
 * las mesas cerradas. Se llega desde el inicio.
 *
 * El juego sale del menú (`GET /games`), que ya trae su estado y la decisión de
 * acceso del servidor con ese juego. Un juego oculto no le llega a un cliente:
 * para él no existe.
 */

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";

import { AppHeader } from "@/components/AppHeader";
import { GameIcon } from "@/components/GameIcon";
import { NewSessionForm } from "@/components/mesa/NewSessionForm";
import { PageSkeleton } from "@/components/PageSkeleton";
import { ClosedTables, OpenTables, TABLES_WITH_NUMBERS } from "@/components/mesa/TableLists";
import { VariantChoice, variantLabel } from "@/components/mesa/VariantChoice";
import { Card, ErrorBox } from "@/components/ui";
import { ApiError, gamesApi, sessionsApi, spinsApi } from "@/lib/api-client";
import { GAME_MODULES } from "@/lib/game-modules";
import { useSession } from "@/lib/session";
import type { GameMenuItem, GameVariantResponse } from "@/lib/types/games";
import type { CreateSessionRequest, SessionResponse } from "@/lib/types/sessions";
import type { BulkSpinsRequest } from "@/lib/types/spins";

export function GamePage({ slug }: { slug: string }) {
  const { user, withToken } = useSession();
  const router = useRouter();

  const [game, setGame] = useState<GameMenuItem | null | undefined>(undefined);
  const [openTables, setOpenTables] = useState<SessionResponse[]>([]);
  const [closedTables, setClosedTables] = useState<SessionResponse[]>([]);
  // Números de cada mesa abierta, en orden cronológico (el más reciente al final).
  const [numbers, setNumbers] = useState<Record<string, string[]>>({});
  const [hasGuides, setHasGuides] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [starting, setStarting] = useState<GameVariantResponse | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);
  const formRef = useRef<HTMLDivElement>(null);

  const load = useCallback(async () => {
    const [menu, active, closed] = await Promise.all([
      withToken((t) => gamesApi.list(t)),
      withToken((t) => sessionsApi.list(t, "active")),
      withToken((t) => sessionsApi.list(t, "closed")),
    ]);
    const abiertas = active.filter((s) => s.game_slug === slug);
    const conNumeros = await Promise.all(
      abiertas
        .slice(0, TABLES_WITH_NUMBERS)
        .map(async (s) => {
          const giros = await withToken((t) => spinsApi.list(t, s.id));
          return [s.id, giros.map((g) => g.result_value)] as const;
        }),
    );
    setGame(menu.items.find((g) => g.slug === slug) ?? null);
    setOpenTables(abiertas);
    setClosedTables(closed.filter((s) => s.game_slug === slug));
    setNumbers(Object.fromEntries(conNumeros));
  }, [withToken, slug]);

  useEffect(() => {
    load().catch((e) => setError(e instanceof Error ? e.message : "Error inesperado"));
  }, [load]);

  // Las guías son aparte: si fallan (o el juego no está en el plan), la página
  // sigue sin la tarjeta en vez de mostrar un error.
  useEffect(() => {
    withToken((t) => gamesApi.guides(t, slug))
      .then((g) => setHasGuides(g.videos.length > 0 || g.pdfs.length > 0))
      .catch(() => setHasGuides(false));
  }, [withToken, slug]);

  useEffect(() => {
    if (starting) formRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  }, [starting]);

  async function hideTable(s: SessionResponse) {
    await withToken((t) => sessionsApi.hide(t, s.id));
    setOpenTables((all) => all.filter((x) => x.id !== s.id));
    setClosedTables((all) => all.filter((x) => x.id !== s.id));
  }

  async function startSession(body: CreateSessionRequest, initial: BulkSpinsRequest | null) {
    setPending(true);
    setFormError(null);
    try {
      const sesion = await withToken((t) => sessionsApi.create(t, body));
      // La carga inicial va después de crear la sesión porque necesita su id.
      // Si falla, la sesión ya existe: se avisa sin entrar y queda listada en
      // las mesas abiertas de esta página, para no crear una segunda al reintentar.
      if (initial) {
        try {
          await withToken((t) => spinsApi.createBulk(t, sesion.id, initial));
        } catch (e) {
          setFormError(
            (e instanceof ApiError ? e.message : "No se pudieron cargar los números") +
              " La mesa quedó creada y aparece en tus mesas abiertas.",
          );
          setPending(false);
          load().catch(() => undefined);
          return;
        }
      }
      router.push(`/juegos/${sesion.game_slug}/mesa/${sesion.id}`);
    } catch (e) {
      setFormError(e instanceof ApiError ? e.message : "No se pudo crear la mesa");
      setPending(false);
    }
  }

  if (!user || game === undefined) {
    return error ? (
      <Pantalla>
        <ErrorBox message={error} />
      </Pantalla>
    ) : (
      <PageSkeleton />
    );
  }

  if (game === null) {
    return (
      <Pantalla>
        <Aviso titulo="Este juego no está disponible" />
      </Pantalla>
    );
  }

  const esAdmin = user.role === "admin";
  if (game.status === "coming_soon" && !esAdmin) {
    return (
      <Pantalla>
        <Aviso titulo={`${game.name}: próximamente`} texto={game.description || undefined} />
      </Pantalla>
    );
  }
  if (!game.access.granted) {
    return (
      <Pantalla>
        <Aviso titulo="Este juego no está incluido en tu plan" texto="Está disponible en otro plan.">
          <Link
            href="/planes"
            className="inline-flex rounded-lg bg-gold px-4 py-2.5 text-sm font-bold text-gold-ink hover:bg-gold-soft"
          >
            Ver planes
          </Link>
        </Aviso>
      </Pantalla>
    );
  }

  // Deportes no abre mesas: su página es /deportes.
  const modulo = GAME_MODULES[game.module];
  if (!modulo.needsVariants) {
    return <IrA href={modulo.home(game.slug)} />;
  }

  const menorVentaja = Math.min(...game.variants.map((v) => v.house_edge));

  return (
    <Pantalla>
      <header className="flex flex-wrap items-start gap-4">
        <span className="flex h-14 w-14 shrink-0 items-center justify-center rounded-xl border border-gold/40 text-gold">
          <GameIcon icon={game.icon} className="h-8 w-8" />
        </span>
        <div className="min-w-0 flex-1">
          <h1 className="font-display text-4xl font-semibold leading-none tracking-tight sm:text-5xl">
            {game.name}
          </h1>
          {game.description ? (
            <p className="mt-2 max-w-prose text-sm text-muted">{game.description}</p>
          ) : null}
        </div>
        {/* En el celular va debajo de la descripción, alineado con ella (el
            ícono mide 3.5rem y el espacio 1rem); desde `sm`, al lado del título. */}
        {hasGuides ? (
          <div className="-mt-1 basis-full pl-[4.5rem] sm:mt-0 sm:basis-auto sm:pl-0">
            <Link
              href={`/juegos/${slug}/guias`}
              data-testid="guias-enlace"
              className="inline-flex shrink-0 items-center gap-2 rounded-lg border border-edge bg-ink-sunken px-3 py-2 text-sm font-bold text-muted transition-colors hover:border-gold/50 hover:text-white"
            >
              <svg aria-hidden viewBox="0 0 20 20" fill="currentColor" className="h-4 w-4 text-gold">
                <path d="M6.3 3.2A1 1 0 0 0 4.8 4v12a1 1 0 0 0 1.5.8l10-6a1 1 0 0 0 0-1.7l-10-6Z" />
              </svg>
              Guías de uso
            </Link>
          </div>
        ) : null}
      </header>

      <OpenTables sessions={openTables} variants={game.variants} numbers={numbers} onHide={hideTable} />

      <section className="mt-10" aria-labelledby="abrir-mesa">
        <h2 id="abrir-mesa" className="font-display text-2xl font-semibold leading-tight">
          Abrir una mesa nueva
        </h2>
        {game.variants.length === 0 ? (
          <p className="mt-3 text-sm text-muted">Este juego todavía no tiene variantes.</p>
        ) : (
          <ul className="mt-4 grid gap-3 sm:grid-cols-2">
            {game.variants.map((v) => (
              <VariantChoice
                key={v.id}
                variant={v}
                lowestEdge={game.variants.length > 1 && v.house_edge === menorVentaja}
                selected={starting?.id === v.id}
                primary={openTables.length === 0}
                onStart={() => {
                  setStarting(v);
                  setFormError(null);
                }}
              />
            ))}
          </ul>
        )}
        {starting ? (
          <div
            ref={formRef}
            className="mt-4 scroll-mt-6 rounded-card border border-gold/40 bg-ink-raised p-4 sm:p-6"
          >
            <h3 className="font-display text-2xl font-semibold leading-tight">
              Mesa {variantLabel(starting).toLowerCase()}
            </h3>
            <p className="mb-5 mt-1 text-sm text-muted">
              Define tu banca y tu límite antes de empezar, no durante la partida.
            </p>
            <NewSessionForm
              variant={starting}
              pending={pending}
              error={formError}
              onCancel={() => {
                setStarting(null);
                setFormError(null);
              }}
              onSubmit={startSession}
            />
          </div>
        ) : null}
      </section>

      <ClosedTables sessions={closedTables} onHide={hideTable} />
    </Pantalla>
  );
}

/** Lleva a la página propia del módulo y, mientras tanto, la silueta. */
function IrA({ href }: { href: string }) {
  const router = useRouter();
  useEffect(() => {
    router.replace(href);
  }, [router, href]);
  return <PageSkeleton />;
}

function Pantalla({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex-1">
      <AppHeader />
      <main className="mx-auto max-w-5xl px-4 pb-12 pt-6 sm:px-6">
        <Link
          href="/dashboard"
          className="mb-6 inline-flex items-center gap-1.5 rounded-lg border border-edge bg-ink-sunken px-3 py-2 text-sm font-bold text-muted transition-colors hover:border-gold/50 hover:text-white"
        >
          <span aria-hidden>←</span> Volver al menú
        </Link>
        {children}
      </main>
    </div>
  );
}

function Aviso({
  titulo,
  texto,
  children,
}: {
  titulo: string;
  texto?: string;
  children?: React.ReactNode;
}) {
  return (
    <Card>
      <h1 className="font-display text-3xl font-semibold leading-tight">{titulo}</h1>
      {texto ? <p className="mt-2 text-sm text-muted">{texto}</p> : null}
      {children ? <div className="mt-5 flex flex-wrap gap-3">{children}</div> : null}
    </Card>
  );
}
