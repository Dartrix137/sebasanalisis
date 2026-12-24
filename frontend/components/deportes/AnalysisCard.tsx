"use client";

/**
 * La tarjeta de análisis de deportes, común a los tres modos.
 *
 * A la vista, en este orden (requerimientos del cliente, 22 de diciembre):
 *
 * 1. Liga, fecha, hora y partido, con sus escudos (`Crest`).
 * 2. El nivel, grande, y la línea que aclara qué mide.
 * 3. El mercado y la opción: "Apostar: …" si llega a su cuota mínima; si no,
 *    "Opción evaluada: …" con el motivo, nunca como recomendación.
 * 4. La estimación, la cuota (promedio de las casas, o "Tu cuota") y la mínima.
 * 5. El monto que permiten los límites, si se recomienda.
 * 6. Al pie, la línea fija (D5).
 *
 * "¿Por qué recomendamos esta apuesta?" (`OptionFacts`) va después de las cifras:
 * los últimos partidos de los dos equipos, o del jugador.
 *
 * Plegado en "Ver análisis detallado": la estimación **junto a** la probabilidad
 * que implica la cuota, la cuota justa, los factores y la versión del modelo.
 * Las reglas de devolución tienen su propio desplegable, siempre presente.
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
 * Lenguaje: nunca "pick", "fija" ni que algo "va a" pasar (§0 de
 * ARQUITECTURA_Y_ESTADISTICA.md).
 */

import Link from "next/link";
import { useEffect, useState, type ReactNode } from "react";

import { EventCrests, LeagueLogo } from "@/components/deportes/Crest";
import { Fold } from "@/components/deportes/Fold";
import { LevelBadge } from "@/components/deportes/Level";
import { LiveStatus, useLiveAge } from "@/components/deportes/LiveStatus";
import { OptionFacts } from "@/components/deportes/OptionFacts";
import { StakePanel } from "@/components/deportes/StakePanel";
import { Card } from "@/components/ui";
import {
  AVERAGE_ODDS_NOTE,
  BAND_NOTE,
  FAIR_ODDS_NOTE,
  LIVE_BASIS,
  SPORTS_DISCLAIMER,
  STOP_LABELS,
  closedLabel,
  formatDateTime,
  formatOdds,
  formatPercent,
  formatTime,
  levelOf,
  livePause,
  marketBasis,
  marketNeedsLine,
  marketLabel,
  missingLabel,
  optionLabel,
  overMaxOdds,
  periodLabel,
  marketRules,
  refundRules,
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
        <div className="flex items-center gap-2">
          <LeagueLogo image={event.competition.image} />
          <p className="text-xs text-muted">
            {event.competition.name} · {formatDateTime(event.starts_at)} (hora de Colombia)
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

        <Fold title="Reglas de devolución" className="mt-3">
          <p className="text-xs leading-relaxed text-muted">{refundRules(event.sport)}</p>
          {evaluation && marketRules(evaluation.market_key) ? (
            <p className="mt-2 text-xs leading-relaxed text-muted">{marketRules(evaluation.market_key)}</p>
          ) : null}
        </Fold>
        {/* 6. La línea fija */}
        <p className="mt-4 border-t border-edge pt-3 text-xs leading-relaxed text-muted">{SPORTS_DISCLAIMER}</p>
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
  const level = evaluation ? levelOf(evaluation) : null;
  const incompleta = (evaluation?.missing.length ?? 0) > 0;
  return (
    <>
      {/* 2. El nivel */}
      {level ? (
        <div className="mt-4">
          <LevelBadge level={level} />
          <p className="mt-1.5 text-xs text-muted">{BAND_NOTE}</p>
        </div>
      ) : null}

      {/* 3. El mercado y la opción */}
      {evaluation ? (
        <p className="mt-4 text-sm text-muted">
          Mercado analizado: {marketLabel(evaluation.market_key)} ·{" "}
          {periodLabel(evaluation.period, event.sport, evaluation.set_number)}
        </p>
      ) : null}
      <p className={`${evaluation ? "mt-1" : "mt-4"} text-2xl font-bold leading-tight text-white sm:text-3xl`}>
        {evaluation
          ? `${recomienda ? "Apostar" : incompleta ? "Sin evaluar" : "Opción evaluada"}: ${optionLabel(evaluation, event)}`
          : live
            ? "No apostar en este momento"
            : "No apostar este partido"}
      </p>
      {!recomienda ? (
        <p className="mt-2 text-sm text-white">{noBetText ?? noBetReason(evaluation, event, oddsSource)}</p>
      ) : null}

      {evaluation ? (
        <>
          {/* 4. Las tres cifras */}
          <Cifras evaluation={evaluation} oddsSource={oddsSource} oddsCapturedAt={oddsCapturedAt} live={live} />
          {/* En vivo la estimación parte del marcador: los partidos anteriores no la explican. */}
          {!live && !incompleta ? <OptionFacts event={event} evaluation={evaluation} recommended={recomienda} /> : null}
          <Detalle evaluation={evaluation} event={event} live={live} />
        </>
      ) : null}

      {/* 5. El monto */}
      {recomienda ? (
        <section className="mt-4">
          <h3 className="mb-2 text-sm font-bold text-white">Monto</h3>
          <Monto bankroll={bankroll} />
        </section>
      ) : null}
    </>
  );
}

/** Los modos 1 y 2: se muestra la mejor revisada, que no se recomienda. */
export const NO_OPTION =
  "Ninguna opción llega a su cuota mínima: la sugerencia es no apostar. Esta es la que más se acerca.";

