"use client";

/**
 * Los tutoriales en "Ayuda y tutoriales": un enlace a las guías de cada juego al
 * que entra la cuenta y que las tiene. La página es pública; esto solo sale con
 * sesión y acceso, porque las guías piden acceso (`GET /games/{slug}/guides`).
 * Si algo falla no sale nada: el soporte, que va debajo, se ve igual.
 */

import Link from "next/link";
import { useEffect, useState } from "react";

import { gamePlayable } from "@/components/GameMenu";
import { gamesApi } from "@/lib/api-client";
import { gameTitle } from "@/lib/game-modules";
import { useSession } from "@/lib/session";
import type { GameMenuItem } from "@/lib/types/games";

export function HelpTutorials() {
  const { user, withToken } = useSession();
  const [games, setGames] = useState<GameMenuItem[]>([]);
  const granted = Boolean(user?.access.granted);
  const isAdmin = user?.role === "admin";

  useEffect(() => {
    if (!granted) return;
    withToken(async (t) => {
      const playable = (await gamesApi.list(t)).items.filter((g) => gamePlayable(g, isAdmin));
      const guides = await Promise.all(playable.map((g) => gamesApi.guides(t, g.slug)));
      return playable.filter((_, i) => guides[i].videos.length > 0 || guides[i].pdf !== null);
    })
      .then(setGames)
      .catch(() => undefined);
  }, [granted, isAdmin, withToken]);

  if (!granted || games.length === 0) return null;

  return (
    <section aria-labelledby="tutoriales" className="mt-8">
      <h2 id="tutoriales" className="font-display text-2xl font-semibold leading-tight">
        Tutoriales
      </h2>
      <ul className="mt-3 grid gap-3">
        {games.map((game) => (
          <li key={game.id}>
            <Link
              href={`/juegos/${game.slug}/guias`}
              className="flex min-h-16 items-center justify-between gap-3 rounded-card border border-edge bg-ink-raised px-5 py-4 transition-colors hover:border-gold/60"
            >
              <span>
                <span className="block font-bold text-white">{gameTitle(game)}</span>
                <span className="block text-sm text-muted">Cómo usarlo, paso a paso.</span>
              </span>
              <span aria-hidden className="text-gold">
                ›
              </span>
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}
