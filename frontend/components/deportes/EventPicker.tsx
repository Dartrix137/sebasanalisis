"use client";

/**
 * Buscador de partidos de los modos 2 y 3: deporte, equipo, día (de Bogotá) y
 * liga. Con un equipo escrito se busca en todo el calendario cargado, no solo en
 * el día. Al elegir un partido la lista se pliega (`collapse`) y la pantalla baja
 * al resultado; "Cambiar partido" la abre con los mismos filtros.
 * Los partidos salen de `GET /sports/events`, solo de las ligas encendidas y sin los
 * terminados. El calendario lo trae el proveedor, nunca el usuario.
 *
 * Con `allowLive` se elige "Prepartido" o "En vivo". En vivo están los de fútbol que van
 * en juego y se pueden analizar, con su minuto y su marcador, sin mirar el día; la lista
 * se vuelve a leer sola. Una combinada es solo de partidos sin empezar: no lo lleva.
 */

import { useEffect, useMemo, useRef, useState } from "react";

import { EventCrests } from "@/components/deportes/Crest";
import { ModalityTabs, Notice, modalityNotice, useModalities, type Modality } from "@/components/deportes/Modality";
import { SportTabs } from "@/components/deportes/SportsShell";
import { Button, ErrorBox, Field } from "@/components/ui";
import { ApiError, sportsApi } from "@/lib/api-client";
import {
  SPORTS,
  TIME_NOTE,
  formatDateTime,
  formatDay,
  formatTime,
  livePhaseLabel,
  todayInBogota,
  type Sport,
} from "@/lib/sports";
import { useSession } from "@/lib/session";
import type { SportsEventItem, SportsEventListItem } from "@/lib/types/sports";

/** Desde cuántas letras se busca un equipo, y cuánto se espera a que termine de escribir. */
const MIN_TEAM = 2;
const TYPING_MS = 350;
/** Cada cuánto se vuelve a leer la lista de los que van en juego. */
const LIVE_LIST_MS = 30_000;

