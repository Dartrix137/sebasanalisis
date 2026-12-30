"use client";

/**
 * La carcasa de las pantallas de `/deportes` (Fase 6, tarea 11).
 *
 * Va dentro de `AccessGate` (acceso de la cuenta) y decide, con el juego de
 * módulo `sports` del menú (`GET /games`), si se muestra la pantalla:
 *
 * - "Próximamente": un cliente ve el aviso; un administrador entra, para
 *   probarlo antes de publicarlo (decisión del 2026-12-07). El servidor lo hace
 *   cumplir igual: a un cliente le responde 409 en toda ruta de `/sports`.
 * - Fuera del plan de la cuenta: el aviso con el enlace a los planes.
 * - Oculto: para un cliente no existe.
 */

import Link from "next/link";
import { useEffect, useState } from "react";
import type { ReactNode } from "react";

import { AppHeader } from "@/components/AppHeader";
import { PageSkeleton } from "@/components/PageSkeleton";
import { Card, ErrorBox } from "@/components/ui";
import { ApiError, gamesApi } from "@/lib/api-client";
import { useSession } from "@/lib/session";
import type { GameMenuItem } from "@/lib/types/games";

export function SportsShell({
  title,
  intro,
  gold = false,
  back = { href: "/deportes", label: "Deportes" },
  children,
}: {
  title: string;
  intro?: string;
  /** El título en dorado: las tres modalidades (revisión final del cliente, p. 17). */
  gold?: boolean;
  back?: { href: string; label: string };
  children: ReactNode;
}) {
  const { user, withToken } = useSession();
  const [game, setGame] = useState<GameMenuItem | null | undefined>(undefined);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    withToken((t) => gamesApi.list(t))
      .then((menu) => setGame(menu.items.find((g) => g.module === "sports") ?? null))
      .catch((e) => setError(e instanceof ApiError ? e.message : "No se pudo cargar deportes"));
  }, [withToken]);

  if (error) {
    return (
      <Marco back={back}>
        <ErrorBox message={error} />
      </Marco>
    );
  }
  if (!user || game === undefined) return <PageSkeleton />;
  if (game === null) {
    return (
      <Marco back={{ href: "/dashboard", label: "Volver al menú" }}>
        <Aviso titulo="Deportes no está disponible" />
      </Marco>
    );
  }
  if (game.status === "coming_soon" && user.role !== "admin") {
    return (
      <Marco back={{ href: "/dashboard", label: "Volver al menú" }}>
        <Aviso titulo={`${game.name}: próximamente`} texto={game.description || undefined} />
      </Marco>
    );
  }
  if (!game.access.granted) {
    return (
      <Marco back={{ href: "/dashboard", label: "Volver al menú" }}>
        <Aviso titulo="Deportes no está incluido en tu plan" texto="Está disponible en otro plan.">
          <Link
            href="/planes"
            className="inline-flex rounded-lg bg-gold px-4 py-2.5 text-sm font-bold text-gold-ink hover:bg-gold-soft"
          >
            Ver planes
          </Link>
        </Aviso>
      </Marco>
    );
  }

  return (
    <Marco back={back}>
      <header className="mb-6">
        <h1
          className={`font-display text-4xl font-semibold leading-none tracking-tight sm:text-5xl ${gold ? "text-gold" : ""}`}
        >
          {title}
        </h1>
        {intro ? <p className="mt-3 max-w-prose text-sm text-muted">{intro}</p> : null}
        {game.status === "coming_soon" ? (
          <p className="mt-3 inline-block rounded-full border border-edge px-2.5 py-0.5 text-xs font-bold text-muted">
            Próximamente: solo lo ve un administrador
          </p>
        ) : null}
      </header>
      {children}
    </Marco>
  );
}

function Marco({ back, children }: { back: { href: string; label: string }; children: ReactNode }) {
  return (
    <div className="flex-1">
      <AppHeader />
      <main className="mx-auto max-w-5xl px-4 pb-12 pt-6 sm:px-6">
        <Link
          href={back.href}
          className="mb-6 inline-flex items-center gap-1.5 rounded-lg border border-edge bg-ink-sunken px-3 py-2 text-sm font-bold text-muted transition-colors hover:border-gold/50 hover:text-white"
        >
          <span aria-hidden>←</span> {back.label}
        </Link>
        {children}
      </main>
    </div>
  );
}

function Aviso({ titulo, texto, children }: { titulo: string; texto?: string; children?: ReactNode }) {
  return (
    <Card>
      <h1 className="font-display text-3xl font-semibold leading-tight">{titulo}</h1>
      {texto ? <p className="mt-2 text-sm text-muted">{texto}</p> : null}
      {children ? <div className="mt-5 flex flex-wrap gap-3">{children}</div> : null}
    </Card>
  );
}

/** Los tres deportes, como botones con su icono: el elegido va marcado. */
export function SportTabs<T extends string>({
  options,
  value,
  onChange,
  label,
}: {
  options: { value: T; label: string; icon?: string }[];
  value: T;
  onChange: (value: T) => void;
  label: string;
}) {
  return (
    <div role="group" aria-label={label} className="flex flex-wrap gap-2">
      {options.map((o) => (
        <button
          key={o.value}
          type="button"
          aria-pressed={o.value === value}
          onClick={() => onChange(o.value)}
          className={`min-h-11 rounded-lg border px-4 py-2 text-sm font-bold transition-colors ${
            o.value === value
              ? "border-gold bg-gold/10 text-gold"
              : "border-edge bg-ink-sunken text-muted hover:border-gold/50 hover:text-white"
          }`}
        >
          {o.icon ? (
            <span aria-hidden className="mr-1.5">
              {o.icon}
            </span>
          ) : null}
          {o.label}
        </button>
      ))}
    </div>
  );
}
