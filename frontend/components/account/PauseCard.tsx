"use client";

/**
 * Pausar mi cuenta (requerimientos del cliente para deportes, "mecanismos de
 * pausa"; pedido por el usuario el 2026-12-18).
 *
 * La cuenta elige un plazo y lo confirma en la misma tarjeta (sin ventanas del
 * navegador). Hasta esa fecha no entra a ningún juego: lo decide el servidor
 * (`core/access.has_access`, motivo `paused`). La pausa solo se alarga y la
 * cuenta no la puede levantar; un administrador sí, con motivo. No toca la
 * suscripción, y la pantalla lo dice antes de confirmar.
 */

import { useState } from "react";

import { SuccessBox } from "@/components/AuthShell";
import { Button, Card, CardHeader, ErrorBox } from "@/components/ui";
import { ApiError, authApi } from "@/lib/api-client";
import { PAUSE_OPTIONS, formatPauseEnd, isPaused } from "@/lib/pause";
import { useSession } from "@/lib/session";

type Days = (typeof PAUSE_OPTIONS)[number]["days"];

export function PauseCard() {
  const { user, withToken, updateUser } = useSession();
  const [days, setDays] = useState<Days | null>(null);
  const [confirming, setConfirming] = useState(false);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState(false);

  const paused = isPaused(user?.paused_until);
  const elegido = PAUSE_OPTIONS.find((o) => o.days === days) ?? null;

  async function confirmar() {
    if (days === null) return;
    setPending(true);
    setError(null);
    try {
      const next = await withToken((t) => authApi.pause(t, { days }));
      updateUser(next);
      setDone(true);
      setConfirming(false);
      setDays(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "No se pudo pedir la pausa");
    } finally {
      setPending(false);
    }
  }

  return (
    <Card>
      <CardHeader
        title="Pausar mi cuenta"
        subtitle="Si quieres tomar distancia, puedes pedir que la cuenta no entre a ningún juego durante un tiempo: ni a la ruleta ni a deportes."
      />
      <ul className="mb-4 list-disc space-y-1 pl-5 text-sm leading-relaxed text-muted">
        <li>Durante la pausa no puedes abrir mesas, ver recomendaciones ni registrar apuestas.</li>
        <li>No se puede acortar ni cancelar desde aquí. Solo se puede alargar.</li>
        <li>
          Tu suscripción no se detiene: el período pagado sigue corriendo y, si se renueva sola, se
          sigue cobrando. Si no quieres el cobro, gestiona la renovación en Suscripción.
        </li>
        <li>Mi cuenta sigue disponible: tus datos, tus pagos y tus documentos.</li>
      </ul>

      {paused && user?.paused_until ? (
        <p className="mb-4 rounded-lg border border-edge p-3.5 text-sm text-white" role="status">
          Tu cuenta está en pausa hasta el {formatPauseEnd(user.paused_until)}.
        </p>
      ) : null}
      {done ? <SuccessBox message="Pausa registrada." /> : null}

      <fieldset className="space-y-3">
        <legend className="mb-2 text-sm font-bold text-white">
          {paused ? "Alargar la pausa por" : "Pausar por"}
        </legend>
        <div role="group" aria-label="Plazo de la pausa" className="flex flex-wrap gap-2">
          {PAUSE_OPTIONS.map((o) => (
            <button
              key={o.days}
              type="button"
              aria-pressed={o.days === days}
              onClick={() => {
                setDays(o.days);
                setConfirming(false);
                setDone(false);
                setError(null);
              }}
              className={`min-h-11 rounded-lg border px-4 py-2 text-sm font-bold transition-colors ${
                o.days === days
                  ? "border-gold bg-gold/10 text-gold"
                  : "border-edge bg-ink-sunken text-muted hover:border-gold/50 hover:text-white"
              }`}
            >
              {o.label}
            </button>
          ))}
        </div>
      </fieldset>

      {elegido && !confirming ? (
        <Button className="mt-4" onClick={() => setConfirming(true)}>
          Pausar {elegido.label}
        </Button>
      ) : null}
      {elegido && confirming ? (
        <div className="mt-4 space-y-3 rounded-lg border border-edge p-3.5">
          <p className="text-sm text-white">
            ¿Pausar la cuenta {elegido.label}? Desde ahora y hasta que termine no podrás usar ningún
            juego, y no lo podrás deshacer.
          </p>
          {error ? <ErrorBox message={error} /> : null}
          <div className="flex flex-wrap gap-2">
            <Button variant="danger" onClick={confirmar} disabled={pending}>
              {pending ? "Un momento…" : "Sí, pausar"}
            </Button>
            <Button variant="ghost" onClick={() => setConfirming(false)} disabled={pending}>
              Cancelar
            </Button>
          </div>
        </div>
      ) : null}
    </Card>
  );
}
