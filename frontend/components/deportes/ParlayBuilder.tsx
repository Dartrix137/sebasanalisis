"use client";

/**
 * Armar una combinada: de 2 a 6 selecciones, cada una con su partido, su
 * mercado y la cuota de la casa del usuario. Se analiza con
 * `POST /sports/parlays/evaluate`; un error que trae `detail.leg` se pinta en
 * esa selección y se quita al editarla.
 *
 * Una selección completa se resume en una fila, con "Editar" y "Quitar": al pulsar
 * "Listo", al agregar otra o al analizar.
 */

import { useState } from "react";

import { parseOdds } from "@/components/deportes/BetForm";
import { EventCrests } from "@/components/deportes/Crest";
import { EventPicker } from "@/components/deportes/EventPicker";
import {
  EMPTY_LEG,
  LEG_HINT,
  LegFields,
  buildLegRequest,
  parseLine,
  withEvent,
  type LegDraft,
} from "@/components/deportes/LegFields";
import { ParlayCard } from "@/components/deportes/ParlayCard";
import { Button, ErrorBox } from "@/components/ui";
import { ApiError, sportsApi } from "@/lib/api-client";
import { useSession } from "@/lib/session";
import { formatOdds, marketNeedsLine, optionLabel } from "@/lib/sports";
import { useScrollTo } from "@/lib/use-scroll-to";
import type {
  SportsBankrollResponse,
  SportsEvaluateRequest,
  SportsEventItem,
  SportsParlayEvaluationResponse,
  SportsParlayItem,
} from "@/lib/types/sports";

const MIN_LEGS = 2;
const MAX_LEGS = 6;

interface Leg {
  /** Identifica la selección aunque se quite otra. */
  key: number;
  draft: LegDraft;
  /** Elegir otro partido: abre el buscador de nuevo. */
  changing: boolean;
  /** Completa y resumida en una fila. */
  done: boolean;
}

/** Las completas quedan resumidas. */
function collapsed(legs: Leg[]): Leg[] {
  return legs.map((l) => (buildLegRequest(l.draft).request ? { ...l, changing: false, done: true } : l));
}

