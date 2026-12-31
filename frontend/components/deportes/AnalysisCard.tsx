"use client";

/**
 * La tarjeta de análisis de deportes, común a los tres modos: el encabezado del partido
 * (liga, fecha, hora y escudos) y la opción (`OptionBody`), con el botón de registrar al
 * final.
 *
 * Arriba de los escudos va el título dorado (`headline`): "Mejor apuesta del partido", "del
 * día" o "en vivo", solo si la opción se recomienda, y "Evaluación de tu apuesta", siempre.
 * En "Analizar un partido", si ninguna se recomienda, va el aviso (`SIN_RECOMENDACION`). Sin
 * cuotas o sin datos (`pending`) solo se dice qué falta.
 *
 * Un partido de fútbol **en juego** lleva su minuto, su marcador y la edad de la
 * lectura; la recomendación se retira si la casa suspende, si la lectura
 * envejece o si ya es tarde en el partido (`livePause`).
 *
 * Un partido que ya no se ofrece (aplazado, cancelado, en juego o terminado)
 * muestra su estado en lugar de la recomendación y no deja registrar. Con el
 * capital real sin margen (`stop_reason`), el análisis sigue completo, como en la
 * ruleta: la opción va sin "Apostar" y debajo sale el aviso (`AnalysisStopNotice`).
 *
 * Lenguaje: nunca "pick", "fija" ni que algo "va a" pasar (§0 de
 * ARQUITECTURA_Y_ESTADISTICA.md).
 */

import { useEffect, useState, type ReactNode } from "react";

import { EventCrests, LeagueLogo } from "@/components/deportes/Crest";
import { LiveStatus, useLiveAge } from "@/components/deportes/LiveStatus";
import { Notice, OptionBody, RefundRules, type OddsSource } from "@/components/deportes/OptionBody";
import { AnalysisStopNotice } from "@/components/deportes/StopNotice";
import { Card } from "@/components/ui";
import { EVALUATED_LINE, closedLabel, competitionLabel, formatDateTime, livePause } from "@/lib/sports";
import type {
  SportsBankrollResponse,
  SportsEvaluationItem,
  SportsEventItem,
  SportsLiveStatus,
} from "@/lib/types/sports";

