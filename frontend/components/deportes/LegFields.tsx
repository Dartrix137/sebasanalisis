"use client";

/**
 * Los campos de una apuesta de "Analizar mi apuesta": mercado, equipo (los dos o
 * uno solo), tiempo de juego, set, jugador (en los mercados de jugador de la NBA),
 * opción, línea y la cuota de la casa. Solo salen los que pide el mercado. Los usa la apuesta sencilla y cada
 * selección de una combinada.
 *
 * El ámbito no se guarda: para la API, los goles de un equipo son otro mercado
 * (`football.team_goals`) y el lado va en la opción (`home_over`). Aquí se elige
 * aparte para que no parezcan lo mismo que los del partido.
 *
 * Es un componente controlado: el borrador (`LegDraft`) vive en quien lo usa.
 * El partido se elige aparte (`EventPicker`) y llega en el borrador.
 */

import { useEffect, useEffectEvent, useMemo, useState } from "react";

import { parseOdds } from "@/components/deportes/BetForm";
import { Field } from "@/components/ui";
import { sportsApi } from "@/lib/api-client";
import {
  baseMarket,
  isPlayerMarket,
  lineLabel,
  marketNeedsLine,
  marketsOf,
  periodLabel,
  pickableMarkets,
  selectionLabel,
  teamMarket,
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
  playerName: string;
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
  playerName: "",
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

type Scope = "all" | "home" | "away";

/** De quién es el dato de la apuesta: de los dos equipos o de uno. */
function scopeOf(draft: LegDraft): Scope {
  if (teamMarket(draft.marketKey)?.key !== draft.marketKey) return "all";
  return draft.selection.startsWith("home") ? "home" : "away";
}

/** Cambia el ámbito y conserva el "más" o "menos" y el período, si el mercado nuevo lo tiene. */
function withScope(draft: LegDraft, sport: SportsEventItem["sport"], scope: Scope): LegDraft {
  const key = scope === "all" ? baseMarket(draft.marketKey) : (teamMarket(draft.marketKey)?.key ?? draft.marketKey);
  const next = withMarket(draft, sport, key);
  const side = draft.selection.endsWith("under") ? "under" : "over";
  const periods = marketsOf(sport).find((m) => m.key === key)?.periods ?? [];
  return {
    ...next,
    period: periods.includes(draft.period) ? draft.period : next.period,
    selection: scope === "all" ? side : `${scope}_${side}`,
  };
}

/** Elige el partido. Si es del mismo deporte se conserva el mercado elegido. */
export function withEvent(draft: LegDraft, event: SportsEventItem): LegDraft {
  const next: LegDraft = {
    ...draft,
    event,
    ...(event.id !== draft.event?.id ? { playerId: "", playerName: "" } : {}),
  };
  return withMarket(next, event.sport, event.sport === draft.event?.sport ? draft.marketKey : "");
}

function withPlayer(draft: LegDraft, player: SportsPlayerItem | undefined): LegDraft {
  return { ...draft, playerId: player?.id ?? "", playerName: player?.name ?? "" };
}

/** Una línea escrita a mano (`9,5`, `-3`) como la espera la API; null si no es un número de dos decimales como mucho. */
export function parseLine(text: string): string | null {
  const match = /^([+-]?\d{1,3})(?:[.,](\d{1,2}))?$/.exec(text.trim());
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
        error: "Escribe la línea de tu casa, en números (por ejemplo 9,5).",
      };
    }
    const steps = spec.quarterLines ? 4 : 2;
    if (!Number.isInteger(Number(lineValue) * steps)) {
      return {
        request: null,
        error: spec.quarterLines
          ? `Esa línea va de cuarto en cuarto (por ejemplo ${spec.kind === "handicap" ? "-0,5, -0,75 o -1" : "2,5, 2,75 o 3"}).`
          : "La línea va de medio en medio (por ejemplo 9, 9,5 o 10).",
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

/** La instrucción del formulario (revisión final del cliente, p. 6). */
export const LEG_HINT = "Ingresa el mercado, la línea y la cuota tal como aparecen en tu casa de apuestas.";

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
  const markets = useMemo(() => (event ? pickableMarkets(event.sport) : []), [event]);
  const spec = event ? (marketsOf(event.sport).find((m) => m.key === marketKey) ?? null) : null;
  const scope = scopeOf(value);
  const needsPlayer = marketKey !== "" && isPlayerMarket(marketKey);
  const eventId = event?.id ?? null;
  const overUnder = scope !== "all" || (spec?.selections.every((s) => s === "over" || s === "under") ?? false);

  /** Los jugadores del partido elegido, con el partido al que pertenecen. */
  const [loaded, setLoaded] = useState<{ eventId: string; list: SportsPlayerItem[] } | null>(null);
  const players = loaded && loaded.eventId === eventId ? loaded.list : null;

  const putPlayers = useEffectEvent((id: string, list: SportsPlayerItem[]) => {
    setLoaded({ eventId: id, list });
    onChange((d) => (list.some((p) => p.id === d.playerId) ? d : withPlayer(d, list[0])));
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
        value={baseMarket(marketKey)}
        onChange={(v) => edit("marketKey", (d) => withMarket(d, event.sport, v))}
      >
        {markets.map((m) => (
          <option key={m.key} value={m.key}>
            {m.label}
          </option>
        ))}
      </Select>
      {teamMarket(marketKey) ? (
        <Select
          label={event.sport === "tennis" ? "Jugador(es)" : "Equipo(s)"}
          value={scope}
          onChange={(v) => edit("marketKey", (d) => withScope(d, event.sport, v as Scope))}
        >
          <option value="all">{event.sport === "tennis" ? "Los dos jugadores" : "Los dos equipos"}</option>
          <option value="home">{event.sport === "tennis" ? event.home : `Equipo local: ${event.home}`}</option>
          <option value="away">{event.sport === "tennis" ? event.away : `Equipo visitante: ${event.away}`}</option>
        </Select>
      ) : null}
      {spec.periods.length > 1 ? (
        <Select label="Tiempo de juego" value={period} onChange={(v) => edit("period", (d) => ({ ...d, period: v as Period }))}>
          {spec.periods.map((p) => (
            <option key={p} value={p}>
              {p === "full" ? "Todo el partido" : periodLabel(p, event.sport)}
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
            onChange={(v) => edit("playerId", (d) => withPlayer(d, players.find((p) => p.id === v)))}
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
        label={overUnder ? "Más o menos" : "Opción"}
        value={value.selection}
        onChange={(v) => edit("selection", (d) => ({ ...d, selection: v }))}
      >
        {spec.selections
          .filter((s) => scope === "all" || s.startsWith(scope))
          .map((s) => (
            <option key={s} value={s}>
              {scope === "all" ? selectionLabel(spec.key, s, event) : s.endsWith("over") ? "Más" : "Menos"}
            </option>
          ))}
      </Select>
      {marketNeedsLine(spec.key) ? (
        <Field
          label={lineLabel(spec.key)}
          inputMode="decimal"
          value={value.line}
          onChange={(e) => edit("line", (d) => ({ ...d, line: e.target.value }))}
          hint={
            spec.kind === "handicap"
              ? `La línea de la opción elegida, con su signo (por ejemplo ${spec.quarterLines ? "-0,75" : "-5,5"}).`
              : "La línea de tu casa (por ejemplo 9,5)."
          }
        />
      ) : null}
      <Field
        label="Cuota de tu casa"
        inputMode="decimal"
        value={value.odds}
        onChange={(e) => edit("odds", (d) => ({ ...d, odds: e.target.value }))}
        hint="La cuota decimal, por ejemplo 1,85."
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
