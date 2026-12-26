"use client";

/**
 * Recomendaciones del día (modo 1; D5: así se llama en pantalla). Una sola por
 * deporte, o ninguna. La publica el servidor a una hora fija y queda congelada;
 * antes de esa hora se dice a qué hora sale (`GET /sports/daily`). "Todos" muestra la mejor de
 * las de cada deporte, elegida con la misma regla (`GET /sports/daily/overall`).
 * Si ninguna opción se recomienda, se muestra la primera de las revisadas como
 * "Opción evaluada". Se muestra lo que se revisó y la hora de las cuotas. Nunca "picks", "fijas"
 * ni "tipster".
 */

import { useCallback, useEffect, useState } from "react";

import { AccessGate } from "@/components/AccessGate";
import { AnalysisCard } from "@/components/deportes/AnalysisCard";
import { BetForm } from "@/components/deportes/BetForm";
import { SportTabs, SportsShell } from "@/components/deportes/SportsShell";
import { Card, ErrorBox } from "@/components/ui";
import { ApiError, sportsApi } from "@/lib/api-client";
import { SPORTS, SPORTS_DISCLAIMER, TIME_NOTE, formatTime, levelReason, sportLabel, type Sport } from "@/lib/sports";
import { useSession } from "@/lib/session";
import type {
  SportsBankrollResponse,
  SportsDailyOverallResponse,
  SportsDailyRecommendation,
  SportsDailyResponse,
} from "@/lib/types/sports";

type Alcance = Sport | "all";

const ALCANCES: { value: Alcance; label: string }[] = [{ value: "all", label: "Todos" }, ...SPORTS];

/**
 * La del día tiene criterios propios (`core/sports_analysis.DAILY_EXCLUDED` y su cuota
 * máxima): no puede decir que ninguna opción se recomienda en los otros modos.
 */
const SIN_RECOMENDACION =
  "Ninguna opción de los partidos revisados cumple los criterios de la recomendación del día.";

/** Pasada la hora, cada cuánto se mira si ya se publicó. */
const PENDIENTE_MS = 60_000;

/** Lo que muestra la pantalla, sea de un deporte o de todos. */
type Vista = {
  day: string;
  status: SportsDailyResponse["status"];
  publishAt: string;
  /** Ya es la hora y todavía no se publica (al llegar la respuesta). */
  reviewing: boolean;
  rec: SportsDailyRecommendation | null;
  /** Sin recomendación, la mejor opción revisada. */
  evaluada: SportsDailyRecommendation | null;
  eventsReviewed: number;
  marketsReviewed: number;
  oddsCapturedAt: string | null;
  publishedAt: string | null;
};

function yaEsHora(publishAt: string): boolean {
  return Date.now() >= new Date(publishAt).getTime();
}

function deUnDeporte(d: SportsDailyResponse): Vista {
  return {
    day: d.day,
    status: d.status,
    publishAt: d.publish_at,
    reviewing: yaEsHora(d.publish_at),
    rec: d.recommendation,
    evaluada: d.evaluated,
    eventsReviewed: d.events_reviewed,
    marketsReviewed: d.markets_reviewed,
    oddsCapturedAt: d.odds_captured_at,
    publishedAt: d.published_at,
  };
}

/** La general: lo revisado es la suma de los deportes; las horas, las de la elegida o la más reciente. */
function deTodos(d: SportsDailyOverallResponse): Vista {
  const elegida = d.sports.find((x) => x.sport === d.sport) ?? null;
  const horas = d.sports.map((x) => x.odds_captured_at).filter((h): h is string => h !== null).sort();
  return {
    day: d.day,
    status: d.status,
    publishAt: d.publish_at,
    reviewing: yaEsHora(d.publish_at),
    rec: d.recommendation,
    evaluada: d.evaluated,
    eventsReviewed: d.sports.reduce((n, x) => n + x.events_reviewed, 0),
    marketsReviewed: d.sports.reduce((n, x) => n + x.markets_reviewed, 0),
    oddsCapturedAt: elegida ? elegida.odds_captured_at : (horas.at(-1) ?? null),
    publishedAt: elegida ? elegida.published_at : null,
  };
}

export default function DiaPage() {
  return (
    <AccessGate>
      <SportsShell
        title="Recomendaciones del día"
        intro="Se revisan los partidos del día de las ligas disponibles. Si ninguna cumple los criterios de la recomendación del día, no se recomienda ninguna."
      >
        <Dia />
      </SportsShell>
    </AccessGate>
  );
}

