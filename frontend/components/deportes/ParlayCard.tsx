"use client";

/**
 * La tarjeta de una combinada analizada (`POST /sports/parlays/evaluate`).
 *
 * "Apostar" solo si cada selección lo es por sí sola; si no, "No apostar" y
 * cuáles fallan, con el mismo motivo que da la tarjeta de una apuesta sencilla.
 * La combinada no tiene nivel propio ni umbral: lleva la cuota total, la
 * estimación junto a la probabilidad de la cuota (siempre las dos, o ninguna) y
 * lo que paga de más o de menos que la estimación. Al pie, registrarla.
 */

import Link from "next/link";
import { useState, type ReactNode } from "react";

import { ProbabilityPair, edgeText, noBetReason } from "@/components/deportes/AnalysisCard";
import { StakeField, StopNotice, useStake } from "@/components/deportes/BetForm";
import { Button, Card, Checkbox, ErrorBox, SuccessBox } from "@/components/ui";
import { ApiError, sportsApi } from "@/lib/api-client";
import { formatMoney, parseMoneyToCents } from "@/lib/money";
import { useSession } from "@/lib/session";
import {
  BAND_LABELS,
  SPORTS_DISCLAIMER,
  STOP_LABELS,
  formatOdds,
  formatPercent,
  optionLabel,
} from "@/lib/sports";
import type {
  SportsBankrollResponse,
  SportsParlayEvaluationResponse,
  SportsParlayItem,
} from "@/lib/types/sports";

export const PARLAY_NOTE =
  "Una combinada multiplica también el margen de la casa: la cuota total sube, y la probabilidad de acertarla baja.";

