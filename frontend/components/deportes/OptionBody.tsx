"use client";

/**
 * Lo que se dice de una opción evaluada, igual en todas las pantallas de deportes
 * (ajustes de interfaz del cliente, 2026-12-30): la recomendación, "Analizar mi apuesta",
 * los bloques de mercados y cada selección de una combinada.
 *
 * 1. El nivel.
 * 2. "Apostar: …" solo si se recomienda; "Opción evaluada: …" si no; "Tu apuesta: …" con
 *    la cuota del usuario.
 * 3. El aviso, una sola vez: bajo el título o, con la cuota del usuario, bajo el nivel. En
 *    un bloque de mercado lo dice el bloque (`notice`), no cada opción.
 * 4. "Probabilidad estimada" y la cuota, cada una con su nota.
 * 5. Con la cuota del usuario, "¿Qué dice el bot?".
 * 6. "Ver análisis detallado", cerrado: los últimos partidos, la estimación **junto a** la
 *    probabilidad de la cuota y lo técnico. Y el enlace a las reglas de devolución.
 *
 * Si falta información no hay nivel, ni cifras del modelo, ni reglas: solo qué falta.
 */

import type { ReactNode } from "react";

import { DetailToggle, RulesToggle } from "@/components/deportes/Fold";
import { LevelBadge } from "@/components/deportes/Level";
import { OptionFacts, useFacts } from "@/components/deportes/OptionFacts";
import {
  AVERAGE_ODDS_NOTE,
  EVALUATED_LINE,
  FAIR_ODDS_NOTE,
  HIT_LABEL,
  LIVE_BASIS,
  RECOMMENDED_LINE,
  blockLabel,
  botText,
  formatOdds,
  formatPercent,
  formatTime,
  hitNote,
  levelOf,
  levelReason,
  marketBasis,
  marketRules,
  measuredText,
  missingLabel,
  optionLabel,
  refundRules,
  splitLine,
  valueText,
  voidCase,
} from "@/lib/sports";
import type { SportsEvaluationItem, SportsEventItem } from "@/lib/types/sports";

export type OddsSource = "market" | "user";

export function OptionBody({
  event,
  evaluation: e,
  oddsSource,
  oddsCapturedAt,
  recommended = e.decision === "RECOMMEND",
  stop = null,
  live = false,
  embedded = false,
  notice = true,
}: {
  event: SportsEventItem;
  evaluation: SportsEvaluationItem;
  /** `market`: el promedio de las casas; `user`: la cuota que escribió el usuario. */
  oddsSource: OddsSource;
  oddsCapturedAt?: string | null;
  recommended?: boolean;
  /** El aviso de que el capital ya no acepta montos; con él no se dice "Apostar". */
  stop?: ReactNode;
  live?: boolean;
  /** Una selección de una combinada: el nivel, el título, el aviso y el veredicto los dice quien la contiene. */
  embedded?: boolean;
  /** El aviso; en falso, ya lo dijo el bloque de su mercado. */
  notice?: boolean;
}) {
  const incomplete = e.missing.length > 0;
  const level = levelOf(e);
  const user = oddsSource === "user";
  // En vivo la estimación parte del marcador: los partidos anteriores no la explican.
  const facts = useFacts(event, e, live || incomplete);
  const option = optionLabel(e, event);
  // Por qué no se recomienda va a la vista; lo demás, en el detalle.
  const reason = incomplete ? missingReason(e) : user || recommended ? null : levelReason(e);

  return (
    <>
      {level && !embedded ? (
        <div className="mt-4">
          <LevelBadge level={level} />
          {user && notice ? <Notice>{EVALUATED_LINE}</Notice> : null}
        </div>
      ) : null}
      {embedded ? null : (
        <>
          <p className="mt-4 text-2xl font-bold leading-tight text-white">
            {incomplete ? (
              `Pendiente de análisis: ${option}`
            ) : user ? (
              <>
                <span className="text-gold">Tu apuesta:</span> {option}
              </>
            ) : !recommended ? (
              `Opción evaluada: ${option}`
            ) : stop ? (
              option
            ) : (
              <>
                <span className="text-gold">Apostar:</span> {option}
              </>
            )}
          </p>
          {incomplete || user || !notice ? null : (
            <Notice>{recommended ? RECOMMENDED_LINE : EVALUATED_LINE}</Notice>
          )}
        </>
      )}
      {recommended && stop ? <div className="mt-3">{stop}</div> : null}
      {reason ? (
        <p data-testid="motivo" className="mt-2 text-sm text-white">
          {reason}
        </p>
      ) : null}
      {e.market_key === "football.draw_no_bet" && !incomplete ? (
        <p className="mt-2 text-sm text-white">Si hay empate, se devuelve la apuesta.</p>
      ) : null}

      <Cifras evaluation={e} user={user} live={live} />
      {user && !incomplete && !embedded ? <BotSays>{botText(e, Boolean(stop))}</BotSays> : null}
      {incomplete ? null : (
        <>
          <DetailToggle>
            {facts ? (
              <OptionFacts event={event} evaluation={e} facts={facts} recommended={recommended && !user && !stop} />
            ) : null}
            <Detalle evaluation={e} event={event} live={live} oddsCapturedAt={oddsCapturedAt} />
          </DetailToggle>
          <RefundRules event={event} evaluation={e} />
        </>
      )}
    </>
  );
}

/** El aviso de una tarjeta: pequeño y gris, siempre a la vista. */
export function Notice({ children }: { children: ReactNode }) {
  return (
    <p data-testid="aviso" className="mt-2 text-xs leading-snug text-muted">
      {children}
    </p>
  );
}

