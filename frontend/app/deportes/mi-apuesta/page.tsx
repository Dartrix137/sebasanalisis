"use client";

/**
 * Analizar mi apuesta (modo 3): el usuario elige el partido y escribe su
 * apuesta (mercado, tramo, opción, línea y la cuota de su casa). El servidor
 * comprueba que el mercado sea compatible con el partido y la evalúa con esa
 * línea y esa cuota, sin cambiarlas (`POST /sports/evaluate`). Si no es
 * compatible, responde con el motivo y aquí se muestra tal cual.
 *
 * En los mercados de jugador de la NBA se elige además el jugador, de la lista
 * del partido (`GET /sports/events/{id}/players`).
 */

import { useCallback, useEffect, useMemo, useState } from "react";

import { AccessGate } from "@/components/AccessGate";
import { AnalysisCard } from "@/components/deportes/AnalysisCard";
import { BetForm, parseOdds } from "@/components/deportes/BetForm";
import { EventPicker } from "@/components/deportes/EventPicker";
import { SportsShell } from "@/components/deportes/SportsShell";
import { Button, ErrorBox, Field } from "@/components/ui";
import { ApiError, sportsApi } from "@/lib/api-client";
import {
  isPlayerMarket,
  marketNeedsLine,
  marketsOf,
  periodLabel,
  selectionLabel,
  type Period,
} from "@/lib/sports";
import { useSession } from "@/lib/session";
import type {
  SportsBankrollResponse,
  SportsEvaluationResponse,
  SportsEventItem,
  SportsPlayerItem,
} from "@/lib/types/sports";

export default function MiApuestaPage() {
  return (
    <AccessGate>
      <SportsShell
        title="Analizar mi apuesta"
        intro="Escribe la apuesta como la ves en tu casa: el mercado, la línea y la cuota decimal. La línea no se cambia por otra."
      >
        <MiApuesta />
      </SportsShell>
    </AccessGate>
  );
}

const SELECT =
  "min-h-12 w-full rounded-lg border border-edge bg-ink-sunken px-3.5 py-2.5 text-base text-white outline-none focus:border-gold/60 sm:text-sm";

/** Se lee al llegar la respuesta, nunca al pintar. */
function currentTime(): number {
  return Date.now();
}

/** Una línea escrita a mano (`9,5`, `-3`) como la espera la API; null si no es un número de un decimal. */
function parseLine(text: string): string | null {
  const match = /^([+-]?\d{1,3})(?:[.,](\d))?$/.exec(text.trim());
  if (!match) return null;
  return match[2] ? `${match[1]}.${match[2]}` : match[1];
}

