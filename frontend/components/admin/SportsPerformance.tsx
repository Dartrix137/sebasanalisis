"use client";

/**
 * Desempeño del motor de deportes, con filtros (Motor > Deportes). **Solo admin.**
 *
 * Describe lo que ya pasó: no valida un mercado ni reemplaza su backtest. Por eso el ROI
 * va con su intervalo, o con el aviso de que faltan partidos, y la nota de los filtros no
 * se quita: buscar el filtro que da bien siempre encuentra uno.
 */

import { useEffect, useMemo, useState } from "react";

import { MobileFilters } from "@/components/admin/MobileFilters";
import { SelectField } from "@/components/admin/SelectField";
import { Button, Card, CardHeader, ErrorBox, Field } from "@/components/ui";
import { ApiError, adminSportsApi } from "@/lib/api-client";
import { useSession } from "@/lib/session";
import {
  MARKETS,
  SPORTS,
  formatOdds,
  formatPercent,
  marketLabel,
  marketSpec,
  periodLabel,
  sportLabel,
  todayInBogota,
} from "@/lib/sports";
import type { AdminSportsPerformanceResponse, SportsPerformanceFilters } from "@/lib/types/sports";

type Source = "daily" | "live_best" | "live" | "snapshot";

const SOURCES: Record<Source, { label: string; text: string }> = {
  daily: {
    label: "Recomendación del día",
    text: "Cada partido cuenta una vez, con la primera recomendación que se emitió.",
  },
  live_best: {
    label: "Mejor recomendación en vivo",
    text: "Cada partido cuenta una vez, con la primera que se destacó.",
  },
  live: {
    label: "Todo lo recomendado en vivo",
    text: "Una vez por opción y marcador. Varias de un mismo partido no son independientes.",
  },
  snapshot: {
    label: "Foto antes del partido",
    text: "Todas las opciones del mercado justo antes de empezar, se hayan recomendado o no. Se mide un mercado a la vez, y como mucho 92 días.",
  },
};

const EMPTY: SportsPerformanceFilters = {
  source: "daily",
  sport: "",
  competition_id: "",
  market_key: "",
  period: "",
  date_from: "",
  date_to: "",
  odds_min: "",
  odds_max: "",
  version: "",
};

const units = (n: number) => n.toFixed(2).replace(".", ",");
const signed = (n: number) => `${n > 0 ? "+" : ""}${formatPercent(n)}`;
const loss = (n: number) => n.toFixed(4).replace(".", ",");

/** Una cuota escrita, como la recibe la API; null si no vale. */
function oddsParam(raw: string): string | null {
  const text = raw.trim().replace(",", ".");
  if (text === "") return "";
  const value = Number(text);
  return Number.isFinite(value) && value > 1 && value <= 1000 ? text : null;
}

