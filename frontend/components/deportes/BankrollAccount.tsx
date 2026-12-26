"use client";

/**
 * Una cuenta de "Gestión de capital": la de dinero real o la simulada, que
 * nunca se mezclan (diseño del 2026-12-22). Muestra el saldo de la etapa y de
 * qué sale, y deja anotar retiros y recargas, anularlos y empezar otra etapa.
 *
 * - Un retiro o una recarga cambia el saldo, nunca el resultado de las
 *   apuestas ni lo que queda del límite de pérdida. Lo calcula el servidor.
 * - Una etapa sin apuestas ni movimientos no se cierra: el mismo botón cambia
 *   su capital inicial.
 * - El estado de parar no ofrece empezar otra etapa: recomienda parar. Los
 *   botones van aparte, siempre en el mismo sitio.
 */

import { useState, type ReactNode } from "react";

import { StopNotice } from "@/components/deportes/StopNotice";
import { Button, Card, CardHeader, ErrorBox, Field } from "@/components/ui";
import { ApiError, sportsApi } from "@/lib/api-client";
import { formatMoney, parseMoneyToCents } from "@/lib/money";
import { useSession } from "@/lib/session";
import { formatDate, formatDateTime } from "@/lib/sports";
import type { SportsBankrollResponse, SportsBankrollState } from "@/lib/types/sports";

type Accion = "withdrawal" | "deposit" | "stage";

const MOVIMIENTO = { deposit: "Recarga", withdrawal: "Retiro" } as const;

/** Los rechazos porque la etapa o el movimiento cambió desde otra pestaña. */
const CAMBIO = new Set(["stage_changed", "stage_closed", "already_voided"]);

const signed = (cents: number, currency: string) => `${cents > 0 ? "+" : ""}${formatMoney(cents, currency)}`;
const tone = (cents: number) => (cents > 0 ? "text-signal-strong" : cents < 0 ? "text-table-red" : "text-white");

