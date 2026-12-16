"use client";

/**
 * Armar una combinada: de 2 a 6 selecciones, cada una con su partido, su
 * mercado y la cuota de la casa del usuario. Se analiza con
 * `POST /sports/parlays/evaluate`; un error que trae `detail.leg` se pinta en
 * esa selección y se quita al editarla.
 */

import { useState } from "react";

import { EventPicker } from "@/components/deportes/EventPicker";
import {
  EMPTY_LEG,
  LegFields,
  buildLegRequest,
  withEvent,
  type LegDraft,
} from "@/components/deportes/LegFields";
import { ParlayCard } from "@/components/deportes/ParlayCard";
import { Button, ErrorBox } from "@/components/ui";
import { ApiError, sportsApi } from "@/lib/api-client";
import { useSession } from "@/lib/session";
import type {
  SportsBankrollResponse,
  SportsEvaluateRequest,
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
}

export function ParlayBuilder({
  bankroll,
  onRegistered,
}: {
  bankroll: SportsBankrollResponse | null;
  onRegistered: (parlay: SportsParlayItem) => void;
}) {
  const { withToken } = useSession();
  const [legs, setLegs] = useState<Leg[]>([
    { key: 1, draft: EMPTY_LEG, changing: false },
    { key: 2, draft: EMPTY_LEG, changing: false },
  ]);
  const [nextKey, setNextKey] = useState(3);
  /** El error de cada selección, por su `key`. */
  const [legErrors, setLegErrors] = useState<Record<number, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);
  const [result, setResult] = useState<SportsParlayEvaluationResponse | null>(null);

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
    setLegs((ls) => [...ls, { key: nextKey, draft: EMPTY_LEG, changing: false }]);
    setNextKey((k) => k + 1);
    setResult(null);
    setError(null);
  }

  function removeLeg(key: number) {
    setLegs((ls) => ls.filter((l) => l.key !== key));
    setLegErrors({});
    setResult(null);
    setError(null);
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
      setResult(await withToken((t) => sportsApi.evaluateParlay(t, { legs: requests })));
    } catch (err) {
      if (err instanceof ApiError) {
        const index = (err.detail as { leg?: unknown } | undefined)?.leg;
        const target = typeof index === "number" ? legs[index] : undefined;
        if (target) {
          setLegErrors({ [target.key]: err.message });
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
                    selectedId={draft.event?.id ?? null}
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
                <LegFields
                  value={draft}
                  onChange={(update) => patch(leg.key, (l) => ({ ...l, draft: update(l.draft) }))}
                  onEdit={() => touched(leg.key)}
                />
              ) : null}

              {legErrors[leg.key] ? <ErrorBox message={legErrors[leg.key]} /> : null}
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
        <ParlayCard key={result.id} result={result} bankroll={bankroll} onRegistered={onRegistered} />
      ) : null}
    </div>
  );
}
