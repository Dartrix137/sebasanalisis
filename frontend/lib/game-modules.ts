/**
 * Registro de módulos del frontend (§7.3 de la Fase 4): adónde lleva un juego
 * y qué pantalla juega una mesa, según el `module` de su juego. Es el par de
 * `backend/app/api/game_modules.py`.
 *
 * - `discrete_outcome`: el juego abre su página (`/juegos/<slug>`), donde se
 *   abre una mesa, y la mesa la juega `DiscreteOutcomeSession` con su
 *   `categories_json`. Un juego nuevo de resultados discretos no necesita nada
 *   aquí.
 * - `sports` (Fase 6): no tiene mesas ni variantes. El juego abre `/deportes`,
 *   con sus tres modos, el capital y las estadísticas.
 */

import type { ComponentType } from "react";

import { DiscreteOutcomeSession } from "@/components/mesa/DiscreteOutcomeSession";
import type { GameMenuItem, GameModule } from "@/lib/types/games";

export type SessionScreen = ComponentType<{ sessionId: string }>;

interface ModuleEntry {
  /** La página a la que lleva el juego desde el menú. */
  home: (slug: string) => string;
  /** Si el juego necesita variantes para poder entrar (abrir una mesa). */
  needsVariants: boolean;
  /** La pantalla de una mesa abierta; null si el módulo no tiene mesas. */
  session: SessionScreen | null;
}

export const GAME_MODULES: Record<GameModule, ModuleEntry> = {
  discrete_outcome: {
    home: (slug) => `/juegos/${slug}`,
    needsVariants: true,
    session: DiscreteOutcomeSession,
  },
  sports: {
    home: () => "/deportes",
    needsVariants: false,
    session: null,
  },
};

/** El nombre de un juego en el inicio y en los planes. */
export function gameTitle(game: { module: string; name: string }): string {
  if (game.module === "sports") return "Bot de apuestas deportivas";
  return `Bot de ${game.name.charAt(0).toLowerCase()}${game.name.slice(1)}`;
}

/** Su tarjeta en "Videotutoriales" (requerimientos del cliente, 16). */
export function tutorialEntry(game: { module: string; name: string }): { title: string; text: string } {
  if (game.module === "sports") {
    return { title: "Cómo utilizar deportivas", text: "Tres funciones de análisis." };
  }
  return {
    title: `Cómo utilizar ${game.name.charAt(0).toLowerCase()}${game.name.slice(1)}`,
    text: "Registrar giros e interpretar datos.",
  };
}

/**
 * Cómo se presenta un juego en el inicio (correcciones del cliente, 15).
 * Deportes lleva sus textos; un juego de mesa los saca de su nombre y de su
 * descripción, así que uno nuevo no necesita nada aquí.
 */
export function gameEntry(game: GameMenuItem): { title: string; text: string; action: string } {
  if (game.module === "sports") {
    return {
      title: gameTitle(game),
      text: "Fútbol, baloncesto y tenis",
      action: "Acceder a deportivas",
    };
  }
  const name = game.name.charAt(0).toLowerCase() + game.name.slice(1);
  return { title: gameTitle(game), text: game.description, action: `Acceder a ${name}` };
}
