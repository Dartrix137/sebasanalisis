"use client";

/**
 * Admin de deportes (Fase 6, tareas 10 y 12): los ajustes de cada mercado (el
 * general y los de cada liga), la versión del modelo con su informe de backtest
 * tal cual, las ligas encendidas y el desempeño de la recomendación del día,
 * en totales por mercado y una por una con su partido y su cierre.
 *
 * Son métricas internas que el cliente no ve: aquí "ganadas" y "perdidas" se
 * llaman así. Un informe se muestra con su veredicto como salió; un mercado que
 * no pasó su backtest nunca se presenta como validado. Todo cambio pide motivo
 * y queda en la bitácora.
 */

import { useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useState } from "react";

import { PageSkeleton } from "@/components/PageSkeleton";
import { Badge, Button, Card, CardHeader, Checkbox, ErrorBox, Field } from "@/components/ui";
import { ApiError, adminSportsApi, sportsApi } from "@/lib/api-client";
import { formatDateTime } from "@/lib/admin";
import {
  EVENT_STATUS_LABELS,
  MARKETS,
  SPORTS,
  formatOdds,
  formatPercent,
  marketLabel,
  optionLabel,
  sportLabel,
  todayInBogota,
} from "@/lib/sports";
import { useSession } from "@/lib/session";
import type {
  AdminSportsCompetition,
  AdminSportsHistory,
  AdminSportsMarketPerformance,
  AdminSportsMarketSetting,
  AdminSportsMarketsResponse,
  AdminSportsModelVersion,
  AdminSportsRecommendationRow,
  SportsModalityItem,
  UpdateSportsMarketSettingRequest,
} from "@/lib/types/sports";

type Sport = AdminSportsMarketSetting["sport"];
type Defaults = AdminSportsMarketsResponse["defaults"];
type ThresholdField = "min_edge" | "band_strong";
type SettingField = ThresholdField | "max_odds";

const SELECT =
  "min-h-11 w-full rounded-lg border border-edge bg-ink-sunken px-3 py-2 text-sm text-white outline-none focus:border-gold/60";

function message(err: unknown, fallback: string): string {
  return err instanceof ApiError || err instanceof Error ? err.message : fallback;
}

export default function AdminSportsPage() {
  const { user, loading } = useSession();
  const router = useRouter();

  useEffect(() => {
    if (loading) return;
    if (!user) router.replace("/login");
    else if (user.role !== "admin") router.replace("/dashboard");
  }, [loading, user, router]);

  if (loading || !user || user.role !== "admin") return <PageSkeleton shape="list" />;

  return (
    <main className="mx-auto max-w-5xl space-y-6 px-4 py-6 sm:p-6">
      <header>
        <h1 className="font-display text-3xl font-semibold leading-none">Deportes</h1>
        <p className="mt-1 text-sm text-muted">
          Mercados, versiones del modelo con su informe, ligas y desempeño de la recomendación del
          día. Métricas internas que el cliente no ve. Todo cambio pide motivo y queda en la
          bitácora.
        </p>
      </header>
      <ModalitiesPanel />
      <MarketsPanel />
      <ReportsPanel />
      <CompetitionsPanel />
      <PerformancePanel
        mode="daily"
        title="Desempeño de la recomendación del día"
        subtitle="Por mercado: ganadas, perdidas y devueltas de lo que se recomendó, y el ROI a una unidad con la cuota publicada. Solo el modo 1: el modo 2 no se guarda y las evaluaciones del modo 3 son de cada cuenta."
        empty="Todavía no hay recomendaciones del día."
      />
      <RecommendationsPanel />
      <PerformancePanel
        mode="live_best"
        title="Desempeño de la mejor recomendación en vivo"
        subtitle="La que se destacó en “Recomendaciones del día”, En vivo. Cada partido cuenta una vez, con la primera: varias de un mismo partido no son independientes."
        empty="Todavía no se ha destacado ninguna en vivo."
      />
      <PerformancePanel
        mode="live"
        title="Desempeño en vivo (goles de fútbol)"
        subtitle="Cada recomendación en vivo que vio alguien, una vez por opción y marcador. El cálculo no se pudo medir contra las cuotas en vivo, porque no hay historial de ellas: esta tabla es la medición. El “No apostar” no se guarda."
        empty="Todavía no hay recomendaciones en vivo."
      />
    </main>
  );
}

