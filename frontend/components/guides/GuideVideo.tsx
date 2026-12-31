"use client";

/**
 * Un video de las guías, incrustado desde YouTube en modo de privacidad
 * mejorada (`www.youtube-nocookie.com`, decidido el 2026-11-12). El origen está
 * en `frame-src` de la CSP (`lib/csp.ts`) y YouTube figura en las políticas de
 * cookies y de datos: cambiarlo pide tocar las dos cosas.
 *
 * El reproductor muestra la miniatura del video y espera: no empieza solo. El
 * navegador no avisa si un marco de otro sitio no cargó, así que el reintento y
 * la ayuda van siempre debajo.
 */

import Link from "next/link";
import { useState } from "react";

import { YOUTUBE_EMBED_ORIGIN } from "@/lib/csp";
import type { GuidePdfResponse, GuideVideoResponse } from "@/lib/types/games";

/** Una duración como la muestra un reproductor: `713` → `11:53`; `3725` → `1:02:05`. */
export function formatDuration(seconds: number): string {
  const [h, m, s] = [Math.floor(seconds / 3600), Math.floor((seconds % 3600) / 60), seconds % 60];
  const dos = (n: number) => String(n).padStart(2, "0");
  return h > 0 ? `${h}:${dos(m)}:${dos(s)}` : `${m}:${dos(s)}`;
}

/** El ancla de un video en la página de las guías. */
export function videoAnchor(video: Pick<GuideVideoResponse, "youtube_id">): string {
  return `video-${video.youtube_id}`;
}

export function GuideVideo({ video }: { video: GuideVideoResponse }) {
  const [intento, setIntento] = useState(0);
  // `rel=0`: al terminar, solo sugiere videos del mismo canal.
  const src = `${YOUTUBE_EMBED_ORIGIN}/embed/${encodeURIComponent(video.youtube_id)}?rel=0`;
  return (
    <div>
      <div className="aspect-video w-full overflow-hidden rounded-card border border-edge bg-ink-sunken">
        <iframe
          key={intento}
          src={src}
          title={video.title}
          loading="lazy"
          allow="encrypted-media; picture-in-picture; fullscreen"
          allowFullScreen
          referrerPolicy="strict-origin-when-cross-origin"
          className="h-full w-full"
        />
      </div>
      <p className="mt-1 flex flex-wrap items-center gap-x-3 text-sm text-muted">
        <span>Duración: {formatDuration(video.seconds)}</span>
        <button
          type="button"
          onClick={() => setIntento(intento + 1)}
          className="min-h-11 font-bold text-gold hover:text-gold-soft"
        >
          ¿No carga? Reintentar
        </button>
        <Link href="/soporte" className="inline-flex min-h-11 items-center font-bold text-gold hover:text-gold-soft">
          Pedir ayuda
        </Link>
      </p>
    </div>
  );
}

/** El enlace para descargar un PDF de la guía: está en Cloudinary o en nuestro sitio (`/guias/...`). */
export function GuidePdfLink({ pdf }: { pdf: GuidePdfResponse }) {
  return (
    <a
      href={pdf.url}
      target="_blank"
      rel="noopener noreferrer"
      // Los de Cloudinary ya llegan como descarga (`fl_attachment`).
      download={pdf.url.startsWith("/") || undefined}
      data-testid="guia-pdf"
      className="inline-flex min-h-11 items-center justify-center gap-2 rounded-lg border border-edge bg-ink-sunken px-4 py-2.5 text-sm font-bold text-white transition-colors hover:border-gold/50"
    >
      <span aria-hidden>↓</span> Descargar {pdf.title}
    </a>
  );
}

/** Los PDF de un juego, uno al lado del otro. */
export function PdfLinks({ pdfs }: { pdfs: GuidePdfResponse[] }) {
  return (
    <div className="flex flex-wrap gap-3">
      {pdfs.map((pdf) => (
        <GuidePdfLink key={pdf.url} pdf={pdf} />
      ))}
    </div>
  );
}
