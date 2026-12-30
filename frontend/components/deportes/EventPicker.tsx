"use client";

/**
 * Buscador de partidos de los modos 2 y 3 (revisión final del cliente, p. 8 y 10).
 *
 * - **Por equipo o jugador**: las coincidencias salen pegadas al texto, antes de la fecha
 *   y la liga, y son de todo el calendario cargado.
 * - **Por liga y fecha**: el selector trae todas las ligas disponibles (en el tenis, los
 *   torneos), también las que ese día no tienen partidos (`GET /sports/competitions`).
 *   Elegir una busca en todos los días; sin partidos se dice cuándo es el próximo.
 *
 * Al elegir un partido la búsqueda se cierra, la lista se pliega (`collapse`) y la pantalla
 * baja a él; "Cambiar partido" la abre con los mismos filtros. Los partidos salen de
 * `GET /sports/events`, solo de las ligas encendidas y sin los terminados. El calendario lo
 * trae el proveedor, nunca el usuario.
 *
 * Con `allowLive` se elige "Prepartido" o "En vivo". En vivo están los que van en juego y
 * se pueden analizar, con su minuto y su marcador, sin mirar el día; la lista se vuelve a
 * leer sola. Una combinada es solo de partidos sin empezar: no lo lleva.
 */

import { useEffect, useMemo, useRef, useState } from "react";

import { EventCrests } from "@/components/deportes/Crest";
import { ModalityTabs, Notice, modalityNotice, useModalities, type Modality } from "@/components/deportes/Modality";
import { SportTabs } from "@/components/deportes/SportsShell";
import { Button, ErrorBox, Field } from "@/components/ui";
import { ApiError, sportsApi } from "@/lib/api-client";
import {
  ODDS_STATE_LABELS,
  SPORTS,
  TIME_NOTE,
  calendarDays,
  competitionLabel,
  formatDateTime,
  formatDay,
  formatTime,
  livePhaseLabel,
  todayInBogota,
  type Sport,
} from "@/lib/sports";
import { useSession } from "@/lib/session";
import type { SportsCatalogResponse, SportsEventItem, SportsEventListItem } from "@/lib/types/sports";

/** Desde cuántas letras se busca un equipo, y cuánto se espera a que termine de escribir. */
const MIN_TEAM = 2;
const TYPING_MS = 350;
/** Cada cuánto se vuelve a leer la lista de los que van en juego. */
const LIVE_LIST_MS = 30_000;
/** El tope del servidor en una búsqueda de todos los días. */
const MAX_EVENTS = 200;

const SELECT =
  "min-h-12 w-full rounded-lg border border-edge bg-ink-sunken px-3.5 py-2.5 text-base text-white outline-none focus:border-gold/60 sm:text-sm";

/** Una liga o un torneo del selector. */
interface League {
  /** `c:<id>` de una liga, o `t:<nombre>` de un torneo. */
  value: string;
  label: string;
  next: string | null;
}

