"use client";

/**
 * Lo que emitió el motor de deportes, una por una, con su partido, el marcador y su
 * cierre: para revisarlo partido por partido contra el resultado real.
 */

import { useEffect, useState } from "react";

import { Badge, Card, CardHeader, ErrorBox, Field } from "@/components/ui";
import { SelectField } from "@/components/admin/SelectField";
import { formatDateTime } from "@/lib/admin";
import { ApiError, adminSportsApi } from "@/lib/api-client";
import { useSession } from "@/lib/session";
import {
  EVENT_STATUS_LABELS,
  SPORTS,
  formatOdds,
  formatPercent,
  marketLabel,
  optionLabel,
  sportLabel,
  todayInBogota,
} from "@/lib/sports";
import type { AdminSportsRecommendationRow } from "@/lib/types/sports";

type Sport = AdminSportsRecommendationRow["sport"];

const SETTLEMENT_LABELS: Record<AdminSportsRecommendationRow["settlement"], string> = {
  pending: "Pendiente",
  won: "Ganada",
  lost: "Perdida",
  void: "Devuelta",
};

function statusText(status: string): string {
  return EVENT_STATUS_LABELS[status] ?? (status === "scheduled" ? "Por jugar" : status);
}

/** Un día de Bogotá menos `days` días, en `AAAA-MM-DD`. */
function daysBefore(day: string, days: number): string {
  const d = new Date(`${day}T12:00:00Z`);
  d.setUTCDate(d.getUTCDate() - days);
  return d.toISOString().slice(0, 10);
}

export function RecommendationsPanel() {
  const { withToken } = useSession();
  const hoy = todayInBogota();
  const [mode, setMode] = useState<"daily" | "live">("daily");
  const [sport, setSport] = useState<Sport | "">("");
  const [from, setFrom] = useState(() => daysBefore(hoy, 13));
  const [to, setTo] = useState(hoy);
  const [rows, setRows] = useState<AdminSportsRecommendationRow[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let vigente = true;
    withToken((t) => adminSportsApi.recommendations(t, { mode, sport: sport || undefined, from, to }))
      .then((r) => {
        if (!vigente) return;
        setError(null);
        setRows(r.rows);
      })
      .catch((e) => {
        if (vigente) setError(e instanceof ApiError ? e.message : "No se pudo cargar la lista");
      });
    return () => {
      vigente = false;
    };
  }, [withToken, mode, sport, from, to]);

  return (
    <Card>
      <CardHeader
        title="Recomendaciones emitidas, una por una"
        subtitle="Cada recomendación con su partido, el marcador, el dato del mercado (si el proveedor lo dio) y su cierre, para revisarlas partido por partido contra el resultado real. En la del día incluye el “No apostar” con su mejor candidato, y las que actualizaron a otra del mismo partido: esas no cuentan en el desempeño. Como mucho 62 días por consulta; fechas de Colombia."
      />
      <div className="mb-3 grid gap-3 sm:grid-cols-4">
        <SelectField<"daily" | "live">
          label="Modo"
          value={mode}
          options={[["daily", "Recomendación del día"], ["live", "En vivo"]]}
          onChange={setMode}
        />
        <SelectField<Sport | "">
          label="Deporte"
          value={sport}
          options={[["", "Todos"], ...SPORTS.map((s) => [s.value, s.label] as const)]}
          onChange={setSport}
        />
        <Field label="Desde" type="date" value={from} max={to} onChange={(e) => setFrom(e.target.value)} />
        <Field label="Hasta" type="date" value={to} min={from} onChange={(e) => setTo(e.target.value)} />
      </div>
      {error ? <ErrorBox message={error} /> : null}
      {rows === null && !error ? (
        <p className="text-sm text-muted">Cargando…</p>
      ) : rows && rows.length === 0 ? (
        <p className="text-sm text-muted">No hay recomendaciones en esas fechas.</p>
      ) : rows ? (
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="text-muted">
              <tr>
                <th className="py-1 pr-3">{mode === "daily" ? "Día" : "Emitida"}</th>
                <th className="py-1 pr-3">Partido</th>
                <th className="py-1 pr-3">Opción</th>
                <th className="py-1 pr-3 text-right">Cuota</th>
                <th className="py-1 pr-3 text-right">Estimación</th>
                <th className="py-1 pr-3 text-right">Cuota sin margen</th>
                <th className="py-1 pr-3">Decisión</th>
                <th className="py-1 pr-3">Resultado</th>
                <th className="py-1 text-right">Dato</th>
              </tr>
            </thead>
            <tbody className="tabular-nums text-white">
              {rows.map((r) => (
                <tr key={r.id} className="border-t border-edge align-top">
                  <td className="py-1 pr-3 whitespace-nowrap">{r.day ?? formatDateTime(r.published_at)}</td>
                  <td className="py-1 pr-3">
                    {r.home} – {r.away}
                    <span className="block text-muted">
                      {sportLabel(r.sport)} · {r.competition} · {formatDateTime(r.starts_at)}
                    </span>
                  </td>
                  <td className="py-1 pr-3">
                    {optionLabel(r, { home: r.home, away: r.away, sport: r.sport })}
                    <span className="block text-muted">{marketLabel(r.market_key)}</span>
                  </td>
                  <td className="py-1 pr-3 text-right">{r.odds === null ? "—" : formatOdds(r.odds)}</td>
                  <td className="py-1 pr-3 text-right">
                    {r.model_probability === null ? "—" : formatPercent(r.model_probability)}
                  </td>
                  <td className="py-1 pr-3 text-right">
                    {r.market_probability === null ? "—" : formatPercent(r.market_probability)}
                  </td>
                  <td className="py-1 pr-3">
                    {r.decision === "RECOMMEND" ? <Badge tone="ok">Apostar</Badge> : "No apostar"}
                    {r.counted ? null : <span className="block text-muted">No cuenta: actualiza a otra</span>}
                  </td>
                  <td className="py-1 pr-3">
                    {SETTLEMENT_LABELS[r.settlement]}
                    <span className="block text-muted">
                      {r.home_score === null || r.away_score === null
                        ? statusText(r.event_status)
                        : `${r.home_score}-${r.away_score} · ${statusText(r.event_status)}`}
                    </span>
                  </td>
                  <td className="py-1 text-right">
                    {r.stat_total === null ? "—" : String(r.stat_total).replace(".", ",")}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
    </Card>
  );
}
