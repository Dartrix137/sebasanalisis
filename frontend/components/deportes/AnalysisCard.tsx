"use client";

/**
 * La tarjeta de análisis de deportes, común a los tres modos (Fase 6, tarea 11).
 *
 * En este orden, y por diseño (requerimientos del cliente, §11.2):
 *
 * 1. Partido, mercado, tramo, opción y línea.
 * 2. La estimación estadística y la probabilidad que implica la cuota, siempre
 *    las dos juntas (o ninguna, si falta información).
 * 3. La cuota consultada (el promedio de las casas, con su hora) o la del
 *    usuario, y la cuota mínima desde la que se recomienda.
 * 4. El nivel, con la línea que aclara qué mide.
 * 5. Los factores del análisis y lo que falta, si falta algo.
 * 6. El monto que permiten los límites.
 * 7. Al pie, las reglas de devolución y la línea fija (D5), haya o no recomendación.
 *
 * Un partido de fútbol **en juego** lleva su minuto, su marcador y la edad de la
 * lectura; la recomendación se retira si la casa suspende, si la lectura
 * envejece o si ya es tarde en el partido (`livePause`).
 *
 * Un partido que ya no se ofrece (aplazado, cancelado, en juego o terminado)
 * muestra su estado en lugar de la recomendación y no deja registrar. Con el
 * capital real en estado de parar, ese estado ocupa el lugar de la
 * recomendación, como en la ruleta.
 *
 * Lenguaje: "Apostar: …" o "No apostar este partido"; nunca "pick", "fija" ni
 * que algo "va a" pasar (§0 de ARQUITECTURA_Y_ESTADISTICA.md).
 */

import Link from "next/link";
import { useEffect, useState, type ReactNode } from "react";

import { LiveStatus, useLiveAge } from "@/components/deportes/LiveStatus";
import { StakePanel } from "@/components/deportes/StakePanel";
import { Card } from "@/components/ui";
import {
  BAND_LABELS,
  BAND_NOTE,
  LIVE_BASIS,
  SPORTS_DISCLAIMER,
  STOP_LABELS,
  closedLabel,
  formatDateTime,
  formatLine,
  formatOdds,
  formatPercent,
  formatSignedLine,
  formatTime,
  livePause,
  marketBasis,
  marketLabel,
  marketSpec,
  missingLabel,
  optionLabel,
  overMaxOdds,
  periodLabel,
  marketRules,
  refundRules,
  selectionLabel,
} from "@/lib/sports";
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
  noBetText,
  pendingText,
  live = null,
  receivedAt = 0,
  children,
}: {
  event: SportsEventItem;
  /** La opción analizada; null si no hubo ninguna que mostrar (modo 2 sin cuotas). */
  evaluation: SportsEvaluationItem | null;
  /** `market`: el promedio de las casas (modos 1 y 2); `user`: la cuota del usuario (modo 3). */
  oddsSource: "market" | "user";
  oddsCapturedAt?: string | null;
  /** El capital de la cuenta, para el monto; null si no se pudo leer. */
  bankroll?: SportsBankrollResponse | null;
  /** Por qué no se recomienda, cuando no hay una opción que nombrar. */
  noBetText?: string;
  /** Qué falta para poder evaluar el partido: ocupa el lugar de "No apostar". */
  pendingText?: string;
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
  // Como en la ruleta: con el capital real en estado de parar, ese estado ocupa
  // el lugar de la recomendación.
  const parar = recomienda ? (bankroll?.real?.stop_reason ?? null) : null;

  return (
    <Card className={recomienda && !parar ? "border-gold/50" : ""}>
      <div data-testid="tarjeta-analisis">
        <p className="text-xs text-muted">
          {event.competition.name} · {formatDateTime(event.starts_at)} (hora de Colombia)
        </p>
        <h2 className="mt-1 text-lg font-bold text-white">
          {event.home} vs. {event.away}
        </h2>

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
        ) : pendingText ? (
          <>
            <p className="mt-3 text-2xl font-bold leading-tight text-white sm:text-3xl">Pendiente de análisis</p>
            <p className="mt-2 text-sm text-white">{pendingText}</p>
          </>
        ) : parar ? (
          <>
            <p className="mt-3 text-2xl font-bold leading-tight text-white sm:text-3xl">
              {STOP_LABELS[parar] ?? "Dejar de apostar"}
            </p>
            <p className="mt-2 text-sm text-white">
              Sugerencia: deja de apostar con dinero real. Puedes revisar tus límites en{" "}
              <Link href="/deportes/capital" className="font-bold text-gold hover:text-gold-soft">
                Gestión de capital
              </Link>
              .
            </p>
          </>
        ) : (
          <Decision
            event={event}
            evaluation={evaluation}
            recomienda={recomienda}
            oddsSource={oddsSource}
            oddsCapturedAt={oddsCapturedAt}
            noBetText={noBetText}
            bankroll={bankroll}
            live={live !== null}
          />
        )}

        {/* Empezó con la tarjeta abierta: quien ya apostó en su casa todavía puede anotarlo. */}
        {children && (!cerrado || (!cerradoAlAbrir && event.status === "scheduled")) ? <div className="mt-4">{children}</div> : null}

        <p className="mt-5 border-t border-edge pt-3 text-xs leading-relaxed text-muted">
          {refundRules(event.sport)}
        </p>
        {evaluation && marketRules(evaluation.market_key) ? (
          <p className="mt-2 text-xs leading-relaxed text-muted">{marketRules(evaluation.market_key)}</p>
        ) : null}
        {/* 7. La línea fija */}
        <p className="mt-2 text-xs leading-relaxed text-muted">{SPORTS_DISCLAIMER}</p>
      </div>
    </Card>
  );
}

