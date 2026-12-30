"use client";

/**
 * Registrar una apuesta que el usuario hizo en su casa, con su cuota real y, si
 * quiere, el monto (`StakeFields`). No hace falta tener capital configurado. El
 * registro es opcional: el análisis se puede consultar sin apostar, y la decisión
 * final es siempre del usuario.
 *
 * - La apuesta apunta a la recomendación analizada (`recommendation_id`): la
 *   del día o un "Analizar mi apuesta". Desde "Analizar un partido" no hay
 *   fila guardada, así que antes se evalúa la opción con la cuota analizada
 *   (`POST /sports/evaluate`), como lo pide la API.
 * - Si la cuota escrita difiere de la analizada en más de 0,05, el servidor
 *   responde 409 `odds_changed` con la evaluación nueva: se muestra y se pide
 *   confirmar antes de guardar (foco 4 de la revisión).
 * - Real o simulada, nunca mezcladas.
 */

import { useState } from "react";

import { LimitRejected, StakeFields, isLimitError, useStake } from "@/components/deportes/StakeFields";
import { Button, Checkbox, ErrorBox, Field, SuccessBox } from "@/components/ui";
import { ApiError, sportsApi } from "@/lib/api-client";
import { formatMoney } from "@/lib/money";
import { formatOdds } from "@/lib/sports";
import { useSession } from "@/lib/session";
import type {
  SportsBankrollResponse,
  SportsBetItem,
  SportsEvaluationItem,
  SportsEventItem,
} from "@/lib/types/sports";

type Option = Pick<SportsEvaluationItem, "market_key" | "period" | "set_number" | "line" | "selection" | "player_id">;

/** Una cuota escrita a mano (`2,10` o `2.10`) como la espera la API; null si no es válida. */
export function parseOdds(text: string): string | null {
  const match = /^(\d{1,4})(?:[.,](\d{1,3}))?$/.exec(text.trim());
  if (!match) return null;
  const value = `${match[1]}.${(match[2] ?? "").padEnd(3, "0")}`;
  return Number(value) > 1 && Number(value) <= 1000 ? value : null;
}

/** Una cuota de la API para un campo: `3` → `3.00`. */
function oddsInput(odds: number): string {
  return odds.toFixed(2);
}

/** "5.000 COP", o "sin monto". */
export function registeredStake(b: { stake_cents: number | null; currency: string | null }): string {
  return b.stake_cents !== null && b.currency !== null ? formatMoney(b.stake_cents, b.currency) : "sin monto";
}

