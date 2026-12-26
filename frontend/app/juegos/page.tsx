"use client";

/**
 * Mis herramientas (ajustes finales del cliente, p. 3): los bots de la cuenta,
 * al mismo nivel y sin nada más. Las mesas de cada uno viven en su página.
 */

import { useEffect, useState } from "react";

import { AccessGate } from "@/components/AccessGate";
import { AppHeader } from "@/components/AppHeader";
import { GameMenu } from "@/components/GameMenu";
import { InlineSkeleton } from "@/components/PageSkeleton";
import { ErrorBox } from "@/components/ui";
import { ApiError, gamesApi } from "@/lib/api-client";
import { useSession } from "@/lib/session";
import type { GameMenuItem } from "@/lib/types/games";

export default function JuegosPage() {
  return (
    <AccessGate>
      <Herramientas />
    </AccessGate>
  );
}

function Herramientas() {
  const { user, withToken } = useSession();
  const [games, setGames] = useState<GameMenuItem[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    withToken((t) => gamesApi.list(t))
      .then((menu) => setGames(menu.items))
      .catch((e) => setError(e instanceof ApiError ? e.message : "No se pudieron cargar tus herramientas"));
  }, [withToken]);

  return (
    <div className="flex-1">
      <AppHeader />
      <main className="mx-auto max-w-5xl px-4 pb-12 pt-8 sm:px-6">
        <h1 className="font-display text-4xl font-semibold leading-none tracking-tight">Mis herramientas</h1>
        {error ? (
          <div className="mt-6">
            <ErrorBox message={error} />
          </div>
        ) : games === null ? (
          <div className="mt-6">
            <InlineSkeleton cards={2} />
          </div>
        ) : games.length === 0 ? (
          <p className="mt-6 text-sm text-muted">No hay herramientas disponibles todavía.</p>
        ) : (
          <section aria-labelledby="bots">
            <h2 id="bots" className="sr-only">
              Bots
            </h2>
            <GameMenu games={games} isAdmin={user?.role === "admin"} />
          </section>
        )}
      </main>
    </div>
  );
}
