"use client";

/**
 * Los campos de una apuesta de "Analizar mi apuesta": mercado, tramo, set,
 * jugador (en los mercados de jugador de la NBA), opción, línea y la cuota de
 * la casa. Los usa la apuesta sencilla y cada selección de una combinada.
 *
 * Es un componente controlado: el borrador (`LegDraft`) vive en quien lo usa.
 * El partido se elige aparte (`EventPicker`) y llega en el borrador.
 */

import { useEffect, useEffectEvent, useMemo, useState } from "react";

import { parseOdds } from "@/components/deportes/BetForm";
import { Field } from "@/components/ui";
import { sportsApi } from "@/lib/api-client";
import {
  isPlayerMarket,
  marketNeedsLine,
  marketsOf,
  periodLabel,
  selectionLabel,
  type Period,
} from "@/lib/sports";
import { useSession } from "@/lib/session";
import type { SportsEvaluateRequest, SportsEventItem, SportsPlayerItem } from "@/lib/types/sports";

export interface LegDraft {
  event: SportsEventItem | null;
  marketKey: string;
  period: Period;
  setNumber: number;
  selection: string;
  line: string;
  odds: string;
  playerId: string;
}

export const EMPTY_LEG: LegDraft = {
  event: null,
  marketKey: "",
  period: "full",
  setNumber: 1,
  selection: "",
  line: "",
  odds: "",
  playerId: "",
};

/** Deja elegido un mercado del deporte, con su primer tramo y su primera opción. */
export function withMarket(draft: LegDraft, sport: SportsEventItem["sport"], key: string): LegDraft {
  const m = marketsOf(sport).find((x) => x.key === key) ?? marketsOf(sport)[0];
  return {
    ...draft,
    marketKey: m?.key ?? "",
    period: m?.periods[0] ?? "full",
    selection: m?.selections[0] ?? "",
  };
}

/** Elige el partido. Si es del mismo deporte se conserva el mercado elegido. */
export function withEvent(draft: LegDraft, event: SportsEventItem): LegDraft {
  const next: LegDraft = {
    ...draft,
    event,
    playerId: event.id !== draft.event?.id ? "" : draft.playerId,
  };
  return withMarket(next, event.sport, event.sport === draft.event?.sport ? draft.marketKey : "");
}

/** Una línea escrita a mano (`9,5`, `-3`) como la espera la API; null si no es un número de un decimal. */
export function parseLine(text: string): string | null {
  const match = /^([+-]?\d{1,3})(?:[.,](\d))?$/.exec(text.trim());
  if (!match) return null;
  return match[2] ? `${match[1]}.${match[2]}` : match[1];
}

/** La petición de la API a partir del borrador, o el motivo por el que todavía no se puede armar. */
export function buildLegRequest(
  draft: LegDraft,
): { request: SportsEvaluateRequest; error: null } | { request: null; error: string } {
  const { event } = draft;
  const spec = event ? (marketsOf(event.sport).find((m) => m.key === draft.marketKey) ?? null) : null;
  if (!event || !spec) return { request: null, error: "Elige el partido." };
  const oddsValue = parseOdds(draft.odds);
  if (!oddsValue) {
    return { request: null, error: "Escribe la cuota decimal de tu casa, mayor que 1 (por ejemplo 1,85)." };
  }
  const needsPlayer = isPlayerMarket(spec.key);
  if (needsPlayer && !draft.playerId) return { request: null, error: "Elige el jugador." };
  let lineValue: string | null = null;
  if (marketNeedsLine(spec.key)) {
    lineValue = parseLine(draft.line);
    if (lineValue === null) {
      return {
        request: null,
        error: "Escribe la línea de tu casa, con un decimal como mucho (por ejemplo 9,5).",
      };
    }
  }
  return {
    request: {
      event_id: event.id,
      market_key: spec.key,
      period: draft.period,
      set_number: draft.period === "set" ? draft.setNumber : null,
      line: lineValue,
      selection: draft.selection,
      odds: oddsValue,
      player_id: needsPlayer ? draft.playerId : null,
    },
    error: null,
  };
}

const SELECT =
  "min-h-12 w-full rounded-lg border border-edge bg-ink-sunken px-3.5 py-2.5 text-base text-white outline-none focus:border-gold/60 sm:text-sm";

