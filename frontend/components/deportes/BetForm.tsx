"use client";

/**
 * Registrar una apuesta que el usuario hizo en su casa, con su cuota y su monto
 * reales (Fase 6, tarea 9 en la API). Opcional: el análisis se puede consultar
 * sin apostar, y la decisión final es siempre del usuario.
 *
 * - La apuesta apunta a la recomendación analizada (`recommendation_id`): la
 *   del día o un "Analizar mi apuesta". Desde "Analizar un partido" no hay
 *   fila guardada, así que antes se evalúa la opción con la cuota analizada
 *   (`POST /sports/evaluate`), como lo pide la API.
 * - Si la cuota escrita difiere de la analizada en más de 0,05, el servidor
 *   responde 409 `odds_changed` con la evaluación nueva: se muestra y se pide
 *   confirmar antes de guardar (foco 4 de la revisión).
 * - Real o simulada, nunca mezcladas. Con la cuenta en estado de parar no se
 *   ofrece monto.
 */

import Link from "next/link";
import { useState } from "react";

import { Button, Checkbox, ErrorBox, Field, SuccessBox } from "@/components/ui";
import { ApiError, sportsApi } from "@/lib/api-client";
import { centsToInput, formatMoney, parseMoneyToCents } from "@/lib/money";
import { formatOdds, overMaxOdds, STOP_LABELS } from "@/lib/sports";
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

type BankrollState = NonNullable<SportsBankrollResponse["real"]>;

/** El monto de un formulario de registro: el que sugiere el capital, o el que escribe el usuario. */
export function useStake(bankroll: SportsBankrollResponse | null, simulated: boolean) {
  const [stake, setStake] = useState<string | null>(null);
  const state: BankrollState | null = (simulated ? bankroll?.simulated : bankroll?.real) ?? null;
  const suggested = state ? (state.next_stake_fits ? state.next_stake_cents : state.max_stake_cents) : 0;
  return {
    state,
    stakeText: stake ?? (suggested > 0 ? centsToInput(suggested) : ""),
    setStake,
    /** Vuelve al monto sugerido (al cambiar entre real y simulada). */
    reset: () => setStake(null),
    parado: state?.stop_reason ?? null,
  };
}

/** El aviso que ocupa el lugar de los montos cuando el capital está en estado de parar. */
export function StopNotice({ reason, simulated }: { reason: string; simulated: boolean }) {
  return (
    <p className="text-sm font-bold text-table-red">
      {STOP_LABELS[reason]}: no se ofrecen más montos en {simulated ? "la simulación" : "dinero real"}.
    </p>
  );
}

/** El campo del monto, con lo que permiten los límites. */
export function StakeField({
  value,
  onChange,
  state,
  currency,
}: {
  value: string;
  onChange: (value: string) => void;
  state: BankrollState | null;
  currency: string;
}) {
  return (
    <Field
      label="Monto"
      inputMode="decimal"
      value={value}
      onChange={(e) => onChange(e.target.value)}
      hint={`En ${currency}. ${state ? `Tus límites permiten hasta ${formatMoney(state.max_stake_cents, currency)}.` : ""}`}
    />
  );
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

  const settings = bankroll?.settings ?? null;
  const { state, stakeText, setStake, reset, parado } = useStake(bankroll, simulated);

  if (done) {
    return (
      <SuccessBox
        message={`${done.simulated ? "Apuesta simulada registrada" : "Apuesta registrada"}: ${formatMoney(done.stake_cents, done.currency)} a ${formatOdds(done.odds)}.`}
      />
    );
  }

  if (!open) {
    return (
      <Button
        variant="ghost"
        onClick={() => {
          setOpen(true);
          onOpen?.();
        }}
      >
        Registrar apuesta
      </Button>
    );
  }

  if (!settings) {
    return (
      <p className="text-sm text-muted">
        Para registrar apuestas,{" "}
        <Link href="/deportes/capital" className="font-bold text-gold hover:text-gold-soft">
          configura tu capital
        </Link>{" "}
        primero.
      </p>
    );
  }

  async function submit(confirm: boolean) {
    setError(null);
    const oddsValue = parseOdds(odds);
    const stakeCents = parseMoneyToCents(stakeText);
    if (!oddsValue) {
      setError("Escribe la cuota decimal de tu casa, mayor que 1 (por ejemplo 1,85).");
      return;
    }
    if (!stakeCents) {
      setError("Escribe el monto que apostaste.");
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
          stake_cents: stakeCents,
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
            reset();
            setChanged(null);
          }}
        >
          Apuesta simulada, sin dinero real
        </Checkbox>
      ) : null}
      {parado ? (
        <StopNotice reason={parado} simulated={simulated} />
      ) : (
        <div className="grid gap-3 sm:grid-cols-2">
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
          <StakeField value={stakeText} onChange={setStake} state={state} currency={settings.currency} />
        </div>
      )}
      {changed ? (
        <div className="rounded-lg border border-gold/50 bg-gold/10 px-3.5 py-3 text-sm text-white">
          <p className="font-bold">La cuota cambió: se volvió a evaluar.</p>
          <p className="mt-1 text-muted">
            Con {formatOdds(Number(parseOdds(odds) ?? 0))}:{" "}
            {changed.decision === "RECOMMEND"
              ? "sigue llegando a la cuota mínima"
              : overMaxOdds(changed)
                ? `pasa de la cuota máxima que se recomienda, ${formatOdds(changed.max_odds ?? 0)} (No apostar)`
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
      {error ? <ErrorBox message={error} /> : null}
      {changed || parado ? null : (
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