function Decision({
  event,
  evaluation,
  recomienda,
  oddsSource,
  oddsCapturedAt,
  noBetText,
  bankroll,
  live,
}: {
  event: SportsEventItem;
  evaluation: SportsEvaluationItem | null;
  recomienda: boolean;
  oddsSource: "market" | "user";
  oddsCapturedAt?: string | null;
  noBetText?: string;
  bankroll?: SportsBankrollResponse | null;
  live: boolean;
}) {
  return (
    <>
      {/* 1. La decisión y la opción */}
      <p className="mt-3 text-2xl font-bold leading-tight text-white sm:text-3xl">
        {recomienda && evaluation
          ? `Apostar: ${optionLabel(evaluation, event)}`
          : live
            ? "No apostar en este momento"
            : "No apostar este partido"}
      </p>
      {evaluation ? (
        <p className="mt-1 text-sm text-muted">
          {marketLabel(evaluation.market_key)} · {periodLabel(evaluation.period, event.sport, evaluation.set_number)} ·{" "}
          {selectionLabel(evaluation.market_key, evaluation.selection, event)}
          {evaluation.line !== null ? ` · Línea ${lineText(evaluation)}` : ""}
        </p>
      ) : null}
      {!recomienda ? (
        <p className="mt-2 text-sm text-white">
          {noBetText ?? noBetReason(evaluation, event, oddsSource)}
        </p>
      ) : null}

      {evaluation ? (
        <Detalle
          evaluation={evaluation}
          event={event}
          oddsSource={oddsSource}
          oddsCapturedAt={oddsCapturedAt}
          live={live}
        />
      ) : null}

      {/* 6. El monto */}
      {recomienda ? (
        <section className="mt-4">
          <h3 className="mb-2 text-sm font-bold text-white">Monto</h3>
          <Monto bankroll={bankroll} />
        </section>
      ) : null}
    </>
  );
}

/** Por qué una opción no se recomienda. La usa también cada selección de una combinada. */
export function noBetReason(
  evaluation: SportsEvaluationItem | null,
  event: SportsEventItem,
  oddsSource: "market" | "user",
): string {
  if ((evaluation?.missing.length ?? 0) > 0) return "Información insuficiente para evaluar esta opción.";
  if (oddsSource !== "user") return "Ninguna opción llega a su cuota mínima.";
  if (evaluation && overMaxOdds(evaluation)) {
    return `Tu cuota pasa de la cuota máxima que se recomienda (${formatOdds(evaluation.max_odds ?? 0)}): con cuotas altas la estimación es menos confiable.`;
  }
  return `Tu apuesta (${evaluation ? optionLabel(evaluation, event) : ""}) no llega a la cuota mínima.`;
}

function minOddsNote(e: SportsEvaluationItem): string {
  if (e.min_odds === null || e.max_odds === null) return "Desde esta cuota se recomienda. Compárala con la de tu casa.";
  if (e.min_odds > e.max_odds) return `Pasa de la cuota máxima que se recomienda (${formatOdds(e.max_odds)}).`;
  return `Se recomienda desde esta cuota y hasta ${formatOdds(e.max_odds)}. Compárala con la de tu casa.`;
}

function lineText(e: SportsEvaluationItem): string {
  if (e.line === null) return "";
  return marketSpec(e.market_key)?.kind === "handicap" ? formatSignedLine(e.line) : formatLine(e.line);
}

/** La estimación y la probabilidad de la cuota, siempre juntas; ninguna si falta información. */
export function ProbabilityPair({
  evaluation: e,
  live = false,
  className = "mt-4",
}: {
  evaluation: SportsEvaluationItem;
  live?: boolean;
  className?: string;
}) {
  if (e.model_probability === null || e.market_probability === null) return null;
  return (
    <dl className={`${className} grid gap-2 rounded-lg border border-edge bg-ink-sunken px-3.5 py-3 sm:grid-cols-2`}>
      <Dato label="Estimación estadística" nota={live ? "Con el marcador y el tiempo que falta." : "A partir de resultados anteriores."}>
        {formatPercent(e.model_probability)}
      </Dato>
      <Dato
        label={
          e.margin_removed
            ? "La cuota implica, sin el margen de las casas"
            : "La cuota implica, con el margen de la casa"
        }
      >
        {formatPercent(e.market_probability)}
      </Dato>
    </dl>
  );
}

