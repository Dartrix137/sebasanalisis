/**
 * Los bloques de "Otras opciones y mercados": uno por mercado, ámbito y tramo ("Goles por
 * equipo primer tiempo"), con dos opciones como mucho (ajustes de interfaz del cliente,
 * p. 2). Si alguna se recomienda, van solo las recomendadas; si ninguna, las mejores
 * evaluadas, sin recomendarlas. Dentro de un bloque, el orden es el del servidor: primero el
 * nivel.
 */

import { blockLabel, blockOrder, lineKey, marketIcon, marketsOf, missingLabel } from "./sports";
import type { SportsAnalysisResponse, SportsEvaluationItem } from "./types/sports";

export interface Block {
  key: string;
  icon: string;
  label: string;
  options: SportsEvaluationItem[];
}

const OPTIONS = 2;

function blockKey(e: SportsEvaluationItem): string {
  return `${e.market_key}|${e.period}|${e.set_number}`;
}

/** Sin repetir la principal, y una sola opción por línea: nunca "más" y "menos" de la misma. */
export function marketBlocks(
  analysis: SportsAnalysisResponse,
  accepts: (odds: number | null) => boolean = () => true,
): Block[] {
  const main = analysis.best ?? analysis.closest;
  const lines = new Set(main ? [`${blockKey(main)}|${lineKey(main)}`] : []);
  const blocks = new Map<string, Block>();
  // Las recomendadas van antes que el resto: en cuanto un bloque tiene una, las demás no entran.
  for (const e of analysis.evaluations) {
    if (e.missing.length > 0 || !accepts(e.odds)) continue;
    const key = blockKey(e);
    const line = `${key}|${lineKey(e)}`;
    const block = blocks.get(key) ?? {
      key,
      icon: marketIcon(e.market_key),
      label: blockLabel(e, analysis.event.sport),
      options: [],
    };
    const recommended = block.options[0]?.decision === "RECOMMEND";
    if (lines.has(line) || block.options.length >= OPTIONS || (recommended && e.decision !== "RECOMMEND")) continue;
    lines.add(line);
    block.options.push(e);
    blocks.set(key, block);
  }
  const order = (b: Block) => blockOrder(b.options[0]);
  return [...blocks.values()].sort((a, b) => order(a) - order(b));
}

/** Lo que falta de un mercado: las cuotas de las casas, o datos para estimarlo. */
export interface MissingBlock {
  label: string;
  /** Qué dato falta; null si lo que falta es la cuota. */
  detail: string | null;
}

const ODDS_CODES = new Set(["cuota", "cuotas_previas"]);

/**
 * Los mercados del deporte que no salen, separados por el motivo. En vivo no va: solo se
 * evalúan los goles.
 */
export function missingBlocks(analysis: SportsAnalysisResponse): { odds: MissingBlock[]; stats: MissingBlock[] } {
  const groups = { odds: [] as MissingBlock[], stats: [] as MissingBlock[] };
  if (analysis.live !== null) return groups;
  for (const m of marketsOf(analysis.event.sport)) {
    const found = analysis.evaluations.filter((e) => e.market_key === m.key);
    if (found.some((e) => e.missing.length === 0)) continue;
    const label = blockLabel({ market_key: m.key, period: "full", set_number: null }, m.sport);
    const codes = [...new Set(found.flatMap((e) => e.missing))].filter((c) => !ODDS_CODES.has(c));
    if (codes.length === 0) groups.odds.push({ label, detail: null });
    else groups.stats.push({ label, detail: `Falta: ${codes.map(missingLabel).join("; ")}.` });
  }
  return groups;
}

export function optionKey(e: SportsEvaluationItem): string {
  return [e.market_key, e.period, e.set_number, e.line, e.selection, e.player_id].join("|");
}
