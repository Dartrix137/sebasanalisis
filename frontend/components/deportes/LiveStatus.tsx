"use client";

/**
 * Cómo va un partido de fútbol en juego: minuto, marcador y hace cuántos
 * segundos se leyó (2026-12-14). La edad la cuenta también la pantalla, para
 * que un dato que dejó de actualizarse se retire aunque la API no responda.
 */

import { useEffect, useState } from "react";

import { livePhaseLabel } from "@/lib/sports";
import type { SportsEventItem, SportsLiveStatus } from "@/lib/types/sports";

/** Los segundos que tiene la lectura, contando los que pasaron desde que llegó la respuesta. */
export function useLiveAge(live: SportsLiveStatus | null, receivedAt: number): number | null {
  const [now, setNow] = useState(() => Date.now());
  const active = live !== null && live.age_seconds !== null;
  useEffect(() => {
    if (!active) return;
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [active]);
  if (!live || live.age_seconds === null) return null;
  return live.age_seconds + Math.max(0, Math.floor((now - receivedAt) / 1000));
}

export function LiveStatus({
  event,
  live,
  age,
}: {
  event: SportsEventItem;
  live: SportsLiveStatus;
  age: number | null;
}) {
  return (
    <div
      data-testid="partido-en-vivo"
      className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1 rounded-lg border border-edge bg-ink-sunken px-3.5 py-2.5 text-sm text-white"
    >
      <span className="rounded-full border border-gold/60 bg-gold/10 px-2.5 py-0.5 text-xs font-bold uppercase tracking-wider text-gold">
        En vivo
      </span>
      {live.phase ? (
        <>
          <span className="font-bold tabular-nums">
            {event.home} {live.home_goals} - {live.away_goals} {event.away}
          </span>
          <span className="tabular-nums">{livePhaseLabel(live.phase, live.minute)}</span>
        </>
      ) : null}
      {age !== null ? <span className="text-xs tabular-nums text-muted">Leído hace {age} s</span> : null}
    </div>
  );
}