export function BetForm({
  event,
  option,
  analyzedOdds,
  recommendationId,
  bankroll,
  onRegistered,
  onOpen,
  allowSimulated = true,
}: {
  event: SportsEventItem;
  option: Option;
  /** La cuota con la que se analizó (la de las casas o la del usuario). */
  analyzedOdds: number | null;
  /** La recomendación guardada; sin ella se evalúa antes de registrar (modo 2). */
  recommendationId?: string;
  bankroll: SportsBankrollResponse | null;
  onRegistered: (bet: SportsBetItem) => void;
  /** Se abrió el formulario (en vivo, la página deja fija esta opción). */
  onOpen?: () => void;
  /** Con el partido en juego, una simulada va solo con la recomendación en vivo. */
  allowSimulated?: boolean;
}) {
  const { withToken } = useSession();
  const [open, setOpen] = useState(false);
  const [simulated, setSimulated] = useState(false);
  const [odds, setOdds] = useState(analyzedOdds !== null ? oddsInput(analyzedOdds) : "");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [changed, setChanged] = useState<SportsEvaluationItem | null>(null);
  const [savedId, setSavedId] = useState<string | null>(recommendationId ?? null);
  const [done, setDone] = useState<SportsBetItem | null>(null);

  const [limit, setLimit] = useState<string | null>(null);
  const stake = useStake(bankroll, simulated);

  if (done) {
    return (
      <SuccessBox
        message={`${done.simulated ? "Apuesta simulada registrada" : "Apuesta registrada"}: ${registeredStake(done)} a ${formatOdds(done.odds)}.`}
      />
    );
  }

  if (!open) {
    return (
      <Button
        className="w-full"
        onClick={() => {
          setOpen(true);
          onOpen?.();
        }}
      >
        Registrar apuesta
      </Button>
    );
  }

  async function submit(confirm: boolean, withoutStake = false) {
    setError(null);
    setLimit(null);
    const oddsValue = parseOdds(odds);
    if (withoutStake) stake.setText("");
    const amount = withoutStake ? { stake_cents: null, currency: null } : stake.read();
    if (!oddsValue) {
      setError("Escribe la cuota decimal de tu casa, mayor que 1 (por ejemplo 1,85).");
      return;
    }
    if ("error" in amount) {
      setError(amount.error);
      return;
    }
    setPending(true);
    try {
      let recId = savedId;
      if (!recId) {
        // Modo 2: se guarda primero la opción con la cuota analizada.
        const analyzed = analyzedOdds !== null ? (parseOdds(analyzedOdds.toFixed(3)) ?? oddsValue) : oddsValue;
        const evaluated = await withToken((t) =>
          sportsApi.evaluate(t, {
            event_id: event.id,
            market_key: option.market_key,
            period: option.period,
            set_number: option.set_number,
            line: option.line,
            selection: option.selection,
            player_id: option.player_id,
            odds: analyzed,
          }),
        );
        recId = evaluated.id;
        setSavedId(recId);
      }
      const bet = await withToken((t) =>
        sportsApi.registerBet(t, {
          event_id: event.id,
          market_key: option.market_key,
          period: option.period,
          set_number: option.set_number,
          line: option.line,
          selection: option.selection,
          player_id: option.player_id,
          odds: oddsValue,
          ...amount,
          simulated,
          recommendation_id: recId,
          confirm_new_odds: confirm,
        }),
      );
      setDone(bet);
      onRegistered(bet);
    } catch (e) {
      if (e instanceof ApiError && e.code === "odds_changed") {
        const detail = e.detail as { evaluation?: SportsEvaluationItem } | undefined;
        setChanged(detail?.evaluation ?? null);
      } else if (isLimitError(e)) {
        setChanged(null);
        setLimit(e.message);
      } else {
        setError(e instanceof ApiError ? e.message : "No se pudo registrar la apuesta");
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
        void submit(false);
      }}
    >
      <p className="text-sm font-bold text-white">Registrar la apuesta que hiciste en tu casa</p>
      {allowSimulated ? (
        <Checkbox
          checked={simulated}
          onChange={(e) => {
            setSimulated(e.target.checked);
            setChanged(null);
            setLimit(null);
          }}
        >
          Apuesta simulada, sin dinero real
        </Checkbox>
      ) : null}
      <Field
        label="Tu cuota"
        inputMode="decimal"
        value={odds}
        onChange={(e) => {
          setOdds(e.target.value);
          setChanged(null);
        }}
        hint="La cuota decimal de tu casa, la real."
      />
      <StakeFields stake={stake} onChange={() => setLimit(null)} />
      {changed ? (
        <div className="rounded-lg border border-gold/50 bg-gold/10 px-3.5 py-3 text-sm text-white">
          <p className="font-bold">La cuota cambió: se volvió a evaluar.</p>
          <p className="mt-1 text-muted">
            Con {formatOdds(Number(parseOdds(odds) ?? 0))}:{" "}
            {changed.decision === "RECOMMEND"
              ? "sigue llegando a la cuota mínima"
              : "ya no llega a la cuota mínima (No apostar)"}
            {changed.min_odds !== null ? `; la mínima es ${formatOdds(changed.min_odds)}` : ""}.
          </p>
          <div className="mt-3 flex flex-wrap gap-2">
            <Button type="button" disabled={pending} onClick={() => void submit(true)}>
              Registrar con esta cuota
            </Button>
            <Button type="button" variant="ghost" onClick={() => setChanged(null)}>
              Corregir la cuota
            </Button>
          </div>
        </div>
      ) : null}
      {limit ? (
        <LimitRejected
          message={limit}
          pending={pending}
          onWithout={() => void submit(false, true)}
          onChange={() => setLimit(null)}
        />
      ) : null}
      {error ? <ErrorBox message={error} /> : null}
      {changed || limit ? null : (
        <div className="flex flex-wrap gap-2">
          <Button type="submit" disabled={pending}>
            {pending ? "Guardando…" : "Guardar apuesta"}
          </Button>
          <Button type="button" variant="ghost" onClick={() => setOpen(false)}>
            Cancelar
          </Button>
        </div>
      )}
    </form>
  );
}