export function BankrollAccount({
  state: s,
  currency,
  simulated,
  onChange,
}: {
  state: SportsBankrollState;
  currency: string;
  simulated: boolean;
  onChange: (r: SportsBankrollResponse) => void;
}) {
  const { withToken } = useSession();
  const [accion, setAccion] = useState<Accion | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  async function enviar(call: (token: string) => Promise<SportsBankrollResponse>) {
    setError(null);
    setPending(true);
    try {
      onChange(await withToken(call));
      setAccion(null);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "No se pudo guardar el cambio");
      if (e instanceof ApiError && e.code && CAMBIO.has(e.code)) {
        // Lo que hay en pantalla quedó viejo: se vuelve a leer, y el usuario decide con lo de ahora.
        setAccion(null);
        await withToken((t) => sportsApi.bankroll(t))
          .then(onChange)
          .catch(() => undefined);
      }
    } finally {
      setPending(false);
    }
  }

  function abrir(a: Accion) {
    setError(null);
    setAccion(accion === a ? null : a);
  }

  return (
    <Card>
      <div data-testid={simulated ? "cuenta-simulada" : "cuenta-real"}>
        <CardHeader
          title={simulated ? "Simulación" : "Dinero real"}
          subtitle={simulated ? "Sin dinero real, con los mismos límites y sus propias etapas." : undefined}
        />
        <p className="text-xs text-muted">Saldo actual · etapa {s.stage_number}</p>
        <p className="font-display text-3xl font-semibold tabular-nums text-white" data-testid="saldo-actual">
          {formatMoney(s.balance_cents, currency)}
        </p>
        <dl className="mb-4 mt-3 space-y-1.5 border-t border-edge pt-3 text-sm">
          <Linea label="Capital de la etapa">{formatMoney(s.initial_cents, currency)}</Linea>
          <Linea label="Resultado de apuestas" testId="resultado-etapa">
            <span className={tone(s.profit_cents)}>{signed(s.profit_cents, currency)}</span>
          </Linea>
          <Linea label="Recargas y retiros" testId="movimientos-etapa">
            {signed(s.movements_cents, currency)}
          </Linea>
          <Linea label="En juego (pendientes)">{formatMoney(s.open_exposure_cents, currency)}</Linea>
        </dl>

        {s.stop_reason ? (
          <StopNotice state={s}>
            Subir el límite, recargar o empezar otra etapa no cambia el margen de las casas.
          </StopNotice>
        ) : (
          <div className="rounded-lg border border-edge bg-ink-sunken px-3.5 py-3 text-sm">
            <dl>
              <Linea label="Tus límites permiten hasta" testId="monto-maximo">
                {formatMoney(s.max_stake_cents, currency)}
              </Linea>
            </dl>
            {s.near_loss_limit ? (
              <p className="mt-2 text-xs font-bold text-gold">Ya perdiste el 80 % de tu límite de pérdida.</p>
            ) : null}
          </div>
        )}

        <div className="mt-4 flex flex-wrap gap-2">
          <Button variant="ghost" aria-expanded={accion === "withdrawal"} onClick={() => abrir("withdrawal")}>
            Retirar
          </Button>
          <Button variant="ghost" aria-expanded={accion === "deposit"} onClick={() => abrir("deposit")}>
            Recargar
          </Button>
          <Button variant="ghost" aria-expanded={accion === "stage"} onClick={() => abrir("stage")}>
            {s.stage_unused ? "Cambiar el capital inicial" : "Empezar una etapa nueva"}
          </Button>
        </div>

        {accion === "stage" ? (
          <MontoForm
            key="stage"
            label={s.stage_unused ? "Capital inicial" : "Capital de la etapa nueva"}
            action={s.stage_unused ? "Guardar" : "Cerrar esta etapa y empezar otra"}
            pending={pending}
            onCancel={() => setAccion(null)}
            onSubmit={(cents) =>
              enviar((t) =>
                sportsApi.startStage(t, {
                  simulated,
                  stage_number: s.stage_number,
                  stage_unused: s.stage_unused,
                  initial_cents: cents,
                }),
              )
            }
          >
            {s.stage_unused ? null : (
              <p className="text-sm text-muted">
                La etapa actual se cierra y queda guardada con su resultado. Empezar otra no borra ni recupera lo
                perdido, y no se puede deshacer.
                {s.open_exposure_cents > 0 ? " Tus apuestas pendientes pasan a la etapa nueva." : ""}
              </p>
            )}
          </MontoForm>
        ) : accion ? (
          <MontoForm
            key={accion}
            label={accion === "deposit" ? "Monto de la recarga" : "Monto del retiro"}
            action={accion === "deposit" ? "Anotar la recarga" : "Anotar el retiro"}
            pending={pending}
            onCancel={() => setAccion(null)}
            onSubmit={(cents) =>
              enviar((t) => sportsApi.addMovement(t, { simulated, kind: accion, amount_cents: cents }))
            }
          >
            <p className="text-sm text-muted">
              Solo lo anotas aquí: Sebasanálisis no mueve dinero. No cuenta como ganancia ni como pérdida.
            </p>
          </MontoForm>
        ) : null}
        {error ? (
          <div className="mt-3">
            <ErrorBox message={error} />
          </div>
        ) : null}

        {s.movements.length > 0 ? (
          <section className="mt-5">
            <h3 className="text-sm font-bold text-white">Movimientos de esta etapa</h3>
            <ul className="mt-2 divide-y divide-edge" data-testid="movimientos">
              {s.movements.map((m) => (
                <li key={m.id} className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm">
                  <span className={m.voided_at ? "text-muted line-through" : "text-white"}>
                    {MOVIMIENTO[m.kind]} · {formatMoney(m.amount_cents, currency)}
                  </span>
                  <span className="flex items-center gap-3 text-xs text-muted">
                    {formatDateTime(m.created_at)}
                    {m.voided_at ? (
                      <span>Anulado</span>
                    ) : (
                      <button
                        type="button"
                        disabled={pending}
                        aria-label={`Anular: ${MOVIMIENTO[m.kind]} de ${formatMoney(m.amount_cents, currency)}`}
                        onClick={() => enviar((t) => sportsApi.voidMovement(t, m.id))}
                        className="min-h-11 font-bold text-gold hover:text-gold-soft disabled:opacity-60"
                      >
                        Anular
                      </button>
                    )}
                  </span>
                </li>
              ))}
            </ul>
          </section>
        ) : null}

        {s.previous_stages.length > 0 ? (
          <section className="mt-5">
            <h3 className="text-sm font-bold text-white">Etapas anteriores</h3>
            <ul className="mt-2 divide-y divide-edge" data-testid="etapas-anteriores">
              {s.previous_stages.map((e) => (
                <li key={e.number} className="py-2 text-sm">
                  <p className="text-xs text-muted">
                    Etapa {e.number} · {formatDate(e.started_at)} – {formatDate(e.closed_at)}
                  </p>
                  <p className="flex flex-wrap justify-between gap-x-3 tabular-nums text-white">
                    <span>
                      {formatMoney(e.initial_cents, currency)} → {formatMoney(e.final_cents, currency)}
                    </span>
                    <span className={`font-bold ${tone(e.profit_cents)}`}>{signed(e.profit_cents, currency)}</span>
                  </p>
                  {e.movements_cents !== 0 ? (
                    <p className="text-xs text-muted">
                      Recargas y retiros: {signed(e.movements_cents, currency)}
                    </p>
                  ) : null}
                </li>
              ))}
            </ul>
            <p className="mt-2 border-t border-edge pt-2 text-sm text-muted" data-testid="resultado-todas">
              Resultado de todas tus etapas:{" "}
              <span className={`font-bold tabular-nums ${tone(s.all_stages_profit_cents)}`}>
                {signed(s.all_stages_profit_cents, currency)}
              </span>
            </p>
          </section>
        ) : null}
      </div>
    </Card>
  );
}

function Linea({ label, testId, children }: { label: string; testId?: string; children: ReactNode }) {
  return (
    <div className="flex flex-wrap justify-between gap-x-3">
      <dt className="text-muted">{label}</dt>
      <dd className="font-bold tabular-nums text-white" data-testid={testId}>
        {children}
      </dd>
    </div>
  );
}

function MontoForm({
  label,
  action,
  pending,
  onSubmit,
  onCancel,
  children,
}: {
  label: string;
  action: string;
  pending: boolean;
  onSubmit: (cents: number) => void;
  onCancel: () => void;
  children?: ReactNode;
}) {
  const [text, setText] = useState("");
  const [invalid, setInvalid] = useState(false);

  return (
    <form
      className="mt-3 space-y-3 rounded-lg border border-edge bg-ink-sunken p-3.5"
      onSubmit={(e) => {
        e.preventDefault();
        const cents = parseMoneyToCents(text);
        setInvalid(cents === null);
        if (cents !== null) onSubmit(cents);
      }}
    >
      {children}
      <Field
        label={label}
        inputMode="decimal"
        value={text}
        onChange={(e) => {
          setText(e.target.value);
          setInvalid(false);
        }}
        error={invalid ? "Escribe un monto mayor que cero, sin puntos de miles." : undefined}
      />
      <div className="flex flex-wrap gap-2">
        <Button type="submit" disabled={pending}>
          {pending ? "Guardando…" : action}
        </Button>
        <Button variant="ghost" type="button" disabled={pending} onClick={onCancel}>
          Cancelar
        </Button>
      </div>
    </form>
  );
}
