"use client";

/**
 * La mesa dejó de aceptar apuestas (decidido el 2026-09-24): el servidor devuelve
 * `stop_reason` porque la banca ya no cubre la apuesta base, o porque se alcanzó
 * el límite de pérdida.
 *
 * La recomendación sigue (decidido el 2026-12-24): `StopNotice` va dentro de su
 * tarjeta, en lugar de los montos, y `StopCard` ocupa el lugar de las apuestas del
 * giro, con el resumen de la banca y las dos salidas. La sesión no se cierra sola, a propósito: una sesión cerrada no
 * deja deshacer su último número, y si fue un error de ingreso el usuario
 * quedaría sin arreglo. Por eso la tarjeta recuerda "Deshacer último".
 */

import Link from "next/link";

import { Button, Card } from "@/components/ui";
import type { SessionResponse } from "@/lib/types/sessions";

const CURRENCY = new Intl.NumberFormat("es-CO", {
  style: "currency",
  currency: "COP",
  maximumFractionDigits: 0,
});

/** Por qué parar, dentro de la tarjeta de recomendación. */
export function StopNotice({ session }: { session: SessionResponse }) {
  const sinBanca = session.stop_reason === "bankroll_exhausted";
  return (
    <div
      role="status"
      className="mt-4 rounded-lg border border-table-red/50 bg-table-red/10 px-3.5 py-3"
    >
      <p className="text-lg font-bold leading-tight text-white">
        {sinBanca ? "BANCA AGOTADA" : "LÍMITE DE PÉRDIDA ALCANZADO"}
      </p>
      <p className="mt-1 text-sm leading-relaxed text-white">
        {sinBanca ? (
          <>
            Tu banca ({CURRENCY.format(session.bankroll_current)}) ya no cubre la
            apuesta base de {CURRENCY.format(session.base_bet)}.
          </>
        ) : (
          <>
            Llevas {CURRENCY.format(session.bankroll_start - session.bankroll_current)}{" "}
            perdidos: alcanzaste el límite de {CURRENCY.format(session.loss_limit ?? 0)}{" "}
            que fijaste en esta mesa.
          </>
        )}{" "}
        Lo recomendable es <span className="font-bold">dejar de apostar</span>.
      </p>
    </div>
  );
}

export function StopCard({
  session,
  busy,
  onClose,
}: {
  session: SessionResponse;
  busy: boolean;
  onClose: () => void;
}) {
  const resultado = session.bankroll_current - session.bankroll_start;

  return (
    <Card className="border-table-red/40">
      <span className="inline-block rounded-full border border-table-red/50 bg-table-red/10 px-2.5 py-0.5 text-xs font-bold uppercase tracking-wider text-table-red">
        Dejar de apostar
      </span>
      <h2 className="mt-2 text-xl font-bold leading-tight text-white">
        Esta mesa ya no acepta apuestas
      </h2>
      <p className="mt-2 text-sm leading-relaxed text-muted">
        Puedes seguir anotando números y viendo la recomendación. Reponer la banca o
        subir el límite para recuperar lo perdido no cambia la ventaja de la casa.
      </p>

      <dl className="mt-4 grid grid-cols-3 gap-2 rounded-lg border border-edge bg-ink-sunken px-3.5 py-3 text-center">
        <div>
          <dt className="text-xs text-muted">Banca inicial</dt>
          <dd className="text-sm font-bold tabular-nums text-white">
            {CURRENCY.format(session.bankroll_start)}
          </dd>
        </div>
        <div>
          <dt className="text-xs text-muted">Banca actual</dt>
          <dd className="text-sm font-bold tabular-nums text-white">
            {CURRENCY.format(session.bankroll_current)}
          </dd>
        </div>
        <div>
          <dt className="text-xs text-muted">Resultado</dt>
          <dd
            className={`text-sm font-bold tabular-nums ${resultado < 0 ? "text-table-red" : "text-white"}`}
          >
            {resultado < 0 ? "−" : "+"}
            {CURRENCY.format(Math.abs(resultado))}
          </dd>
        </div>
      </dl>

      <div className="mt-4 flex flex-wrap gap-2">
        <Button disabled={busy} onClick={onClose}>
          Cerrar mesa
        </Button>
        <Link
          href={`/juegos/${session.game_slug}#abrir-mesa`}
          className="rounded-lg border border-edge bg-ink-sunken px-4 py-2.5 text-sm font-bold text-white transition-colors hover:border-gold/50"
        >
          Abrir una mesa nueva
        </Link>
      </div>

      <p className="mt-4 border-t border-edge pt-3 text-xs leading-relaxed text-muted">
        ¿Un número quedó mal ingresado? Usa{" "}
        <span className="font-bold text-white">Deshacer último</span> en la mesa: si
        la banca vuelve a cubrir la apuesta base, la mesa sigue como antes.
      </p>
    </Card>
  );
}
