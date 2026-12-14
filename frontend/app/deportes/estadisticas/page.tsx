"use client";

/**
 * Mis estadísticas de deportes (`GET /sports/stats` y `GET /sports/bets`): las
 * apuestas reales o las simuladas, nunca mezcladas. Muestra lo positivo y lo
 * negativo: resultado neto, rendimiento, y las ganadas junto con las que se
 * esperarían por las cuotas (como los giros con ganancia de la ruleta). Una
 * apuesta se corrige con motivo (`PATCH /sports/bets/{id}`).
 */

import { useCallback, useEffect, useState } from "react";

import { AccessGate } from "@/components/AccessGate";
import { SportTabs, SportsShell } from "@/components/deportes/SportsShell";
import { Button, Card, CardHeader, ErrorBox, Field } from "@/components/ui";
import { ApiError, sportsApi } from "@/lib/api-client";
import { formatMoney, parseMoneyToCents } from "@/lib/money";
import { TIME_NOTE, formatDateTime, formatOdds, formatPercent, marketLabel, optionLabel, sportLabel } from "@/lib/sports";
import { parseOdds } from "@/components/deportes/BetForm";
import { useSession } from "@/lib/session";
import type { SportsBetItem, SportsBetTotals, SportsStatsResponse } from "@/lib/types/sports";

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

const ESTADOS: Record<SportsBetItem["status"], string> = {
  pending: "Pendiente",
  won: "Ganada",
  lost: "Perdida",
  void: "Devuelta",
};

function Estadisticas() {
  const { withToken } = useSession();
  const [tipo, setTipo] = useState<Tipo>("real");
  const [stats, setStats] = useState<SportsStatsResponse | null>(null);
  const [bets, setBets] = useState<SportsBetItem[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    const simulated = tipo === "simulada";
    setError(null);
    Promise.all([
      withToken((t) => sportsApi.stats(t, simulated)),
      withToken((t) => sportsApi.bets(t, simulated)),
    ])
      .then(([s, b]) => {
        setStats(s);
        setBets(b.bets);
      })
      .catch((e) => setError(e instanceof ApiError ? e.message : "No se pudieron cargar tus estadísticas"));
  }, [withToken, tipo]);

  useEffect(() => {
    setStats(null);
    setBets(null);
    load();
  }, [load]);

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
        onChange={setTipo}
      />
      {error ? <ErrorBox message={error} /> : null}
      {!stats || !bets ? (
        error ? null : <p className="text-sm text-muted">Cargando…</p>
      ) : stats.total.bets === 0 ? (
        <Card>
          <p className="text-sm text-muted">
            Todavía no registraste apuestas {tipo === "real" ? "reales" : "simuladas"}.
          </p>
        </Card>
      ) : (
        <>
          <p className="text-xs text-muted">{TIME_NOTE}</p>
          <Card>
            <CardHeader title={tipo === "real" ? "Apuestas reales" : "Apuestas simuladas"} />
            <Totales totals={stats.total} currency={currency} main />
            {stats.initial_cents !== null && stats.balance_cents !== null ? (
              <p className="mt-3 text-sm text-muted">
                Capital inicial {formatMoney(stats.initial_cents, currency)} · saldo{" "}
                <span className="font-bold text-white">{formatMoney(stats.balance_cents, currency)}</span>
              </p>
            ) : null}
          </Card>

          {stats.by_market.length > 0 ? (
            <Card>
              <CardHeader title="Por deporte y mercado" />
              <ul className="space-y-3">
                {stats.by_market.map((m) => (
                  <li key={`${m.sport}-${m.market_key}`} className="border-t border-edge pt-3 first:border-0 first:pt-0">
                    <p className="text-sm font-bold text-white">
                      {sportLabel(m.sport)} · {marketLabel(m.market_key)}
                    </p>
                    <Totales totals={m} currency={currency} />
                  </li>
                ))}
              </ul>
            </Card>
          ) : null}

          {stats.evolution.length > 0 ? (
            <Card>
              <CardHeader title="Evolución del saldo" subtitle="El saldo después de cada apuesta liquidada." />
              <ol className="space-y-1 text-sm">
                {stats.evolution.map((p, i) => (
                  <li key={`${p.at}-${i}`} className="flex justify-between gap-3">
                    <span className="text-muted">{formatDateTime(p.at)}</span>
                    <span className="font-bold tabular-nums text-white">{formatMoney(p.balance_cents, currency)}</span>
                  </li>
                ))}
              </ol>
            </Card>
          ) : null}

          <Card>
            <CardHeader title="Historial" />
            <ul data-testid="historial" className="space-y-3">
              {bets.map((b) => (
                <BetRow key={b.id} bet={b} onCorrected={load} />
              ))}
            </ul>
          </Card>
        </>
      )}
    </div>
  );
}

