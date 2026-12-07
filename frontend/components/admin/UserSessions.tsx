"use client";

/**
 * Las mesas de una cuenta, en el detalle de `/admin/usuarios` (2026-12-07).
 *
 * Nació de un caso de soporte: dos usuarios veían siempre "No apostar" y para
 * saber por qué hubo que consultar la base a mano (abrían mesas nuevas solo con
 * la carga inicial y repetían la misma lista). Aquí se ven, por mesa, cuántos
 * números tiene, cuántas veces el motor recomendó o dijo "No apostar" y, al
 * abrirla, cada número con lo que respondió el motor después de él.
 *
 * Es del admin: "acierto" y "fallo" se usan tal cual, y nada de esto lo ve el
 * cliente. Es de solo lectura.
 */

import { useCallback, useEffect, useState } from "react";

import { Badge, ErrorBox } from "@/components/ui";
import { ApiError, adminApi } from "@/lib/api-client";
import { formatDateTime } from "@/lib/admin";
import { useSession } from "@/lib/session";
import type {
  AdminSessionDetailResponse,
  AdminSessionListResponse,
  AdminSessionSummary,
  AdminSpinRow,
} from "@/lib/types/admin";

const STATUS_LABEL: Record<string, string> = {
  active: "Abierta",
  closed: "Cerrada",
  abandoned: "Abandonada",
};

const BAND_LABEL: Record<string, string> = {
  none: "sin señal",
  weak: "débil",
  medium: "media",
  strong: "fuerte",
};

const OUTCOME_LABEL: Record<string, string> = {
  PENDING: "pendiente",
  HIT: "acierto",
  MISS: "fallo",
};

function messageOf(err: unknown): string {
  return err instanceof ApiError ? err.message : "No se pudo completar la solicitud";
}

function score(value: number): string {
  return value.toFixed(1);
}

export function UserSessions({ userId }: { userId: string }) {
  const { withToken } = useSession();
  const [list, setList] = useState<AdminSessionListResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [openId, setOpenId] = useState<string | null>(null);

  const load = useCallback(async () => {
    setList(await withToken((t) => adminApi.listUserSessions(t, userId)));
  }, [withToken, userId]);

  useEffect(() => {
    load().catch((e) => setError(messageOf(e)));
  }, [load]);

  return (
    <section data-testid="mesas-de-la-cuenta">
      <h3 className="text-sm font-bold text-white">Mesas</h3>
      {error ? (
        <div className="mt-2">
          <ErrorBox message={error} />
        </div>
      ) : !list ? null : list.items.length === 0 ? (
        <p className="mt-2 text-sm text-muted">Esta cuenta no ha abierto ninguna mesa.</p>
      ) : (
        <>
          <ul className="mt-2 divide-y divide-edge">
            {list.items.map((m) => (
              <li key={m.id} className="py-1">
                <SessionRow
                  session={m}
                  open={openId === m.id}
                  onToggle={() => setOpenId(openId === m.id ? null : m.id)}
                />
                {openId === m.id ? <SessionDetail sessionId={m.id} /> : null}
              </li>
            ))}
          </ul>
          <p className="mt-2 text-xs text-muted">
            {list.total > list.items.length
              ? `Se muestran las ${list.items.length} más recientes de ${list.total}. `
              : ""}
            Toca una mesa para ver cada número con lo que respondió el motor después de él.
          </p>
        </>
      )}
    </section>
  );
}

function SessionRow({
  session: m,
  open,
  onToggle,
}: {
  session: AdminSessionSummary;
  open: boolean;
  onToggle: () => void;
}) {
  return (
    <button
      type="button"
      onClick={onToggle}
      aria-expanded={open}
      className="w-full rounded-md px-1 py-1.5 text-left text-sm hover:bg-white/5"
    >
      <span className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1">
        <span className="text-white">
          <span className="font-bold">{formatDateTime(m.started_at)}</span>
          {" · "}
          {m.variant_name}
          {m.name ? ` · ${m.name}` : ""}
        </span>
        <span className="flex flex-wrap gap-1.5">
          {m.repeated_initial_batch ? <Badge>Misma carga inicial que otra mesa</Badge> : null}
          <Badge tone={m.status === "active" ? "ok" : "off"}>
            {STATUS_LABEL[m.status] ?? m.status}
          </Badge>
        </span>
      </span>
      <span className="mt-0.5 block text-xs text-muted">
        {m.spins_count} {m.spins_count === 1 ? "número" : "números"} (carga inicial:{" "}
        {m.initial_batch_count})
        {" · "}Recomendó {m.recommendations}
        {" · "}No apostar {m.no_bets}
        {" · "}Score máx. {m.max_signal_score === null ? "—" : score(m.max_signal_score)}
        {m.last_spin_at ? ` · último número ${formatDateTime(m.last_spin_at)}` : ""}
      </span>
    </button>
  );
}

function SessionDetail({ sessionId }: { sessionId: string }) {
  const { withToken } = useSession();
  const [detail, setDetail] = useState<AdminSessionDetailResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    withToken((t) => adminApi.getSession(t, sessionId))
      .then(setDetail)
      .catch((e) => setError(messageOf(e)));
  }, [withToken, sessionId]);

  if (error) {
    return (
      <div className="mt-2">
        <ErrorBox message={error} />
      </div>
    );
  }
  if (!detail) return <p className="mt-2 px-1 text-xs text-muted">Cargando la mesa…</p>;

  return (
    <div className="mt-2 rounded-lg border border-edge p-3">
      <p className="text-xs text-muted">
        Umbrales de la variante: débil {score(detail.weak_threshold)} · medio{" "}
        {score(detail.recommendation_threshold)}
      </p>
      {detail.spins.length === 0 ? (
        <p className="mt-2 text-sm text-muted">Esta mesa no tiene ningún número.</p>
      ) : (
        <ol className="mt-2 max-h-96 space-y-1 overflow-y-auto text-sm">
          {detail.spins.map((s) => (
            <SpinLine key={s.spin_index} spin={s} />
          ))}
        </ol>
      )}
    </div>
  );
}

function SpinLine({ spin: s }: { spin: AdminSpinRow }) {
  const r = s.recommendation;
  return (
    <li
      data-testid="numero-de-mesa"
      className="flex flex-wrap items-baseline gap-x-3 gap-y-0.5 border-b border-edge/50 pb-1"
    >
      <span className="w-8 text-right text-xs text-muted">{s.spin_index}</span>
      <span className="w-8 font-bold text-white">{s.result_value}</span>
      <span className="text-xs text-muted">
        {formatDateTime(s.created_at)}
        {s.source === "initial_batch" ? " · carga inicial" : ""}
      </span>
      <span className="text-xs text-white">
        {r === null
          ? ""
          : r.decision === "RECOMMEND"
            ? `Recomendó ${r.option_label} · ${score(r.signal_score)} (${BAND_LABEL[r.signal_band] ?? r.signal_band}) · ${OUTCOME_LABEL[r.outcome] ?? r.outcome}`
            : `No apostar · ${score(r.signal_score)}`}
      </span>
    </li>
  );
}
