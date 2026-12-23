"use client";

/**
 * Analizar un partido (modo 2): el usuario elige el partido y el servidor
 * revisa los mercados disponibles con las cuotas de las casas
 * (`GET /sports/events/{id}/analysis`). Se destaca el mejor, o "No apostar
 * este partido" si ninguna opción llega a su cuota mínima. Debajo, plegadas,
 * las opciones revisadas, cada una con sus dos probabilidades juntas.
 *
 * Con un partido de fútbol en juego se vuelve a consultar solo, mientras la
 * pestaña esté a la vista. Si la página se abrió antes, consulta al empezar el
 * partido y pasa a en vivo. Si el usuario abre el formulario de registro, su
 * opción queda fija (`held`): un gol retira la recomendación, pero no el
 * formulario de una apuesta que ya hizo en su casa.
 */

import { useCallback, useEffect, useState, type ReactNode } from "react";

import { AccessGate } from "@/components/AccessGate";
import { AnalysisCard } from "@/components/deportes/AnalysisCard";
import { BetForm } from "@/components/deportes/BetForm";
import { EventPicker } from "@/components/deportes/EventPicker";
import { SportsShell } from "@/components/deportes/SportsShell";
import { ErrorBox } from "@/components/ui";
import { ApiError, sportsApi } from "@/lib/api-client";
import {
  formatDateTime,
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
          pendingText={pendiente(analysis)}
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
          ) : analysis.best ? (
            <BetForm
              event={analysis.event}
              option={analysis.best}
              analyzedOdds={analysis.best.odds}
              bankroll={bankroll}
              onRegistered={loadBankroll}
            />
          ) : null}
          <Preliminar analysis={analysis} />
          <Revisadas analysis={analysis} />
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

/** Cuándo volver a consultar un partido de fútbol: al empezar y mientras se juega; null si ya no hace falta. */
function segundosHastaLaProxima({ event, live }: SportsAnalysisResponse): number | null {
  if (live) {
    // Tarde en el partido ya no cambia nada.
    if (live.status === "closed" && live.phase !== null) return null;
    return proximaLectura(live.refresh_seconds, live.age_seconds);
  }
  if (event.sport !== "football" || event.status !== "scheduled") return null;
  const falta = new Date(event.starts_at).getTime() - Date.now();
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
function pendiente(a: SportsAnalysisResponse): string | undefined {
  if (a.live) return undefined;
  if (a.data_status === "stale_odds" && a.odds_stale_since) {
    return `Las cuotas de este partido no se actualizan desde el ${formatDateTime(a.odds_stale_since)}: con cuotas vencidas no se evalúa nada. Si tienes la cuota de tu casa, evalúala en "Analizar mi apuesta".`;
  }
  if (a.data_status === "pending_odds") {
    const consulta = a.odds_checked_at
      ? ` Última consulta: ${formatDateTime(a.odds_checked_at)} (hora de Colombia).`
      : "";
    return `Todavía no hay cuotas de este partido. Se consultan a medida que se acerca la hora de inicio.${consulta}`;
  }
  if (a.data_status === "pending_stats") {
    return "Hay cuotas, pero los equipos o jugadores de este partido todavía no tienen estadísticas suficientes para evaluarlas.";
  }
  return undefined;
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

/** Sin cuotas vigentes: la estimación de cada mercado y la cuota desde la que se recomendaría. */
function Preliminar({ analysis }: { analysis: SportsAnalysisResponse }) {
  if (analysis.preliminary.length === 0) return null;
  const event = analysis.event;
  return (
    <section aria-label="Análisis preliminar" className="rounded-lg border border-edge bg-ink-sunken px-3.5 py-3">
      <h3 className="text-sm font-bold text-white">Análisis preliminar</h3>
      <p className="mt-1 text-xs leading-relaxed text-muted">
        Estimaciones a partir de resultados anteriores, sin comparar con una cuota. No es una recomendación: puede
        cambiar cuando lleguen las cuotas.
      </p>
      <ul className="mt-3 space-y-2 text-sm">
        {analysis.preliminary.map((p) => (
          <li
            key={`${p.market_key}-${p.period}-${p.set_number}-${p.line}-${p.selection}`}
            className="border-t border-edge pt-2"
          >
            <p className="font-bold text-white">{optionLabel(p, event)}</p>
            <p className="text-xs text-muted">
              {marketLabel(p.market_key)} · {periodLabel(p.period, event.sport, p.set_number)}
            </p>
            <p className="text-xs text-muted">
              Estimación {formatPercent(p.model_probability)} · cuota mínima {formatOdds(p.min_odds)}
              {p.min_odds > p.max_odds ? `, pasa de la cuota máxima que se recomienda (${formatOdds(p.max_odds)})` : ""}
            </p>
          </li>
        ))}
      </ul>
    </section>
  );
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
