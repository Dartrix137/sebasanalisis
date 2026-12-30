/**
 * Los bloques de "Otras opciones y mercados": uno por mercado, ámbito y tramo ("Goles por
 * equipo primer tiempo"), con dos opciones, y la tercera solo si también se recomienda
 * (revisión final del cliente, p. 2 y 5). Dentro de un bloque, el orden es el del servidor.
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
const OPTIONS_IF_RECOMMENDED = 3;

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
  for (const e of analysis.evaluations) {
    if (e.missing.length > 0 || !accepts(e.odds)) continue;
    const key = blockKey(e);
    const line = `${key}|${lineKey(e)}`;
    const shown = blocks.get(key)?.options.length ?? 0;
    const room = e.decision === "RECOMMEND" ? OPTIONS_IF_RECOMMENDED : OPTIONS;
    if (lines.has(line) || shown >= room) continue;
    lines.add(line);
    const block = blocks.get(key) ?? {
      key,
      icon: marketIcon(e.market_key),
      label: blockLabel(e, analysis.event.sport),
      options: [],
    };
    block.options.push(e);
    blocks.set(key, block);
  }
  const order = (b: Block) => blockOrder(b.options[0]);
  return [...blocks.values()].sort((a, b) => order(a) - order(b));
}

/**
 * Los mercados del deporte que no salen, con el motivo. En vivo no va: solo se evalúan los
 * goles.
 */
export function missingBlocks(analysis: SportsAnalysisResponse): { label: string; reason: string }[] {
  if (analysis.live !== null) return [];
  return marketsOf(analysis.event.sport).flatMap((m) => {
    const found = analysis.evaluations.filter((e) => e.market_key === m.key);
    if (found.some((e) => e.missing.length === 0)) return [];
    const label = blockLabel({ market_key: m.key, period: "full", set_number: null }, m.sport);
    const missing = [...new Set(found.flatMap((e) => e.missing))].map(missingLabel).join("; ");
    return [{ label, reason: missing ? `Falta: ${missing}.` : "Sin cuotas de las casas consultadas." }];
  });
}

export function optionKey(e: SportsEvaluationItem): string {
  return [e.market_key, e.period, e.set_number, e.line, e.selection, e.player_id].join("|");
}
