"use client";

/**
 * Inicio (correcciones del cliente, 15): el saludo, el estado de la membresía y
 * un acceso por juego. Las mesas, sus giros y su banca viven en la página de su
 * juego (`/juegos/<slug>`), y las apuestas deportivas, en `/deportes`.
 */

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";

import { AppHeader } from "@/components/AppHeader";
import { AccessGate } from "@/components/AccessGate";
import { GameMenu } from "@/components/GameMenu";
import { GuidesModal } from "@/components/guides/GuidesModal";
import { HelpTutorials } from "@/components/guides/HelpTutorials";
import { PageSkeleton } from "@/components/PageSkeleton";
import { ErrorBox } from "@/components/ui";
import { VerifyEmailNotice } from "@/components/VerifyEmailNotice";
import { authApi, gamesApi } from "@/lib/api-client";
import { formatLegalDate } from "@/lib/legal";
import { useSession } from "@/lib/session";
import type { UserResponse } from "@/lib/types/auth";
import type { GameGuidesResponse, GameMenuItem } from "@/lib/types/games";

const NAV = [
  { href: "/dashboard", label: "Inicio" },
  { href: "/historial", label: "Mi historial" },
  { href: "/cuenta", label: "Mi cuenta" },
  { href: "/soporte", label: "Ayuda y tutoriales" },
];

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
  const [error, setError] = useState<string | null>(null);
  const [ready, setReady] = useState(false);
  // La ventana de las guías: sale una vez, a la cuenta con acceso que no la ha
  // cerrado, con las guías del primer juego que puede jugar (hoy, la ruleta).
  const [guias, setGuias] = useState<{ game: GameMenuItem; guides: GameGuidesResponse } | null>(
    null,
  );
  const guiasPedidas = useRef(false);
  const guiasAnotadas = useRef(false);

  useEffect(() => {
    if (loading) return;
    if (!user) {
      router.replace("/login");
      return;
    }
    withToken((t) => gamesApi.list(t))
      .then((g) => setGames(g.items))
      .catch((e) => setError(e instanceof Error ? e.message : "Error inesperado"))
      .finally(() => setReady(true));
  }, [loading, user, router, withToken]);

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

  const primerNombre = user.display_name?.trim().split(/\s+/)[0];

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

      <main className="mx-auto max-w-5xl px-4 pb-12 pt-6 sm:px-6 sm:pt-8">
        <h1 className="font-display text-4xl font-semibold leading-none tracking-tight sm:text-5xl">
          {primerNombre ? (
            <>
              ¡Hola, <span className="text-gold">{primerNombre}</span>!
            </>
          ) : (
            "¡Hola!"
          )}
        </h1>
        <p data-testid="membresia" className="mt-2 text-sm font-bold text-signal-strong">
          {membershipText(user)}
        </p>

        {/* El aviso va una sola vez, aquí: no se repite dentro de los bots. */}
        <p data-testid="aviso-inicio" className="mt-4 max-w-prose text-xs leading-relaxed text-muted">
          Herramientas de análisis estadístico · +18. No son predicciones ni aseguran aciertos o ganancias. Apostar
          implica riesgo de perder dinero. Juega con responsabilidad.
        </p>

        <VerifyEmailNotice />

        {error ? (
          <div className="mt-6">
            <ErrorBox message={error} />
          </div>
        ) : null}

        <section className="mt-2" aria-labelledby="juegos">
          <h2 id="juegos" className="sr-only">
            Tus juegos
          </h2>
          {ready && games.length === 0 && !error ? (
            <p className="mt-4 text-sm text-muted">
              No hay juegos disponibles todavía.
              {user.role === "admin"
                ? " Crea uno desde el panel de administración."
                : " Vuelve más tarde."}
            </p>
          ) : null}
          <GameMenu games={games} isAdmin={user.role === "admin"} />
        </section>

        <HelpTutorials />

        <nav aria-label="Secciones" className="mt-6 flex flex-wrap gap-x-1">
          {NAV.map((item) => (
            <Link
              key={item.href}
              href={item.href}
              aria-current={item.href === "/dashboard" ? "page" : undefined}
              className="inline-flex min-h-11 items-center px-2.5 text-sm font-bold text-gold hover:text-gold-soft aria-[current=page]:text-white"
            >
              {item.label}
            </Link>
          ))}
        </nav>
      </main>
    </div>
  );
}

/** El estado de la cuenta, según la decisión de acceso del servidor. */
function membershipText({ access }: UserResponse): string {
  if (access.reason === "admin") return "Administrador";
  const label = access.reason === "subscription" ? "Membresía activa" : "Acceso activo";
  return access.until ? `${label} hasta el ${formatLegalDate(access.until)}` : label;
}
