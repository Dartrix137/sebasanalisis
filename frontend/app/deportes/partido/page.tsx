"use client";

/**
 * Analizar un partido (modo 2): el usuario elige el partido y el servidor
 * revisa los mercados disponibles con las cuotas de las casas
 * (`GET /sports/events/{id}/analysis`). Se destaca la mejor; si ninguna se
 * recomienda, se avisa y la mejor evaluada va como "Opción evaluada". Debajo,
 * cerradas y agrupadas por tema, las demás (`ReviewedOptions`).
 *
 * Sin cuotas dice "Pendiente de cuotas"; con cuotas vencidas o sin estadísticas,
 * "Pendiente de análisis". Mientras tanto se vuelve a consultar solo.
 *
 * Con un partido de fútbol en juego se vuelve a consultar solo, mientras la
 * pestaña esté a la vista. Si la página se abrió antes, consulta al empezar el
 * partido y pasa a en vivo. Si el usuario abre el formulario de registro, su
 * opción queda fija (`held`): un gol retira la recomendación, pero no el
 * formulario de una apuesta que ya hizo en su casa.
 */

import { useCallback, useEffect, useState, type ReactNode } from "react";

import { AccessGate } from "@/components/AccessGate";
import { AnalysisCard, NO_OPTION } from "@/components/deportes/AnalysisCard";
import { BetForm } from "@/components/deportes/BetForm";
import { EventPicker } from "@/components/deportes/EventPicker";
import { ALL_ODDS, ReviewedOptions, type OddsFilter } from "@/components/deportes/ReviewedOptions";
import { Fold } from "@/components/deportes/Fold";
import { SportsShell } from "@/components/deportes/SportsShell";
import { ErrorBox } from "@/components/ui";
import { ApiError, sportsApi } from "@/lib/api-client";
import {
  formatDateTime,
  formatPercent,
  optionLabel,
  marketGroupLabel,
  HIT_LABEL,
} from "@/lib/sports";
import { useSession } from "@/lib/session";
import type {
  SportsAnalysisResponse,
  SportsBankrollResponse,
  SportsEvaluationItem,
  SportsEventItem,
} from "@/lib/types/sports";

export default function PartidoPage() {
  return (
    <AccessGate>
      <SportsShell
        title="Analizar un partido"
        intro="Elige el partido: se revisan sus mercados disponibles con las cuotas de las casas. No hace falta elegir un mercado. Si es de fútbol y ya empezó, se revisan los goles en vivo."
      >
        <Partido />
      </SportsShell>
    </AccessGate>
  );
}

/** La opción en vivo que el usuario está registrando. */
interface Held {
  id: string;
  option: SportsEvaluationItem;
  registered: boolean;
}