function MiApuesta() {
  const { withToken } = useSession();
  const [event, setEvent] = useState<SportsEventItem | null>(null);
  const [marketKey, setMarketKey] = useState("");
  const [period, setPeriod] = useState<Period>("full");
  const [setNumber, setSetNumber] = useState(1);
  const [selection, setSelection] = useState("");
  const [line, setLine] = useState("");
  const [odds, setOdds] = useState("");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<SportsEvaluationResponse | null>(null);
  /** Cuándo llegó el resultado, para contar la edad de una evaluación en vivo. */
  const [receivedAt, setReceivedAt] = useState(0);
  const [bankroll, setBankroll] = useState<SportsBankrollResponse | null>(null);
  /** Los jugadores del partido elegido; null mientras cargan. */
  const [players, setPlayers] = useState<SportsPlayerItem[] | null>(null);
  const [playerId, setPlayerId] = useState("");

  const loadBankroll = useCallback(() => {
    withToken((t) => sportsApi.bankroll(t))
      .then(setBankroll)
      .catch(() => setBankroll(null));
  }, [withToken]);

  useEffect(loadBankroll, [loadBankroll]);

  const eventId = event?.id ?? null;
  const needsPlayer = marketKey !== "" && isPlayerMarket(marketKey);
  useEffect(() => {
    if (!eventId || !needsPlayer) return;
    let vigente = true;
    withToken((t) => sportsApi.players(t, eventId))
      .then((r) => {
        if (!vigente) return;
        setPlayers(r.players);
        setPlayerId((actual) => (r.players.some((p) => p.id === actual) ? actual : (r.players[0]?.id ?? "")));
      })
      .catch(() => {
        if (vigente) setPlayers([]);
      });
    return () => {
      vigente = false;
    };
  }, [eventId, needsPlayer, withToken]);

  const markets = useMemo(() => (event ? marketsOf(event.sport) : []), [event]);
  const spec = markets.find((m) => m.key === marketKey) ?? null;

  /** Deja elegido un mercado del deporte, con su primer tramo y su primera opción. */
  function ponerMercado(sport: SportsEventItem["sport"], key: string) {
    const m = marketsOf(sport).find((x) => x.key === key) ?? marketsOf(sport)[0];
    setMarketKey(m?.key ?? "");
    setPeriod(m?.periods[0] ?? "full");
    setSelection(m?.selections[0] ?? "");
    setResult(null);
    setError(null);
  }

  function elegirPartido(e: SportsEventItem) {
    if (e.id !== event?.id) {
      setPlayers(null);
      setPlayerId("");
    }
    setEvent(e);
    // Si es del mismo deporte se conserva el mercado elegido.
    ponerMercado(e.sport, e.sport === event?.sport ? marketKey : "");
  }

  function elegirMercado(key: string) {
    if (event) ponerMercado(event.sport, key);
  }

  async function evaluar(e: React.FormEvent) {
    e.preventDefault();
    if (!event || !spec) return;
    setError(null);
    setResult(null);
    const oddsValue = parseOdds(odds);
    if (!oddsValue) {
      setError("Escribe la cuota decimal de tu casa, mayor que 1 (por ejemplo 1,85).");
      return;
    }
    if (needsPlayer && !playerId) {
      setError("Elige el jugador.");
      return;
    }
    let lineValue: string | null = null;
    if (marketNeedsLine(spec.key)) {
      lineValue = parseLine(line);
      if (lineValue === null) {
        setError("Escribe la línea de tu casa, con un decimal como mucho (por ejemplo 9,5).");
        return;
      }
    }
    setPending(true);
    try {
      const r = await withToken((t) =>
        sportsApi.evaluate(t, {
          event_id: event.id,
          market_key: spec.key,
          period,
          set_number: period === "set" ? setNumber : null,
          line: lineValue,
          selection,
          odds: oddsValue,
          player_id: needsPlayer ? playerId : null,
        }),
      );
      setReceivedAt(currentTime());
      setResult(r);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "No se pudo evaluar la apuesta");
    } finally {
      setPending(false);
    }
  }

  return (
    <div className="space-y-6">
      <EventPicker selectedId={event?.id ?? null} onSelect={elegirPartido} />

      {event && spec ? (
        <form onSubmit={evaluar} className="space-y-4 rounded-card border border-edge bg-ink-raised p-4 sm:p-5">
          <p className="text-sm font-bold text-white">
            Tu apuesta en {event.home} vs. {event.away}
          </p>
          <div className="grid gap-3 sm:grid-cols-2">
            <Select label="Mercado" value={marketKey} onChange={(v) => elegirMercado(v)}>
              {markets.map((m) => (
                <option key={m.key} value={m.key}>
                  {m.label}
                </option>
              ))}
            </Select>
            {spec.periods.length > 1 ? (
              <Select label="Tramo" value={period} onChange={(v) => setPeriod(v as Period)}>
                {spec.periods.map((p) => (
                  <option key={p} value={p}>
                    {periodLabel(p, event.sport)}
                  </option>
                ))}
              </Select>
            ) : null}
            {period === "set" ? (
              <Select label="Set" value={String(setNumber)} onChange={(v) => setSetNumber(Number(v))}>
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
                <Select label="Jugador" value={playerId} onChange={setPlayerId}>
                  {players.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name} ({p.side === "home" ? event.home : event.away})
                    </option>
                  ))}
                </Select>
              )
            ) : null}
            <Select label="Opción" value={selection} onChange={setSelection}>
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
                value={line}
                onChange={(e) => setLine(e.target.value)}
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
              value={odds}
              onChange={(e) => setOdds(e.target.value)}
              hint="La cuota decimal de tu casa."
            />
          </div>
          {error ? <ErrorBox message={error} /> : null}
          <Button type="submit" disabled={pending}>
            {pending ? "Evaluando…" : "Evaluar mi apuesta"}
          </Button>
        </form>
      ) : null}

      {result ? (
        <AnalysisCard
          key={result.id}
          event={result.event}
          evaluation={result.evaluation}
          oddsSource="user"
          bankroll={bankroll}
          live={result.live}
          receivedAt={receivedAt}
        >
          <BetForm
            event={result.event}
            option={result.evaluation}
            analyzedOdds={result.evaluation.odds}
            recommendationId={result.id}
            bankroll={bankroll}
            onRegistered={loadBankroll}
            allowSimulated={result.live === null}
          />
        </AnalysisCard>
      ) : null}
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
