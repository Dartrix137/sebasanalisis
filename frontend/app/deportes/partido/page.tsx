"use client";

/**
 * Analizar un partido (modo 2): el usuario elige el partido y el servidor
 * revisa los mercados disponibles con las cuotas de las casas
 * (`GET /sports/events/{id}/analysis`). Se destaca el mejor, o "No apostar
 * este partido" si ninguna opción llega a su cuota mínima. Debajo, plegadas,
 * las opciones revisadas, cada una con sus dos probabilidades juntas.
 */

import { useCallback, useEffect, useState } from "react";

import { AccessGate } from "@/components/AccessGate";
import { AnalysisCard } from "@/components/deportes/AnalysisCard";
import { BetForm } from "@/components/deportes/BetForm";
import { EventPicker } from "@/components/deportes/EventPicker";
import { SportsShell } from "@/components/deportes/SportsShell";
import { ErrorBox } from "@/components/ui";
import { ApiError, sportsApi } from "@/lib/api-client";
import {
  formatOdds,
  formatPercent,
  missingLabel,
  optionLabel,
  overMaxOdds,
  periodLabel,
  marketLabel,
} from "@/lib/sports";
import { useSession } from "@/lib/session";
import type {
  SportsAnalysisResponse,
  SportsBankrollResponse,
  SportsEventItem,
} from "@/lib/types/sports";

export default function PartidoPage() {
  return (
    <AccessGate>
      <SportsShell
        title="Analizar un partido"
        intro="Elige el partido: se revisan sus mercados disponibles con las cuotas de las casas. No hace falta elegir un mercado."
      >
        <Partido />
      </SportsShell>
    </AccessGate>
  );
}

function Partido() {
  const { withToken } = useSession();
  const [event, setEvent] = useState<SportsEventItem | null>(null);
  const [analysis, setAnalysis] = useState<SportsAnalysisResponse | null>(null);
  const [bankroll, setBankroll] = useState<SportsBankrollResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadBankroll = useCallback(() => {
    withToken((t) => sportsApi.bankroll(t))
      .then(setBankroll)
      .catch(() => setBankroll(null));
  }, [withToken]);

  useEffect(loadBankroll, [loadBankroll]);

  useEffect(() => {
    if (!event) return;
    let vigente = true;
    setAnalysis(null);
    setError(null);
    withToken((t) => sportsApi.analysis(t, event.id))
      .then((r) => {
        if (vigente) setAnalysis(r);
      })
      .catch((e) => {
        if (vigente) setError(e instanceof ApiError ? e.message : "No se pudo analizar el partido");
      });
    return () => {
      vigente = false;
    };
  }, [withToken, event]);

  return (
    <div className="space-y-6">
      <EventPicker selectedId={event?.id ?? null} onSelect={setEvent} />
      {error ? <ErrorBox message={error} /> : null}
      {event && !analysis && !error ? <p className="text-sm text-muted">Analizando…</p> : null}
      {analysis ? (
        <AnalysisCard
          key={analysis.event.id}
          event={analysis.event}
          evaluation={analysis.best}
          oddsSource="market"
          oddsCapturedAt={analysis.odds_captured_at}
          bankroll={bankroll}
          noBetText={analysis.best ? undefined : sinRecomendacion(analysis)}
        >
          {analysis.best ? (
            <BetForm
              event={analysis.event}
              option={analysis.best}
              analyzedOdds={analysis.best.odds}
              bankroll={bankroll}
              onRegistered={loadBankroll}
            />
          ) : null}
          <Revisadas analysis={analysis} />
        </AnalysisCard>
      ) : null}
    </div>
  );
}

function sinRecomendacion(a: SportsAnalysisResponse): string {
  if (a.evaluations.length === 0) {
    return "Este partido no tiene cuotas de los mercados disponibles: no hay nada que evaluar.";
  }
  if (a.evaluations.every((e) => e.missing.length > 0)) {
    return "Información insuficiente para evaluar los mercados de este partido.";
  }
  if (a.evaluations.some(overMaxOdds)) {
    return "Ninguna opción llega a su cuota mínima sin pasar de la cuota máxima que se recomienda.";
  }
  return "Ninguna opción llega a su cuota mínima.";
}

function Revisadas({ analysis }: { analysis: SportsAnalysisResponse }) {
  if (analysis.evaluations.length === 0) return null;
  const event = analysis.event;
  return (
    <details className="mt-4 rounded-lg border border-edge bg-ink-sunken px-3.5 py-3">
      <summary className="cursor-pointer text-sm font-bold text-white">
        Opciones revisadas ({analysis.evaluations.length} en {analysis.markets_reviewed}{" "}
        {analysis.markets_reviewed === 1 ? "mercado" : "mercados"})
      </summary>
      <ul className="mt-3 space-y-2 text-sm">
        {analysis.evaluations.map((e) => (
          <li
            key={`${e.market_key}-${e.period}-${e.set_number}-${e.line}-${e.selection}`}
            className="border-t border-edge pt-2"
          >
            <p className="font-bold text-white">{optionLabel(e, event)}</p>
            <p className="text-xs text-muted">
              {marketLabel(e.market_key)} · {periodLabel(e.period, event.sport, e.set_number)}
            </p>
            {e.missing.length > 0 ? (
              <p className="text-xs text-muted">Falta: {e.missing.map(missingLabel).join("; ")}.</p>
            ) : (
              <p className="text-xs text-muted">
                {e.model_probability !== null && e.market_probability !== null
                  ? `Estimación ${formatPercent(e.model_probability)} · la cuota implica ${formatPercent(e.market_probability)}`
                  : ""}
                {e.odds !== null ? ` · cuota ${formatOdds(e.odds)}` : ""}
                {e.min_odds !== null ? ` · mínima ${formatOdds(e.min_odds)}` : ""}
                {overMaxOdds(e) ? " · pasa de la cuota máxima" : ""}
              </p>
            )}
          </li>
        ))}
      </ul>
    </details>
  );
}
