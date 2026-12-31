/**
 * El nivel de una opción, a lo ancho y con color: verde (alto), amarillo (medio, distinto
 * del dorado de la marca), gris (ajustado) y rojo (bajo). El color nunca va solo: el texto
 * dice lo mismo. Mide cuánto paga la cuota frente a la estimación, no la probabilidad de
 * acertar: lo aclara el aviso de la tarjeta (`RECOMMENDED_LINE`, `EVALUATED_LINE`).
 */

import { LEVEL_LABELS, type Level } from "@/lib/sports";

const COLORS: Record<Level, string> = {
  strong: "bg-signal-strong text-white",
  medium: "bg-signal-caution text-gold-ink",
  near: "bg-slate-500 text-white",
  low: "bg-table-red text-white",
};

export function LevelBadge({ level, small = false }: { level: Level | null; small?: boolean }) {
  if (level === null) return null;
  return (
    <span
      data-testid="nivel"
      className={`rounded-lg font-bold uppercase tracking-wide ${COLORS[level]} ${
        small ? "inline-block px-2 py-0.5 text-xs" : "block px-3 py-2 text-center text-base sm:text-lg"
      }`}
    >
      {LEVEL_LABELS[level]}
    </span>
  );
}