/** Las opciones del selector. Dos ligas con el mismo nombre llevan su país. */
function leaguesOf(catalog: SportsCatalogResponse | null): { tournaments: League[]; competitions: League[] } {
  const names = (catalog?.competitions ?? []).map((c) => c.name);
  const repeated = new Set(names.filter((n, i) => names.indexOf(n) !== i));
  return {
    tournaments: (catalog?.tournaments ?? []).map((t) => ({ value: `t:${t.name}`, label: t.name, next: t.next_at })),
    competitions: (catalog?.competitions ?? []).map((c) => ({
      value: `c:${c.id}`,
      label: repeated.has(c.name) && c.country ? `${c.name} (${c.country})` : c.name,
      next: c.next_at,
    })),
  };
}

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
  const [today] = useState(todayInBogota);
  /** El día; vacío, todos los del calendario. */
  const [day, setDay] = useState(today);
  const [league, setLeague] = useState("");
  const [team, setTeam] = useState("");
  /** Lo que ya se busca: el texto, cuando el usuario deja de escribir. */
  const [query, setQuery] = useState("");
  const [changing, setChanging] = useState(false);
  const chosenRef = useRef<HTMLDivElement>(null);
  const plegado = collapse && selected !== null && !changing;
  const [catalog, setCatalog] = useState<{ sport: Sport; data: SportsCatalogResponse } | null>(null);
  const [events, setEvents] = useState<SportsEventListItem[] | null>(null);
  // Hasta qué día carga el servidor los partidos.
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
    let vigente = true;
    withToken((t) => sportsApi.competitions(t, sport))
      .then((data) => {
        if (vigente) setCatalog({ sport, data });
      })
      .catch(() => {
        // Sin el catálogo se puede buscar por equipo y por día.
      });
    return () => {
      vigente = false;
    };
  }, [withToken, sport]);

  useEffect(() => {
    if (plegado) return;
    let vigente = true;
    setEvents(null);
    setError(null);
    function cargar() {
      if (document.hidden) return;
      // Con un equipo escrito no cuentan ni el día ni la liga.
      const filters = query
        ? { team: query }
        : {
            date: live ? null : day,
            all_days: !live && day === "",
            competition: league.startsWith("c:") ? league.slice(2) : null,
            tournament: league.startsWith("t:") ? league.slice(2) : null,
          };
      withToken((t) => sportsApi.events(t, { sport, ...filters, ...(live ? { modality: "live" } : {}) }))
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
  }, [withToken, sport, day, league, query, live, plegado]);

  const leagues = useMemo(() => leaguesOf(catalog?.sport === sport ? catalog.data : null), [catalog, sport]);
  const chosen = [...leagues.tournaments, ...leagues.competitions].find((l) => l.value === league) ?? null;
  const days = lastDay ? calendarDays(today, lastDay) : [today];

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
              {formatDateTime(selected.starts_at)} · {competitionLabel(selected)}
            </span>
          </span>
        </span>
        <Button type="button" variant="ghost" onClick={() => setChanging(true)}>
          Cambiar partido
        </Button>
      </div>
    );
  }

  const list = (
    <>
      {error ? <ErrorBox message={error} /> : null}
      {events === null && !error ? <p className="text-sm text-muted">Cargando partidos…</p> : null}
      {events !== null && events.length === 0 ? (
        notice ? (
          <Notice {...notice} />
        ) : (
          <Empty
            live={live}
            readAt={readAt}
            query={query}
            lastDay={lastDay}
            day={day}
            league={chosen}
            onAllDays={() => setDay("")}
          />
        )
      ) : null}
      {events !== null && events.length > 0 ? (
        <ul className="grid gap-2 sm:grid-cols-2">
          {events.map((e) => (
            <li key={e.id}>
              <EventRow
                event={e}
                withDate={query !== "" || day === ""}
                pressed={e.id === selected?.id}
                onClick={() => {
                  setChanging(false);
                  setTeam("");
                  setQuery("");
                  onSelect(e);
                }}
              />
            </li>
          ))}
        </ul>
      ) : null}
      {events !== null && events.length >= MAX_EVENTS ? (
        <p className="text-xs text-muted">Se muestran los primeros {MAX_EVENTS}. Elige una liga o un día para ver menos.</p>
      ) : null}
    </>
  );

  return (
    <section aria-label="Elegir partido" className="space-y-4">
      {allowLive ? (
        <ModalityTabs
          value={modality}
          onChange={(m) => {
            setModality(m);
            setLeague("");
          }}
        />
      ) : null}
      <SportTabs
        label="Deporte"
        options={SPORTS}
        value={sport}
        onChange={(s) => {
          setSport(s);
          setLeague("");
        }}
      />
      <Field
        label={sport === "tennis" ? "Buscar por jugador" : "Buscar por equipo"}
        type="search"
        value={team}
        maxLength={60}
        autoComplete="off"
        onChange={(e) => setTeam(e.target.value)}
        hint={live ? "Entre los partidos en juego." : "Busca en todos los días disponibles."}
      />
      {query ? (
        <div role="region" aria-label="Coincidencias" className="space-y-3">
          {list}
        </div>
      ) : null}
      <div className="grid gap-3 sm:grid-cols-2">
        {live ? null : (
          <label className="block">
            <span className="mb-1.5 block text-sm font-bold text-white">Fecha</span>
            <select value={day} onChange={(e) => setDay(e.target.value)} className={SELECT}>
              <option value="">Todos los días disponibles</option>
              {days.map((d) => (
                <option key={d} value={d}>
                  {d === today ? `Hoy, ${formatDay(d)}` : formatDay(d)}
                </option>
              ))}
            </select>
          </label>
        )}
        <label className="block">
          <span className="mb-1.5 block text-sm font-bold text-white">{sport === "tennis" ? "Torneo" : "Liga"}</span>
          <select
            value={league}
            onChange={(e) => {
              setLeague(e.target.value);
              // Una liga se busca en todo el calendario; después se puede elegir un día.
              if (e.target.value) setDay("");
            }}
            className={SELECT}
          >
            <option value="">{sport === "tennis" ? "Todos" : "Todas"}</option>
            <LeagueOptions leagues={leagues.tournaments} />
            {leagues.tournaments.length > 0 ? (
              <optgroup label="Circuitos">
                <LeagueOptions leagues={leagues.competitions} />
              </optgroup>
            ) : (
              <LeagueOptions leagues={leagues.competitions} />
            )}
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
      {query ? null : list}
      {collapse && selected ? (
        <Button type="button" variant="ghost" onClick={() => setChanging(false)}>
          Volver a {selected.home} vs. {selected.away}
        </Button>
      ) : null}
    </section>
  );
}