export function LegFields({
  value,
  onChange,
  onEdit,
}: {
  value: LegDraft;
  /** Recibe una función, porque la lista de jugadores llega sola y puede cruzarse con lo que escribe el usuario. */
  onChange: (update: (draft: LegDraft) => LegDraft) => void;
  /** Se llama cuando el usuario cambia un campo (no cuando llegan los jugadores). */
  onEdit?: (field: keyof LegDraft) => void;
}) {
  const { withToken } = useSession();
  const { event, marketKey, period } = value;
  const markets = useMemo(() => (event ? marketsOf(event.sport) : []), [event]);
  const spec = markets.find((m) => m.key === marketKey) ?? null;
  const needsPlayer = marketKey !== "" && isPlayerMarket(marketKey);
  const eventId = event?.id ?? null;

  /** Los jugadores del partido elegido, con el partido al que pertenecen. */
  const [loaded, setLoaded] = useState<{ eventId: string; list: SportsPlayerItem[] } | null>(null);
  const players = loaded && loaded.eventId === eventId ? loaded.list : null;

  const putPlayers = useEffectEvent((id: string, list: SportsPlayerItem[]) => {
    setLoaded({ eventId: id, list });
    onChange((d) => (list.some((p) => p.id === d.playerId) ? d : { ...d, playerId: list[0]?.id ?? "" }));
  });

  useEffect(() => {
    if (!eventId || !needsPlayer) return;
    let vigente = true;
    withToken((t) => sportsApi.players(t, eventId))
      .then((r) => {
        if (vigente) putPlayers(eventId, r.players);
      })
      .catch(() => {
        if (vigente) setLoaded({ eventId, list: [] });
      });
    return () => {
      vigente = false;
    };
  }, [eventId, needsPlayer, withToken]);

  function edit(field: keyof LegDraft, update: (draft: LegDraft) => LegDraft) {
    onChange(update);
    onEdit?.(field);
  }

  if (!event || !spec) return null;

  return (
    <div className="grid gap-3 sm:grid-cols-2">
      <Select
        label="Mercado"
        value={marketKey}
        onChange={(v) => edit("marketKey", (d) => withMarket(d, event.sport, v))}
      >
        {markets.map((m) => (
          <option key={m.key} value={m.key}>
            {m.label}
          </option>
        ))}
      </Select>
      {spec.periods.length > 1 ? (
        <Select label="Tramo" value={period} onChange={(v) => edit("period", (d) => ({ ...d, period: v as Period }))}>
          {spec.periods.map((p) => (
            <option key={p} value={p}>
              {periodLabel(p, event.sport)}
            </option>
          ))}
        </Select>
      ) : null}
      {period === "set" ? (
        <Select
          label="Set"
          value={String(value.setNumber)}
          onChange={(v) => edit("setNumber", (d) => ({ ...d, setNumber: Number(v) }))}
        >
          {[1, 2, 3, 4, 5].map((n) => (
            <option key={n} value={n}>
              Set {n}
            </option>
          ))}
        </Select>
      ) : null}
      {needsPlayer ? (
        players === null ? (
          <p className="text-sm text-muted sm:col-span-2">Cargando los jugadores del partido…</p>
        ) : players.length === 0 ? (
          <p className="text-sm text-muted sm:col-span-2">
            No hay jugadores registrados de este partido: los mercados de jugador son solo de la NBA.
          </p>
        ) : (
          <Select
            label="Jugador"
            value={value.playerId}
            onChange={(v) => edit("playerId", (d) => ({ ...d, playerId: v }))}
          >
            {players.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name} ({p.side === "home" ? event.home : event.away})
              </option>
            ))}
          </Select>
        )
      ) : null}
      <Select
        label="Opción"
        value={value.selection}
        onChange={(v) => edit("selection", (d) => ({ ...d, selection: v }))}
      >
        {spec.selections.map((s) => (
          <option key={s} value={s}>
            {selectionLabel(spec.key, s, event)}
          </option>
        ))}
      </Select>
      {marketNeedsLine(spec.key) ? (
        <Field
          label="Línea"
          inputMode="decimal"
          value={value.line}
          onChange={(e) => edit("line", (d) => ({ ...d, line: e.target.value }))}
          hint={
            spec.kind === "handicap"
              ? "La de la opción elegida, con su signo (por ejemplo -5,5)."
              : "Por ejemplo 9,5."
          }
        />
      ) : null}
      <Field
        label="Tu cuota"
        inputMode="decimal"
        value={value.odds}
        onChange={(e) => edit("odds", (d) => ({ ...d, odds: e.target.value }))}
        hint="La cuota decimal de tu casa."
      />
    </div>
  );
}

function Select({
  label,
  value,
  onChange,
  children,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  children: React.ReactNode;
}) {
  return (
    <label className="block">
      <span className="mb-1.5 block text-sm font-bold text-white">{label}</span>
      <select value={value} onChange={(e) => onChange(e.target.value)} className={SELECT}>
        {children}
      </select>
    </label>
  );
}