export function AnalysisCard({
  event,
  evaluation,
  oddsSource,
  oddsCapturedAt,
  bankroll,
  headline,
  noBetText,
  pending,
  live = null,
  receivedAt = 0,
  children,
}: {
  event: SportsEventItem;
  /** La opción analizada; null si no hubo ninguna que mostrar (modo 2 sin cuotas). */
  evaluation: SportsEvaluationItem | null;
  oddsSource: OddsSource;
  oddsCapturedAt?: string | null;
  /** El capital de la cuenta, para avisar si ya no acepta montos; null si no se pudo leer. */
  bankroll?: SportsBankrollResponse | null;
  /** El título de la tarjeta. Con la cuota de las casas sale solo si la opción se recomienda. */
  headline: string;
  /** Por qué no se recomienda, cuando no hay una opción que nombrar. */
  noBetText?: string;
  /** Qué falta para poder evaluar el partido: ocupa el lugar de "No apostar". */
  pending?: { title: string; text: string };
  /** Cómo va el partido, si está en juego (solo fútbol). */
  live?: SportsLiveStatus | null;
  /** Cuándo llegó esa respuesta (`Date.now()`). */
  receivedAt?: number;
  /** Lo que va antes del pie: registrar la apuesta, las opciones revisadas. */
  children?: ReactNode;
}) {
  const [now, setNow] = useState(() => Date.now());
  const [cerradoAlAbrir] = useState(() => closedLabel(event, now) !== null);
  // Abierta desde antes, la recomendación se retira a la hora del partido.
  useEffect(() => {
    const falta = new Date(event.starts_at).getTime() - Date.now();
    if (falta <= 0) return;
    const timer = setTimeout(() => setNow(Date.now()), falta + 500);
    return () => clearTimeout(timer);
  }, [event.starts_at]);
  // Un partido aplazado, cancelado, en juego o terminado ya no se ofrece: su
  // estado ocupa el lugar de la recomendación (Review Focus 1).
  const cerrado = live ? null : closedLabel(event, now);
  const age = useLiveAge(live, receivedAt);
  const pausa = live ? livePause(live, age) : null;
  const recomienda = !cerrado && !pausa && evaluation?.decision === "RECOMMEND";
  // Como en la ruleta: sin margen en el capital real el análisis sigue, sin decir "Apostar".
  const parar = Boolean(bankroll?.real?.stop_reason);

  return (
    <Card className={recomienda && !parar ? "border-gold/50" : ""}>
      <div data-testid="tarjeta-analisis">
        {oddsSource === "user" ? (
          <CardTitle>{headline}</CardTitle>
        ) : recomienda && !parar ? (
          <CardTitle star>{headline}</CardTitle>
        ) : null}
        <div className="flex items-center gap-2">
          <LeagueLogo image={event.competition.image} />
          <p className="text-xs text-muted">
            {competitionLabel(event)} · {formatDateTime(event.starts_at)} (hora de Colombia)
          </p>
        </div>
        <div className="mt-2 flex items-center gap-3">
          <EventCrests event={event} size="lg" />
          <h2 className="min-w-0 text-lg font-bold leading-snug text-white">
            {event.home} vs. {event.away}
          </h2>
        </div>

        {live ? <LiveStatus event={event} live={live} age={age} /> : null}

        {pausa ? (
          <>
            <p className="mt-3 text-2xl font-bold leading-tight text-white sm:text-3xl">{pausa.title}</p>
            <p className="mt-2 text-sm text-white">{pausa.text}</p>
          </>
        ) : cerrado ? (
          <>
            <p className="mt-3 text-2xl font-bold leading-tight text-white sm:text-3xl">{cerrado}</p>
            <p className="mt-2 text-sm text-white">Este partido ya no se ofrece para apostar.</p>
          </>
        ) : pending ? (
          <>
            <p className="mt-3 text-2xl font-bold leading-tight text-white sm:text-3xl">{pending.title}</p>
            <p className="mt-2 text-sm text-white">{pending.text}</p>
          </>
        ) : (
          <>
            {evaluation && !recomienda && evaluation.missing.length === 0 && oddsSource === "market" ? (
              <div
                data-testid="sin-recomendacion"
                className="mt-4 rounded-lg border border-edge bg-ink-sunken px-3.5 py-3"
              >
                <p className="text-base font-bold text-white">{SIN_RECOMENDACION}</p>
                <p className="mt-1 text-sm text-muted">{NO_OPTION} Esta es la mejor evaluada:</p>
              </div>
            ) : null}
            {evaluation ? (
              <OptionBody
                event={event}
                evaluation={evaluation}
                oddsSource={oddsSource}
                oddsCapturedAt={oddsCapturedAt}
                recommended={recomienda}
                stop={parar ? <AnalysisStopNotice state={bankroll?.real ?? null} /> : null}
                live={live !== null}
              />
            ) : (
              <>
                <p className="mt-4 text-2xl font-bold leading-tight text-white sm:text-3xl">
                  {live ? "No apostar en este momento" : "No apostar este partido"}
                </p>
                <Notice>{EVALUATED_LINE}</Notice>
                <p data-testid="motivo" className="mt-2 text-sm text-white">
                  {noBetText ?? NO_OPTION}
                </p>
              </>
            )}
          </>
        )}

        {(cerrado || pausa) && evaluation ? <RefundRules event={event} evaluation={evaluation} /> : null}

        {/* Empezó con la tarjeta abierta: quien ya apostó en su casa todavía puede anotarlo. */}
        {children && (!cerrado || (!cerradoAlAbrir && event.status === "scheduled")) ? <div className="mt-4">{children}</div> : null}

      </div>
    </Card>
  );
}

/** El título dorado de una tarjeta, centrado, encima de los escudos. */
export function CardTitle({ star = false, children }: { star?: boolean; children: ReactNode }) {
  return (
    <p
      data-testid="titulo-tarjeta"
      className="mb-4 text-balance text-center font-display text-[1.75rem] font-bold uppercase leading-tight text-gold"
    >
      {star ? <span aria-hidden>★ </span> : null}
      {children}
    </p>
  );
}

const SIN_RECOMENDACION = "No hay una recomendación viable en este partido";

/** Los modos 1 y 2, sin recomendación. */
export const NO_OPTION = "Ninguna opción revisada se recomienda: la sugerencia es no apostar.";