// ---------- Antes del partido y en vivo ----------

const MODALITY_LABELS = { prematch: "Prepartido", live: "En vivo" } as const;

function ModalitiesPanel() {
  const { withToken } = useSession();
  const [sports, setSports] = useState<SportsModalityItem[] | null>(null);
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  useEffect(() => {
    withToken((t) => sportsApi.modalities(t))
      .then((r) => setSports(r.sports))
      .catch((e) => setError(message(e, "No se pudieron cargar las modalidades")));
  }, [withToken]);

  async function cambiar(sport: Sport, modality: keyof typeof MODALITY_LABELS, enabled: boolean) {
    setError(null);
    if (reason.trim().length < 3) return setError("Escribe el motivo del cambio.");
    setPending(true);
    try {
      const r = await withToken((t) =>
        adminSportsApi.updateModality(t, { sport, modality, enabled, reason: reason.trim() }),
      );
      setSports(r.sports);
      setReason("");
    } catch (err) {
      setError(message(err, "No se pudo guardar el cambio"));
    } finally {
      setPending(false);
    }
  }

  return (
    <Card>
      <CardHeader
        title="Prepartido y en vivo"
        subtitle="Apagar uno quita sus partidos, sus análisis y su recomendación de las pantallas del cliente. La ingesta, los resultados y la medición siguen, y nadie pierde lo que ya registró."
      />
      {sports === null ? (
        error ? null : <p className="text-sm text-muted">Cargando…</p>
      ) : (
        <>
          <Field label="Motivo del cambio" value={reason} onChange={(e) => setReason(e.target.value)} />
          <ul className="mt-3 grid gap-2 sm:grid-cols-2">
            {sports.flatMap((s) =>
              (["prematch", "live"] as const).map((m) => (
                <li
                  key={`${s.sport}-${m}`}
                  data-testid={`modalidad-${s.sport}-${m}`}
                  className="flex items-center justify-between gap-3 rounded-lg border border-edge p-3"
                >
                  <div className="min-w-0">
                    <p className="text-sm font-bold text-white">
                      {sportLabel(s.sport)} · {MODALITY_LABELS[m]}
                    </p>
                    {s[m] === "none" ? (
                      <p className="text-xs text-muted">Sin cobertura en vivo</p>
                    ) : (
                      <Badge tone={s[m] === "on" ? "ok" : "off"}>{s[m] === "on" ? "Encendido" : "Apagado"}</Badge>
                    )}
                  </div>
                  {s[m] === "none" ? null : (
                    <Button
                      type="button"
                      variant="ghost"
                      disabled={pending}
                      onClick={() => void cambiar(s.sport, m, s[m] === "off")}
                    >
                      {s[m] === "on" ? "Apagar" : "Encender"}
                    </Button>
                  )}
                </li>
              )),
            )}
          </ul>
        </>
      )}
      {error ? <div className="mt-3"><ErrorBox message={error} /></div> : null}
    </Card>
  );
}

// ---------- Mercados ----------

