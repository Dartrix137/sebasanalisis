"use client";

/**
 * El escudo de un equipo (o la foto de un tenista) y el logo de la liga.
 *
 * Los sirve nuestra API (`home_image`, `away_image`, `competition.image`): el
 * navegador nunca se los pide al proveedor. Sin imagen, o si no carga, van las
 * iniciales. Son un adorno: el nombre siempre está escrito al lado, así que un lector
 * de pantalla no los lee.
 */

import { useState } from "react";

import { API_BASE_URL } from "@/lib/api-client";
import { initials } from "@/lib/sports";
import type { SportsEventItem } from "@/lib/types/sports";

type Size = "sm" | "lg";

const BOX: Record<Size, string> = { sm: "h-8 w-8 text-[11px]", lg: "h-11 w-11 text-sm" };

function Crest({ image, name, photo, size, side }: { image: string | null; name: string; photo: boolean; size: Size; side: "home" | "away" }) {
  // La que falló, y no un "falló" suelto: al cambiar de partido se intenta con la nueva.
  const [broken, setBroken] = useState<string | null>(null);
  const shape = photo ? "rounded-full" : "rounded-lg";
  return (
    <span data-testid={`escudo-${side}`} className={`${BOX[size]} ${shape} flex shrink-0 items-center justify-center overflow-hidden`}>
      {image && image !== broken ? (
        // Ya viene reducida (128 px): no pasa por el optimizador de Next.
        // eslint-disable-next-line @next/next/no-img-element
        <img
          src={`${API_BASE_URL}${image}`}
          alt=""
          loading="lazy"
          decoding="async"
          onError={() => setBroken(image)}
          // Fondo claro: hay escudos negros que sobre el azul no se ven.
          className={`h-full w-full ${photo ? "bg-ink object-cover" : "bg-white object-contain p-1"}`}
        />
      ) : (
        <span className={`${shape} flex h-full w-full items-center justify-center border border-edge bg-ink font-bold text-muted`}>
          {initials(name)}
        </span>
      )}
    </span>
  );
}

/** Los dos lados del partido, el local primero. */
export function EventCrests({ event, size = "sm" }: { event: SportsEventItem; size?: Size }) {
  const photo = event.sport === "tennis";
  return (
    <span aria-hidden className="flex shrink-0 gap-1">
      <Crest image={event.home_image} name={event.home} photo={photo} size={size} side="home" />
      <Crest image={event.away_image} name={event.away} photo={photo} size={size} side="away" />
    </span>
  );
}

/** El logo de la liga; nada si no lo hay, porque su nombre va al lado. */
export function LeagueLogo({ image }: { image: string | null }) {
  const [broken, setBroken] = useState<string | null>(null);
  if (!image || image === broken) return null;
  return (
    // eslint-disable-next-line @next/next/no-img-element
    <img
      src={`${API_BASE_URL}${image}`}
      alt=""
      data-testid="logo-liga"
      loading="lazy"
      decoding="async"
      onError={() => setBroken(image)}
      className="h-5 w-5 shrink-0 rounded bg-white object-contain p-0.5"
    />
  );
}
