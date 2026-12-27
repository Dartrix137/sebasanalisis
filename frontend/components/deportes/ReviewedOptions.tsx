"use client";

/**
 * Las otras opciones de un partido: los mercados, agrupados por tema en desplegables
 * cerrados, y dentro sus opciones en el orden del servidor: primero el nivel, el mismo
 * orden que elige la principal. Un
 * partido de baloncesto trae cientos: de cada mercado y tramo van como mucho tres,
 * contando la principal si es de ahí, y una por línea (nunca "más" y "menos" de la
 * misma). El resto se puede evaluar en "Analizar mi apuesta".
 *
 * El rango de cuota es un filtro para mirar, no una regla: no cambia cuál se
 * recomienda. Cualquier opción con estimación se puede registrar, también una de
 * nivel bajo; la decisión es del usuario.
 */

import { useMemo } from "react";

import { Detalle } from "@/components/deportes/AnalysisCard";
import { BetForm, parseOdds } from "@/components/deportes/BetForm";
import { Fold } from "@/components/deportes/Fold";
import { LevelBadge } from "@/components/deportes/Level";
import { OptionFacts } from "@/components/deportes/OptionFacts";
import { SportTabs } from "@/components/deportes/SportsShell";
import { Field } from "@/components/ui";
import {
  HIT_LABEL,
  formatOdds,
  formatPercent,
  levelOf,
  levelReason,
  lineKey,
  marketGroupLabel,
  marketLabel,
  marketTheme,
  optionLabel,
  hitNote,
  splitLine,
} from "@/lib/sports";
import type { SportsAnalysisResponse, SportsBankrollResponse, SportsEvaluationItem } from "@/lib/types/sports";

type RangeKey = "all" | "low" | "medium" | "high" | "custom";

export interface OddsFilter {
  range: RangeKey;
  from: string;
  to: string;
}

export const ALL_ODDS: OddsFilter = { range: "all", from: "", to: "" };

const RANGES: { value: RangeKey; label: string }[] = [
  { value: "all", label: "Todas" },
  { value: "low", label: "1,01 a 1,49" },
  { value: "medium", label: "1,50 a 1,99" },
  { value: "high", label: "Desde 2,00" },
  { value: "custom", label: "Otro rango" },
];

/** Las opciones de un mercado que se muestran, contando la principal. */
const MAX_PER_MARKET = 3;

function inRange(odds: number | null, filter: OddsFilter): boolean {
  if (filter.range === "all") return true;
  if (odds === null) return false;
  if (filter.range === "low") return odds < 1.5;
  if (filter.range === "medium") return odds >= 1.5 && odds < 2;
  if (filter.range === "high") return odds >= 2;
  // Un extremo vacío o mal escrito no filtra.
  const from = Number(parseOdds(filter.from) ?? 0);
  const to = Number(parseOdds(filter.to) ?? Infinity);
  return odds >= from && odds <= to;
}

function optionKey(e: SportsEvaluationItem): string {
  return [e.market_key, e.period, e.set_number, e.line, e.selection, e.player_id].join("|");
}

interface Group {
  key: string;
  theme: string;
  label: string;
  options: SportsEvaluationItem[];
}

function groupKey(e: SportsEvaluationItem): string {
  return `${e.market_key}|${e.period}|${e.set_number}`;
}

/** Un grupo por mercado y tramo; los grupos y sus opciones, en el orden del servidor. */
function groupOptions(analysis: SportsAnalysisResponse, filter: OddsFilter): Group[] {
  const groups = new Map<string, Group>();
  const main = analysis.best ?? analysis.closest;
  const lines = new Set(main ? [`${groupKey(main)}|${lineKey(main)}`] : []);
  for (const e of analysis.evaluations) {
    if (e.missing.length > 0 || !inRange(e.odds, filter)) continue;
    const key = groupKey(e);
    const line = `${key}|${lineKey(e)}`;
    const room = MAX_PER_MARKET - (main && groupKey(main) === key ? 1 : 0);
    if (lines.has(line) || (groups.get(key)?.options.length ?? 0) >= room) continue;
    lines.add(line);
    const group = groups.get(key) ?? {
      key,
      theme: marketTheme(e),
      label: marketGroupLabel(e, analysis.event.sport),
      options: [],
    };
    group.options.push(e);
    groups.set(key, group);
  }
  return [...groups.values()];
}

/** Los mercados por tema, en el orden en que aparecen. */
function byTheme(groups: Group[]): [string, Group[]][] {
  const themes = new Map<string, Group[]>();
  for (const g of groups) themes.set(g.theme, [...(themes.get(g.theme) ?? []), g]);
  return [...themes];
}

/** Los mercados con cuota en los que no se pudo evaluar ninguna opción. */
function marketsWithoutData(analysis: SportsAnalysisResponse): string[] {
  const evaluated = new Set(analysis.evaluations.filter((e) => e.missing.length === 0).map((e) => e.market_key));
  const missing = analysis.evaluations.filter((e) => !evaluated.has(e.market_key)).map((e) => marketLabel(e.market_key));
  return [...new Set(missing)];
}