function Dia() {
  const { withToken } = useSession();
  const [alcance, setAlcance] = useState<Alcance>("all");
  const [daily, setDaily] = useState<Vista | null>(null);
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
      const pedido: Promise<Vista> =
        alcance === "all"
          ? withToken((t) => sportsApi.dailyOverall(t)).then(deTodos)
          : withToken((t) => sportsApi.daily(t, alcance)).then(deUnDeporte);
      pedido
        .then((r) => {
          if (!vigente) return;
          setPreparando(false);
          setDaily(r);
          // Con la página abierta, la recomendación aparece sola al publicarse.
          if (r.status === "pending") {
            const falta = new Date(r.publishAt).getTime() - Date.now() + 1000;
            reintento = setTimeout(cargar, r.reviewing ? PENDIENTE_MS : falta);
          }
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
  }, [withToken, alcance]);

  const rec = daily?.rec ?? null;
  const mostrada = rec ?? daily?.evaluada ?? null;

  return (
    <div className="space-y-5">
      <SportTabs label="Deporte" options={ALCANCES} value={alcance} onChange={setAlcance} />
      {alcance === "all" ? (
        <p className="text-sm text-muted">
          La mejor de las recomendaciones del día de fútbol, baloncesto y tenis, elegida con la misma regla que
          dentro de cada deporte.
        </p>
      ) : null}
      {error ? <ErrorBox message={error} /> : null}
      {preparando ? (
        <p className="text-sm text-muted">La recomendación del día se está preparando…</p>
      ) : null}
      {daily === null && !error && !preparando ? <p className="text-sm text-muted">Cargando…</p> : null}

      {daily && mostrada ? (
        <AnalysisCard
          key={mostrada.id}
          event={mostrada.event}
          evaluation={mostrada.evaluation}
          oddsSource="market"
          oddsCapturedAt={daily.oddsCapturedAt}
          bankroll={bankroll}
          noBetText={rec ? undefined : `${levelReason(mostrada.evaluation)} ${SIN_RECOMENDACION}`}
        >
          <BetForm
            event={mostrada.event}
            option={mostrada.evaluation}
            analyzedOdds={mostrada.evaluation.odds}
            // Una evaluada no es la recomendación del día: su apuesta se analiza aparte.
            recommendationId={rec?.id}
            bankroll={bankroll}
            onRegistered={loadBankroll}
          />
        </AnalysisCard>
      ) : null}

      {daily?.status === "pending" ? <Pendiente vista={daily} /> : null}

      {daily && daily.status !== "pending" && !mostrada ? (
        <Card>
          <p className="text-2xl font-bold text-white">No apostar</p>
          <p className="mt-2 text-sm text-white">
            {alcance === "all"
              ? "Hoy no hay una recomendación en ningún deporte."
              : `Hoy no hay una recomendación de ${sportLabel(alcance).toLowerCase()}.`}
          </p>
          <p className="mt-1 text-sm text-muted">
            {daily.eventsReviewed > 0
              ? daily.status === "published"
                ? SIN_RECOMENDACION
                : "Los partidos revisados no tienen opciones que se puedan evaluar."
              : "No hay partidos pendientes con cuotas en las ligas disponibles."}
          </p>
          <p className="mt-5 border-t border-edge pt-3 text-xs leading-relaxed text-muted">
            {SPORTS_DISCLAIMER}
          </p>
        </Card>
      ) : null}

      {daily && daily.status !== "pending" ? (
        <dl className="grid gap-2 text-sm sm:grid-cols-2" aria-label="Alcance de la revisión">
          <Dato label="Partidos revisados">{daily.eventsReviewed}</Dato>
          <Dato label="Mercados revisados">{daily.marketsReviewed}</Dato>
          <Dato label="Cuotas actualizadas">
            {daily.oddsCapturedAt ? `a las ${formatTime(daily.oddsCapturedAt)}` : "sin cuotas"}
          </Dato>
          {daily.publishedAt ? <Dato label="Publicada">a las {formatTime(daily.publishedAt)}</Dato> : null}
        </dl>
      ) : null}
      {daily ? <p className="text-xs text-muted">{TIME_NOTE}</p> : null}
    </div>
  );
}

/** Antes de publicarse: a qué hora sale, o que ya se está revisando. */
function Pendiente({ vista }: { vista: Vista }) {
  return (
    <Card>
      <p className="text-2xl font-bold text-white">Pendiente de análisis</p>
      <p className="mt-2 text-sm text-white">
        {vista.reviewing
          ? "Se están revisando los partidos de hoy. La recomendación aparece aquí en unos minutos."
          : `La recomendación de hoy se publica a las ${formatTime(vista.publishAt)}, con las cuotas de esa hora.`}
      </p>
      <p className="mt-5 border-t border-edge pt-3 text-xs leading-relaxed text-muted">{SPORTS_DISCLAIMER}</p>
    </Card>
  );
}

function Dato({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="rounded-lg border border-edge bg-ink-sunken px-3.5 py-2.5">
      <dt className="text-xs text-muted">{label}</dt>
      <dd className="font-bold text-white">{children}</dd>
    </div>
  );
}