/** Por qué una opción no se recomienda. La usa también cada selección de una combinada. */
export function noBetReason(
  evaluation: SportsEvaluationItem | null,
  event: SportsEventItem,
  oddsSource: "market" | "user",
): string {
  if (evaluation && evaluation.missing.length > 0) {
    return `Información insuficiente para evaluar esta opción. Falta: ${evaluation.missing.map(missingLabel).join("; ")}.`;
  }
  if (oddsSource !== "user") return NO_OPTION;
  if (evaluation && overMaxOdds(evaluation)) {
    return `Tu cuota pasa de la cuota máxima que se recomienda (${formatOdds(evaluation.max_odds ?? 0)}): con cuotas altas la estimación es menos confiable.`;
  }
  return `Tu apuesta (${evaluation ? optionLabel(evaluation, event) : ""}) no llega a la cuota mínima. La sugerencia es no apostar; la decisión es tuya.`;
}

function minOddsNote(e: SportsEvaluationItem): string {
  if (e.min_odds === null || e.max_odds === null) return "Desde esta cuota se recomienda. Compárala con la de tu casa.";
  if (e.min_odds > e.max_odds) return `Pasa de la cuota máxima que se recomienda (${formatOdds(e.max_odds)}).`;
  return `Se recomienda desde esta cuota y hasta ${formatOdds(e.max_odds)}. Compárala con la de tu casa.`;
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

/** Cuándo se devuelve: justo en una línea entera o, sin línea, con un empate. */
function voidCase(e: SportsEvaluationItem): string {
  return marketNeedsLine(e.market_key) ? "termine justo en la línea" : "termine en empate";
}

/** Lo que se ve sin desplegar nada: la estimación, la cuota y la mínima. */
function Cifras({
  evaluation: e,
  oddsSource,
  oddsCapturedAt,
  live,
}: {
  evaluation: SportsEvaluationItem;
  oddsSource: "market" | "user";
  oddsCapturedAt?: string | null;
  live: boolean;
}) {
  if (e.model_probability === null && e.odds === null) return null;
  return (
    <dl className="mt-4 grid grid-cols-2 gap-x-4 gap-y-4 rounded-lg border border-edge bg-ink-sunken px-3.5 py-3.5 max-sm:[&>:nth-child(3)]:col-span-2 sm:grid-cols-3">
      {e.model_probability !== null ? (
        <Dato
          label="Probabilidad estimada"
          big
          nota={
            e.void_probability > 0
              ? `Además, ${formatPercent(e.void_probability)} de que ${voidCase(e)} y se devuelva.`
              : undefined
          }
        >
          {formatPercent(e.model_probability)}
        </Dato>
      ) : null}
      {e.odds !== null ? (
        <Dato
          label={oddsSource === "user" ? "Tu cuota" : live ? "Cuota en vivo" : "Cuota promedio"}
          big
          nota={
            oddsSource === "user"
              ? undefined
              : live
                ? "La cuota en vivo de una casa. La de la tuya puede ser otra, y cambia en segundos."
                : `${AVERAGE_ODDS_NOTE}${oddsCapturedAt ? ` Actualizada a las ${formatTime(oddsCapturedAt)} (hora de Colombia).` : ""}`
          }
        >
          {formatOdds(e.odds)}
        </Dato>
      ) : null}
      {e.min_odds !== null ? (
        <Dato label="Cuota mínima" big nota={minOddsNote(e)}>
          {formatOdds(e.min_odds)}
        </Dato>
      ) : null}
    </dl>
  );
}

/** Lo técnico, plegado. Aquí la estimación va siempre junto a la probabilidad de la cuota. */
function Detalle({ evaluation: e, event, live }: { evaluation: SportsEvaluationItem; event: SportsEventItem; live: boolean }) {
  if (e.missing.length > 0) return null;
  return (
    <Fold title="Ver análisis detallado" className="mt-3">
      <ProbabilityPair evaluation={e} live={live} className="" />
      {e.fair_odds !== null ? (
        <dl className="mt-3">
          <Dato
            label="Cuota justa estimada"
            nota={`${FAIR_ODDS_NOTE}${e.void_probability > 0 ? " Descuenta la posible devolución." : ""}`}
          >
            {formatOdds(e.fair_odds)}
          </Dato>
        </dl>
      ) : null}
      <h3 className="mb-1 mt-4 text-sm font-bold text-white">Factores del análisis</h3>
      <ul className="list-disc space-y-1 pl-5 text-sm text-muted">
        <li>Fundamento: {live ? LIVE_BASIS : marketBasis(e.market_key, event.sport)}.</li>
        {e.edge !== null ? <li>{edgeText(e.edge)}</li> : null}
        {e.void_probability > 0 ? (
          <li>
            Estimación de que {voidCase(e)} y se devuelva: {formatPercent(e.void_probability)}.
          </li>
        ) : null}
        {e.model_version !== null ? <li>Versión del modelo: {e.model_version}.</li> : null}
      </ul>
    </Fold>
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

export function Dato({
  label,
  nota,
  big = false,
  children,
}: {
  label: string;
  nota?: string;
  big?: boolean;
  children: ReactNode;
}) {
  return (
    <div>
      <dt className="text-xs text-muted">{label}</dt>
      <dd className={`${big ? "text-2xl" : "text-lg"} font-bold tabular-nums text-white`}>{children}</dd>
      {nota ? <dd className="mt-0.5 text-xs text-muted">{nota}</dd> : null}
    </div>
  );
}