function Totales({
  totals: t,
  currency,
  main = false,
}: {
  totals: SportsBetTotals;
  currency: string;
  /** El total general: lleva el id que leen los tests. */
  main?: boolean;
}) {
  return (
    <dl className="mt-2 grid grid-cols-2 gap-2 text-sm sm:grid-cols-4">
      <Dato label="Apuestas" testId={main ? "total-apuestas" : undefined}>
        {t.bets}
      </Dato>
      <Dato label="Ganadas">
        {t.won}
        <span className="block text-xs font-normal text-muted">
          esperables por las cuotas: {t.won_expected_by_odds.toLocaleString("es-CO", { maximumFractionDigits: 1 })}
        </span>
      </Dato>
      <Dato label="Perdidas">{t.lost}</Dato>
      <Dato label="Devueltas · pendientes">
        {t.void} · {t.pending}
      </Dato>
      <Dato label="Resultado neto">
        {t.profit_cents >= 0 ? "+" : ""}
        {formatMoney(t.profit_cents, currency)}
      </Dato>
      <Dato label="Apostado (ganadas y perdidas)">{formatMoney(t.staked_cents, currency)}</Dato>
      <Dato label="Rendimiento sobre lo apostado">{t.roi === null ? "—" : formatPercent(t.roi)}</Dato>
    </dl>
  );
}

function Dato({ label, testId, children }: { label: string; testId?: string; children: React.ReactNode }) {
  return (
    <div className="rounded-lg border border-edge bg-ink-sunken px-3 py-2">
      <dt className="text-xs text-muted">{label}</dt>
      <dd className="font-bold tabular-nums text-white" data-testid={testId}>
        {children}
      </dd>
    </div>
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

function BetRow({ bet: b, onCorrected }: { bet: SportsBetItem; onCorrected: () => void }) {
  const { withToken } = useSession();
  const [open, setOpen] = useState(false);
  const [status, setStatus] = useState<"" | "won" | "lost" | "void">("");
  const [odds, setOdds] = useState("");
  const [stake, setStake] = useState("");
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  async function corregir(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    const oddsValue = odds.trim() ? parseOdds(odds) : null;
    const stakeCents = stake.trim() ? parseMoneyToCents(stake) : null;
    if (odds.trim() && !oddsValue) return setError("La cuota no es válida.");
    if (stake.trim() && !stakeCents) return setError("El monto no es válido.");
    if (reason.trim().length < 3) return setError("Escribe el motivo de la corrección.");
    setPending(true);
    try {
      await withToken((t) =>
        sportsApi.correctBet(t, b.id, {
          reason: reason.trim(),
          status: status || null,
          odds: oddsValue,
          stake_cents: stakeCents,
        }),
      );
      setOpen(false);
      onCorrected();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "No se pudo corregir la apuesta");
    } finally {
      setPending(false);
    }
  }

  return (
    <li className="border-t border-edge pt-3 first:border-0 first:pt-0">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="text-sm font-bold text-white">
            {b.event.home} vs. {b.event.away}
          </p>
          <p className="text-xs text-muted">
            {optionLabel(b, b.event)} · cuota {formatOdds(b.odds)} · {formatMoney(b.stake_cents, b.currency)} ·{" "}
            {formatDateTime(b.created_at)}
          </p>
          {b.corrections.length > 0 ? (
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
          ) : b.corrected_at ? (
            <p className="text-xs text-muted">Corregida: {b.correction_reason}</p>
          ) : null}
        </div>
        <div className="text-right">
          <p className="text-sm font-bold text-white">{ESTADOS[b.status]}</p>
          {b.profit_cents !== null ? (
            <p className="text-xs tabular-nums text-muted">
              {b.profit_cents >= 0 ? "+" : ""}
              {formatMoney(b.profit_cents, b.currency)}
              {b.balance_after_cents !== null ? ` · saldo ${formatMoney(b.balance_after_cents, b.currency)}` : ""}
            </p>
          ) : null}
        </div>
      </div>
      {open ? (
        <form onSubmit={corregir} className="mt-3 space-y-3 rounded-lg border border-edge bg-ink-sunken p-3">
          <div className="grid gap-3 sm:grid-cols-3">
            <label className="block">
              <span className="mb-1.5 block text-sm font-bold text-white">Resultado</span>
              <select
                value={status}
                onChange={(e) => setStatus(e.target.value as typeof status)}
                className="min-h-12 w-full rounded-lg border border-edge bg-ink-raised px-3.5 py-2.5 text-base text-white outline-none focus:border-gold/60 sm:text-sm"
              >
                <option value="">Sin cambio</option>
                <option value="won">Ganada</option>
                <option value="lost">Perdida</option>
                <option value="void">Devuelta</option>
              </select>
            </label>
            <Field label="Cuota correcta" inputMode="decimal" value={odds} onChange={(e) => setOdds(e.target.value)} hint="Vacío: sin cambio." />
            <Field label="Monto correcto" inputMode="decimal" value={stake} onChange={(e) => setStake(e.target.value)} hint="Vacío: sin cambio." />
          </div>
          <Field label="Motivo" value={reason} onChange={(e) => setReason(e.target.value)} />
          {error ? <ErrorBox message={error} /> : null}
          <div className="flex flex-wrap gap-2">
            <Button type="submit" disabled={pending}>
              {pending ? "Guardando…" : "Guardar la corrección"}
            </Button>
            <Button type="button" variant="ghost" onClick={() => setOpen(false)}>
              Cancelar
            </Button>
          </div>
        </form>
      ) : (
        <button
          type="button"
          onClick={() => setOpen(true)}
          className="mt-1 text-xs font-bold text-gold hover:text-gold-soft"
        >
          Corregir
        </button>
      )}
    </li>
  );
}
