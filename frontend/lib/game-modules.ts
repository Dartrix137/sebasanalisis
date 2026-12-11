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
import type { GameModule } from "@/lib/types/games";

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
