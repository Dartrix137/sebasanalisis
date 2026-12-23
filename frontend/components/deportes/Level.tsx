/**
 * El nivel de una opción, grande y con color: verde (fuerte), dorado (medio) y
 * rojo (bajo). El color nunca va solo: el texto dice lo mismo. Mide cuánto paga
 * la cuota frente a la estimación, no la probabilidad de acertar (`BAND_NOTE`).
 */

import { LEVEL_LABELS, type Level } from "@/lib/sports";

const COLORS: Record<Level, string> = {
  strong: "bg-signal-strong text-white",
  medium: "bg-gold text-gold-ink",
  low: "bg-table-red text-white",
};

export function LevelBadge({ level, small = false }: { level: Level | null; small?: boolean }) {
  if (level === null) return null;
  return (
    <span
      data-testid="nivel"
      className={`inline-block rounded-lg font-bold uppercase tracking-wide ${COLORS[level]} ${
        small ? "px-2 py-0.5 text-xs" : "px-3.5 py-1.5 text-xl"
      }`}
    >
      {LEVEL_LABELS[level]}
    </span>
  );
}