function MarketsPanel() {
  const { withToken } = useSession();
  const [data, setData] = useState<AdminSportsMarketsResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [sport, setSport] = useState<"" | Sport>("");
  const [search, setSearch] = useState("");

  const load = useCallback(
    () =>
      withToken((t) => adminSportsApi.markets(t))
        .then((r) => {
          setData(r);
          setError(null);
        })
        .catch((e) => setError(message(e, "No se pudieron cargar los mercados"))),
    [withToken],
  );

  useEffect(() => {
    void load();
  }, [load]);

  const generales = useMemo(() => {
    const map = new Map<string, AdminSportsMarketSetting>();
    for (const m of data?.markets ?? []) if (m.competition === null) map.set(m.market_key, m);
    return map;
  }, [data]);

  const texto = search.trim().toLowerCase();
  const filas = (data?.markets ?? []).filter(
    (m) =>
      (!sport || m.sport === sport) &&
      (!texto || (m.competition?.name.toLowerCase().includes(texto) ?? false)),
  );

  return (
    <Card>
      <CardHeader
        title="Mercados"
        subtitle="El ajuste general vale para todas las ligas; el de una liga manda sobre el general. Un valor vacío hereda: de la liga al general, y del general al motor."
      />
      <div className="mb-4 grid gap-3 sm:grid-cols-2">
        <label className="block text-sm">
          <span className="mb-1 block font-bold text-white">Deporte</span>
          <select value={sport} onChange={(e) => setSport(e.target.value as "" | Sport)} className={SELECT}>
            <option value="">Todos</option>
            {SPORTS.map((s) => (
              <option key={s.value} value={s.value}>
                {s.label}
              </option>
            ))}
          </select>
        </label>
        <Field
          label="Buscar liga"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          hint="Muestra solo los ajustes de las ligas con ese nombre."
        />
      </div>
      {error ? <ErrorBox message={error} /> : null}
      {data === null ? (
        <p className="text-sm text-muted">Cargando…</p>
      ) : filas.length === 0 ? (
        <p className="text-sm text-muted">Ningún ajuste coincide.</p>
      ) : (
        <ul className="space-y-3">
          {filas.map((m) => (
            <MarketRow
              key={m.id}
              setting={m}
              general={m.competition ? generales.get(m.market_key) : undefined}
              defaults={data.defaults}
              onSaved={load}
            />
          ))}
        </ul>
      )}
    </Card>
  );
}

/** El valor que usa el análisis: el de la fila, el del general o el del motor. */
function effective(
  field: SettingField,
  setting: AdminSportsMarketSetting,
  general: AdminSportsMarketSetting | undefined,
  defaults: Defaults,
): { value: number; from: "propio" | "general" | "motor" } {
  if (setting[field] !== null) return { value: setting[field], from: "propio" };
  if (general && general[field] !== null) return { value: general[field], from: "general" };
  return { value: defaults[field], from: "motor" };
}

const THRESHOLDS: { field: ThresholdField; label: string }[] = [
  { field: "min_edge", label: "Se recomienda y es nivel medio desde" },
  { field: "band_strong", label: "Nivel fuerte desde" },
];

function toInput(value: number | null): string {
  return value === null ? "" : String(value).replace(".", ",");
}

