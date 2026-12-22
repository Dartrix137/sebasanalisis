"use client";

/**
 * Mis estadísticas de deportes (`GET /sports/stats` y `GET /sports/bets`): las
 * apuestas reales o las simuladas, nunca mezcladas. Muestra lo positivo y lo
 * negativo: resultado neto, rendimiento, y las ganadas junto con las que se
 * esperarían por las cuotas (como los giros con ganancia de la ruleta). Va por
 * etapa del capital, la actual al abrir; con "Todas" no hay saldo ni gráfica,
 * porque sumar los saldos de etapas distintas no significa nada. Una
 * apuesta se corrige con motivo (`PATCH /sports/bets/{id}`).
 */

import { useCallback, useEffect, useRef, useState } from "react";

import { AccessGate } from "@/components/AccessGate";
import { BalanceChart } from "@/components/deportes/BalanceChart";
import { SportTabs, SportsShell } from "@/components/deportes/SportsShell";
import { Button, Card, CardHeader, ErrorBox } from "@/components/ui";
import { ApiError, sportsApi } from "@/lib/api-client";
import { formatMoney } from "@/lib/money";
import { TIME_NOTE, formatDateTime, formatOdds, formatPercent, marketLabel, matchScore, matchTime, optionLabel, sportLabel } from "@/lib/sports";
import { BetCorrectionForm } from "@/components/deportes/BetCorrectionForm";
import { useSession } from "@/lib/session";
import type { SportsBetItem, SportsBetTotals, SportsParlayItem, SportsMarketTotals, SportsStatsResponse } from "@/lib/types/sports";

export default function EstadisticasPage() {
  return (
    <AccessGate>
      <SportsShell
        title="Mis estadísticas"
        intro="Tus apuestas registradas, el saldo y el rendimiento. Las simuladas van aparte de las reales."
      >
        <Estadisticas />
      </SportsShell>
    </AccessGate>
  );
}

type Tipo = "real" | "simulada";

/** Una etapa del capital, todas, o la actual: su número se sabe con la respuesta. */
type Etapa = number | "todas" | "actual";

const ESTADOS: Record<SportsBetItem["status"], string> = {
  pending: "Pendiente",
  won: "Ganada",
  lost: "Perdida",
  void: "Devuelta",
};

