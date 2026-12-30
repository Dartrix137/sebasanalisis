"use client";

/**
 * Historial (correcciones del cliente, 15): el de cada módulo, en un solo lugar.
 * Las mesas cerradas salen aquí, también las que se eliminaron de la lista de su juego; las apuestas deportivas tienen su historial en
 * `/deportes/estadisticas`, y solo se ofrece a la cuenta que entra a deportes.
 */

import Link from "next/link";
import { useEffect, useState } from "react";

import { AccessGate } from "@/components/AccessGate";
import { AppHeader } from "@/components/AppHeader";
import { gamePlayable } from "@/components/GameMenu";
import { InlineSkeleton } from "@/components/PageSkeleton";
import { ClosedTables } from "@/components/mesa/TableLists";
import { ErrorBox } from "@/components/ui";
import { ApiError, gamesApi, sessionsApi } from "@/lib/api-client";
import { useSession } from "@/lib/session";
import type { SessionResponse } from "@/lib/types/sessions";

export default function HistorialPage() {
  return (
    <AccessGate>
      <Historial />
    </AccessGate>
  );
}

function Historial() {
  const { user, withToken } = useSession();
  const [closed, setClosed] = useState<SessionResponse[] | null>(null);
  const [sports, setSports] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const isAdmin = user?.role === "admin";

  useEffect(() => {
    Promise.all([
      withToken((t) => sessionsApi.list(t, "closed", true)),
      withToken((t) => gamesApi.list(t)),
    ])
      .then(([tables, menu]) => {
        setClosed(tables);
        setSports(menu.items.some((g) => g.module === "sports" && gamePlayable(g, isAdmin)));
      })
      .catch((e) => setError(e instanceof ApiError ? e.message : "No se pudo cargar el historial"));
  }, [withToken, isAdmin]);

  return (
    <div className="flex-1">
      <AppHeader />
      <main className="mx-auto max-w-5xl px-4 pb-12 pt-8 sm:px-6">
        <h1 className="font-display text-4xl font-semibold leading-none tracking-tight">Mi historial</h1>
        {error ? (
          <div className="mt-6">
            <ErrorBox message={error} />
          </div>
        ) : closed === null ? (
          <div className="mt-6">
            <InlineSkeleton cards={2} />
          </div>
        ) : (
          <>
            {sports ? (
              <Link
                href="/deportes/estadisticas"
                className="mt-6 flex min-h-14 items-center justify-between gap-4 rounded-card border border-edge bg-ink-raised px-5 py-4 transition-colors hover:border-gold/60"
              >
                <span>
                  <span className="block font-bold text-white">Apuestas deportivas</span>
                  <span className="block text-sm text-muted">Tus apuestas, resultados y estadísticas.</span>
                </span>
                <span aria-hidden className="text-muted">
                  ›
                </span>
              </Link>
            ) : null}
            {closed.length > 0 ? (
              <ClosedTables sessions={closed} />
            ) : (
              <p className="mt-6 text-sm text-muted">Todavía no has cerrado ninguna mesa.</p>
            )}
          </>
        )}
      </main>
    </div>
  );
}