export function SportsPerformance() {
  const { withToken } = useSession();
  const [form, setForm] = useState<SportsPerformanceFilters>(EMPTY);
  /** Lo último que llegó, con la fuente que se pidió: el formulario puede ir ya por otra. */
  const [shown, setShown] = useState<{ data: AdminSportsPerformanceResponse; source: Source } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [exporting, setExporting] = useState(false);

  const source = form.source as Source;
  const data = shown?.source === source ? shown.data : null;
  const spec = marketSpec(form.market_key);
  const min = oddsParam(form.odds_min);
  const max = oddsParam(form.odds_max);
  const badOdds = min === null || max === null;
  const needsMarket = source === "snapshot" && !form.market_key;

  /** Los filtros que se piden; null si algo está a medias. */
  const filters = useMemo<SportsPerformanceFilters | null>(
    () => (min === null || max === null || needsMarket ? null : { ...form, odds_min: min, odds_max: max }),
    [form, min, max, needsMarket],
  );

  useEffect(() => {
    if (!filters) return;
    let vigente = true;
    // Espera a que se termine de escribir una cuota o una fecha.
    const timer = setTimeout(() => {
      setLoading(true);
      withToken((t) => adminSportsApi.performance(t, filters))
        .then((r) => {
          if (!vigente) return;
          setShown({ data: r, source: filters.source as Source });
          setError(null);
        })
        .catch((e) => {
          if (vigente) setError(e instanceof ApiError ? e.message : "No se pudo cargar el desempeño");
        })
        .finally(() => {
          if (vigente) setLoading(false);
        });
    }, 300);
    return () => {
      vigente = false;
      clearTimeout(timer);
    };
  }, [withToken, filters]);

  function set(changes: Partial<SportsPerformanceFilters>) {
    setForm((f) => ({ ...f, ...changes }));
  }

  async function descargar() {
    if (!filters) return;
    setExporting(true);
    setError(null);
    try {
      const blob = await withToken((t) => adminSportsApi.exportPerformance(t, filters));
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = `deportes-${source}-${todayInBogota()}.xlsx`;
      link.click();
      URL.revokeObjectURL(url);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "No se pudo descargar el Excel");
    } finally {
      setExporting(false);
    }
  }

  const activos = Object.entries(form).filter(([key, value]) => key !== "source" && value !== "").length;
  const mercados = MARKETS.filter((m) => !form.sport || m.sport === form.sport);

  return (
    <Card>
      <CardHeader title="Desempeño" subtitle="A una unidad por recomendación, con la cuota que se publicó." />
      <div className="grid gap-3 sm:grid-cols-3">
        <div className="sm:col-span-3">
          <SelectField<Source>
            label="Qué se mide"
            value={source}
            options={(Object.keys(SOURCES) as Source[]).map((s) => [s, SOURCES[s].label] as const)}
            onChange={(v) => set({ source: v, competition_id: "", version: "" })}
            hint={SOURCES[source].text}
          />
        </div>
        <MobileFilters active={activos}>
          <SelectField
            label="Deporte"
            value={form.sport}
            options={[["", "Todos"], ...SPORTS.map((s) => [s.value as string, s.label] as const)]}
            onChange={(v) => set({ sport: v, competition_id: "", market_key: "", period: "", version: "" })}
          />
          <SelectField
            label="Liga"
            value={form.competition_id}
            options={[
              ["", "Todas"],
              ...(data?.competitions ?? []).map((c) => [c.id, c.country ? `${c.name} (${c.country})` : c.name] as const),
            ]}
            onChange={(v) => set({ competition_id: v })}
          />
          <SelectField
            label="Mercado"
            value={form.market_key}
            options={[
              ["", source === "snapshot" ? "Elige un mercado" : "Todos"],
              ...mercados.map((m) => [m.key, form.sport ? m.label : `${sportLabel(m.sport)} · ${m.label}`] as const),
            ]}
            onChange={(v) => set({ market_key: v, period: "", version: "" })}
          />
          <SelectField
            label="Período"
            value={form.period}
            disabled={!spec}
            hint={spec ? undefined : "Elige antes un mercado."}
            options={[["", "Todos"], ...(spec?.periods ?? []).map((p) => [p as string, periodLabel(p, spec!.sport)] as const)]}
            onChange={(v) => set({ period: v })}
          />
          <SelectField
            label="Versión del modelo"
            value={form.version}
            disabled={!spec}
            hint={spec ? undefined : "Elige antes un mercado."}
            options={[["", "Todas"], ...(data?.versions ?? []).map((v) => [String(v), String(v)] as const)]}
            onChange={(v) => set({ version: v })}
          />
          <div className="grid grid-cols-2 gap-3">
            <Field
              label="Cuota desde"
              inputMode="decimal"
              value={form.odds_min}
              onChange={(e) => set({ odds_min: e.target.value })}
            />
            <Field
              label="Cuota hasta"
              inputMode="decimal"
              value={form.odds_max}
              onChange={(e) => set({ odds_max: e.target.value })}
            />
          </div>
          <Field
            label="Partidos desde"
            type="date"
            value={form.date_from}
            max={form.date_to || undefined}
            onChange={(e) => set({ date_from: e.target.value })}
          />
          <Field
            label="Partidos hasta"
            type="date"
            value={form.date_to}
            min={form.date_from || undefined}
            onChange={(e) => set({ date_to: e.target.value })}
          />
          <div className="flex items-end">
            <Button type="button" variant="ghost" onClick={() => setForm({ ...EMPTY, source })}>
              Quitar filtros
            </Button>
          </div>
        </MobileFilters>
      </div>
      <p className="mt-3 text-xs text-muted">
        Describe lo que ya pasó y no valida ningún mercado: eso lo dicen los informes de backtest. Si pruebas muchos
        filtros, alguno saldrá bien por azar.
      </p>
      <div className="mt-4 space-y-4" aria-busy={loading}>
        {error ? <ErrorBox message={error} /> : null}
        {badOdds ? <ErrorBox message="Escribe cuotas mayores que 1, o déjalas vacías." /> : null}
        {needsMarket ? (
          <p className="text-sm text-muted">Elige un mercado para ver la foto.</p>
        ) : data === null ? (
          error || badOdds ? null : <p className="text-sm text-muted">Cargando…</p>
        ) : filters && !error ? (
          <Results data={data} source={source} exporting={exporting} onExport={() => void descargar()} />
        ) : null}
      </div>
    </Card>
  );
}