function Estadisticas() {
  const { withToken } = useSession();
  const [tipo, setTipo] = useState<Tipo>("real");
  const [etapa, setEtapa] = useState<Etapa>("actual");
  // Las etapas de la cuenta, aparte de las cifras: el selector sigue ahí mientras carga otra, o si falla.
  const [etapas, setEtapas] = useState<number[]>([]);
  const [stats, setStats] = useState<SportsStatsResponse | null>(null);
  const [bets, setBets] = useState<SportsBetItem[] | null>(null);
  const [parlays, setParlays] = useState<SportsParlayItem[]>([]);
  const [error, setError] = useState<string | null>(null);

  // Cada carga lleva su número: al cambiar rápido de etapa, una respuesta vieja no pisa a la nueva.
  const carga = useRef(0);

  const load = useCallback(async () => {
    const id = ++carga.current;
    const simulated = tipo === "simulada";
    setError(null);
    try {
      let numero = typeof etapa === "number" ? etapa : undefined;
      let s: SportsStatsResponse | null = null;
      if (etapa === "actual") {
        s = await withToken((t) => sportsApi.stats(t, simulated));
        numero = s.stages.at(-1);
        if (numero !== undefined) s = null;
      }
      const [st, b] = await Promise.all([
        s ?? withToken((t) => sportsApi.stats(t, simulated, numero)),
        withToken((t) => sportsApi.bets(t, simulated, numero)),
      ]);
      if (id !== carga.current) return;
      setEtapas(st.stages);
      setStats(st);
      setBets(b.bets);
      setParlays(b.parlays);
    } catch (e) {
      if (id !== carga.current) return;
      setError(e instanceof ApiError ? e.message : "No se pudieron cargar tus estadísticas");
    }
  }, [withToken, tipo, etapa]);

  useEffect(() => {
    setStats(null);
    setBets(null);
    void load();
  }, [load]);

  const actual = etapas.at(-1);
  const currency = stats?.currency ?? "";

  return (
    <div className="space-y-6">
      <SportTabs
        label="Tipo de apuestas"
        options={[
          { value: "real", label: "Reales" },
          { value: "simulada", label: "Simuladas" },
        ]}
        value={tipo}
        onChange={(t) => {
          setTipo(t);
          setEtapa("actual");
          setEtapas([]);
        }}
      />
      {actual !== undefined && etapas.length > 1 ? (
        <label className="block max-w-xs">
          <span className="mb-1.5 block text-sm font-bold text-white">Etapa del capital</span>
          <select
            value={etapa === "actual" ? actual : etapa}
            onChange={(e) => setEtapa(e.target.value === "todas" ? "todas" : Number(e.target.value))}
            className="min-h-12 w-full rounded-lg border border-edge bg-ink-sunken px-3.5 py-2.5 text-base text-white outline-none focus:border-gold/60 sm:text-sm"
          >
            {[...etapas].reverse().map((n) => (
              <option key={n} value={n}>
                {n === actual ? `Etapa ${n} (la actual)` : `Etapa ${n}`}
              </option>
            ))}
            <option value="todas">Todas</option>
          </select>
        </label>
      ) : null}
      {error ? (
        <div className="space-y-3">
          <ErrorBox message={error} />
          <Button variant="ghost" onClick={() => void load()}>
            Reintentar
          </Button>
        </div>
      ) : null}
      {!stats || !bets ? (
        error ? null : <p className="text-sm text-muted">Cargando…</p>
      ) : stats.total.bets === 0 ? (
        <Card>
          <p className="text-sm text-muted">
            {stats.stage !== null && stats.stages.length > 1
              ? "Esta etapa no tiene apuestas."
              : `Todavía no registraste apuestas ${tipo === "real" ? "reales" : "simuladas"}.`}
          </p>
        </Card>
      ) : (
        <>
          <p className="text-xs text-muted">{TIME_NOTE}</p>
          <Card>
            <CardHeader title={tipo === "real" ? "Apuestas reales" : "Apuestas simuladas"} />
            <Resumen totals={stats.total} currency={currency} />
            <p className="mt-4 text-sm text-muted">
              <span data-testid="total-apuestas" className="font-bold text-white">
                {stats.total.bets}
              </span>{" "}
              {stats.total.bets === 1 ? "apuesta" : "apuestas"} · {stats.total.void}{" "}
              {stats.total.void === 1 ? "devuelta" : "devueltas"} · {stats.total.pending}{" "}
              {stats.total.pending === 1 ? "pendiente" : "pendientes"}
            </p>
            {stats.initial_cents !== null && stats.balance_cents !== null ? (
              <p className="mt-1 text-sm text-muted">
                Capital inicial {formatMoney(stats.initial_cents, currency)} · saldo{" "}
                <span className="font-bold text-white">{formatMoney(stats.balance_cents, currency)}</span>
                {stats.movements_cents ? ` · recargas y retiros ${signed(stats.movements_cents, currency)}` : ""}
              </p>
            ) : null}
          </Card>

          {stats.evolution.length >= 2 ? (
            <Card>
              <CardHeader title="Evolución del saldo" subtitle="El saldo después de cada apuesta liquidada, recarga o retiro." />
              <BalanceChart points={stats.evolution} initialCents={stats.initial_cents} currency={currency} />
            </Card>
          ) : null}

          {stats.by_market.length > 0 ? <PorMercado markets={stats.by_market} currency={currency} /> : null}

          <Historial
            bets={bets}
            parlays={parlays}
            conEtapa={stats.stage === null && stats.stages.length > 1}
            onCorrected={load}
          />
        </>
      )}
    </div>
  );
}

const signed = (cents: number, currency: string) => `${cents > 0 ? "+" : ""}${formatMoney(cents, currency)}`;
const tone = (cents: number) => (cents > 0 ? "text-signal-strong" : cents < 0 ? "text-table-red" : "text-white");
const oneDecimal = (n: number) => n.toLocaleString("es-CO", { maximumFractionDigits: 1 });

/**
 * Las tres cifras de arriba. Las ganadas van siempre con las que se esperarían
 * por las cuotas, como los giros con ganancia de la ruleta.
 */
