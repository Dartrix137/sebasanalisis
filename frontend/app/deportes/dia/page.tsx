"use client";

/**
 * Recomendaciones del día (modo 1; D5: así se llama en pantalla). Una sola por
 * deporte, o ninguna: la primera consulta del día la publica y la congela, y
 * las siguientes la leen (`GET /sports/daily`). Se muestra lo que se revisó y
 * la hora de las cuotas. Nunca "picks", "fijas" ni "tipster".
 */

import { useCallback, useEffect, useState } from "react";

import { AccessGate } from "@/components/AccessGate";
import { AnalysisCard } from "@/components/deportes/AnalysisCard";
import { BetForm } from "@/components/deportes/BetForm";
import { SportTabs, SportsShell } from "@/components/deportes/SportsShell";
import { Card, ErrorBox } from "@/components/ui";
import { ApiError, sportsApi } from "@/lib/api-client";
import { SPORTS, SPORTS_DISCLAIMER, TIME_NOTE, formatTime, sportLabel, type Sport } from "@/lib/sports";
import { useSession } from "@/lib/session";
import type { SportsBankrollResponse, SportsDailyResponse } from "@/lib/types/sports";

export default function DiaPage() {
  return (
    <AccessGate>
      <SportsShell
        title="Recomendaciones del día"
        intro="Se revisan los partidos del día de las ligas disponibles. Si ninguna opción llega a su cuota mínima, no se publica nada."
      >
        <Dia />
      </SportsShell>
    </AccessGate>
  );
}

function Dia() {
  const { withToken } = useSession();
  const [sport, setSport] = useState<Sport>("football");
  const [daily, setDaily] = useState<SportsDailyResponse | null>(null);
  const [bankroll, setBankroll] = useState<SportsBankrollResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [preparando, setPreparando] = useState(false);

  const loadBankroll = useCallback(() => {
    withToken((t) => sportsApi.bankroll(t))
      .then(setBankroll)
      .catch(() => setBankroll(null));
  }, [withToken]);

  useEffect(loadBankroll, [loadBankroll]);

  useEffect(() => {
    let vigente = true;
    let reintento: ReturnType<typeof setTimeout> | undefined;
    function cargar() {
      withToken((t) => sportsApi.daily(t, sport))
        .then((r) => {
          if (!vigente) return;
          setPreparando(false);
          setDaily(r);
        })
        .catch((e) => {
          if (!vigente) return;
          // Otra consulta la está publicando en este momento: se espera y se reintenta.
          if (e instanceof ApiError && e.code === "daily_in_progress") {
            setPreparando(true);
            reintento = setTimeout(cargar, 5000);
            return;
          }
          setError(e instanceof ApiError ? e.message : "No se pudo cargar la recomendación del día");
        });
    }
    setDaily(null);
    setError(null);
    cargar();
    return () => {
      vigente = false;
      if (reintento) clearTimeout(reintento);
    };
  }, [withToken, sport]);

  const rec = daily?.recommendation ?? null;

  return (
    <div className="space-y-5">
      <SportTabs label="Deporte" options={SPORTS} value={sport} onChange={setSport} />
      {error ? <ErrorBox message={error} /> : null}
      {preparando ? (
        <p className="text-sm text-muted">La recomendación del día se está preparando…</p>
      ) : null}
      {daily === null && !error && !preparando ? <p className="text-sm text-muted">Cargando…</p> : null}

      {daily && rec ? (
        <AnalysisCard
          event={rec.event}
          evaluation={rec.evaluation}
          oddsSource="market"
          oddsCapturedAt={daily.odds_captured_at}
          bankroll={bankroll}
        >
          <BetForm
            event={rec.event}
            option={rec.evaluation}
            analyzedOdds={rec.evaluation.odds}
            recommendationId={rec.id}
            bankroll={bankroll}
            onRegistered={loadBankroll}
          />
        </AnalysisCard>
      ) : null}

      {daily && !rec ? (
        <Card>
          <p className="text-2xl font-bold text-white">No apostar</p>
          <p className="mt-2 text-sm text-white">
            Hoy no hay una recomendación de {sportLabel(sport).toLowerCase()}.
          </p>
          <p className="mt-1 text-sm text-muted">
            {daily.events_reviewed > 0
              ? "Ninguna opción de los partidos revisados llega a su cuota mínima."
              : "No hay partidos pendientes con cuotas en las ligas disponibles."}
          </p>
          <p className="mt-5 border-t border-edge pt-3 text-xs leading-relaxed text-muted">
            {SPORTS_DISCLAIMER}
          </p>
        </Card>
      ) : null}

      {daily ? (
        <dl className="grid gap-2 text-sm sm:grid-cols-2" aria-label="Alcance de la revisión">
          <Alcance label="Día">{daily.day}</Alcance>
          <Alcance label="Partidos revisados">{daily.events_reviewed}</Alcance>
          <Alcance label="Mercados revisados">{daily.markets_reviewed}</Alcance>
          <Alcance label="Cuotas actualizadas">
            {daily.odds_captured_at ? `a las ${formatTime(daily.odds_captured_at)}` : "sin cuotas"}
          </Alcance>
          {daily.published_at ? (
            <Alcance label="Publicada">a las {formatTime(daily.published_at)}</Alcance>
          ) : null}
        </dl>
      ) : null}
      {daily ? <p className="text-xs text-muted">{TIME_NOTE}</p> : null}
    </div>
  );
}

function Alcance({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="rounded-lg border border-edge bg-ink-sunken px-3.5 py-2.5">
      <dt className="text-xs text-muted">{label}</dt>
      <dd className="font-bold text-white">{children}</dd>
    </div>
  );
}
