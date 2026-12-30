"use client";

/**
 * Mis estadísticas de deportes (`GET /sports/stats` y `GET /sports/bets`): las
 * apuestas reales o las simuladas, nunca mezcladas, y solo las que el usuario
 * registró. La **efectividad** y el **ROI** van separados (requerimientos del
 * cliente, p. 10; 2026-12-26): la primera sale de todas las ganadas y perdidas, sin
 * las pendientes ni las devueltas, y va siempre con cuántas son y con las que se
 * esperarían por las cuotas; el segundo, solo de las que tienen monto.
 *
 * Primero van los conteos y la efectividad; el dinero, plegado en "Capital" (revisión
 * final del cliente, p. 13). Al abrir se ven todas las etapas del capital ("Período de
 * registro"): con varias no hay saldo ni gráfica, porque sumar los saldos de etapas
 * distintas no significa nada, y se pide elegir una. Lo registrado sin capital solo está
 * en "Todas". El historial es `BetHistory`.
 */

import { useCallback, useEffect, useRef, useState } from "react";

import { AccessGate } from "@/components/AccessGate";
import { BalanceChart } from "@/components/deportes/BalanceChart";
import { BetHistory } from "@/components/deportes/BetHistory";
import { Fold } from "@/components/deportes/Fold";
import { SportTabs, SportsShell } from "@/components/deportes/SportsShell";
import { Button, Card, CardHeader, ErrorBox } from "@/components/ui";
import { ApiError, sportsApi } from "@/lib/api-client";
import { formatMoney } from "@/lib/money";
import { TIME_NOTE, formatPercent, marketLabel, sportLabel } from "@/lib/sports";
import { useSession } from "@/lib/session";
import type {
  SportsBetItem,
  SportsBetTotals,
  SportsMarketTotals,
  SportsParlayItem,
  SportsStatsResponse,
} from "@/lib/types/sports";

export default function EstadisticasPage() {
  return (
    <AccessGate>
      <SportsShell
        title="Mis estadísticas"
        intro="Solo las apuestas que registraste. Las simuladas van aparte de las reales."
      >
        <Estadisticas />
      </SportsShell>
    </AccessGate>
  );
}

type Tipo = "real" | "simulada";

/** Una etapa del capital, o todas. */
type Etapa = number | "todas";

