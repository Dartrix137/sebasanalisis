"use client";

/**
 * El apartado "Guías" de un juego, `/juegos/<slug>/guias` (2026-11-12): los
 * videos de uso, en orden, y los PDF para descargar. Es lo mismo que la ventana
 * que sale una vez en el inicio, para volver a verlo cuando se quiera.
 */

import Link from "next/link";
import { useEffect, useState } from "react";

import { AppHeader } from "@/components/AppHeader";
import { PageSkeleton } from "@/components/PageSkeleton";
import { Card, ErrorBox } from "@/components/ui";
import { gamesApi } from "@/lib/api-client";
import { GAME_MODULES } from "@/lib/game-modules";
import { useSession } from "@/lib/session";
import type { GameGuidesResponse } from "@/lib/types/games";

import { GuideVideo, PdfLinks, videoAnchor } from "./GuideVideo";

export function GuidesPage({ slug }: { slug: string }) {
  const { withToken } = useSession();
  const [guides, setGuides] = useState<GameGuidesResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  // La página del juego: deportes no vive en `/juegos/<slug>`.
  const [home, setHome] = useState(`/juegos/${slug}`);
  const [mesa, setMesa] = useState(true);

  useEffect(() => {
    withToken((t) => gamesApi.guides(t, slug))
      .then(setGuides)
      .catch((e) => setError(e instanceof Error ? e.message : "Error inesperado"));
    withToken((t) => gamesApi.list(t))
      .then(({ items }) => {
        const game = items.find((g) => g.slug === slug);
        if (!game) return;
        setHome(GAME_MODULES[game.module].home(slug));
        setMesa(game.module !== "sports");
      })
      .catch(() => undefined);
  }, [withToken, slug]);

  // Los videos llegan después de abrir la página: el ancla se busca al tenerlos.
  useEffect(() => {
    if (guides && window.location.hash) document.getElementById(window.location.hash.slice(1))?.scrollIntoView();
  }, [guides]);

  if (!guides && !error) return <PageSkeleton />;

  const vacia = guides !== null && guides.videos.length === 0 && guides.pdfs.length === 0;

  return (
    <div className="flex-1">
      <AppHeader />
      <main className="mx-auto max-w-5xl px-4 pb-12 pt-6 sm:px-6">
        <Link
          href={home}
          className="mb-6 inline-flex items-center gap-1.5 rounded-lg border border-edge bg-ink-sunken px-3 py-2 text-sm font-bold text-muted transition-colors hover:border-gold/50 hover:text-white"
        >
          <span aria-hidden>←</span> Volver al juego
        </Link>
        <h1 className="font-display text-4xl font-semibold leading-none tracking-tight sm:text-5xl">
          Guías
        </h1>
        <p className="mt-2 max-w-prose text-sm text-muted">
          {mesa
            ? "Cómo usar la mesa paso a paso. Los videos van en orden: el segundo continúa el primero."
            : "Cómo usar cada función de deportes, paso a paso."}
        </p>

        {error ? (
          <div className="mt-6">
            <ErrorBox message={error} />
          </div>
        ) : null}

        {vacia ? (
          <Card className="mt-6">
            <p className="text-sm text-muted">Este juego todavía no tiene guías.</p>
          </Card>
        ) : null}

        {guides ? (
          <div className="mt-8 space-y-10">
            {guides.videos.map((video, i) => (
              <section
                key={video.youtube_id}
                id={videoAnchor(video)}
                className="scroll-mt-20"
                aria-labelledby={`guia-video-${i}`}
              >
                <h2
                  id={`guia-video-${i}`}
                  className="mb-3 font-display text-2xl font-semibold leading-tight"
                >
                  {video.title}
                </h2>
                {video.text ? <p className="-mt-2 mb-3 text-sm text-muted">{video.text}</p> : null}
                <GuideVideo video={video} />
              </section>
            ))}
            {guides.pdfs.length > 0 ? (
              <section aria-labelledby="guia-pdf-titulo">
                <h2
                  id="guia-pdf-titulo"
                  className="mb-3 font-display text-2xl font-semibold leading-tight"
                >
                  {guides.pdfs.length > 1 ? "Las guías en PDF" : "La guía en PDF"}
                </h2>
                <PdfLinks pdfs={guides.pdfs} />
              </section>
            ) : null}
          </div>
        ) : null}
      </main>
    </div>
  );
}