export function ReviewedOptions({
  analysis,
  filter,
  onFilter,
  bankroll,
  onRegistered,
}: {
  analysis: SportsAnalysisResponse;
  /** Lo guarda la página: se conserva al cambiar de partido. */
  filter: OddsFilter;
  onFilter: (filter: OddsFilter) => void;
  bankroll: SportsBankrollResponse | null;
  onRegistered: () => void;
}) {
  const groups = useMemo(() => groupOptions(analysis, filter), [analysis, filter]);
  const sinDatos = useMemo(() => marketsWithoutData(analysis), [analysis]);
  const hayOtras = useMemo(() => groupOptions(analysis, ALL_ODDS).length > 0, [analysis]);
  if (analysis.evaluations.length === 0) return null;

  return (
    <section aria-label="Otras opciones y mercados" className="mt-5 space-y-3">
      <div>
        <h3 className="text-base font-bold text-white">Otras opciones y mercados</h3>
        <p className="mt-0.5 text-sm text-muted">
          {hayOtras
            ? "Hasta tres por mercado, contando la de arriba, ordenadas por nivel. Las de nivel bajo no se recomiendan, y las de un mismo mercado dependen entre sí: no son para combinar."
            : "No hay otras opciones para mostrar en este partido."}
        </p>
      </div>
      {hayOtras ? (
        <div className="space-y-2">
          <SportTabs
            label="Rango de cuota"
            options={RANGES}
            value={filter.range}
            onChange={(range) => onFilter({ ...filter, range })}
          />
          {filter.range === "custom" ? (
            <div className="grid grid-cols-2 gap-3">
              <Field
                label="Cuota desde"
                inputMode="decimal"
                value={filter.from}
                onChange={(e) => onFilter({ ...filter, from: e.target.value })}
              />
              <Field
                label="Cuota hasta"
                inputMode="decimal"
                value={filter.to}
                onChange={(e) => onFilter({ ...filter, to: e.target.value })}
              />
            </div>
          ) : null}
          <p className="text-xs text-muted">El rango solo cambia lo que ves en esta lista, no la recomendación.</p>
        </div>
      ) : null}
      {hayOtras && groups.length === 0 ? (
        <p className="text-sm text-muted">Ninguna otra opción de este partido tiene una cuota en ese rango.</p>
      ) : null}
      {byTheme(groups).map(([theme, markets]) => (
        <Theme
          key={theme}
          title={theme}
          markets={markets}
          analysis={analysis}
          bankroll={bankroll}
          onRegistered={onRegistered}
        />
      ))}
      {sinDatos.length > 0 ? (
        <p className="text-xs text-muted">Sin información suficiente para evaluar: {sinDatos.join(", ")}.</p>
      ) : null}
    </section>
  );
}

function Theme({
  title,
  markets,
  analysis,
  bankroll,
  onRegistered,
}: {
  title: string;
  markets: Group[];
  analysis: SportsAnalysisResponse;
  bankroll: SportsBankrollResponse | null;
  onRegistered: () => void;
}) {
  return (
    <div data-testid="tema">
      <Fold title={title} lazy>
        <div className="space-y-4">
          {markets.map((g) => (
            <section key={g.key} aria-label={g.label}>
              <h4 className="mb-2 text-xs font-bold text-muted">{g.label}</h4>
              <ul className="space-y-2">
                {g.options.map((e) => (
                  <Option
                    key={optionKey(e)}
                    evaluation={e}
                    analysis={analysis}
                    bankroll={bankroll}
                    onRegistered={onRegistered}
                  />
                ))}
              </ul>
            </section>
          ))}
        </div>
      </Fold>
    </div>
  );
}

function Option({
  evaluation: e,
  analysis,
  bankroll,
  onRegistered,
}: {
  evaluation: SportsEvaluationItem;
  analysis: SportsAnalysisResponse;
  bankroll: SportsBankrollResponse | null;
  onRegistered: () => void;
}) {
  const label = optionLabel(e, analysis.event);
  return (
    <li aria-label={label} className="rounded-lg border border-edge bg-ink-raised px-3.5 py-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-sm font-bold text-white">{label}</p>
        <LevelBadge level={levelOf(e)} small />
      </div>
      <p className="mt-1 text-sm tabular-nums text-white">
        {e.model_probability !== null ? `${HIT_LABEL}: ${formatPercent(e.model_probability)}` : ""}
        {e.odds !== null ? ` · Cuota ${formatOdds(e.odds)}` : ""}
      </p>
      <p className="mt-1 text-sm text-muted">{levelReason(e)}</p>
      {splitLine(e.line) && e.model_probability !== null ? (
        <p className="mt-1 text-xs text-muted">{hitNote(e)}</p>
      ) : null}
      {/* Lo de adentro se pide al abrirlo: los últimos partidos son una consulta por opción. */}
      <Detalle evaluation={e} event={analysis.event} live={analysis.live !== null} lazy>
        {analysis.live === null ? (
          <OptionFacts event={analysis.event} evaluation={e} recommended={e.decision === "RECOMMEND"} open />
        ) : null}
      </Detalle>
      {/* En vivo solo se registra la recomendación, que el servidor ya guardó. */}
      {analysis.live === null ? (
        <div className="mt-2">
          <BetForm
            event={analysis.event}
            option={e}
            analyzedOdds={e.odds}
            bankroll={bankroll}
            onRegistered={onRegistered}
          />
        </div>
      ) : null}
    </li>
  );
}