function MarketRow({
  setting: m,
  general,
  defaults,
  onSaved,
}: {
  setting: AdminSportsMarketSetting;
  general: AdminSportsMarketSetting | undefined;
  defaults: Defaults;
  onSaved: () => Promise<void>;
}) {
  const { withToken } = useSession();
  const [open, setOpen] = useState(false);
  const [enabled, setEnabled] = useState(m.enabled);
  const [values, setValues] = useState<Record<ThresholdField, string>>({
    min_edge: toInput(m.min_edge),
    band_strong: toInput(m.band_strong),
  });
  const [maxOdds, setMaxOdds] = useState(toInput(m.max_odds));
  const [version, setVersion] = useState(m.active_model_version === null ? "" : String(m.active_model_version));
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  function abrir() {
    setEnabled(m.enabled);
    setValues({
      min_edge: toInput(m.min_edge),
      band_strong: toInput(m.band_strong),
    });
    setMaxOdds(toInput(m.max_odds));
    setVersion(m.active_model_version === null ? "" : String(m.active_model_version));
    setReason("");
    setError(null);
    setOpen(true);
  }

  async function guardar(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    const body: UpdateSportsMarketSettingRequest = { reason: reason.trim() };
    if (enabled !== m.enabled) body.enabled = enabled;
    for (const { field, label } of THRESHOLDS) {
      const raw = values[field].trim().replace(",", ".");
      const value = raw === "" ? null : Number(raw);
      if (value !== null && !(Number.isFinite(value) && value > 0 && value <= 1)) {
        return setError(`${label}: escribe un número mayor que 0 y como mucho 1 (0,05 es 5 %), o déjalo vacío.`);
      }
      if (value !== m[field]) body[field] = value === null ? null : raw;
    }
    const rawMax = maxOdds.trim().replace(",", ".");
    const nuevaMax = rawMax === "" ? null : Number(rawMax);
    if (nuevaMax !== null && !(Number.isFinite(nuevaMax) && nuevaMax > 1 && nuevaMax <= 1000)) {
      return setError("Cuota máxima: escribe una cuota mayor que 1, o déjala vacía.");
    }
    if (nuevaMax !== m.max_odds) body.max_odds = nuevaMax === null ? null : rawMax;
    const nueva = version === "" ? null : Number(version);
    if (nueva !== m.active_model_version) body.active_model_version = nueva;
    if (Object.keys(body).length === 1) return setError("No cambiaste nada.");
    if (body.reason.length < 3) return setError("Escribe el motivo del cambio.");
    setPending(true);
    try {
      await withToken((t) => adminSportsApi.updateMarket(t, m.id, body));
      setOpen(false);
      await onSaved();
    } catch (err) {
      setError(message(err, "No se pudo guardar el ajuste"));
    } finally {
      setPending(false);
    }
  }

  const tope = effective("max_odds", m, general, defaults);
  const ultima = m.versions.length ? m.versions[m.versions.length - 1] : null;

  return (
    <li data-testid="ajuste" className="rounded-lg border border-edge p-3">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="text-sm font-bold text-white">
            {sportLabel(m.sport)} · {marketLabel(m.market_key)}
          </p>
          <p className="text-xs text-muted">
            {m.competition ? `${m.competition.name} (${m.competition.season})` : "Todas las ligas"}
          </p>
        </div>
        <Badge tone={m.enabled ? "ok" : "off"}>{m.enabled ? "Encendido" : "Suspendido"}</Badge>
      </div>
      <dl className="mt-2 grid gap-x-4 gap-y-1 text-xs text-muted sm:grid-cols-2">
        {THRESHOLDS.map(({ field, label }) => {
          const e = effective(field, m, general, defaults);
          return (
            <div key={field} className="flex gap-1">
              <dt>{label}:</dt>
              <dd className="text-white">
                {formatPercent(e.value)}
                {e.from !== "propio" ? <span className="text-muted"> (del {e.from})</span> : null}
              </dd>
            </div>
          );
        })}
        <div className="flex gap-1">
          <dt>Cuota máxima (solo la del día):</dt>
          <dd data-testid="cuota-maxima" className="text-white">
            {formatOdds(tope.value)}
            {tope.from !== "propio" ? <span className="text-muted"> (del {tope.from})</span> : null}
          </dd>
        </div>
        <div className="flex gap-1">
          <dt>Versión en uso:</dt>
          <dd className="text-white">
            <span data-testid="version-en-uso">{m.effective_version ?? "—"}</span>
            {m.active_model_version === null && m.effective_version !== null ? (
              <span className="text-muted"> (la última)</span>
            ) : null}
          </dd>
        </div>
        <div className="flex gap-1">
          <dt>Último informe:</dt>
          <dd className="text-white">
            {m.report_version === null ? "sin informe" : `versión ${m.report_version}: ${m.verdict ?? "sin veredicto"}`}
          </dd>
        </div>
      </dl>
      {open ? (
        <form onSubmit={guardar} className="mt-3 space-y-3 rounded-lg border border-edge bg-ink-sunken p-3">
          <Checkbox checked={enabled} onChange={(e) => setEnabled(e.target.checked)}>
            Encendido
          </Checkbox>
          <div className="grid gap-3 sm:grid-cols-2">
            {THRESHOLDS.map(({ field, label }) => (
              <Field
                key={field}
                label={label}
                inputMode="decimal"
                value={values[field]}
                onChange={(e) => setValues((v) => ({ ...v, [field]: e.target.value }))}
                hint="0,05 = 5 %. Vacío: hereda."
              />
            ))}
          </div>
          <Field
            label="Cuota máxima de la recomendación del día"
            inputMode="decimal"
            value={maxOdds}
            onChange={(e) => setMaxOdds(e.target.value)}
            hint="Criterio interno: solo cuenta en la recomendación del día y el cliente no lo ve. Vacío: hereda."
          />
          <label className="block text-sm">
            <span className="mb-1 block font-bold text-white">Versión del modelo</span>
            <select value={version} onChange={(e) => setVersion(e.target.value)} className={SELECT}>
              <option value="">{ultima === null ? "Sin versiones" : `La última (${ultima})`}</option>
              {m.versions.map((v) => (
                <option key={v} value={String(v)}>
                  {v}
                </option>
              ))}
            </select>
          </label>
          <Field label="Motivo" value={reason} onChange={(e) => setReason(e.target.value)} />
          {error ? <ErrorBox message={error} /> : null}
          <div className="flex flex-wrap gap-2">
            <Button type="submit" disabled={pending}>
              {pending ? "Guardando…" : "Guardar"}
            </Button>
            <Button type="button" variant="ghost" onClick={() => setOpen(false)}>
              Cancelar
            </Button>
          </div>
        </form>
      ) : (
        <button type="button" onClick={abrir} className="mt-2 text-xs font-bold text-gold hover:text-gold-soft">
          Editar
        </button>
      )}
    </li>
  );
}