export function ParlayBuilder({
  initial = null,
  bankroll,
  onRegistered,
}: {
  /** El partido de la primera selección, si se llegó con uno. */
  initial?: SportsEventItem | null;
  bankroll: SportsBankrollResponse | null;
  onRegistered: (parlay: SportsParlayItem) => void;
}) {
  const { withToken } = useSession();
  const [legs, setLegs] = useState<Leg[]>([
    { key: 1, draft: initial ? withEvent(EMPTY_LEG, initial) : EMPTY_LEG, changing: false, done: false },
    { key: 2, draft: EMPTY_LEG, changing: false, done: false },
  ]);
  const [nextKey, setNextKey] = useState(3);
  /** El error de cada selección, por su `key`. */
  const [legErrors, setLegErrors] = useState<Record<number, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);
  const [result, setResult] = useState<SportsParlayEvaluationResponse | null>(null);
  const resultRef = useScrollTo(result?.id);

  /** Lo analizado ya no vale si cambia algo, y el aviso de esa selección tampoco. */
  function touched(key: number) {
    setResult(null);
    setError(null);
    setLegErrors((errors) => {
      if (!(key in errors)) return errors;
      const rest = { ...errors };
      delete rest[key];
      return rest;
    });
  }

  function patch(key: number, update: (leg: Leg) => Leg) {
    setLegs((ls) => ls.map((l) => (l.key === key ? update(l) : l)));
  }

  function addLeg() {
    setLegs((ls) => [...collapsed(ls), { key: nextKey, draft: EMPTY_LEG, changing: false, done: false }]);
    setNextKey((k) => k + 1);
    setResult(null);
    setError(null);
  }

  /** Con solo dos, quitar una la deja vacía: una combinada lleva dos como mínimo. */
  function removeLeg(key: number) {
    setLegs((ls) =>
      ls.length > MIN_LEGS
        ? ls.filter((l) => l.key !== key)
        : ls.map((l) => (l.key === key ? { ...l, draft: EMPTY_LEG, changing: false, done: false } : l)),
    );
    setLegErrors({});
    setResult(null);
    setError(null);
  }

  function finishLeg(leg: Leg) {
    const built = buildLegRequest(leg.draft);
    if (built.request === null) setLegErrors((errors) => ({ ...errors, [leg.key]: built.error }));
    else patch(leg.key, (l) => ({ ...l, changing: false, done: true }));
  }

  async function analizar(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setResult(null);
    setLegErrors({});
    const requests: SportsEvaluateRequest[] = [];
    for (const [i, leg] of legs.entries()) {
      const built = buildLegRequest(leg.draft);
      if (built.request === null) {
        setLegErrors({ [leg.key]: built.error });
        setError(`Revisa la selección ${i + 1}.`);
        return;
      }
      requests.push(built.request);
    }
    setPending(true);
    try {
      const evaluated = await withToken((t) => sportsApi.evaluateParlay(t, { legs: requests }));
      setLegs(collapsed);
      setResult(evaluated);
    } catch (err) {
      if (err instanceof ApiError) {
        const index = (err.detail as { leg?: unknown } | undefined)?.leg;
        const target = typeof index === "number" ? legs[index] : undefined;
        if (target) {
          setLegErrors({ [target.key]: err.message });
          patch(target.key, (l) => ({ ...l, done: false }));
          setError(`Revisa la selección ${(index as number) + 1}.`);
        } else {
          setError(err.message);
        }
      } else {
        setError("No se pudo analizar la combinada");
      }
    } finally {
      setPending(false);
    }
  }

  return (
    <div className="space-y-6">
      <form onSubmit={analizar} className="space-y-4">
        {legs.map((leg, i) => {
          const { draft } = leg;
          const picking = !draft.event || leg.changing;
          if (leg.done && draft.event) {
            return (
              <section
                key={leg.key}
                aria-label={`Selección ${i + 1}`}
                data-testid={`seleccion-${i + 1}`}
                className="flex flex-wrap items-center justify-between gap-3 rounded-card border border-edge bg-ink-raised p-4"
              >
                <div className="flex min-w-0 items-center gap-3">
                  <EventCrests event={draft.event} />
                  <div className="min-w-0">
                    <h2 className="text-xs text-muted">
                      Selección {i + 1} · {draft.event.home} vs. {draft.event.away}
                    </h2>
                    <p className="mt-0.5 text-sm font-bold text-white">
                      {summary(draft, draft.event)}
                    </p>
                  </div>
                </div>
                <div className="flex gap-2">
                  <Button
                    type="button"
                    variant="ghost"
                    onClick={() => patch(leg.key, (l) => ({ ...l, done: false }))}
                  >
                    Editar
                  </Button>
                  <Button type="button" variant="ghost" onClick={() => removeLeg(leg.key)}>
                    Quitar
                  </Button>
                </div>
              </section>
            );
          }
          return (
            <section
              key={leg.key}
              aria-label={`Selección ${i + 1}`}
              data-testid={`seleccion-${i + 1}`}
              className="space-y-4 rounded-card border border-edge bg-ink-raised p-4 sm:p-5"
            >
              <div className="flex items-center justify-between gap-3">
                <h2 className="text-base font-bold text-white">Selección {i + 1}</h2>
                {legs.length > MIN_LEGS ? (
                  <Button type="button" variant="ghost" onClick={() => removeLeg(leg.key)}>
                    Quitar
                  </Button>
                ) : null}
              </div>

              {picking ? (
                <>
                  <EventPicker
                    selected={draft.event}
                    onSelect={(event) => {
                      patch(leg.key, (l) => ({ ...l, draft: withEvent(l.draft, event), changing: false }));
                      touched(leg.key);
                    }}
                  />
                  {draft.event ? (
                    <Button
                      type="button"
                      variant="ghost"
                      onClick={() => patch(leg.key, (l) => ({ ...l, changing: false }))}
                    >
                      Cancelar
                    </Button>
                  ) : null}
                </>
              ) : (
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <p className="text-sm font-bold text-white">
                    {draft.event?.home} vs. {draft.event?.away}
                  </p>
                  <Button
                    type="button"
                    variant="ghost"
                    onClick={() => patch(leg.key, (l) => ({ ...l, changing: true }))}
                  >
                    Cambiar partido
                  </Button>
                </div>
              )}

              {draft.event && draft.marketKey ? (
                <>
                  <p className="text-sm text-muted">{LEG_HINT}</p>
                  <LegFields
                    value={draft}
                    onChange={(update) => patch(leg.key, (l) => ({ ...l, draft: update(l.draft) }))}
                    onEdit={() => touched(leg.key)}
                  />
                </>
              ) : null}

              {legErrors[leg.key] ? <ErrorBox message={legErrors[leg.key]} /> : null}
              {draft.event && !picking ? (
                <Button type="button" variant="ghost" onClick={() => finishLeg(leg)}>
                  Listo
                </Button>
              ) : null}
            </section>
          );
        })}

        {error ? <ErrorBox message={error} /> : null}
        <div className="flex flex-wrap gap-2">
          {legs.length < MAX_LEGS ? (
            <Button type="button" variant="ghost" onClick={addLeg}>
              Agregar selección
            </Button>
          ) : null}
          <Button type="submit" disabled={pending}>
            {pending ? "Analizando…" : "Analizar la combinada"}
          </Button>
        </div>
      </form>

      {result ? (
        <div ref={resultRef} className="scroll-mt-4">
          <ParlayCard key={result.id} result={result} bankroll={bankroll} onRegistered={onRegistered} />
        </div>
      ) : null}
    </div>
  );
}

/** La selección escrita, con su nombre completo y su cuota. */
function summary(draft: LegDraft, event: SportsEventItem): string {
  const option = optionLabel(
    {
      market_key: draft.marketKey,
      selection: draft.selection,
      period: draft.period,
      set_number: draft.period === "set" ? draft.setNumber : null,
      line: marketNeedsLine(draft.marketKey) ? Number(parseLine(draft.line)) : null,
      player_name: draft.playerName || null,
    },
    event,
  );
  return `${option} · Cuota ${formatOdds(Number(parseOdds(draft.odds)))}`;
}