function LeagueOptions({ leagues }: { leagues: League[] }) {
  return leagues.map((l) => (
    <option key={l.value} value={l.value}>
      {l.label}
    </option>
  ));
}

/** Por qué la lista está vacía, y cuándo hay partidos. */
function Empty({
  live,
  readAt,
  query,
  lastDay,
  day,
  league,
  onAllDays,
}: {
  live: boolean;
  readAt: string | null;
  query: string;
  lastDay: string | null;
  day: string;
  league: League | null;
  onAllDays: () => void;
}) {
  const hasta = lastDay ? ` hasta el ${formatDay(lastDay)}` : "";
  let text: string;
  if (live) {
    if (readAt === null) text = "Sin datos en vivo recientes. Esta lista se actualiza sola.";
    else if (query) text = `No hay partidos de “${query}” en juego que se puedan analizar.`;
    else if (league) text = `Ahora no hay partidos de ${league.label} en juego que se puedan analizar.`;
    else text = "Ahora no hay partidos en juego que se puedan analizar. Esta lista se actualiza sola.";
  } else if (query) {
    text = `No hay partidos de “${query}” en las ligas disponibles${hasta}.`;
  } else if (league) {
    const next = league.next ? ` El próximo es el ${formatDateTime(league.next)}.` : "";
    text = day ? `No hay partidos de ${league.label} ese día.${next}` : `No hay partidos de ${league.label}${hasta}.`;
  } else {
    text = day ? "No quedan partidos por jugar ese día en las ligas disponibles." : `No hay partidos por jugar${hasta}.`;
  }
  return (
    <div className="space-y-3">
      <p className="text-sm text-muted">{text}</p>
      {!live && !query && day ? (
        <Button type="button" variant="ghost" onClick={onAllDays}>
          Ver todos los días
        </Button>
      ) : null}
    </div>
  );
}

function EventRow({
  event: e,
  withDate,
  pressed,
  onClick,
}: {
  event: SportsEventListItem;
  withDate: boolean;
  pressed: boolean;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      aria-pressed={pressed}
      aria-label={`${e.home} vs. ${e.away}`}
      onClick={onClick}
      className={`flex w-full items-center gap-3 rounded-lg border px-3.5 py-3 text-left transition-colors ${
        pressed ? "border-gold bg-gold/10" : "border-edge bg-ink-sunken hover:border-gold/50"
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
            : withDate
              ? formatDateTime(e.starts_at)
              : formatTime(e.starts_at)}{" "}
          · {competitionLabel(e)}
        </span>
        {e.live?.status === "suspended" ? (
          <span className="mt-0.5 block text-xs text-gold">Apuestas suspendidas</span>
        ) : null}
        {e.odds_state ? <span className="mt-0.5 block text-xs text-gold">{ODDS_STATE_LABELS[e.odds_state]}</span> : null}
      </span>
    </button>
  );
}
