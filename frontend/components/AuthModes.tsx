"use client";

/**
 * Los cuatro modos de la plataforma en el acceso y el registro (correcciones
 * del cliente, 13): fútbol, baloncesto, tenis y ruleta.
 *
 * "Próximamente" sale del estado real de cada juego (`GET /plans/games`, D8):
 * al activar deportes desde el admin, la etiqueta se quita sola. Si el estado
 * no se pudo leer, deportes no se da por abierto.
 */

import { useEffect, useState } from "react";

import { billingApi } from "@/lib/api-client";
import type { PublicGameResponse } from "@/lib/types/billing";

import { GameIcon } from "./GameIcon";
import { SportIcon } from "./SportIcon";

export function AuthModes() {
  const [games, setGames] = useState<PublicGameResponse[] | null>(null);
  useEffect(() => {
    billingApi
      .games()
      .then(setGames)
      .catch(() => setGames([]));
  }, []);
  const sportsSoon =
    games !== null && games.find((g) => g.module === "sports")?.status !== "active";

  const modes = [
    { label: "Fútbol", icon: <SportIcon name="futbol" />, soon: sportsSoon },
    { label: "Baloncesto", icon: <SportIcon name="baloncesto" />, soon: sportsSoon },
    { label: "Tenis", icon: <SportIcon name="tenis" />, soon: sportsSoon },
    { label: "Ruleta", icon: <GameIcon icon="ruleta" />, soon: false },
  ];
  return (
    <ul aria-label="Modos de la plataforma" className="mt-4 grid w-full max-w-md grid-cols-4 gap-2">
      {modes.map((m) => (
        <li
          key={m.label}
          className="flex min-h-20 flex-col items-center rounded-lg border border-edge bg-ink-raised px-0.5 pb-1.5 pt-2.5 text-center"
        >
          <span className={m.soon ? "text-muted" : "text-gold"}>{m.icon}</span>
          <span className="mt-1 text-xs font-bold text-white">{m.label}</span>
          {m.soon ? <span className="text-[0.6875rem] leading-tight text-muted">Próximamente</span> : null}
        </li>
      ))}
    </ul>
  );
}