function Resumen({ totals: t, currency }: { totals: SportsBetTotals; currency: string }) {
  return (
    <dl className="mt-2 grid gap-3 sm:grid-cols-3">
      <Cifra label="Resultado neto" testId="resumen-neto">
        <span className={tone(t.profit_cents)}>{signed(t.profit_cents, currency)}</span>
      </Cifra>
      <Cifra label="Rendimiento sobre lo apostado" testId="resumen-rendimiento">
        {t.roi === null ? "—" : formatPercent(t.roi)}
      </Cifra>
      <Cifra label="Ganadas" testId="resumen-ganadas">
        {t.won} {t.won === 1 ? "ganada" : "ganadas"}
        <span className="mt-1 block text-xs font-normal text-muted">
          {oneDecimal(t.won_expected_by_odds)} esperables por las cuotas
        </span>
      </Cifra>
    </dl>
  );
}

function Cifra({ label, testId, children }: { label: string; testId: string; children: React.ReactNode }) {
  return (
    <div className="rounded-lg border border-edge bg-ink-sunken px-4 py-3">
      <dt className="text-xs text-muted">{label}</dt>
      <dd className="mt-1 font-display text-2xl font-semibold tabular-nums text-white" data-testid={testId}>
        {children}
      </dd>
    </div>
  );
}