/** Las reglas de devolución, con las del mercado. */
export function RefundRules({ event, evaluation }: { event: SportsEventItem; evaluation: SportsEvaluationItem | null }) {
  const own = evaluation ? marketRules(evaluation) : null;
  return (
    <RulesToggle>
      <p>{refundRules(event.sport)}</p>
      {own ? <p>{own}</p> : null}
    </RulesToggle>
  );
}

/** "¿Qué dice el bot?": el veredicto en palabras, sobre la apuesta que escribió el usuario. */
export function BotSays({ children }: { children: ReactNode }) {
  return (
    <section className="mt-4">
      <h3 className="text-base font-bold text-gold">¿Qué dice el bot?</h3>
      <p data-testid="motivo" className="mt-1 text-sm text-white">
        {children}
      </p>
    </section>
  );
}

function missingReason(evaluation: SportsEvaluationItem): string {
  return `Todavía no hay datos suficientes para evaluarla. Falta: ${evaluation.missing.map(missingLabel).join("; ")}.`;
}

/** Lo que se ve sin desplegar nada: la estimación y la cuota. */
function Cifras({ evaluation: e, user, live }: { evaluation: SportsEvaluationItem; user: boolean; live: boolean }) {
  if (e.model_probability === null && e.odds === null) return null;
  return (
    <dl className="mt-4 grid grid-cols-2 gap-x-4 rounded-lg border border-edge bg-ink-sunken px-3.5 py-3.5">
      {e.model_probability !== null ? (
        <Dato label={HIT_LABEL} big nota={hitNote(e)}>
          {formatPercent(e.model_probability)}
        </Dato>
      ) : null}
      {e.odds !== null ? (
        <Dato
          label={user ? "Tu cuota" : live ? "Cuota en vivo" : "Cuota promedio"}
          big
          nota={
            user
              ? "Ingresada por ti."
              : live
                ? "La cuota en vivo de una casa. La de la tuya puede ser otra, y cambia en segundos."
                : AVERAGE_ODDS_NOTE
          }
        >
          {formatOdds(e.odds)}
        </Dato>
      ) : null}
    </dl>
  );
}

/** Lo técnico. Aquí la estimación va siempre junto a la probabilidad de la cuota. */
function Detalle({
  evaluation: e,
  event,
  live,
  oddsCapturedAt,
}: {
  evaluation: SportsEvaluationItem;
  event: SportsEventItem;
  live: boolean;
  oddsCapturedAt?: string | null;
}) {
  return (
    <div className="mt-4 first:mt-0">
      <p className="mb-3 text-sm text-muted">Mercado analizado: {blockLabel(e, event.sport)}</p>
      {e.model_probability !== null && e.market_probability !== null ? (
        <dl className="grid gap-2 rounded-lg border border-edge bg-ink-sunken px-3.5 py-3 sm:grid-cols-2">
          <Dato
            label="Estimación estadística"
            nota={live ? "Con el marcador y el tiempo que falta." : "A partir de resultados anteriores."}
          >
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
      ) : null}
      <dl className="mt-3 grid gap-3 sm:grid-cols-2">
        {e.min_odds !== null ? (
          <Dato label="Cuota mínima" nota="Desde esta cuota se recomienda. Compárala con la de tu casa.">
            {formatOdds(e.min_odds)}
          </Dato>
        ) : null}
        {e.fair_odds !== null ? (
          <Dato
            label="Cuota justa estimada"
            nota={`${FAIR_ODDS_NOTE}${e.void_probability > 0 ? " Descuenta la posible devolución." : ""}`}
          >
            {formatOdds(e.fair_odds)}
          </Dato>
        ) : null}
      </dl>
      <h3 className="mb-1 mt-4 text-sm font-bold text-white">Cómo se calcula</h3>
      <ul className="list-disc space-y-1 pl-5 text-sm text-muted">
        <li>{levelReason(e)}</li>
        {e.edge !== null ? <li>{valueText(e.edge, e.void_probability > 0)}</li> : null}
        <li>
          Datos que usa: {live ? LIVE_BASIS : marketBasis(e.market_key, event.sport, e.period)}
          {e.history_matches !== null ? ` (${e.history_matches.toLocaleString("es-CO")} partidos)` : ""}.
        </li>
        {e.void_probability > 0 ? (
          <li>
            {splitLine(e.line)
              ? "Parte de la apuesta que se espera de vuelta"
              : `Estimación de que ${voidCase(e)} y se devuelva`}
            : {formatPercent(e.void_probability)}.
          </li>
        ) : null}
        {e.bookmakers !== null ? (
          <li>
            {e.bookmakers === 1 ? "Cuota de una casa" : `Promedio de ${e.bookmakers} casas`}
            {oddsCapturedAt ? `, actualizada a las ${formatTime(oddsCapturedAt)} (hora de Colombia)` : ""}.
          </li>
        ) : null}
        <li>{measuredText(e.measured, live)}</li>
        {e.model_version !== null ? <li>Versión del modelo: {e.model_version}.</li> : null}
      </ul>
    </div>
  );
}

/** Una cifra con su rótulo y su nota. Las grandes, la probabilidad estimada y la cuota, van en dorado. */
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
      <dd className={`${big ? "text-2xl text-gold-figure" : "text-lg text-white"} font-bold tabular-nums`}>{children}</dd>
      {nota ? <dd className="mt-0.5 text-xs text-muted">{nota}</dd> : null}
    </div>
  );
}
