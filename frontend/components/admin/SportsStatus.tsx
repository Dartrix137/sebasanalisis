"use client";

/**
 * Estado de las API de deportes: lo que la ingesta anotó de cada paso, las consultas
 * del día y lo que falta del historial. Leerlo no gasta consultas del proveedor.
 */

import { useCallback, useEffect, useState } from "react";

import { Badge, Button, Card, CardHeader, ErrorBox } from "@/components/ui";
import { formatDateTime } from "@/lib/admin";
import { ApiError, adminSportsApi } from "@/lib/api-client";
import { useSession } from "@/lib/session";
import { sportLabel } from "@/lib/sports";
import type { AdminSportsStatusResponse, AdminSportsSyncStep } from "@/lib/types/sports";

const STEPS: Record<AdminSportsSyncStep["kind"], string> = {
  fixtures: "Calendario próximo",
  fixtures_far: "Calendario lejano",
  results: "Resultados",
  odds: "Cuotas",
  daily: "Revisión de la mejor apuesta del día",
};

const STATES: Record<AdminSportsSyncStep["state"], string> = {
  ok: "Al día",
  failing: "Fallando",
  alert: "Fallando hace rato",
  late: "Sin correr hace rato",
};

const number = (n: number) => n.toLocaleString("es-CO");

export function SportsStatusPanel() {
  const { withToken } = useSession();
  const [data, setData] = useState<AdminSportsStatusResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(
    () =>
      withToken((t) => adminSportsApi.status(t))
        .then((r) => {
          setData(r);
          setError(null);
        })
        .catch((e) => setError(e instanceof ApiError ? e.message : "No se pudo cargar el estado de las API")),
    [withToken],
  );

  useEffect(() => {
    void load();
  }, [load]);

  const problemas = data?.steps.filter((s) => s.state !== "ok").length ?? 0;

  return (
    <Card>
      <CardHeader
        title="Estado de las API"
        subtitle="Cuándo trajo datos cada proveedor por última vez, y si algo está fallando. Las consultas se cuentan por día UTC: el día cambia a las 7:00 p. m. de Colombia."
      />
      {error ? <ErrorBox message={error} /> : null}
      {data === null ? (
        error ? null : <p className="text-sm text-muted">Cargando…</p>
      ) : (
        <div className="space-y-4" data-testid="estado-api">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="text-sm font-bold text-white">
              {!data.provider_on
                ? "La ingesta está apagada: no hay un proveedor configurado."
                : data.steps.length === 0
                  ? "La ingesta todavía no ha dejado registro."
                  : problemas === 0
                    ? "Todo al día."
                    : problemas === 1
                      ? "Un paso necesita revisión."
                      : `${problemas} pasos necesitan revisión.`}
            </p>
            <Button type="button" variant="ghost" onClick={() => void load()}>
              Actualizar
            </Button>
          </div>
          <ul className="grid gap-2 sm:grid-cols-2">
            {data.steps.map((s) => (
              <li key={`${s.provider}-${s.sport}-${s.kind}`} className="rounded-lg border border-edge p-3 text-xs">
                <div className="flex items-start justify-between gap-2">
                  <p className="text-sm font-bold text-white">
                    {sportLabel(s.sport)} · {STEPS[s.kind]}
                  </p>
                  <span
                    className={`shrink-0 whitespace-nowrap ${s.state === "ok" ? "" : "[&>span]:border-table-red/50 [&>span]:text-table-red"}`}
                  >
                    <Badge tone={s.state === "ok" ? "ok" : "neutral"}>{STATES[s.state]}</Badge>
                  </span>
                </div>
                <p className="mt-1 text-muted">
                  Última vez bien: {s.last_success_at ? formatDateTime(s.last_success_at) : "nunca"}
                </p>
                {s.kind === "daily" ? null : (
                  <p className="text-muted">
                    {s.provider}
                    {s.requests_today === null ? "" : ` · ${number(s.requests_today)} consultas hoy`}
                  </p>
                )}
                {s.failing_since ? <p className="text-muted">Falla desde el {formatDateTime(s.failing_since)}</p> : null}
                {s.last_error && s.state !== "ok" && s.state !== "late" ? (
                  <p className="break-words text-muted">Último error: {s.last_error}</p>
                ) : null}
              </li>
            ))}
          </ul>
          <dl className="grid gap-x-6 gap-y-2 border-t border-edge pt-3 text-xs text-muted sm:grid-cols-2">
            <div>
              <dt className="font-bold text-white">Carga del historial, hoy</dt>
              {data.history.length === 0 ? <dd>Sin consultas hoy.</dd> : null}
              {data.history.map((h) => (
                <dd key={h.api}>
                  {h.api}: {number(h.requests_today)} de {number(data.history_daily_limit)} consultas
                </dd>
              ))}
            </div>
            <div>
              <dt className="font-bold text-white">Partidos por volver a pedir</dt>
              <dd data-testid="por-recargar">
                {number(data.to_reload)} ya jugados, de las ligas encendidas. Puede no llegar a cero: de algunos el
                proveedor no tiene estadísticas.
              </dd>
            </div>
            <div data-testid="cuotas-de-hoy">
              <dt className="font-bold text-white">Cuotas de los partidos que faltan hoy</dt>
              {data.odds_today.length === 0 ? <dd>Hoy no quedan partidos con cuotas.</dd> : null}
              {data.odds_today.map((o) => (
                <dd key={o.sport} className={o.stale > 0 ? "text-table-red" : ""}>
                  {sportLabel(o.sport)}: {number(o.stale)} de {number(o.with_odds)} con las cuotas vencidas
                </dd>
              ))}
            </div>
            {data.live.map((f) => (
              <div key={f.provider}>
                <dt className="font-bold text-white">En vivo ({f.provider})</dt>
                <dd>
                  Solo se consulta mientras alguien lo mira. Última consulta: {formatDateTime(f.requested_at)}
                  {f.day_remaining === null ? "" : `. Quedaban ${number(f.day_remaining)} consultas del día`}
                </dd>
              </div>
            ))}
          </dl>
        </div>
      )}
    </Card>
  );
}
