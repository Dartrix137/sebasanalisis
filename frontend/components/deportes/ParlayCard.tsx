"use client";

/**
 * La tarjeta de una combinada analizada (`POST /sports/parlays/evaluate`).
 *
 * Se evalúa como conjunto y el nivel lo decide el servidor (`engine/sports/parlay`):
 * nunca pasa del de su mejor selección. Una que no se recomienda por sí sola no la rechaza,
 * pero se dice cuál es. Si a una le falta información, no hay nivel ni cifras del
 * conjunto y se nombra. Cada selección se despliega con la misma tarjeta de una sencilla
 * (`OptionBody`), sin repetir el aviso ni el veredicto, que son del conjunto. Se puede
 * registrar con cualquier nivel, sin capital y sin monto. Con el capital real sin margen, el análisis sigue y va el aviso.
 */

import { useState } from "react";

import { EventCrests } from "@/components/deportes/Crest";
import { DetailToggle, RulesToggle } from "@/components/deportes/Fold";
import { CardTitle } from "@/components/deportes/AnalysisCard";
import { LevelBadge } from "@/components/deportes/Level";
import { BotSays, Dato, Notice, OptionBody } from "@/components/deportes/OptionBody";
import { registeredStake } from "@/components/deportes/BetForm";
import { LimitRejected, StakeFields, isLimitError, useStake } from "@/components/deportes/StakeFields";
import { AnalysisStopNotice } from "@/components/deportes/StopNotice";
import { Button, Card, Checkbox, ErrorBox, SuccessBox } from "@/components/ui";
import { ApiError, sportsApi } from "@/lib/api-client";
import { useSession } from "@/lib/session";
import {
  EVALUATED_LINE,
  HIT_LABEL,
  HIT_NOTE,
  formatOdds,
  formatPercent,
  levelOf,
  botText,
  levelReason,
  marketRules,
  optionLabel,
  valueText,
} from "@/lib/sports";
import type {
  SportsBankrollResponse,
  SportsEvaluationItem,
  SportsParlayEvaluationResponse,
  SportsParlayItem,
} from "@/lib/types/sports";

export const PARLAY_NOTE =
  "Una combinada multiplica también el margen de la casa: la cuota total sube, y la probabilidad de acertarla baja.";

export const PARLAY_REFUND_NOTE =
  "Si una selección se devuelve (partido aplazado, cancelado o sin terminar a los 7 días, un jugador que no juega o un empate en «Empate no válido»), sale de la combinada y la cuota se recalcula sin ella; si todas se devuelven, se devuelve el monto.";

/** "2" → "La selección 2"; "1, 3" → "Las selecciones 1 y 3". */
function selecciones(result: SportsParlayEvaluationResponse, son: (e: SportsEvaluationItem) => boolean) {
  const cuales = result.legs.flatMap((leg, i) => (son(leg.evaluation) ? [i + 1] : []));
  const varias = cuales.length > 1;
  return {
    varias,
    texto: varias
      ? `Las selecciones ${cuales.slice(0, -1).join(", ")} y ${cuales[cuales.length - 1]}`
      : `La selección ${cuales[0]}`,
    hay: cuales.length > 0,
  };
}

/** El veredicto en palabras; el motivo concreto va en el detalle. */
function motivo(result: SportsParlayEvaluationResponse, stop: boolean): string {
  const faltan = selecciones(result, (e) => e.missing.length > 0);
  if (faltan.hay) {
    return `${faltan.texto} no ${faltan.varias ? "tienen" : "tiene"} información suficiente: todavía no se puede evaluar la combinada.`;
  }
  return botText(result, stop);
}

/** Las selecciones que no se recomendarían por sí solas, si el conjunto sí; null si no hay. */
function sinValorPropio(result: SportsParlayEvaluationResponse): string | null {
  const sinValor = selecciones(result, (e) => e.decision !== "RECOMMEND");
  if (result.decision !== "RECOMMEND" || !sinValor.hay) return null;
  return `${sinValor.texto} no ${sinValor.varias ? "se recomendarían" : "se recomendaría"} por sí ${sinValor.varias ? "solas" : "sola"}: el nivel es el del conjunto.`;
}