function Estadisticas() {
  const { withToken } = useSession();
  const [tipo, setTipo] = useState<Tipo>("real");
  const [etapa, setEtapa] = useState<Etapa>("todas");
  // Las etapas de la cuenta, aparte de las cifras: el selector sigue ahí mientras carga otra, o si falla.
  const [etapas, setEtapas] = useState<number[]>([]);
  // Hay apuestas registradas sin capital: solo se ven con "Todas".
  const [fuera, setFuera] = useState(false);
  const [stats, setStats] = useState<SportsStatsResponse | null>(null);
  const [bets, setBets] = useState<SportsBetItem[] | null>(null);
  // Sigue abierto al cambiar de período.
  const [capitalAbierto, setCapitalAbierto] = useState(false);
  const [parlays, setParlays] = useState<SportsParlayItem[]>([]);
  const [error, setError] = useState<string | null>(null);

  // Cada carga lleva su número: al cambiar rápido de etapa, una respuesta vieja no pisa a la nueva.
  const carga = useRef(0);

  const load = useCallback(async () => {
    const id = ++carga.current;
    const simulated = tipo === "simulada";
    setError(null);
    try {
      const numero = etapa === "todas" ? undefined : etapa;
      const [todas, b] = await Promise.all([
        withToken((t) => sportsApi.stats(t, simulated, numero)),
        withToken((t) => sportsApi.bets(t, simulated, numero)),
      ]);
      // Con una sola etapa, "Todas" es ella: se pide para tener el saldo y su evolución.
      const unica = numero === undefined && !todas.has_unstaged && todas.stages.length === 1;
      const st = unica ? await withToken((t) => sportsApi.stats(t, simulated, todas.stages[0])) : todas;
      if (id !== carga.current) return;
      setEtapas(st.stages);
      setFuera(st.has_unstaged);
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
  const currency = stats?.currency ?? null;
  const variasEtapas = etapas.length > 1 || fuera;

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
          setEtapa("todas");
          setEtapas([]);
        }}
      />
      {actual !== undefined && variasEtapas ? (
        <label className="block max-w-xs">
          <span className="mb-1.5 block text-sm font-bold text-white">Período de registro</span>
          <select
            value={etapa}
            onChange={(e) => setEtapa(e.target.value === "todas" ? "todas" : Number(e.target.value))}
            className="min-h-12 w-full rounded-lg border border-edge bg-ink-sunken px-3.5 py-2.5 text-base text-white outline-none focus:border-gold/60 sm:text-sm"
          >
            <option value="todas">Todas</option>
            {[...etapas].reverse().map((n) => (
              <option key={n} value={n}>
                {n === actual ? `Etapa ${n} (la actual)` : `Etapa ${n}`}
              </option>
            ))}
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
            {stats.stage !== null && variasEtapas
              ? "Esta etapa no tiene apuestas. Con «Todas» se ven las demás."
              : `Todavía no registraste apuestas ${tipo === "real" ? "reales" : "simuladas"}.`}
          </p>
        </Card>
      ) : (
        <>
          <p className="text-xs text-muted">{TIME_NOTE}</p>
          <Card>
            <CardHeader title={tipo === "real" ? "Apuestas reales" : "Apuestas simuladas"} />
            <Conteos totals={stats.total} />
          </Card>

          <Capital
            stats={stats}
            elegirPeriodo={stats.stage === null && stats.stages.length > 0}
            open={capitalAbierto}
            onToggle={setCapitalAbierto}
          />

          {stats.by_market.length > 0 ? <PorMercado markets={stats.by_market} currency={currency} /> : null}

          <BetHistory
            bets={bets}
            parlays={parlays}
            conEtapa={stats.stage === null && variasEtapas && stats.stages.length > 0}
            askCurrency={currency === null}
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

/** "50 %" sobre ganadas y perdidas, o una raya si no hay ninguna. */
const efectividad = (t: SportsBetTotals) => (t.hit_rate === null ? "—" : formatPercent(t.hit_rate));

/** Las ganadas o las decididas: con una media van con decimal, `1,5`. */
const conMedias = (n: number) => (Number.isInteger(n) ? String(n) : oneDecimal(n));

/** El resultado en dinero; una raya si no hay ninguna liquidada con monto. */
const neto = (t: SportsBetTotals, currency: string | null) =>
  currency === null || (t.staked_bets === 0 && t.profit_cents === 0) ? "—" : signed(t.profit_cents, currency);

/**
 * Lo primero que se ve: cuántas hay de cada resultado y la efectividad, que va siempre con
 * sobre cuántas es y con las ganadas que se esperarían por las cuotas, como los giros con
 * ganancia de la ruleta.
 */
function Conteos({ totals: t }: { totals: SportsBetTotals }) {
  const decididas = t.won + t.lost;
  return (
    <>
      <dl className="mt-2 grid grid-cols-2 gap-3 sm:grid-cols-5">
        <Cifra label="Registradas" testId="total-apuestas">
          {t.bets}
        </Cifra>
        <Cifra label="Ganadas" testId="total-ganadas" tone="text-signal-strong">
          {conMedias(t.won)}
        </Cifra>
        <Cifra label="Perdidas" testId="total-perdidas" tone="text-table-red">
          {conMedias(t.lost)}
        </Cifra>
        <Cifra label="Pendientes" testId="total-pendientes" tone="text-signal-caution">
          {t.pending}
        </Cifra>
        <Cifra label="Devueltas" testId="total-devueltas" tone="text-muted">
          {t.void}
        </Cifra>
      </dl>
      <dl className="mt-3">
        <Cifra
          label="Efectividad"
          testId="resumen-efectividad"
          nota={
            decididas === 0
              ? "Todavía no hay apuestas ganadas ni perdidas."
              : `${conMedias(t.won)} ${t.won === 1 ? "ganada" : "ganadas"} de ${conMedias(decididas)} · ${oneDecimal(t.won_expected_by_odds)} esperables por las cuotas. No cuenta las pendientes ni las devueltas.`
          }
        >
          {efectividad(t)}
        </Cifra>
      </dl>
    </>
  );
}

/** El dinero, plegado: solo de las apuestas con monto, y dice cuántas son. */
function Capital({
  stats,
  elegirPeriodo,
  open,
  onToggle,
}: {
  stats: SportsStatsResponse;
  elegirPeriodo: boolean;
  open: boolean;
  onToggle: (open: boolean) => void;
}) {
  const { total: t, currency } = stats;
  const conMonto = `${t.staked_bets} ${t.staked_bets === 1 ? "apuesta" : "apuestas"} con monto`;
  return (
    <div data-testid="capital">
      <Fold title="Capital" open={open} onToggle={onToggle}>
        <dl className="grid gap-3 sm:grid-cols-2">
          <Cifra label="Resultado neto" testId="resumen-neto" tone={tone(t.profit_cents)}>
            {neto(t, currency)}
          </Cifra>
          <Cifra label="Rendimiento de lo apostado (ROI)" testId="resumen-roi">
            {t.roi === null ? "—" : formatPercent(t.roi)}
          </Cifra>
        </dl>
        <p className="mt-2 text-xs text-muted">
          {t.staked_bets === 0
            ? "Se calculan con las apuestas ganadas o perdidas que registres con monto."
            : `Calculados sobre ${conMonto}, entre las ganadas y las perdidas. Las que no lo tienen no se estiman.`}
        </p>
        {currency !== null && stats.initial_cents !== null && stats.balance_cents !== null ? (
          <p className="mt-3 text-sm text-muted">
            Capital inicial {formatMoney(stats.initial_cents, currency)} · saldo{" "}
            <span className="font-bold text-white">{formatMoney(stats.balance_cents, currency)}</span>
            {stats.movements_cents ? ` · recargas y retiros ${signed(stats.movements_cents, currency)}` : ""}
          </p>
        ) : null}
        {currency !== null && stats.evolution.length >= 2 ? (
          <div className="mt-4">
            <h3 className="text-sm font-bold text-white">Evolución del saldo</h3>
            <p className="mb-2 text-xs text-muted">El saldo después de cada apuesta liquidada, recarga o retiro.</p>
            <BalanceChart points={stats.evolution} initialCents={stats.initial_cents} currency={currency} />
          </div>
        ) : elegirPeriodo ? (
          <p className="mt-3 text-sm text-muted">Elige un período de registro para ver el saldo y su evolución.</p>
        ) : null}
      </Fold>
    </div>
  );
}

function Cifra({
  label,
  testId,
  nota,
  tone: color = "text-white",
  children,
}: {
  label: string;
  testId: string;
  nota?: string;
  tone?: string;
  children: React.ReactNode;
}) {
  return (
    <div className="rounded-lg border border-edge bg-ink-sunken px-4 py-3">
      <dt className="text-xs text-muted">{label}</dt>
      <dd className={`mt-1 font-display text-2xl font-semibold tabular-nums ${color}`} data-testid={testId}>
        {children}
        {nota ? <span className="mt-1 block font-sans text-xs font-normal text-muted">{nota}</span> : null}
      </dd>
    </div>
  );
}

function PorMercado({ markets, currency }: { markets: SportsMarketTotals[]; currency: string | null }) {
  return (
    <details data-testid="por-mercado" className="group rounded-card border border-edge bg-ink-raised p-5">
      <summary className="cursor-pointer font-display text-xl font-semibold text-white">
        Por deporte y mercado
      </summary>
      <div className="mt-3 overflow-x-auto">
        <table className="w-full min-w-[38rem] text-left text-sm">
          <thead className="text-xs text-muted">
            <tr>
              <th className="py-2 font-normal">Mercado</th>
              <th className="py-2 text-right font-normal">Apuestas</th>
              <th className="py-2 text-right font-normal">Efectividad</th>
              <th className="py-2 text-right font-normal">Ganadas (esperables)</th>
              <th className="py-2 text-right font-normal">ROI</th>
              <th className="py-2 text-right font-normal">Neto</th>
            </tr>
          </thead>
          <tbody>
            {markets.map((m) => (
              <tr key={`${m.sport}-${m.market_key}`} className="border-t border-edge">
                <td className="py-2 font-bold text-white">
                  {m.sport === "parlay" ? sportLabel(m.sport) : `${sportLabel(m.sport)} · ${marketLabel(m.market_key)}`}
                </td>
                <td className="py-2 text-right tabular-nums">{m.bets}</td>
                <td className="py-2 text-right tabular-nums">{efectividad(m)}</td>
                <td className="py-2 text-right tabular-nums">
                  {conMedias(m.won)} <span className="text-muted">({oneDecimal(m.won_expected_by_odds)})</span>
                </td>
                <td className="py-2 text-right tabular-nums">{m.roi === null ? "—" : formatPercent(m.roi)}</td>
                <td className={`py-2 text-right font-bold tabular-nums ${tone(m.profit_cents)}`}>
                  {neto(m, currency)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </details>
  );
}