function Partido() {
  const { withToken } = useSession();
  const [event, setEvent] = useState<SportsEventItem | null>(null);
  const [analysis, setAnalysis] = useState<SportsAnalysisResponse | null>(null);
  const [receivedAt, setReceivedAt] = useState(0);
  const [held, setHeld] = useState<Held | null>(null);
  const [bankroll, setBankroll] = useState<SportsBankrollResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [filter, setFilter] = useState<OddsFilter>(ALL_ODDS);

  const loadBankroll = useCallback(() => {
    withToken((t) => sportsApi.bankroll(t))
      .then(setBankroll)
      .catch(() => setBankroll(null));
  }, [withToken]);

  useEffect(loadBankroll, [loadBankroll]);

  useEffect(() => {
    if (!event) return;
    let vigente = true;
    let timer: ReturnType<typeof setTimeout> | undefined;
    /** Cuándo toca la próxima consulta; null si no hace falta otra. */
    let proxima: number | null = null;
    setAnalysis(null);
    setError(null);
    setHeld(null);

    function programar(segundos: number) {
      clearTimeout(timer);
      proxima = Date.now() + segundos * 1000;
      timer = setTimeout(consultar, segundos * 1000);
    }

    function consultar() {
      if (!event || document.hidden) return; // Al volver a la pestaña se consulta (`alVolver`).
      withToken((t) => sportsApi.analysis(t, event.id))
        .then((r) => {
          if (!vigente) return;
          setReceivedAt(Date.now());
          setAnalysis(r);
          setError(null);
          const espera = segundosHastaLaProxima(r);
          if (espera === null) proxima = null;
          else programar(espera);
        })
        .catch((e) => {
          if (!vigente) return;
          // En vivo, un fallo suelto no borra la tarjeta: su lectura envejece y se retira sola.
          if (proxima !== null) programar(REINTENTO_SEGUNDOS);
          else setError(e instanceof ApiError ? e.message : "No se pudo analizar el partido");
        });
    }

    function alVolver() {
      if (proxima !== null && Date.now() >= proxima && !document.hidden) consultar();
    }

    consultar();
    document.addEventListener("visibilitychange", alVolver);
    return () => {
      vigente = false;
      clearTimeout(timer);
      document.removeEventListener("visibilitychange", alVolver);
    };
  }, [withToken, event]);

  const destacada = analysis?.best ?? analysis?.closest ?? null;

  return (
    <div className="space-y-6">
      <EventPicker selected={event} onSelect={setEvent} collapse />
      {error ? <ErrorBox message={error} /> : null}
      {event && !analysis && !error ? <p className="text-sm text-muted">Analizando…</p> : null}
      {analysis ? (
        <AnalysisCard
          key={analysis.event.id}
          event={analysis.event}
          evaluation={analysis.best ?? analysis.closest}
          oddsSource="market"
          oddsCapturedAt={analysis.odds_captured_at}
          bankroll={bankroll}
          pending={pendiente(analysis)}
          noBetText={analysis.best ? undefined : sinRecomendacion(analysis)}
          live={analysis.live}
          receivedAt={receivedAt}
        >
          {analysis.live ? (
            <RegistrosEnVivo
              analysis={analysis}
              held={held}
              onHold={setHeld}
              bankroll={bankroll}
              onRegistered={loadBankroll}
            />
          ) : destacada ? (
            <BetForm
              event={analysis.event}
              option={destacada}
              analyzedOdds={destacada.odds}
              bankroll={bankroll}
              onRegistered={loadBankroll}
            />
          ) : null}
          <Preliminar analysis={analysis} />
          {pendiente(analysis) ? null : (
            <ReviewedOptions
              analysis={analysis}
              filter={filter}
              onFilter={setFilter}
              bankroll={bankroll}
              onRegistered={loadBankroll}
            />
          )}
        </AnalysisCard>
      ) : null}
    </div>
  );
}

/** Si falla una consulta en vivo, cuánto esperar para la siguiente. */
const REINTENTO_SEGUNDOS = 15;

/** Cuando la lectura cumpla su plazo: pedirla antes devolvería la misma. */
function proximaLectura(refresh: number, age: number | null): number {
  return Math.max(refresh - (age ?? 0), Math.min(5, refresh));
}

/** Lo que puede durar un partido de fútbol: la misma ventana del servidor (`core/sports_live.WINDOW`). */
const VENTANA_EN_VIVO_MS = 3 * 3600_000;

/** Cada cuánto se vuelve a mirar si ya llegaron las cuotas o las estadísticas: la ingesta corre cada 15 minutos. */
const PENDIENTE_SEGUNDOS = 180;

/**
 * Cuándo volver a consultar: mientras falten datos; y en el fútbol, al empezar y
 * mientras se juega. Null si ya no hace falta.
 */
function segundosHastaLaProxima({ event, live, data_status }: SportsAnalysisResponse): number | null {
  if (live) {
    // Tarde en el partido ya no cambia nada.
    if (live.status === "closed" && live.phase !== null) return null;
    return proximaLectura(live.refresh_seconds, live.age_seconds);
  }
  if (event.status !== "scheduled") return null;
  const falta = new Date(event.starts_at).getTime() - Date.now();
  const pendiente = data_status !== null && data_status !== "ready";
  if (falta > 0 && pendiente) return Math.min(PENDIENTE_SEGUNDOS, falta / 1000 + 1);
  if (event.sport !== "football") return null;
  if (falta > 0) return falta / 1000 + 1;
  // Ya empezó según este reloj y no según el del servidor: en un momento coinciden.
  return falta > -VENTANA_EN_VIVO_MS ? REINTENTO_SEGUNDOS : null;
}

/**
 * Registrar en vivo: la opción que se está registrando queda aunque la
 * recomendación cambie, y la nueva se ofrece cuando la anterior ya se guardó.
 */
