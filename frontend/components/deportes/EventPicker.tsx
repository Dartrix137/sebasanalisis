"use client";

/**
 * Buscador de partidos de los modos 2 y 3: deporte, día (de Bogotá) y liga.
 * Los partidos salen de `GET /sports/events`, solo de las ligas encendidas; el
 * calendario lo trae el proveedor, nunca el usuario.
 */

import { useEffect, useMemo, useState } from "react";

import { SportTabs } from "@/components/deportes/SportsShell";
import { Button, ErrorBox } from "@/components/ui";
import { ApiError, sportsApi } from "@/lib/api-client";
import { EVENT_STATUS_LABELS, SPORTS, TIME_NOTE, formatDay, formatTime, todayInBogota, type Sport } from "@/lib/sports";
import { useSession } from "@/lib/session";
import type { SportsEventItem, SportsEventListItem } from "@/lib/types/sports";

export function EventPicker({
  selectedId,
  onSelect,
}: {
  selectedId: string | null;
  onSelect: (event: SportsEventItem) => void;
}) {
  const { withToken } = useSession();
  const [sport, setSport] = useState<Sport>("football");
  const [day, setDay] = useState(todayInBogota());
  const [competition, setCompetition] = useState("");
  const [events, setEvents] = useState<SportsEventListItem[] | null>(null);
  // Hasta qué día carga el servidor los partidos: después, una lista vacía no es un error.
  const [lastDay, setLastDay] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!/^\d{4}-\d{2}-\d{2}$/.test(day)) return;
    let vigente = true;
    setEvents(null);
    setError(null);
    withToken((t) => sportsApi.events(t, sport, day))
      .then((r) => {
        if (!vigente) return;
        setEvents(r.events);
        setLastDay(r.last_day);
      })
      .catch((e) => {
        if (vigente) setError(e instanceof ApiError ? e.message : "No se pudieron cargar los partidos");
      });
    return () => {
      vigente = false;
    };
  }, [withToken, sport, day]);

  const competitions = useMemo(() => {
    const seen = new Map<string, string>();
    for (const e of events ?? []) seen.set(e.competition.id, e.competition.name);
    return [...seen].sort((a, b) => a[1].localeCompare(b[1], "es"));
  }, [events]);

  const visible = (events ?? []).filter((e) => !competition || e.competition.id === competition);

  return (
    <section aria-label="Elegir partido" className="space-y-4">
      <SportTabs
        label="Deporte"
        options={SPORTS}
        value={sport}
        onChange={(s) => {
          setSport(s);
          setCompetition("");
        }}
      />
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="block">
          <span className="mb-1.5 block text-sm font-bold text-white">Fecha</span>
          <input
            type="date"
            value={day}
            onChange={(e) => {
              setDay(e.target.value);
              setCompetition("");
            }}
            className="min-h-12 w-full rounded-lg border border-edge bg-ink-sunken px-3.5 py-2.5 text-base text-white outline-none focus:border-gold/60 sm:text-sm"
          />
        </label>
        <label className="block">
          <span className="mb-1.5 block text-sm font-bold text-white">Liga</span>
          <select
            value={competition}
            onChange={(e) => setCompetition(e.target.value)}
            className="min-h-12 w-full rounded-lg border border-edge bg-ink-sunken px-3.5 py-2.5 text-base text-white outline-none focus:border-gold/60 sm:text-sm"
          >
            <option value="">Todas</option>
            {competitions.map(([id, name]) => (
              <option key={id} value={id}>
                {name}
              </option>
            ))}
          </select>
        </label>
      </div>

      <p className="text-xs text-muted">
        {lastDay ? `Hay calendario hasta el ${formatDay(lastDay)}. ` : ""}
        {TIME_NOTE}
      </p>
      {error ? <ErrorBox message={error} /> : null}
      {events === null && !error ? <p className="text-sm text-muted">Cargando partidos…</p> : null}
      {events !== null && visible.length === 0 ? (
        lastDay && day > lastDay ? (
          <div className="space-y-3">
            <p className="text-sm text-muted">
              <span className="block font-bold text-white">
                Los partidos de esa fecha todavía no se han cargado
              </span>
              Se van cargando a medida que se acerca el día. Por ahora puedes ver hasta el {formatDay(lastDay)}.
            </p>
            <Button type="button" variant="ghost" onClick={() => setDay(todayInBogota())}>
              Ver los de hoy
            </Button>
          </div>
        ) : (
          <p className="text-sm text-muted">No hay partidos de las ligas disponibles ese día.</p>
        )
      ) : null}
      {visible.length > 0 ? (
        <ul className="grid gap-2 sm:grid-cols-2">
          {visible.map((e) => (
            <li key={e.id}>
              <button
                type="button"
                aria-pressed={e.id === selectedId}
                aria-label={`${e.home} vs. ${e.away}`}
                onClick={() => onSelect(e)}
                className={`w-full rounded-lg border px-3.5 py-3 text-left transition-colors ${
                  e.id === selectedId
                    ? "border-gold bg-gold/10"
                    : "border-edge bg-ink-sunken hover:border-gold/50"
                }`}
              >
                <span className="block text-sm font-bold text-white">
                  {e.home} vs. {e.away}
                </span>
                <span className="mt-0.5 block text-xs text-muted">
                  {formatTime(e.starts_at)} · {e.competition.name}
                  {EVENT_STATUS_LABELS[e.status] ? ` · ${EVENT_STATUS_LABELS[e.status]}` : ""}
                </span>
                {e.data_status && e.data_status !== "ready" ? (
                  <span className="mt-0.5 block text-xs text-gold">
                    {e.data_status === "stale_odds"
                      ? "Pendiente de análisis: cuotas vencidas"
                      : "Pendiente de análisis: sin cuotas"}
                  </span>
                ) : null}
              </button>
            </li>
          ))}
        </ul>
      ) : null}
    </section>
  );
}
