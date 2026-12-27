"use client";

/**
 * "Ayuda" dentro de deportes (requerimientos del cliente, 16): el video de cada
 * función. Mientras no haya videos de deportes en el catálogo
 * (`backend/app/core/guides.py`), no sale nada.
 */

import Link from "next/link";
import { useEffect, useState } from "react";

import { gamesApi } from "@/lib/api-client";
import { useSession } from "@/lib/session";
import type { GuideVideoResponse } from "@/lib/types/games";

import { formatDuration, videoAnchor } from "./GuideVideo";
import { PlayIcon } from "./HelpTutorials";

/** El único juego del módulo de deportes: lo crea una migración. */
const SLUG = "deportes";

export function SportsHelp() {
  const { withToken } = useSession();
  const [videos, setVideos] = useState<GuideVideoResponse[]>([]);

  useEffect(() => {
    withToken((t) => gamesApi.guides(t, SLUG))
      .then((g) => setVideos(g.videos))
      .catch(() => undefined);
  }, [withToken]);

  if (videos.length === 0) return null;

  return (
    <section aria-labelledby="ayuda-deportes">
      <h2 id="ayuda-deportes" className="font-display text-2xl font-semibold leading-tight">
        Ayuda
      </h2>
      <ul className="mt-3 grid gap-3 sm:grid-cols-2">
        {videos.map((v) => (
          <li key={v.youtube_id}>
            <Link
              href={`/juegos/${SLUG}/guias#${videoAnchor(v)}`}
              className="flex h-full items-center gap-4 rounded-card border border-edge bg-ink-raised p-4 transition-colors hover:border-gold/60"
            >
              <PlayIcon />
              <span className="min-w-0 flex-1">
                <span className="block font-bold text-white">{v.title}</span>
                {v.text ? <span className="block text-sm text-muted">{v.text}</span> : null}
                <span className="block text-sm text-muted">{formatDuration(v.seconds)}</span>
              </span>
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}