export function EventPicker({
  selected,
  onSelect,
  collapse = false,
  allowLive = false,
}: {
  selected: SportsEventItem | null;
  onSelect: (event: SportsEventItem) => void;
  /** Con un partido elegido, deja solo su nombre y "Cambiar partido". */
  collapse?: boolean;
  /** Deja elegir los partidos en juego. */
  allowLive?: boolean;
}) {
  const { withToken } = useSession();
  const modalities = useModalities();
  const [modality, setModality] = useState<Modality>("prematch");
  const live = modality === "live";
  const [sport, setSport] = useState<Sport>("football");
  const [day, setDay] = useState(todayInBogota());
  const [competition, setCompetition] = useState("");
  const [team, setTeam] = useState("");
  /** Lo que ya se busca: el texto, cuando el usuario deja de escribir. */
  const [query, setQuery] = useState("");
  const [changing, setChanging] = useState(false);
  const chosenRef = useRef<HTMLDivElement>(null);
  const plegado = collapse && selected !== null && !changing;
  const [events, setEvents] = useState<SportsEventListItem[] | null>(null);
  // Hasta qué día carga el servidor los partidos: después, una lista vacía no es un error.
  const [lastDay, setLastDay] = useState<string | null>(null);
  const [readAt, setReadAt] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const notice = modalityNotice(modalities, sport, modality);

  useEffect(() => {
    const text = team.trim();
    const timer = setTimeout(() => setQuery(text.length >= MIN_TEAM ? text : ""), TYPING_MS);
    return () => clearTimeout(timer);
  }, [team]);

  // Al elegir, el resultado queda a la vista y el foco no se pierde con la lista.
  useEffect(() => {
    if (!plegado) return;
    chosenRef.current?.focus({ preventScroll: true });
    chosenRef.current?.scrollIntoView({ block: "start" });
  }, [plegado, selected?.id]);

  useEffect(() => {
    if (plegado || (!live && !query && !/^\d{4}-\d{2}-\d{2}$/.test(day))) return;
    let vigente = true;
    setEvents(null);
    setError(null);
    function cargar() {
      if (document.hidden) return;
      withToken((t) => {
        if (live) return sportsApi.liveEvents(t, sport, query);
        return query ? sportsApi.eventsByTeam(t, sport, query) : sportsApi.events(t, sport, day);
      })
        .then((r) => {
          if (!vigente) return;
          setEvents(r.events);
          setLastDay(r.last_day);
          setReadAt(r.live_read_at);
          setError(null);
        })
        .catch((e) => {
          if (!vigente) return;
          // En vivo, una lista que no se pudo releer ya no vale.
          if (live) setEvents(null);
          setError(e instanceof ApiError ? e.message : "No se pudieron cargar los partidos");
        });
    }
    cargar();
    if (!live) {
      return () => {
        vigente = false;
      };
    }
    const timer = setInterval(cargar, LIVE_LIST_MS);
    document.addEventListener("visibilitychange", cargar);
    return () => {
      vigente = false;
      clearInterval(timer);
      document.removeEventListener("visibilitychange", cargar);
    };
  }, [withToken, sport, day, query, live, plegado]);

  const competitions = useMemo(() => {
    const seen = new Map<string, string>();
    for (const e of events ?? []) seen.set(e.competition.id, e.competition.name);
    return [...seen].sort((a, b) => a[1].localeCompare(b[1], "es"));
  }, [events]);

  const visible = (events ?? []).filter((e) => !competition || e.competition.id === competition);

  if (plegado) {
    return (
      <div
        ref={chosenRef}
        tabIndex={-1}
        role="group"
        aria-label="Partido elegido"
        className="flex scroll-mt-4 flex-wrap items-center justify-between gap-3 rounded-lg border border-gold/50 bg-ink-sunken px-3.5 py-3 outline-none"
      >
        <span className="flex min-w-0 items-center gap-3">
          <EventCrests event={selected} />
          <span className="min-w-0">
            <span className="block text-sm font-bold text-white">
              {selected.home} vs. {selected.away}
            </span>
            <span className="mt-0.5 block text-xs text-muted">
              {formatDateTime(selected.starts_at)} · {selected.competition.name}
            </span>
          </span>
        </span>
        <Button type="button" variant="ghost" onClick={() => setChanging(true)}>
          Cambiar partido
        </Button>
      </div>
    );
  }

  return (
    <section aria-label="Elegir partido" className="space-y-4">
      {allowLive ? (
        <ModalityTabs
          value={modality}
          onChange={(m) => {
            setModality(m);
            setCompetition("");
          }}
        />
      ) : null}
      <SportTabs
        label="Deporte"
        options={SPORTS}
        value={sport}
        onChange={(s) => {
          setSport(s);
          setCompetition("");
        }}
      />
      <Field
        label={sport === "tennis" ? "Buscar por jugador" : "Buscar por equipo"}
        type="search"
        value={team}
        maxLength={60}
        autoComplete="off"
        onChange={(e) => {
          setTeam(e.target.value);
          setCompetition("");
        }}
        hint={live ? "Entre los partidos en juego." : "Busca en todos los días cargados. Déjalo vacío para ver un día."}
      />
      <div className="grid gap-3 sm:grid-cols-2">
        {live ? null : (
          <label className="block">
            <span className="mb-1.5 block text-sm font-bold text-white">Fecha</span>
            <input
              type="date"
              value={day}
              min={todayInBogota()}
              disabled={query !== ""}
              onChange={(e) => {
                setDay(e.target.value);
                setCompetition("");
              }}
              className="min-h-12 w-full rounded-lg border border-edge bg-ink-sunken px-3.5 py-2.5 text-base text-white outline-none focus:border-gold/60 disabled:opacity-50 sm:text-sm"
            />
          </label>
        )}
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

      {live ? (
        readAt ? (
          <p className="text-xs text-muted">Datos leídos a las {formatTime(readAt)} (hora de Colombia).</p>
        ) : null
      ) : (
        <p className="text-xs text-muted">
          {lastDay ? `Hay calendario hasta el ${formatDay(lastDay)}. ` : ""}
          {TIME_NOTE}
        </p>
      )}
      {error ? <ErrorBox message={error} /> : null}
      {events === null && !error ? <p className="text-sm text-muted">Cargando partidos…</p> : null}
      {events !== null && visible.length === 0 ? (
        notice ? (
          <Notice {...notice} />
        ) : live ? (
          <p className="text-sm text-muted">
            {readAt === null
              ? "Sin datos en vivo recientes. Esta lista se actualiza sola."
              : query
                ? `No hay partidos de “${query}” en juego que se puedan analizar.`
                : "Ahora no hay partidos en juego que se puedan analizar. Esta lista se actualiza sola."}
          </p>
        ) : query ? (
          <p className="text-sm text-muted">
            No hay partidos de “{query}” en las ligas disponibles{lastDay ? ` hasta el ${formatDay(lastDay)}` : ""}.
          </p>
        ) : lastDay && day > lastDay ? (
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
          <p className="text-sm text-muted">No quedan partidos por jugar ese día en las ligas disponibles.</p>
        )
      ) : null}
      {visible.length > 0 ? (
        <ul className="grid gap-2 sm:grid-cols-2">
          {visible.map((e) => (
            <li key={e.id}>
              <button
                type="button"
                aria-pressed={e.id === selected?.id}
                aria-label={`${e.home} vs. ${e.away}`}
                onClick={() => {
                  setChanging(false);
                  onSelect(e);
                }}
                className={`flex w-full items-center gap-3 rounded-lg border px-3.5 py-3 text-left transition-colors ${
                  e.id === selected?.id
                    ? "border-gold bg-gold/10"
                    : "border-edge bg-ink-sunken hover:border-gold/50"
                }`}
              >
                <EventCrests event={e} />
                <span className="min-w-0">
                  <span className="block text-sm font-bold text-white">
                    {e.home} vs. {e.away}
                  </span>
                  <span className="mt-0.5 block text-xs text-muted">
                    {e.live
                      ? `${e.live.phase ? livePhaseLabel(e.live.phase, e.live.minute) : "En juego"} · ${e.live.home_goals} - ${e.live.away_goals}`
                      : query
                        ? formatDateTime(e.starts_at)
                        : formatTime(e.starts_at)}{" "}
                    · {e.competition.name}
                  </span>
                  {e.live?.status === "suspended" ? (
                    <span className="mt-0.5 block text-xs text-gold">Apuestas suspendidas</span>
                  ) : null}
                  {e.data_status && e.data_status !== "ready" ? (
                    <span className="mt-0.5 block text-xs text-gold">
                      {e.data_status === "stale_odds"
                        ? "Pendiente de análisis: cuotas vencidas"
                        : "Pendiente de cuotas"}
                    </span>
                  ) : null}
                </span>
              </button>
            </li>
          ))}
        </ul>
      ) : null}
      {collapse && selected ? (
        <Button type="button" variant="ghost" onClick={() => setChanging(false)}>
          Volver a {selected.home} vs. {selected.away}
        </Button>
      ) : null}
    </section>
  );
}
