"use client";

/**
 * "Otras opciones y mercados": una columna de bloques, uno por mercado (`lib/sports-blocks`),
 * cerrados al entrar. Abrir uno cierra el anterior, y el título que se tocó se queda donde
 * estaba en la pantalla. Dentro va el aviso, una vez por mercado, y cada opción lleva la
 * misma tarjeta que la principal (`OptionBody`).
 *
 * El rango de cuota es un filtro para mirar, no una regla: no cambia cuál se recomienda.
 * Cualquier opción con estimación se puede registrar, también una que no se recomienda; la
 * decisión es del usuario.
 */

import Link from "next/link";
import { useId, useLayoutEffect, useMemo, useRef, useState } from "react";

import { BetForm, parseOdds } from "@/components/deportes/BetForm";
import { Fold } from "@/components/deportes/Fold";
import { Notice, OptionBody } from "@/components/deportes/OptionBody";
import { SportTabs } from "@/components/deportes/SportsShell";
import { Field } from "@/components/ui";
import { EVALUATED_LINE, RECOMMENDED_LINE, optionLabel } from "@/lib/sports";
import { marketBlocks, missingBlocks, optionKey, type Block, type MissingBlock } from "@/lib/sports-blocks";
import type { SportsAnalysisResponse, SportsBankrollResponse } from "@/lib/types/sports";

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