export function ParlayCard({
  result,
  bankroll,
  onRegistered,
}: {
  result: SportsParlayEvaluationResponse;
  bankroll: SportsBankrollResponse | null;
  onRegistered: (parlay: SportsParlayItem) => void;
}) {
  const recomienda = result.decision === "RECOMMEND";
  // Como en la sencilla: sin margen en el capital real el análisis sigue, sin decir "Apostar".
  const parar = Boolean(bankroll?.real?.stop_reason);
  const level = levelOf(result);
  const edge = result.edge;
  const flojas = sinValorPropio(result);
  // Las reglas propias de los mercados elegidos (la prórroga, las amarillas...), una vez cada una.
  const rules = [...new Set(result.legs.flatMap((leg) => marketRules(leg.evaluation) ?? []))];

  return (
    <Card className={recomienda && !parar ? "border-gold/50" : ""}>
      <div data-testid="tarjeta-combinada">
        <CardTitle>Evaluación de tu apuesta</CardTitle>
        <p className="text-xs text-muted">Se evalúa como conjunto, con tu cuota total</p>
        {level ? (
          <div className="mt-4">
            <LevelBadge level={level} />
            <Notice>{EVALUATED_LINE}</Notice>
          </div>
        ) : null}
        <p data-testid="veredicto-combinada" className="mt-4 text-2xl font-bold leading-tight text-white">
          {level ? (
            <>
              <span className="text-gold">Tu combinada:</span> {result.legs.length} selecciones
            </>
          ) : (
            "Combinada pendiente de análisis"
          )}
        </p>
        {recomienda && parar ? (
          <div className="mt-3">
            <AnalysisStopNotice state={bankroll?.real ?? null} />
          </div>
        ) : null}

        <dl className="mt-4 grid grid-cols-2 gap-4 rounded-lg border border-edge bg-ink-sunken px-3.5 py-3.5">
          {result.model_probability !== null ? (
            <Dato label={HIT_LABEL} big nota={`De acertar todas las selecciones. ${HIT_NOTE}`}>
              {formatPercent(result.model_probability)}
            </Dato>
          ) : null}
          <Dato label="Tu cuota total" big nota="Ingresada por ti: tus cuotas, multiplicadas.">
            {formatOdds(result.total_odds)}
          </Dato>
        </dl>
        <BotSays>{motivo(result, parar)}</BotSays>
        {flojas ? (
          <p data-testid="selecciones-flojas" className="mt-2 text-sm text-muted">
            {flojas}
          </p>
        ) : null}

        <ol className="mt-3 space-y-2">
          {result.legs.map((leg, i) => {
            const e = leg.evaluation;
            return (
              <li key={leg.recommendation_id} data-testid={`fila-seleccion-${i + 1}`}>
                <details className="rounded-lg border border-edge bg-ink-sunken">
                  <summary className="flex cursor-pointer items-center justify-between gap-3 px-3.5 py-3">
                    <span className="min-w-0">
                      <span className="mb-1.5 block">
                        <EventCrests event={leg.event} />
                      </span>
                      <span className="block text-xs text-muted">
                        Selección {i + 1} · {leg.event.home} vs. {leg.event.away}
                      </span>
                      <span className="mt-0.5 block text-sm font-bold text-white">{optionLabel(e, leg.event)}</span>
                      <span className="mt-1.5 flex flex-wrap items-center gap-2">
                        <LevelBadge level={levelOf(e)} small />
                        <span className="text-sm tabular-nums text-muted">
                          {e.odds !== null ? `Cuota ${formatOdds(e.odds)}` : ""}
                          {e.missing.length > 0 ? " · Pendiente de análisis" : ""}
                        </span>
                      </span>
                    </span>
                    <span aria-hidden className="text-muted transition-transform [[open]>summary>&]:rotate-180">
                      ▾
                    </span>
                  </summary>
                  <div className="px-3.5 pb-3.5">
                    <OptionBody event={leg.event} evaluation={e} oddsSource="user" embedded />
                  </div>
                </details>
              </li>
            );
          })}
        </ol>

        <DetailToggle>
          {result.model_probability !== null && result.market_probability !== null ? (
            <dl className="grid gap-2 rounded-lg border border-edge bg-ink-sunken px-3.5 py-3 sm:grid-cols-2">
              <Dato label="Estimación estadística" nota="De la combinada entera, a partir de resultados anteriores.">
                {formatPercent(result.model_probability)}
              </Dato>
              <Dato label="La cuota total implica, con el margen de la casa">
                {formatPercent(result.market_probability)}
              </Dato>
            </dl>
          ) : null}
          {edge !== null ? (
            <p className="mt-2 text-sm text-muted">
              {levelReason(result, true)} {valueText(edge, false)}
            </p>
          ) : null}
          <p className="mt-3 text-xs leading-relaxed text-muted">{PARLAY_NOTE}</p>
        </DetailToggle>
        {level ? (
          <RulesToggle>
            <p>{PARLAY_REFUND_NOTE}</p>
            {rules.map((rule) => (
              <p key={rule}>{rule}</p>
            ))}
          </RulesToggle>
        ) : null}

        <div className="mt-4">
          <ParlayRegister result={result} bankroll={bankroll} onRegistered={onRegistered} />
        </div>
      </div>
    </Card>
  );
}