function RegistrosEnVivo({
  analysis,
  held,
  onHold,
  bankroll,
  onRegistered,
}: {
  analysis: SportsAnalysisResponse;
  held: Held | null;
  onHold: (held: Held) => void;
  bankroll: SportsBankrollResponse | null;
  onRegistered: () => void;
}) {
  const actual: Held | null =
    analysis.best && analysis.recommendation_id
      ? { id: analysis.recommendation_id, option: analysis.best, registered: false }
      : null;
  const items: Held[] = [];
  if (held) items.push(held);
  if (actual && (!held || (held.registered && held.id !== actual.id))) items.push(actual);

  return items.map((item): ReactNode => {
    const cambio = held === item && !item.registered && actual?.id !== item.id;
    return (
      <div key={item.id} className="mb-3 space-y-2">
        {cambio ? (
          <p className="text-sm text-white">
            La recomendación ya cambió. Registra esta apuesta solo si la hiciste en tu casa:{" "}
            <span className="font-bold">{optionLabel(item.option, analysis.event)}</span>.
          </p>
        ) : null}
        <BetForm
          event={analysis.event}
          option={item.option}
          analyzedOdds={item.option.odds}
          recommendationId={item.id}
          bankroll={bankroll}
          onOpen={() => onHold(item)}
          onRegistered={() => {
            onHold({ ...item, registered: true });
            onRegistered();
          }}
        />
      </div>
    );
  });
}

/** Qué falta para evaluar el partido; undefined si ya se puede (o si ya no está por jugar). */
function pendiente(a: SportsAnalysisResponse): { title: string; text: string } | undefined {
  if (a.live) return undefined;
  const sola = "Esta pantalla se actualiza sola.";
  const consulta = a.odds_checked_at
    ? ` Última consulta de cuotas: ${formatDateTime(a.odds_checked_at)} (hora de Colombia).`
    : "";
  if (a.data_status === "stale_odds" && a.odds_stale_since) {
    return {
      title: "Pendiente de análisis",
      text: `Las cuotas de este partido no se actualizan desde el ${formatDateTime(a.odds_stale_since)} (hora de Colombia), y con cuotas vencidas no se evalúa nada. ${sola} Si tienes la cuota de tu casa, evalúala en "Analizar mi apuesta".`,
    };
  }
  if (a.data_status === "pending_odds") {
    const estado =
      a.preliminary.length > 0
        ? "Ya hay estadísticas. El análisis completo se mostrará cuando lleguen las cuotas."
        : "Todavía no hay cuotas de este partido. Se consultan a medida que se acerca la hora de inicio.";
    return { title: "Pendiente de cuotas", text: `${estado} ${sola}${consulta}` };
  }
  if (a.data_status === "pending_stats") {
    return {
      title: "Pendiente de análisis",
      text: `Hay cuotas, pero todavía no hay estadísticas suficientes de estos equipos o jugadores para evaluarlas. ${sola}${consulta}`,
    };
  }
  return undefined;
}

/** Por qué no hay ninguna opción que mostrar; con una evaluada, el motivo es el suyo. */
function sinRecomendacion(a: SportsAnalysisResponse): string | undefined {
  if (a.closest) return undefined;
  if (a.evaluations.length === 0) {
    return "Este partido no tiene cuotas de los mercados disponibles: no hay nada que evaluar.";
  }
  if (a.evaluations.every((e) => e.missing.length > 0)) {
    return "Información insuficiente para evaluar los mercados de este partido.";
  }
  return NO_OPTION;
}

/** Sin cuotas vigentes: la estimación de cada mercado, plegada. Sin nivel, sin cuota mínima y sin "Apostar". */
function Preliminar({ analysis }: { analysis: SportsAnalysisResponse }) {
  if (analysis.preliminary.length === 0) return null;
  const event = analysis.event;
  const markets = new Map<string, SportsAnalysisResponse["preliminary"]>();
  for (const p of analysis.preliminary) {
    const label = marketGroupLabel(p, event.sport);
    markets.set(label, [...(markets.get(label) ?? []), p]);
  }
  return (
    <Fold title="Análisis preliminar">
      <section aria-label="Análisis preliminar">
        <p className="text-xs leading-relaxed text-muted">
          {HIT_LABEL}, calculada con resultados anteriores y sin comparar con una cuota. No es una recomendación ni
          asegura el resultado: puede cambiar cuando lleguen las cuotas.
        </p>
        {[...markets].map(([label, options]) => (
          <div key={label} className="mt-3 border-t border-edge pt-2.5">
            <h4 className="text-xs text-muted">{label}</h4>
            <ul className="mt-1 space-y-1 text-sm">
              {options.map((p) => (
                <li key={`${p.line}-${p.selection}`} className="flex items-baseline justify-between gap-3">
                  <span className="min-w-0 font-bold text-white">{optionLabel(p, event)}</span>
                  <span className="shrink-0 tabular-nums text-white">{formatPercent(p.model_probability)}</span>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </section>
    </Fold>
  );
}