export const PARLAY_REFUND_NOTE =
  "Si una selección se devuelve (partido aplazado, cancelado o sin terminar a los 7 días, o un jugador que no juega), sale de la combinada y la cuota se recalcula sin ella; si todas se devuelven, se devuelve el monto.";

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
  // Como en la sencilla: con el capital real en estado de parar, ese estado ocupa el lugar de la recomendación.
  const parar = recomienda ? (bankroll?.real?.stop_reason ?? null) : null;
  const conProbabilidades = result.model_probability !== null && result.market_probability !== null;
  const edge = result.edge;
  const fallan = result.failing_legs.map((i) => i + 1);

  return (
    <Card className={recomienda && !parar ? "border-gold/50" : ""}>
      <div data-testid="tarjeta-combinada">
        <p className="text-xs text-muted">Combinada de {result.legs.length} selecciones</p>
        <p data-testid="veredicto-combinada" className="mt-2 text-2xl font-bold leading-tight text-white sm:text-3xl">
          {parar ? (STOP_LABELS[parar] ?? "Dejar de apostar") : recomienda ? "Apostar" : "No apostar"}
        </p>
        <p className="mt-2 text-sm text-white">
          {parar ? (
            <>
              Sugerencia: deja de apostar con dinero real. Puedes revisar tus límites en{" "}
              <Link href="/deportes/capital" className="font-bold text-gold hover:text-gold-soft">
                Gestión de capital
              </Link>
              .
            </>
          ) : recomienda ? (
            "Cada selección llega por sí sola a su cuota mínima, sin pasar de la cuota máxima."
          ) : (
            `${
              fallan.length === 1
                ? `La selección ${fallan[0]} no pasa por sí sola`
                : `Las selecciones ${fallan.slice(0, -1).join(", ")} y ${fallan[fallan.length - 1]} no pasan por sí solas`
            }: una combinada solo se recomienda si cada selección lo es.`
          )}
        </p>

        <p className="mt-4 text-lg font-bold tabular-nums text-white">Cuota total {formatOdds(result.total_odds)}</p>

        {conProbabilidades ? (
          <dl className="mt-3 grid gap-2 rounded-lg border border-edge bg-ink-sunken px-3.5 py-3 sm:grid-cols-2">
            <Dato label="Estimación estadística" nota="De la combinada entera, a partir de resultados anteriores.">
              {formatPercent(result.model_probability ?? 0)}
            </Dato>
            <Dato label="La cuota total implica, con el margen de la casa">
              {formatPercent(result.market_probability ?? 0)}
            </Dato>
          </dl>
        ) : null}
        {edge !== null ? (
          <p className="mt-2 text-sm text-muted">
            {edge >= 0
              ? `La cuota total paga ${formatPercent(edge)} más que la estimación.`
              : `La cuota total paga ${formatPercent(-edge)} menos que la estimación.`}
          </p>
        ) : null}

        <p className="mt-3 text-xs leading-relaxed text-muted">{PARLAY_NOTE}</p>
        <p className="mt-2 text-xs leading-relaxed text-muted">{PARLAY_REFUND_NOTE}</p>

        <ol className="mt-4 space-y-2">
          {result.legs.map((leg, i) => {
            const e = leg.evaluation;
            const ok = e.decision === "RECOMMEND";
            return (
              <li
                key={leg.recommendation_id}
                data-testid={`fila-seleccion-${i + 1}`}
                className="rounded-lg border border-edge bg-ink-sunken px-3.5 py-3"
              >
                <p className="text-xs text-muted">
                  Selección {i + 1} · {leg.event.home} vs. {leg.event.away}
                </p>
                <p className="mt-0.5 text-sm font-bold text-white">{optionLabel(e, leg.event)}</p>
                <div className="mt-1 flex flex-wrap items-center gap-2 text-sm">
                  {e.odds !== null ? <span className="tabular-nums text-muted">Cuota {formatOdds(e.odds)}</span> : null}
                  {e.band !== "none" ? (
                    <span className="rounded-full border border-gold/60 bg-gold/10 px-2.5 py-0.5 text-xs font-bold uppercase tracking-wider text-gold">
                      {BAND_LABELS[e.band]}
                    </span>
                  ) : null}
                  <span className={`font-bold ${ok ? "text-white" : "text-table-red"}`}>
                    {ok ? "Apostar" : "No apostar"}
                  </span>
                </div>
                {!ok ? <p className="mt-1 text-sm text-white">{noBetReason(e, leg.event, "user")}</p> : null}
                <ProbabilityPair evaluation={e} className="mt-2" />
                {e.edge !== null ? <p className="mt-1 text-xs text-muted">{edgeText(e.edge)}</p> : null}
              </li>
            );
          })}
        </ol>

        <div className="mt-4">
          <ParlayRegister result={result} bankroll={bankroll} onRegistered={onRegistered} />
        </div>

        <p className="mt-5 border-t border-edge pt-3 text-xs leading-relaxed text-muted">{SPORTS_DISCLAIMER}</p>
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

  const settings = bankroll?.settings ?? null;
  const { state, stakeText, setStake, reset, parado } = useStake(bankroll, simulated);

  if (done) {
    return (
      <SuccessBox
        message={`${done.simulated ? "Combinada simulada registrada" : "Combinada registrada"}: ${formatMoney(done.stake_cents, done.currency)} a cuota total ${formatOdds(done.total_odds)}.`}
      />
    );
  }

  if (!open) {
    return (
      <Button variant="ghost" onClick={() => setOpen(true)}>
        Registrar combinada
      </Button>
    );
  }

  if (!settings) {
    return (
      <p className="text-sm text-muted">
        Para registrar combinadas,{" "}
        <Link href="/deportes/capital" className="font-bold text-gold hover:text-gold-soft">
          configura tu capital
        </Link>{" "}
        primero.
      </p>
    );
  }

  async function submit() {
    setError(null);
    const stakeCents = parseMoneyToCents(stakeText);
    if (!stakeCents) {
      setError("Escribe el monto que apostaste.");
      return;
    }
    setPending(true);
    try {
      const parlay = await withToken((t) =>
        sportsApi.registerParlay(t, { analysis_id: result.id, stake_cents: stakeCents, simulated }),
      );
      setDone(parlay);
      onRegistered(parlay);
    } catch (e) {
      if (e instanceof ApiError) {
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
          reset();
        }}
      >
        Apuesta simulada, sin dinero real
      </Checkbox>
      {parado ? (
        <StopNotice reason={parado} simulated={simulated} />
      ) : (
        <StakeField value={stakeText} onChange={setStake} state={state} currency={settings.currency} />
      )}
      {error ? <ErrorBox message={error} /> : null}
      {parado ? null : (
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

function Dato({ label, nota, children }: { label: string; nota?: string; children: ReactNode }) {
  return (
    <div>
      <dt className="text-xs text-muted">{label}</dt>
      <dd className="text-lg font-bold tabular-nums text-white">{children}</dd>
      {nota ? <dd className="text-xs text-muted">{nota}</dd> : null}
    </div>
  );
}
