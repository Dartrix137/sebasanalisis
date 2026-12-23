"use client";

/**
 * Las opciones revisadas de un partido, agrupadas por mercado en desplegables.
 * Un partido de baloncesto puede traer cientos: de cada mercado se ven primero
 * las de mayor nivel y las demás se piden con un botón.
 *
 * El rango de cuota es un filtro para mirar, no una regla: no cambia cuál se
 * recomienda. Cualquier opción con estimación se puede registrar, también una de
 * nivel bajo; la decisión es del usuario.
 */

import { useMemo, useState } from "react";

import { BetForm, parseOdds } from "@/components/deportes/BetForm";
import { LevelBadge } from "@/components/deportes/Level";
import { SportTabs } from "@/components/deportes/SportsShell";
import { Button, Field } from "@/components/ui";
import {
  formatOdds,
  formatPercent,
  levelOf,
  marketLabel,
  missingLabel,
  optionLabel,
  overMaxOdds,
  periodLabel,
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

/** Cuántas opciones de un mercado se ven antes de pedir más. */
const PAGE = 6;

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
  label: string;
  options: SportsEvaluationItem[];
}

/** Un grupo por mercado y tramo, en el orden en que los manda el servidor; dentro, primero la mayor diferencia. */
function groupOptions(analysis: SportsAnalysisResponse, filter: OddsFilter): Group[] {
  const groups = new Map<string, Group>();
  for (const e of analysis.evaluations) {
    if (!inRange(e.odds, filter)) continue;
    const key = `${e.market_key}|${e.period}|${e.set_number}`;
    const group = groups.get(key) ?? {
      key,
      label:
        marketLabel(e.market_key) +
        (e.period === "full" ? "" : ` · ${periodLabel(e.period, analysis.event.sport, e.set_number)}`),
      options: [],
    };
    group.options.push(e);
    groups.set(key, group);
  }
  const rank = (e: SportsEvaluationItem) => (overMaxOdds(e) ? -1 : 0) + (e.edge ?? -10);
  for (const g of groups.values()) g.options.sort((a, b) => rank(b) - rank(a));
  return [...groups.values()];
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
  if (analysis.evaluations.length === 0) return null;

  return (
    <section aria-label="Opciones revisadas" className="mt-5 space-y-3">
      <div>
        <h3 className="text-base font-bold text-white">Opciones revisadas</h3>
        <p className="mt-0.5 text-sm text-muted">
          {analysis.evaluations.length} {analysis.evaluations.length === 1 ? "opción" : "opciones"} en{" "}
          {analysis.markets_reviewed} {analysis.markets_reviewed === 1 ? "mercado" : "mercados"}.
        </p>
      </div>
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
      {groups.length === 0 ? (
        <p className="text-sm text-muted">Ninguna opción de este partido tiene una cuota en ese rango.</p>
      ) : null}
      {groups.map((g) => (
        <MarketGroup
          key={g.key}
          group={g}
          analysis={analysis}
          bankroll={bankroll}
          onRegistered={onRegistered}
        />
      ))}
    </section>
  );
}

function MarketGroup({
  group,
  analysis,
  bankroll,
  onRegistered,
}: {
  group: Group;
  analysis: SportsAnalysisResponse;
  bankroll: SportsBankrollResponse | null;
  onRegistered: () => void;
}) {
  const [open, setOpen] = useState(false);
  const [shown, setShown] = useState(PAGE);
  const rest = group.options.length - shown;
  return (
    <details
      className="rounded-lg border border-edge bg-ink-sunken"
      open={open}
      onToggle={(e) => setOpen(e.currentTarget.open)}
    >
      <summary className="flex min-h-12 cursor-pointer items-center justify-between gap-3 px-3.5 py-3 text-sm font-bold text-white">
        <span>{group.label}</span>
        <span className="flex items-center gap-2 text-muted">
          <span className="tabular-nums">{group.options.length}</span>
          <span aria-hidden className={`transition-transform ${open ? "rotate-180" : ""}`}>
            ▾
          </span>
        </span>
      </summary>
      {/* Cerrado no se pinta: con cientos de opciones, son cientos de formularios. */}
      {open ? (
        <div className="space-y-2 px-3.5 pb-3.5">
          <ul className="space-y-2">
            {group.options.slice(0, shown).map((e) => (
              <Option
                key={optionKey(e)}
                evaluation={e}
                analysis={analysis}
                bankroll={bankroll}
                onRegistered={onRegistered}
              />
            ))}
          </ul>
          {rest > 0 ? (
            <Button type="button" variant="ghost" onClick={() => setShown((n) => n + PAGE * 2)}>
              Ver más ({rest})
            </Button>
          ) : null}
        </div>
      ) : null}
    </details>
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
      {e.missing.length > 0 ? (
        <p className="mt-1 text-xs text-muted">Falta: {e.missing.map(missingLabel).join("; ")}.</p>
      ) : (
        <>
          <p className="mt-1 text-sm tabular-nums text-white">
            {e.odds !== null ? `Cuota ${formatOdds(e.odds)}` : ""}
            {e.min_odds !== null ? ` · mínima ${formatOdds(e.min_odds)}` : ""}
            {overMaxOdds(e) ? " · pasa de la cuota máxima" : ""}
          </p>
          {e.model_probability !== null && e.market_probability !== null ? (
            <p className="mt-0.5 text-xs text-muted">
              Estimación {formatPercent(e.model_probability)} · la cuota implica {formatPercent(e.market_probability)}
            </p>
          ) : null}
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
        </>
      )}
    </li>
  );
}