// ---------- Informes ----------

function ReportsPanel() {
  const { withToken } = useSession();
  const [market, setMarket] = useState("");
  const [versions, setVersions] = useState<AdminSportsModelVersion[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function elegir(key: string) {
    setMarket(key);
    setVersions(null);
    setError(null);
    if (!key) return;
    try {
      setVersions((await withToken((t) => adminSportsApi.reports(t, key))).versions);
    } catch (err) {
      setError(message(err, "No se pudieron cargar los informes"));
    }
  }

  return (
    <Card>
      <CardHeader
        title="Informes de backtest"
        subtitle="Cada versión del modelo con su informe tal cual salió. Un mercado que no pasó su backtest no está validado, aunque se recomiende."
      />
      <label className="block text-sm">
        <span className="mb-1 block font-bold text-white">Informes del mercado</span>
        <select value={market} onChange={(e) => void elegir(e.target.value)} className={SELECT}>
          <option value="">Elige un mercado</option>
          {MARKETS.map((m) => (
            <option key={m.key} value={m.key}>
              {sportLabel(m.sport)} · {m.label}
            </option>
          ))}
        </select>
      </label>
      {error ? <div className="mt-3"><ErrorBox message={error} /></div> : null}
      {market && versions !== null ? (
        versions.length === 0 ? (
          <p className="mt-3 text-sm text-muted">Este mercado no tiene versiones del modelo.</p>
        ) : (
          <ul className="mt-3 space-y-3">
            {versions.map((v) => (
              <li key={v.version} data-testid="informe" className="rounded-lg border border-edge p-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <p className="text-sm font-bold text-white">Versión {v.version}</p>
                  <Badge>{v.verdict ?? "sin informe"}</Badge>
                </div>
                <p className="text-xs text-muted">Guardada el {formatDateTime(v.created_at)}</p>
                {v.report ? (
                  <details className="mt-2 text-xs">
                    <summary className="cursor-pointer font-bold text-gold">Informe completo</summary>
                    <pre className="mt-2 max-h-96 overflow-auto rounded bg-ink-sunken p-2 text-muted">
                      {JSON.stringify(v.report, null, 2)}
                    </pre>
                  </details>
                ) : null}
                <details className="mt-1 text-xs">
                  <summary className="cursor-pointer font-bold text-gold">Parámetros</summary>
                  <pre className="mt-2 max-h-96 overflow-auto rounded bg-ink-sunken p-2 text-muted">
                    {JSON.stringify(v.params, null, 2)}
                  </pre>
                </details>
              </li>
            ))}
          </ul>
        )
      ) : null}
    </Card>
  );
}

// ---------- Ligas ----------

function CompetitionsPanel() {
  const { withToken } = useSession();
  const [sport, setSport] = useState<"" | Sport>("");
  const [search, setSearch] = useState("");
  const [list, setList] = useState<{ items: AdminSportsCompetition[]; total: number } | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(
    () =>
      withToken((t) => adminSportsApi.competitions(t, { sport: sport || undefined, q: search }))
        .then((r) => {
          setList({ items: r.competitions, total: r.total });
          setError(null);
        })
        .catch((e) => setError(message(e, "No se pudieron cargar las ligas"))),
    [withToken, sport, search],
  );

  useEffect(() => {
    const t = setTimeout(() => void load(), 300);
    return () => clearTimeout(t);
  }, [load]);

  return (
    <Card>
      <CardHeader
        title="Ligas"
        subtitle="Una liga suspendida sale de las recomendaciones del día y de los partidos para analizar, y la ingesta deja de traer sus partidos. Al encender una de fútbol o de baloncesto, su historial de dos años se carga solo, por partes."
      />
      <div className="mb-4 grid gap-3 sm:grid-cols-2">
        <label className="block text-sm">
          <span className="mb-1 block font-bold text-white">Deporte de las ligas</span>
          <select value={sport} onChange={(e) => setSport(e.target.value as "" | Sport)} className={SELECT}>
            <option value="">Todos</option>
            {SPORTS.map((s) => (
              <option key={s.value} value={s.value}>
                {s.label}
              </option>
            ))}
          </select>
        </label>
        <Field label="Buscar en las ligas" value={search} onChange={(e) => setSearch(e.target.value)} />
      </div>
      {error ? <ErrorBox message={error} /> : null}
      {list === null ? (
        <p className="text-sm text-muted">Cargando…</p>
      ) : list.items.length === 0 ? (
        <p className="text-sm text-muted">Ninguna liga coincide.</p>
      ) : (
        <>
          <p className="mb-2 text-xs text-muted">
            {list.total > list.items.length
              ? `Se muestran ${list.items.length} de ${list.total}, las encendidas primero. Busca por nombre para ver las demás.`
              : `${list.total} ligas.`}
          </p>
          <ul className="space-y-2">
            {list.items.map((c) => (
              <CompetitionRow key={c.id} competition={c} onSaved={load} />
            ))}
          </ul>
        </>
      )}
    </Card>
  );
}

/** El estado del historial de una liga. El tope se reinicia a las 00:00 UTC, las 7 p. m. en Colombia. */
function historyText(h: AdminSportsHistory): string {
  if (h.status === "complete") return `Historial completo: ${h.total ?? h.loaded} partidos`;
  const avance = h.total === null ? null : `${h.loaded} de ${h.total} partidos`;
  if (h.status === "paused") {
    return `Historial en pausa por el tope del día${avance ? `: ${avance}` : ""}. Sigue después de las 7:00 p. m. (hora de Colombia)`;
  }
  if (h.status === "off") return `Carga del historial apagada${avance ? `: ${avance}` : ""}`;
  if (h.status === "waiting" && h.retry_at) {
    return `Historial en espera por un fallo${avance ? `: ${avance}` : ""}. Se reintenta solo después del ${formatDateTime(h.retry_at)}`;
  }
  return avance ? `Historial cargando: ${avance}` : "Historial cargando: empieza en la próxima corrida de la ingesta";
}

function CompetitionRow({
  competition: c,
  onSaved,
}: {
  competition: AdminSportsCompetition;
  onSaved: () => Promise<void>;
}) {
  const { withToken } = useSession();
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  async function cambiar() {
    setError(null);
    if (reason.trim().length < 3) return setError("Escribe el motivo del cambio.");
    setPending(true);
    try {
      await withToken((t) => adminSportsApi.updateCompetition(t, c.id, { enabled: !c.enabled, reason: reason.trim() }));
      setReason("");
      await onSaved();
    } catch (err) {
      setError(message(err, "No se pudo cambiar la liga"));
    } finally {
      setPending(false);
    }
  }

  return (
    <li data-testid="liga" className="rounded-lg border border-edge p-3">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="text-sm font-bold text-white">{c.name}</p>
          <p className="text-xs text-muted">
            {sportLabel(c.sport)} · {c.country ?? "sin país"} · temporada {c.season} · {c.provider}
          </p>
          {c.history ? (
            <p data-testid="historial" className="mt-1 text-xs text-muted">
              {historyText(c.history)}
            </p>
          ) : null}
        </div>
        <Badge tone={c.enabled ? "ok" : "off"}>{c.enabled ? "Encendida" : "Suspendida"}</Badge>
      </div>
      <div className="mt-2 flex flex-wrap items-end gap-2">
        <div className="min-w-48 flex-1">
          <Field label="Motivo" value={reason} onChange={(e) => setReason(e.target.value)} />
        </div>
        <Button type="button" variant="ghost" disabled={pending} onClick={() => void cambiar()}>
          {c.enabled ? "Suspender" : "Encender"}
        </Button>
      </div>
      {error ? <div className="mt-2"><ErrorBox message={error} /></div> : null}
    </li>
  );
}

// ---------- Desempeño ----------

function PerformancePanel({
  mode,
  title,
  subtitle,
  empty,
}: {
  mode: "daily" | "live" | "live_best";
  title: string;
  subtitle: string;
  empty: string;
}) {
  const { withToken } = useSession();
  const [rows, setRows] = useState<AdminSportsMarketPerformance[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    withToken((t) => adminSportsApi.performance(t, mode))
      .then((r) => setRows(r.markets))
      .catch((e) => setError(message(e, "No se pudo cargar el desempeño")));
  }, [withToken, mode]);

  return (
    <Card>
      <CardHeader
        title={title}
        subtitle={subtitle}
      />
      {error ? <ErrorBox message={error} /> : null}
      {rows === null ? (
        <p className="text-sm text-muted">Cargando…</p>
      ) : rows.length === 0 ? (
        <p className="text-sm text-muted">{empty}</p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="text-muted">
              <tr>
                <th className="py-1 pr-3">Mercado</th>
                <th className="py-1 pr-3 text-right">Recomendadas</th>
                <th className="py-1 pr-3 text-right">Ganadas</th>
                <th className="py-1 pr-3 text-right">Perdidas</th>
                <th className="py-1 pr-3 text-right">Devueltas</th>
                <th className="py-1 pr-3 text-right">Pendientes</th>
                <th className="py-1 pr-3 text-right">No apostar</th>
                <th className="py-1 pr-3 text-right">Unidades</th>
                <th className="py-1 text-right">ROI</th>
              </tr>
            </thead>
            <tbody className="tabular-nums text-white">
              {rows.map((r) => (
                <tr key={r.market_key} className="border-t border-edge">
                  <td className="py-1 pr-3">
                    {sportLabel(r.sport)} · {marketLabel(r.market_key)}
                  </td>
                  <td className="py-1 pr-3 text-right">{r.recommended}</td>
                  <td className="py-1 pr-3 text-right">{r.won}</td>
                  <td className="py-1 pr-3 text-right">{r.lost}</td>
                  <td className="py-1 pr-3 text-right">{r.void}</td>
                  <td className="py-1 pr-3 text-right">{r.pending}</td>
                  <td className="py-1 pr-3 text-right">{r.no_bet}</td>
                  <td className="py-1 pr-3 text-right">{r.profit_units.toFixed(2).replace(".", ",")}</td>
                  <td className="py-1 text-right">{r.roi === null ? "—" : formatPercent(r.roi)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
}

// ---------- Recomendaciones una por una ----------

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

function RecommendationsPanel() {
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
        if (vigente) setError(message(e, "No se pudo cargar la lista"));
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
        <label className="text-sm">
          <span className="mb-1.5 block font-bold text-white">Modo</span>
          <select className={SELECT} value={mode} onChange={(e) => setMode(e.target.value as "daily" | "live")}>
            <option value="daily">Recomendación del día</option>
            <option value="live">En vivo</option>
          </select>
        </label>
        <label className="text-sm">
          <span className="mb-1.5 block font-bold text-white">Deporte</span>
          <select className={SELECT} value={sport} onChange={(e) => setSport(e.target.value as Sport | "")}>
            <option value="">Todos</option>
            {SPORTS.map((s) => (
              <option key={s.value} value={s.value}>
                {s.label}
              </option>
            ))}
          </select>
        </label>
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