export function MarketBlocks({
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
  const [open, setOpen] = useState<string | null>(null);
  const blocks = useMemo(() => marketBlocks(analysis, (odds) => inRange(odds, filter)), [analysis, filter]);
  const hayOtras = useMemo(() => marketBlocks(analysis).length > 0, [analysis]);
  const faltan = useMemo(() => missingBlocks(analysis), [analysis]);
  // Cerrar el bloque de arriba corre la página: se compensa para que el título tocado no salte.
  const tocado = useRef<{ boton: HTMLElement; top: number } | null>(null);
  useLayoutEffect(() => {
    if (!tocado.current) return;
    const { boton, top } = tocado.current;
    tocado.current = null;
    window.scrollBy({ top: boton.getBoundingClientRect().top - top, behavior: "instant" });
  }, [open]);
  if (analysis.evaluations.length === 0) return null;

  function alternar(key: string, boton: HTMLElement) {
    tocado.current = { boton, top: boton.getBoundingClientRect().top };
    setOpen((actual) => (actual === key ? null : key));
  }

  return (
    <section aria-label="Otras opciones y mercados" className="mt-8 space-y-3 [overflow-anchor:none]">
      <div>
        <h3 className="text-center font-display text-2xl font-bold uppercase leading-tight text-gold">
          Otras opciones y mercados
        </h3>
        <p className="mt-1 text-sm text-muted">
          {hayOtras
            ? "Opciones relacionadas: no son para combinar."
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
      {hayOtras && blocks.length === 0 ? (
        <p className="text-sm text-muted">Ninguna otra opción de este partido tiene una cuota en ese rango.</p>
      ) : null}
      {blocks.map((b) => (
        <MarketBlock
          key={b.key}
          block={b}
          open={open === b.key}
          onToggle={(boton) => alternar(b.key, boton)}
          analysis={analysis}
          bankroll={bankroll}
          onRegistered={onRegistered}
        />
      ))}
      {faltan.odds.length + faltan.stats.length > 0 ? (
        <Fold title="Mercados no evaluados">
          <Faltan title="Sin cuotas disponibles" items={faltan.odds} />
          <Faltan title="Datos estadísticos insuficientes" items={faltan.stats} />
        </Fold>
      ) : null}
    </section>
  );
}

/** Los mercados que no se evaluaron por un mismo motivo. */
function Faltan({ title, items }: { title: string; items: MissingBlock[] }) {
  if (items.length === 0) return null;
  return (
    <section aria-label={title} className="mt-3 first:mt-0">
      <h4 className="text-sm font-bold text-white">{title}</h4>
      <ul className="mt-1.5 list-disc space-y-1 pl-5 text-sm text-muted">
        {items.map((f) => (
          <li key={f.label}>
            {f.label}
            {f.detail ? `. ${f.detail}` : ""}
          </li>
        ))}
      </ul>
    </section>
  );
}

/** El paso a "Analizar mi apuesta" con este partido ya elegido. */
export function OwnBetPrompt({ eventId }: { eventId: string }) {
  return (
    <section aria-label="Analizar otro mercado" className="mt-8">
      <h3 className="text-base font-bold text-gold">¿No encuentras el mercado que buscas?</h3>
      <p className="mt-1 text-sm text-muted">
        Si tu casa de apuestas ofrece otro mercado, ingresa la línea y la cuota para consultar su valoración
        estadística, siempre que existan suficientes datos.
      </p>
      <Link
        href={`/deportes/mi-apuesta?partido=${eventId}`}
        className="mt-3 flex min-h-11 w-full items-center justify-center rounded-lg bg-gold px-4 py-2.5 text-sm font-bold text-gold-ink transition-colors hover:bg-gold-soft"
      >
        Analizar mi apuesta
      </Link>
    </section>
  );
}

function MarketBlock({
  block,
  open,
  onToggle,
  analysis,
  bankroll,
  onRegistered,
}: {
  block: Block;
  open: boolean;
  onToggle: (button: HTMLElement) => void;
  analysis: SportsAnalysisResponse;
  bankroll: SportsBankrollResponse | null;
  onRegistered: () => void;
}) {
  const id = useId();
  // Se monta al abrirlo por primera vez y después solo se oculta: así no se pierde un
  // formulario a medio llenar, ni se vuelven a pedir los últimos partidos.
  const [mounted, setMounted] = useState(false);
  if (open && !mounted) setMounted(true);
  const live = analysis.live !== null;
  const recomendadas = block.options[0].decision === "RECOMMEND";
  return (
    <div data-testid="bloque" className={`rounded-lg border ${open ? "border-gold" : "border-edge"}`}>
      <button
        type="button"
        aria-expanded={open}
        aria-controls={id}
        onClick={(e) => onToggle(e.currentTarget)}
        className={`flex min-h-12 w-full items-center gap-3 px-3.5 py-2.5 text-left text-base font-bold ${open ? "text-gold" : "text-white"}`}
      >
        <span aria-hidden className="w-6 shrink-0 text-center text-lg leading-none">
          {block.icon}
        </span>
        <span className="min-w-0 flex-1">{block.label}</span>
        <span aria-hidden className={`text-sm ${open ? "" : "text-muted"}`}>
          {open ? "▲" : "▼"}
        </span>
      </button>
      <div id={id} role="region" aria-label={block.label} hidden={!open} className="px-3.5 pb-3.5">
        {mounted ? <Notice>{recomendadas ? RECOMMENDED_LINE : EVALUATED_LINE}</Notice> : null}
        {mounted ? (
          <ul className="divide-y divide-edge">
            {block.options.map((e) => (
              <li key={optionKey(e)} aria-label={optionLabel(e, analysis.event)} className="pb-5 pt-1 last:pb-0">
                <OptionBody
                  event={analysis.event}
                  evaluation={e}
                  oddsSource="market"
                  oddsCapturedAt={analysis.odds_captured_at}
                  live={live}
                  notice={false}
                />
                {/* En vivo solo se registra la recomendación, que el servidor ya guardó. */}
                {live ? null : (
                  <div className="mt-4">
                    <BetForm
                      event={analysis.event}
                      option={e}
                      analyzedOdds={e.odds}
                      bankroll={bankroll}
                      onRegistered={onRegistered}
                    />
                  </div>
                )}
              </li>
            ))}
          </ul>
        ) : null}
      </div>
    </div>
  );
}