function ParlayRegister({
  result,
  bankroll,
  onRegistered,
}: {
  result: SportsParlayEvaluationResponse;
  bankroll: SportsBankrollResponse | null;
  onRegistered: (parlay: SportsParlayItem) => void;
}) {
  const { withToken } = useSession();
  const [open, setOpen] = useState(false);
  const [simulated, setSimulated] = useState(false);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<SportsParlayItem | null>(null);

  const [limit, setLimit] = useState<string | null>(null);
  const stake = useStake(bankroll, simulated);

  if (done) {
    return (
      <SuccessBox
        message={`${done.simulated ? "Combinada simulada registrada" : "Combinada registrada"}: ${registeredStake(done)} a cuota total ${formatOdds(done.total_odds)}.`}
      />
    );
  }

  if (!open) {
    return (
      <Button className="w-full" onClick={() => setOpen(true)}>
        Registrar combinada
      </Button>
    );
  }

  async function submit(withoutStake = false) {
    setError(null);
    setLimit(null);
    if (withoutStake) stake.setText("");
    const amount = withoutStake ? { stake_cents: null, currency: null } : stake.read();
    if ("error" in amount) {
      setError(amount.error);
      return;
    }
    setPending(true);
    try {
      const parlay = await withToken((t) =>
        sportsApi.registerParlay(t, { analysis_id: result.id, ...amount, simulated }),
      );
      setDone(parlay);
      onRegistered(parlay);
    } catch (e) {
      if (isLimitError(e)) {
        setLimit(e.message);
      } else if (e instanceof ApiError) {
        const leg = (e.detail as { leg?: unknown } | undefined)?.leg;
        setError(typeof leg === "number" ? `Selección ${leg + 1}: ${e.message}` : e.message);
      } else {
        setError("No se pudo registrar la combinada");
      }
    } finally {
      setPending(false);
    }
  }

  return (
    <form
      className="space-y-3 rounded-lg border border-edge bg-ink-sunken p-3.5"
      onSubmit={(e) => {
        e.preventDefault();
        void submit();
      }}
    >
      <p className="text-sm font-bold text-white">Registrar la combinada que hiciste en tu casa</p>
      <p className="text-xs text-muted">
        Se registra con la cuota total de este análisis, {formatOdds(result.total_odds)}.
      </p>
      <Checkbox
        checked={simulated}
        onChange={(e) => {
          setSimulated(e.target.checked);
          setLimit(null);
        }}
      >
        Apuesta simulada, sin dinero real
      </Checkbox>
      <StakeFields stake={stake} onChange={() => setLimit(null)} />
      {limit ? (
        <LimitRejected
          message={limit}
          pending={pending}
          onWithout={() => void submit(true)}
          onChange={() => setLimit(null)}
        />
      ) : null}
      {error ? <ErrorBox message={error} /> : null}
      {limit ? null : (
        <div className="flex flex-wrap gap-2">
          <Button type="submit" disabled={pending}>
            {pending ? "Guardando…" : "Guardar combinada"}
          </Button>
          <Button type="button" variant="ghost" onClick={() => setOpen(false)}>
            Cancelar
          </Button>
        </div>
      )}
    </form>
  );
}
