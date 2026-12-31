"use client";

/**
 * Analizar mi apuesta (modo 3): el usuario elige el partido y escribe su
 * apuesta (mercado, tramo, opción, línea y la cuota de su casa). El servidor
 * comprueba que el mercado sea compatible con el partido y la evalúa con esa
 * línea y esa cuota, sin cambiarlas (`POST /sports/evaluate`). Si no es
 * compatible, responde con el motivo y aquí se muestra tal cual.
 *
 * En los mercados de jugador de la NBA se elige además el jugador, de la lista
 * del partido (`GET /sports/events/{id}/players`).
 *
 * "Combinada" arma de 2 a 6 selecciones (`ParlayBuilder`).
 *
 * Desde "Analizar un partido" llega con ese partido ya elegido (`?partido=<id>`).
 */

import { useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useState } from "react";

import { AccessGate } from "@/components/AccessGate";
import { AnalysisCard } from "@/components/deportes/AnalysisCard";
import { BetForm } from "@/components/deportes/BetForm";
import { EventPicker } from "@/components/deportes/EventPicker";
import { EMPTY_LEG, LEG_HINT, LegFields, buildLegRequest, withEvent, type LegDraft } from "@/components/deportes/LegFields";
import { ParlayBuilder } from "@/components/deportes/ParlayBuilder";
import { SportTabs, SportsShell } from "@/components/deportes/SportsShell";
import { Button, ErrorBox } from "@/components/ui";
import { ApiError, sportsApi } from "@/lib/api-client";
import { useSession } from "@/lib/session";
import { useScrollTo } from "@/lib/use-scroll-to";
import type { SportsBankrollResponse, SportsEvaluationResponse, SportsEventItem } from "@/lib/types/sports";

export default function MiApuestaPage() {
  return (
    <AccessGate>
      <SportsShell
        title="Analizar mi apuesta"
        gold
      >
        {/* useSearchParams necesita un límite de Suspense para el build estático. */}
        <Suspense fallback={null}>
          <MiApuesta />
        </Suspense>
      </SportsShell>
    </AccessGate>
  );
}

type Kind = "single" | "parlay";

const KINDS: { value: Kind; label: string }[] = [
  { value: "single", label: "Sencilla" },
  { value: "parlay", label: "Combinada" },
];

/** Se lee al llegar la respuesta, nunca al pintar. */
function currentTime(): number {
  return Date.now();
}

function MiApuesta() {
  const { withToken } = useSession();
  const [kind, setKind] = useState<Kind>("single");
  const [bankroll, setBankroll] = useState<SportsBankrollResponse | null>(null);

  const loadBankroll = useCallback(() => {
    withToken((t) => sportsApi.bankroll(t))
      .then(setBankroll)
      .catch(() => setBankroll(null));
  }, [withToken]);

  useEffect(loadBankroll, [loadBankroll]);

  const partido = useSearchParams().get("partido");
  /** El partido con el que se llegó; `undefined` mientras carga y null si no hay. */
  const [initial, setInitial] = useState<SportsEventItem | null | undefined>(partido ? undefined : null);
  useEffect(() => {
    if (!partido) return;
    withToken((t) => sportsApi.event(t, partido))
      .then(setInitial)
      // Sin él se elige a mano, como siempre.
      .catch(() => setInitial(null));
  }, [withToken, partido]);

  return (
    <div className="space-y-6">
      <SportTabs label="Tipo de apuesta" options={KINDS} value={kind} onChange={setKind} />
      {initial === undefined ? (
        <p className="text-sm text-muted">Cargando…</p>
      ) : kind === "single" ? (
        <Sencilla initial={initial} bankroll={bankroll} loadBankroll={loadBankroll} />
      ) : (
        // Una combinada es solo de partidos sin empezar.
        <ParlayBuilder
          initial={initial?.status === "scheduled" ? initial : null}
          bankroll={bankroll}
          onRegistered={loadBankroll}
        />
      )}
    </div>
  );
}

function Sencilla({
  initial,
  bankroll,
  loadBankroll,
}: {
  initial: SportsEventItem | null;
  bankroll: SportsBankrollResponse | null;
  loadBankroll: () => void;
}) {
  const { withToken } = useSession();
  const [draft, setDraft] = useState<LegDraft>(() => (initial ? withEvent(EMPTY_LEG, initial) : EMPTY_LEG));
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<SportsEvaluationResponse | null>(null);
  /** Cuándo llegó el resultado, para contar la edad de una evaluación en vivo. */
  const [receivedAt, setReceivedAt] = useState(0);

  const resultRef = useScrollTo(result?.id);

  const { event } = draft;

  async function evaluar(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setResult(null);
    const built = buildLegRequest(draft);
    if (built.request === null) {
      setError(built.error);
      return;
    }
    const request = built.request;
    setPending(true);
    try {
      const r = await withToken((t) => sportsApi.evaluate(t, request));
      setReceivedAt(currentTime());
      setResult(r);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "No se pudo evaluar la apuesta");
    } finally {
      setPending(false);
    }
  }

  return (
    <div className="space-y-6">
      <EventPicker
        selected={event}
        collapse
        allowLive
        onSelect={(e) => {
          setDraft((d) => withEvent(d, e));
          setResult(null);
          setError(null);
        }}
      />

      {event && draft.marketKey ? (
        <form onSubmit={evaluar} className="space-y-4 rounded-card border border-edge bg-ink-raised p-4 sm:p-5">
          <p className="text-sm font-bold text-white">
            Tu apuesta en {event.home} vs. {event.away}
          </p>
          <p className="text-sm text-muted">{LEG_HINT}</p>
          <LegFields
            value={draft}
            onChange={(update) => setDraft(update)}
            onEdit={(field) => {
              // Cambiar el mercado deja sin efecto lo evaluado; la línea y la cuota no.
              if (field === "marketKey") {
                setResult(null);
                setError(null);
              }
            }}
          />
          {error ? <ErrorBox message={error} /> : null}
          <Button type="submit" disabled={pending}>
            {pending ? "Evaluando…" : "Evaluar mi apuesta"}
          </Button>
        </form>
      ) : null}

      {result ? (
        <div ref={resultRef} className="scroll-mt-4">
          <AnalysisCard
            key={result.id}
            event={result.event}
            evaluation={result.evaluation}
            oddsSource="user"
            headline="Evaluación de tu apuesta"
            bankroll={bankroll}
            live={result.live}
            receivedAt={receivedAt}
          >
            <BetForm
              event={result.event}
              option={result.evaluation}
              analyzedOdds={result.evaluation.odds}
              recommendationId={result.id}
              bankroll={bankroll}
              onRegistered={loadBankroll}
              allowSimulated={result.live === null}
            />
          </AnalysisCard>
        </div>
      ) : null}
    </div>
  );
}
