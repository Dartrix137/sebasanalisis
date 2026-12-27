"use client";

/**
 * "Videotutoriales" (requerimientos del cliente, 16): una tarjeta por juego al
 * que entra la cuenta y que tiene videos, con su duración. Va en el inicio,
 * debajo de los bots, y en "Ayuda y tutoriales", que es pública: allí solo sale
 * con sesión y acceso, porque las guías piden acceso.
 *
 * Un juego sin videos no tiene tarjeta, y si algo falla no sale nada: el resto
 * de la página se ve igual. Aquí no se carga YouTube: eso ocurre en la página
 * de las guías.
 */

import Link from "next/link";
import { useEffect, useState } from "react";

import { gamePlayable } from "@/components/GameMenu";
import { gamesApi } from "@/lib/api-client";
import { tutorialEntry } from "@/lib/game-modules";
import { useSession } from "@/lib/session";
import type { GameGuidesResponse, GameMenuItem } from "@/lib/types/games";

import { formatDuration } from "./GuideVideo";

type Tutorial = { game: GameMenuItem; guides: GameGuidesResponse };

export function HelpTutorials() {
  const { user, withToken } = useSession();
  const [tutorials, setTutorials] = useState<Tutorial[]>([]);
  const granted = Boolean(user?.access.granted);
  const isAdmin = user?.role === "admin";

  useEffect(() => {
    if (!granted) return;
    withToken(async (t) => {
      const playable = (await gamesApi.list(t)).items.filter((g) => gamePlayable(g, isAdmin));
      const guides = await Promise.all(playable.map((g) => gamesApi.guides(t, g.slug)));
      return playable
        .map((game, i) => ({ game, guides: guides[i] }))
        .filter(({ guides: g }) => g.videos.length > 0);
    })
      .then(setTutorials)
      .catch(() => undefined);
  }, [granted, isAdmin, withToken]);

  if (!granted || tutorials.length === 0) return null;

  return (
    <section aria-labelledby="tutoriales" className="mt-8">
      <h2 id="tutoriales" className="font-display text-2xl font-semibold leading-tight">
        Videotutoriales
      </h2>
      <ul className="mt-3 grid gap-3 sm:grid-cols-2">
        {tutorials.map(({ game, guides }) => {
          const { title, text } = tutorialEntry(game);
          const seconds = guides.videos.reduce((sum, v) => sum + v.seconds, 0);
          const cuantos = guides.videos.length === 1 ? "1 video" : `${guides.videos.length} videos`;
          return (
            <li key={game.id}>
              <Link
                href={`/juegos/${game.slug}/guias`}
                className="flex h-full items-center gap-4 rounded-card border border-edge bg-ink-raised p-4 transition-colors hover:border-gold/60"
              >
                <PlayIcon />
                <span className="min-w-0 flex-1">
                  <span className="block font-bold text-white">{title}</span>
                  <span className="block text-sm text-muted">{text}</span>
                  <span className="mt-1 block text-sm">
                    <span className="font-bold text-gold">Ver tutorial</span>
                    <span className="text-muted">
                      {" "}
                      · {cuantos}, {formatDuration(seconds)}
                    </span>
                  </span>
                </span>
              </Link>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

/** El triángulo de reproducir. Decorativo. */
export function PlayIcon() {
  return (
    <span
      aria-hidden
      className="flex h-12 w-16 shrink-0 items-center justify-center rounded-lg border border-gold/40 bg-ink-sunken text-gold"
    >
      <svg viewBox="0 0 24 24" className="h-6 w-6" fill="currentColor">
        <path d="M8 5.5v13l10.5-6.5z" />
      </svg>
    </span>
  );
}
