/** La pausa que pide la propia cuenta (`POST /auth/me/pause`). */

/** Los plazos que ofrece la pantalla; el servidor acepta solo estos. */
export const PAUSE_OPTIONS: { days: 1 | 7 | 30 | 90; label: string }[] = [
  { days: 1, label: "24 horas" },
  { days: 7, label: "7 días" },
  { days: 30, label: "30 días" },
  { days: 90, label: "90 días" },
];

/** El fin de la pausa, con la hora de Colombia: "25 de diciembre de 2026, 3:40 p. m.". */
export function formatPauseEnd(iso: string): string {
  return `${new Date(iso).toLocaleString("es-CO", {
    timeZone: "America/Bogota",
    day: "numeric",
    month: "long",
    year: "numeric",
    hour: "numeric",
    minute: "2-digit",
  })} (hora de Colombia)`;
}

/** Si la pausa sigue en pie. */
export function isPaused(pausedUntil: string | null | undefined, now: number = Date.now()): boolean {
  return Boolean(pausedUntil) && new Date(pausedUntil as string).getTime() > now;
}