function Tile({ label, value, note }: { label: string; value: string; note?: string }) {
  return (
    <div className="rounded-lg border border-edge bg-ink-sunken p-3">
      <dt className="text-xs text-muted">{label}</dt>
      <dd className="mt-0.5 text-lg font-bold tabular-nums text-white">{value}</dd>
      {note ? <dd className="text-xs text-muted">{note}</dd> : null}
    </div>
  );
}

const TH = "py-1 pr-3 text-right align-bottom";
const TD = "whitespace-nowrap py-1 pr-3 text-right";

function Results({
  data,
  source,
  exporting,
  onExport,
}: {
  data: AdminSportsPerformanceResponse;
  source: Source;
  exporting: boolean;
  onExport: () => void;
}) {
  const t = data.total;
  const foto = source === "snapshot";
  const noBet = foto ? "Bajo el mínimo" : "No apostar";
  if (t.recommended === 0 && t.no_bet === 0) {
    return <p className="text-sm text-muted">No hay nada con esos filtros.</p>;
  }
  const c = data.comparison;
  return (
    <div className="space-y-5" data-testid="desempeno">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-sm text-muted">
          {data.date_from || data.date_to
            ? `Partidos del ${data.date_from ?? "inicio"} al ${data.date_to ?? "día de hoy"}.`
            : "Todos los partidos."}
          {foto && data.min_edge !== null
            ? ` Cuentan como recomendadas las que llegaban al mínimo general de hoy (${formatPercent(data.min_edge)}).`
            : ""}
        </p>
        <Button type="button" variant="ghost" disabled={exporting} onClick={onExport}>
          {exporting ? "Preparando…" : "Descargar en Excel"}
        </Button>
      </div>
      <dl className="grid grid-cols-2 gap-2 sm:grid-cols-4">
        <Tile label="Recomendadas" value={String(t.recommended)} note={`${noBet}: ${t.no_bet}`} />
        <Tile
          label="Ganadas y perdidas"
          value={`${t.won} y ${t.lost}`}
          note={
            t.expected_won === null
              ? undefined
              : `El modelo esperaba ganar ${t.expected_won.toFixed(1).replace(".", ",")} de ${t.compared}${t.compared < t.won + t.lost ? " (sin las líneas de cuarto)" : ""}`
          }
        />
        <Tile label="Devueltas" value={String(t.void)} />
        <Tile label="Pendientes" value={String(t.pending)} />
        <Tile label="Cuota promedio" value={t.mean_odds === null ? "—" : formatOdds(Math.round(t.mean_odds * 100) / 100)} />
        <Tile label="Unidades" value={units(t.profit_units)} />
        <Tile
          label="ROI"
          value={t.roi === null ? "—" : signed(t.roi)}
          note={
            t.roi === null
              ? undefined
              : data.roi_low === null || data.roi_high === null
                ? "Con menos de 30 partidos cerrados no dice nada todavía"
                : `Entre ${signed(data.roi_low)} y ${signed(data.roi_high)} (95 %)`
          }
        />
        <Tile label="Caída máxima" value={`${units(t.max_drawdown)} unidades`} />
      </dl>

      {data.calibration.length > 0 ? (
        <section>
          <h3 className="text-sm font-bold text-white">Calibración</h3>
          <p className="mb-2 text-xs text-muted">
            De lo que el modelo estimó en cada franja, cuánto se cumplió. Bien calibrado, “Se cumplió” queda cerca de
            “Modelo”. {foto ? "Con todas las opciones del mercado." : "Con lo recomendado."} Sin las devueltas ni las líneas de cuarto.
          </p>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="text-muted">
                <tr>
                  <th className="py-1 pr-3 align-bottom">Estimación</th>
                  <th className={TH}>Opciones</th>
                  <th className={TH}>Modelo</th>
                  <th className={TH}>Cuota</th>
                  <th className={TH}>Se cumplió</th>
                  <th className={TH}>Margen (95 %)</th>
                </tr>
              </thead>
              <tbody className="tabular-nums text-white">
                {data.calibration.map((b) => (
                  <tr key={b.low} className="border-t border-edge">
                    <td className="whitespace-nowrap py-1 pr-3">
                      {Math.round(b.low * 100)} a {Math.round(b.high * 100)} %
                    </td>
                    <td className={TD}>{b.count}</td>
                    <td className={TD}>{formatPercent(b.model)}</td>
                    <td className={TD}>{formatPercent(b.market)}</td>
                    <td className={TD}>{formatPercent(b.observed)}</td>
                    <td className={TD}>
                      {formatPercent(b.observed_low)} a {formatPercent(b.observed_high)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      ) : null}

      {c ? (
        <section className="text-xs text-muted">
          <h3 className="text-sm font-bold text-white">El modelo frente a la cuota</h3>
          <p className="mt-1">
            Error del modelo: {loss(c.model_log_loss)}. Error de la cuota: {loss(c.market_log_loss)}. Menor es mejor, en{" "}
            {c.options} opciones de {c.events} partidos.
          </p>
          <p className="mt-1 text-white">
            {c.diff_low === null || c.diff_high === null
              ? "Faltan partidos para comparar: se necesitan al menos 30 cerrados."
              : c.diff_high < 0
                ? `Aquí el modelo describió mejor lo que pasó (diferencia entre ${loss(c.diff_low)} y ${loss(c.diff_high)}). No es el veredicto del backtest.`
                : c.diff_low > 0
                  ? `Aquí la cuota describió mejor lo que pasó (diferencia entre ${loss(c.diff_low)} y ${loss(c.diff_high)}).`
                  : `No se distinguen (diferencia entre ${loss(c.diff_low)} y ${loss(c.diff_high)}).`}
          </p>
        </section>
      ) : null}

      <section>
        <h3 className="mb-2 text-sm font-bold text-white">Por mercado</h3>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="text-muted">
              <tr>
                <th className="py-1 pr-3 align-bottom">Mercado</th>
                <th className={TH}>Recomendadas</th>
                <th className={TH}>Ganadas</th>
                <th className={TH}>Perdidas</th>
                <th className={TH}>Devueltas</th>
                <th className={TH}>Pendientes</th>
                <th className={TH}>{noBet}</th>
                <th className={TH}>Cuota promedio</th>
                <th className={TH}>Unidades</th>
                <th className={TH}>ROI</th>
                <th className={TH}>Caída máxima</th>
              </tr>
            </thead>
            <tbody className="tabular-nums text-white">
              {data.markets.map((r) => (
                <tr key={r.market_key} className="border-t border-edge">
                  <td className="min-w-40 py-1 pr-3">
                    {sportLabel(r.sport)} · {marketLabel(r.market_key)}
                  </td>
                  <td className={TD}>{r.recommended}</td>
                  <td className={TD}>{r.won}</td>
                  <td className={TD}>{r.lost}</td>
                  <td className={TD}>{r.void}</td>
                  <td className={TD}>{r.pending}</td>
                  <td className={TD}>{r.no_bet}</td>
                  <td className={TD}>
                    {r.mean_odds === null ? "—" : formatOdds(Math.round(r.mean_odds * 100) / 100)}
                  </td>
                  <td className={TD}>{units(r.profit_units)}</td>
                  <td className={TD}>{r.roi === null ? "—" : formatPercent(r.roi)}</td>
                  <td className={TD}>{units(r.max_drawdown)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