/** La diferencia entre lo que paga la cuota y la estimación, como en los factores del análisis. */
export function edgeText(edge: number): string {
  return `Diferencia entre lo que paga la cuota y la estimación: ${edge >= 0 ? "+" : ""}${formatPercent(edge)}.`;
}

function Detalle({
  evaluation: e,
  event,
  oddsSource,
  oddsCapturedAt,
  live,
}: {
  evaluation: SportsEvaluationItem;
  event: SportsEventItem;
  oddsSource: "market" | "user";
  oddsCapturedAt?: string | null;
  live: boolean;
}) {
  return (
    <>
      {/* 2. Las dos probabilidades, juntas */}
      <ProbabilityPair evaluation={e} live={live} />

      {/* 3. La cuota, la justa y la mínima */}
      {e.odds !== null || e.min_odds !== null ? (
        <dl className="mt-2 grid gap-2 rounded-lg border border-edge bg-ink-sunken px-3.5 py-3 sm:grid-cols-3">
          {e.odds !== null ? (
            <Dato
              label={oddsSource === "user" ? "Tu cuota" : "Cuota consultada"}
              nota={
                oddsSource === "user"
                  ? "La de tu casa, como la escribiste."
                  : live
                    ? "La cuota en vivo de una casa. La de la tuya puede ser otra, y cambia en segundos."
                    : `Promedio de la última cuota de cada casa${oddsCapturedAt ? `, actualizada a las ${formatTime(oddsCapturedAt)} (hora de Colombia)` : ""}.`
              }
            >
              {formatOdds(e.odds)}
            </Dato>
          ) : null}
          {e.fair_odds !== null ? (
            <Dato
              label="Cuota justa estimada"
              nota={`Con esta cuota, según la estimación, la apuesta no gana ni pierde en promedio. Sin margen de casa ni umbral${e.void_probability > 0 ? "; descuenta la posible devolución" : ""}.`}
            >
              {formatOdds(e.fair_odds)}
            </Dato>
          ) : null}
          {e.min_odds !== null ? (
            <Dato label="Cuota mínima" nota={minOddsNote(e)}>
              {formatOdds(e.min_odds)}
            </Dato>
          ) : null}
        </dl>
      ) : null}

      {/* 4. El nivel */}
      <div className="mt-3 flex flex-wrap items-center gap-2">
        {e.band !== "none" ? (
          <span className="rounded-full border border-gold/60 bg-gold/10 px-2.5 py-0.5 text-xs font-bold uppercase tracking-wider text-gold">
            {BAND_LABELS[e.band]}
          </span>
        ) : null}
        <p className="text-xs text-muted">{BAND_NOTE}</p>
      </div>

      {/* 5. Factores y lo que falta */}
      <section className="mt-4">
        <h3 className="mb-1 text-sm font-bold text-white">Factores del análisis</h3>
        <ul className="list-disc space-y-1 pl-5 text-sm text-muted">
          <li>Fundamento: {live ? LIVE_BASIS : marketBasis(e.market_key, event.sport)}.</li>
          {e.edge !== null ? (
            <li>
              {edgeText(e.edge)}
            </li>
          ) : null}
          {e.void_probability > 0 ? (
            <li>
              Estimación de que termine justo en la línea y se devuelva: {formatPercent(e.void_probability)}.
            </li>
          ) : null}
          {e.model_version !== null ? <li>Versión del modelo: {e.model_version}.</li> : null}
          {e.missing.length > 0 ? (
            <li className="font-bold text-white">
              Falta: {e.missing.map(missingLabel).join("; ")}.
            </li>
          ) : null}
        </ul>
      </section>
    </>
  );
}

function Monto({ bankroll }: { bankroll?: SportsBankrollResponse | null }) {
  if (!bankroll?.settings || !bankroll.real) {
    return (
      <p className="text-sm text-muted">
        <Link href="/deportes/capital" className="font-bold text-gold hover:text-gold-soft">
          Configura tu capital
        </Link>{" "}
        para ver el monto que permiten tus límites.
      </p>
    );
  }
  return <StakePanel state={bankroll.real} currency={bankroll.settings.currency} simulated={false} compact />;
}

function Dato({ label, nota, children }: { label: string; nota?: string; children: ReactNode }) {
  return (
    <div>
      <dt className="text-xs text-muted">{label}</dt>
      <dd className="text-lg font-bold tabular-nums text-white">{children}</dd>
      {nota ? <dd className="text-xs text-muted">{nota}</dd> : null}
    </div>
  );
}