function PorMercado({ markets, currency }: { markets: SportsMarketTotals[]; currency: string }) {
  return (
    <details data-testid="por-mercado" className="group rounded-card border border-edge bg-ink-raised p-5">
      <summary className="cursor-pointer font-display text-xl font-semibold text-white">
        Por deporte y mercado
      </summary>
      <div className="mt-3 overflow-x-auto">
        <table className="w-full min-w-[32rem] text-left text-sm">
          <thead className="text-xs text-muted">
            <tr>
              <th className="py-2 font-normal">Mercado</th>
              <th className="py-2 text-right font-normal">Apuestas</th>
              <th className="py-2 text-right font-normal">Ganadas (esperables)</th>
              <th className="py-2 text-right font-normal">Neto</th>
              <th className="py-2 text-right font-normal">Rendimiento</th>
            </tr>
          </thead>
          <tbody>
            {markets.map((m) => (
              <tr key={`${m.sport}-${m.market_key}`} className="border-t border-edge">
                <td className="py-2 font-bold text-white">
                  {m.sport === "parlay" ? sportLabel(m.sport) : `${sportLabel(m.sport)} · ${marketLabel(m.market_key)}`}
                </td>
                <td className="py-2 text-right tabular-nums">{m.bets}</td>
                <td className="py-2 text-right tabular-nums">
                  {m.won} <span className="text-muted">({oneDecimal(m.won_expected_by_odds)})</span>
                </td>
                <td className={`py-2 text-right font-bold tabular-nums ${tone(m.profit_cents)}`}>
                  {signed(m.profit_cents, currency)}
                </td>
                <td className="py-2 text-right tabular-nums">{m.roi === null ? "—" : formatPercent(m.roi)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </details>
  );
}

type Filtro = "todas" | SportsBetItem["status"];

/** Filas del historial a la vista; el resto, con "Ver más". */
const HISTORIAL_A_LA_VISTA = 10;

type Fila = { kind: "bet"; bet: SportsBetItem } | { kind: "parlay"; parlay: SportsParlayItem };

function Historial({
  bets,
  parlays,
  conEtapa,
  onCorrected,
}: {
  bets: SportsBetItem[];
  parlays: SportsParlayItem[];
  /** Con todas las etapas a la vez, cada saldo dice de cuál es. */
  conEtapa: boolean;
  onCorrected: () => void;
}) {
  const [filtro, setFiltro] = useState<Filtro>("todas");
  const [visibles, setVisibles] = useState(HISTORIAL_A_LA_VISTA);
  // Las sencillas y las combinadas juntas, de la más reciente a la más vieja.
  const todas: Fila[] = [
    ...bets.map((bet): Fila => ({ kind: "bet", bet })),
    ...parlays.map((parlay): Fila => ({ kind: "parlay", parlay })),
  ].sort((a, b) => {
    const at = a.kind === "bet" ? a.bet.created_at : a.parlay.created_at;
    const bt = b.kind === "bet" ? b.bet.created_at : b.parlay.created_at;
    return new Date(bt).getTime() - new Date(at).getTime();
  });
  const estado = (f: Fila) => (f.kind === "bet" ? f.bet.status : f.parlay.status);
  const lista = filtro === "todas" ? todas : todas.filter((f) => estado(f) === filtro);
  const restantes = lista.length - visibles;

  return (
    <Card>
      <CardHeader title="Historial" />
      <SportTabs
        label="Filtrar historial"
        options={[
          { value: "todas", label: "Todas" },
          { value: "pending", label: "Pendientes" },
          { value: "won", label: "Ganadas" },
          { value: "lost", label: "Perdidas" },
          { value: "void", label: "Devueltas" },
        ]}
        value={filtro}
        onChange={(f) => {
          setFiltro(f);
          setVisibles(HISTORIAL_A_LA_VISTA);
        }}
      />
      {lista.length === 0 ? (
        <p className="mt-4 text-sm text-muted">No hay apuestas con ese estado.</p>
      ) : (
        <ul data-testid="historial" className="mt-4 space-y-3">
          {lista.slice(0, visibles).map((f) =>
            f.kind === "bet" ? (
              <BetRow key={f.bet.id} bet={f.bet} conEtapa={conEtapa} onCorrected={onCorrected} />
            ) : (
              <ParlayRow key={f.parlay.id} parlay={f.parlay} conEtapa={conEtapa} onCorrected={onCorrected} />
            ),
          )}
        </ul>
      )}
      {restantes > 0 ? (
        <Button
          variant="ghost"
          className="mt-3 w-full sm:w-auto"
          onClick={() => setVisibles((v) => v + HISTORIAL_A_LA_VISTA)}
        >
          Ver más ({restantes})
        </Button>
      ) : null}
    </Card>
  );
}

/** Lo que cambió en una corrección, campo por campo: "cuota 2,00 → 2,10". */
function cambios(c: SportsBetItem["corrections"][number], currency: string): string[] {
  const lista: string[] = [];
  if (c.odds_before !== null && c.odds_after !== null) {
    lista.push(`cuota ${formatOdds(c.odds_before)} → ${formatOdds(c.odds_after)}`);
  }
  if (c.stake_before_cents !== null && c.stake_after_cents !== null) {
    lista.push(`monto ${formatMoney(c.stake_before_cents, currency)} → ${formatMoney(c.stake_after_cents, currency)}`);
  }
  if (c.status_before !== null && c.status_after !== null) {
    lista.push(`resultado ${ESTADOS[c.status_before].toLowerCase()} → ${ESTADOS[c.status_after].toLowerCase()}`);
  }
  return lista;
}

function BetRow({
  bet: b,
  conEtapa,
  onCorrected,
}: {
  bet: SportsBetItem;
  conEtapa: boolean;
  onCorrected: () => void }) {
  const { withToken } = useSession();
  const [open, setOpen] = useState(false);

  return (
    <li className="border-t border-edge pt-3 first:border-0 first:pt-0">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="text-sm font-bold text-white">
            {b.event.home} vs. {b.event.away}
          </p>
          <InfoPartido event={b.event} />
          <p className="mt-1 text-xs text-muted">
            {optionLabel(b, b.event)} · cuota {formatOdds(b.odds)} · {formatMoney(b.stake_cents, b.currency)}
          </p>
          <p className="text-xs text-muted">Registrada el {formatDateTime(b.created_at)}</p>
          <Correcciones item={b} />
        </div>
        <Resultado item={b} conEtapa={conEtapa} />
      </div>
      {open ? (
        <BetCorrectionForm
          submit={(body) => withToken((t) => sportsApi.correctBet(t, b.id, body))}
          onDone={() => {
            setOpen(false);
            onCorrected();
          }}
          onCancel={() => setOpen(false)}
          failure="No se pudo corregir la apuesta"
        />
      ) : (
        <CorregirBoton onClick={() => setOpen(true)} />
      )}
    </li>
  );
}

/** Deporte, liga, cuándo es o fue el partido y cómo terminó. */
function InfoPartido({ event }: { event: SportsBetItem["event"] }) {
  const score = matchScore(event);
  return (
    <p className="text-xs text-muted" data-testid="info-partido">
      {sportLabel(event.sport)} · {event.competition.name}
      <span className="block">{matchTime(event)}</span>
      {score ? <span className="block">{score}</span> : null}
    </p>
  );
}

function CorregirBoton({ onClick }: { onClick: () => void }) {
  return (
    <button type="button" onClick={onClick} className="mt-1 text-xs font-bold text-gold hover:text-gold-soft">
      Corregir
    </button>
  );
}

type Registro = Pick<
  SportsBetItem,
  "status" | "profit_cents" | "balance_after_cents" | "stage_number" | "currency" | "corrections" | "corrected_at" | "correction_reason"
>;

/** Lo que se corrigió, con el detalle plegado si hubo más de una corrección. */
function Correcciones({ item: b }: { item: Registro }) {
  if (b.corrections.length > 0) {
    return (
      <details className="mt-1 text-xs text-muted">
        <summary className="cursor-pointer">
          Corregida {b.corrections.length === 1 ? "una vez" : `${b.corrections.length} veces`}
        </summary>
        <ol className="mt-1 space-y-1" data-testid="correcciones">
          {b.corrections.map((c, i) => (
            <li key={`${c.at}-${i}`}>
              {formatDateTime(c.at)}: {cambios(c, b.currency).join("; ")}. Motivo: {c.reason}
            </li>
          ))}
        </ol>
      </details>
    );
  }
  return b.corrected_at ? <p className="text-xs text-muted">Corregida: {b.correction_reason}</p> : null;
}

/** El estado, la ganancia y el saldo de después, a la derecha de la fila. */
function Resultado({ item: b, conEtapa }: { item: Registro; conEtapa: boolean }) {
  return (
    <div className="ml-auto text-right">
      <p className="text-sm font-bold text-white">{ESTADOS[b.status]}</p>
      {conEtapa ? <p className="text-xs text-muted">Etapa {b.stage_number}</p> : null}
      {b.profit_cents !== null ? (
        <p className="text-xs tabular-nums text-muted">
          {b.profit_cents >= 0 ? "+" : ""}
          {formatMoney(b.profit_cents, b.currency)}
          {b.balance_after_cents !== null ? ` · saldo ${formatMoney(b.balance_after_cents, b.currency)}` : ""}
        </p>
      ) : null}
    </div>
  );
}

function ParlayRow({
  parlay: p,
  conEtapa,
  onCorrected,
}: {
  parlay: SportsParlayItem;
  conEtapa: boolean;
  onCorrected: () => void }) {
  const { withToken } = useSession();
  const [open, setOpen] = useState(false);
  const vigente = p.effective_odds !== null && p.effective_odds !== p.total_odds;

  return (
    <li className="border-t border-edge pt-3 first:border-0 first:pt-0" data-testid="fila-combinada">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="text-sm font-bold text-white">Combinada · {p.legs.length} selecciones</p>
          <p className="text-xs text-muted">
            cuota {formatOdds(p.total_odds)}
            {vigente && p.effective_odds !== null ? ` · cuota vigente ${formatOdds(p.effective_odds)}` : ""} ·{" "}
            {formatMoney(p.stake_cents, p.currency)}
          </p>
          <p className="text-xs text-muted">Registrada el {formatDateTime(p.created_at)}</p>
          <details className="mt-1 text-xs text-muted">
            <summary className="cursor-pointer">Ver las selecciones</summary>
            <ol className="mt-1 space-y-2">
              {p.legs.map((l) => (
                <li key={l.event.id}>
                  <span className="font-bold text-white">
                    {l.event.home} vs. {l.event.away}
                  </span>
                  : {optionLabel(l, l.event)} · cuota {formatOdds(l.odds)} · {ESTADOS[l.status].toLowerCase()}
                  <InfoPartido event={l.event} />
                </li>
              ))}
            </ol>
          </details>
          <Correcciones item={p} />
        </div>
        <Resultado item={p} conEtapa={conEtapa} />
      </div>
      {open ? (
        <BetCorrectionForm
          totalOdds
          hasVoidedLeg={p.legs.some((l) => l.status === "void")}
          submit={(body) => withToken((t) => sportsApi.correctParlay(t, p.id, body))}
          onDone={() => {
            setOpen(false);
            onCorrected();
          }}
          onCancel={() => setOpen(false)}
          failure="No se pudo corregir la combinada"
        />
      ) : (
        <CorregirBoton onClick={() => setOpen(true)} />
      )}
    </li>
  );
}
