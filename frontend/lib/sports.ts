/**
 * Deportes (Fase 6, tarea 11): nombres en pantalla de deportes, mercados,
 * tramos y opciones, y el formato de cuotas, líneas y probabilidades.
 *
 * El catálogo es el par de `backend/app/engine/sports/markets.py` (`CATALOG`):
 * qué tramos y qué opciones tiene cada mercado, y si va con línea. El servidor
 * vuelve a validar todo (`_check_option`, 422 con el motivo), así que si los dos
 * se separan la pantalla muestra su mensaje en vez de evaluar algo que no existe.
 *
 * Lenguaje (§0 de ARQUITECTURA_Y_ESTADISTICA.md): "Apostar: …", "No apostar este
 * partido", "estimación estadística". Nunca "pick", "fija" ni "va a ganar".
 */

import type {
  SportsBankrollState,
  SportsAverages,
  SportsBetItem,
  SportsEvaluationItem,
  SportsEventItem,
  SportsEventListItem,
  SportsFactsResponse,
  SportsLiveStatus,
  SportsPlayerFacts,
} from "./types/sports";

export type Sport = SportsEventItem["sport"];
export type Period = SportsEvaluationItem["period"];
export type Band = SportsEvaluationItem["band"];

export const SPORTS: { value: Sport; label: string; icon: string }[] = [
  { value: "football", label: "Fútbol", icon: "⚽" },
  { value: "basketball", label: "Baloncesto", icon: "🏀" },
  { value: "tennis", label: "Tenis", icon: "🎾" },
];

/** En las estadísticas, las combinadas van como un deporte y un mercado más: `"parlay"`. */
export const PARLAY = "parlay";

export function sportLabel(sport: string): string {
  if (sport === PARLAY) return "Combinadas";
  return SPORTS.find((s) => s.value === sport)?.label ?? sport;
}

type Kind =
  | "total"
  | "team_total"
  | "winner"
  | "handicap"
  | "set_winner"
  | "player_total"
  | "result"
  | "double_chance"
  | "both_score";

interface MarketSpec {
  key: string;
  sport: Sport;
  /** De qué trata: el ícono y el orden de su bloque en "Otras opciones y mercados" (`THEMES`). */
  theme: string;
  label: string;
  kind: Kind;
  periods: Period[];
  selections: string[];
  /** Lo que se cuenta, para "Más de 9,5 córners". */
  unit: string;
  /** Acepta líneas de cuarto (-0,75): la mitad del monto va a cada línea vecina. */
  quarterLines?: boolean;
}

const OVER_UNDER = ["over", "under"];
const HOME_AWAY = ["home", "away"];
const FULL_AND_SET: Period[] = ["full", "set"];
const TEAM_OVER_UNDER = ["home_over", "home_under", "away_over", "away_under"];
const HALVES: Period[] = ["full", "first_half", "second_half"];
const HALVES_AND_QUARTERS: Period[] = [...HALVES, "q1", "q2", "q3", "q4"];

/** Las faltas van del partido y del primer tiempo; las de un equipo, solo del partido. */
export const MARKETS: MarketSpec[] = [
  { key: "football.goals", sport: "football", theme: "Goles", label: "Goles", kind: "total", periods: HALVES, selections: OVER_UNDER, unit: "goles" },
  { key: "football.team_goals", sport: "football", theme: "Goles", label: "Goles por equipo", kind: "team_total", periods: HALVES, selections: TEAM_OVER_UNDER, unit: "goles" },
  { key: "football.fouls", sport: "football", theme: "Faltas", label: "Faltas", kind: "total", periods: ["full", "first_half"], selections: OVER_UNDER, unit: "faltas" },
  { key: "football.team_fouls", sport: "football", theme: "Faltas", label: "Faltas por equipo", kind: "team_total", periods: ["full"], selections: TEAM_OVER_UNDER, unit: "faltas" },
  { key: "football.yellow_cards", sport: "football", theme: "Tarjetas", label: "Tarjetas amarillas", kind: "total", periods: HALVES, selections: OVER_UNDER, unit: "tarjetas amarillas", quarterLines: true },
  { key: "football.team_yellow_cards", sport: "football", theme: "Tarjetas", label: "Tarjetas amarillas por equipo", kind: "team_total", periods: HALVES, selections: TEAM_OVER_UNDER, unit: "tarjetas amarillas" },
  { key: "football.corners", sport: "football", theme: "Córners", label: "Córners", kind: "total", periods: HALVES, selections: OVER_UNDER, unit: "córners" },
  { key: "football.team_corners", sport: "football", theme: "Córners", label: "Córners por equipo", kind: "team_total", periods: HALVES, selections: TEAM_OVER_UNDER, unit: "córners" },
  { key: "football.shots", sport: "football", theme: "Tiros", label: "Tiros totales", kind: "total", periods: HALVES, selections: OVER_UNDER, unit: "tiros" },
  { key: "football.team_shots", sport: "football", theme: "Tiros", label: "Tiros por equipo", kind: "team_total", periods: HALVES, selections: TEAM_OVER_UNDER, unit: "tiros" },
  { key: "football.shots_on_target", sport: "football", theme: "Tiros", label: "Tiros a puerta", kind: "total", periods: HALVES, selections: OVER_UNDER, unit: "tiros a puerta" },
  { key: "football.team_shots_on_target", sport: "football", theme: "Tiros", label: "Tiros a puerta por equipo", kind: "team_total", periods: HALVES, selections: TEAM_OVER_UNDER, unit: "tiros a puerta" },
  { key: "football.result", sport: "football", theme: "Resultado", label: "Ganador del partido (1X2)", kind: "result", periods: ["full"], selections: ["home", "draw", "away"], unit: "goles" },
  { key: "football.double_chance", sport: "football", theme: "Resultado", label: "Doble oportunidad", kind: "double_chance", periods: ["full"], selections: ["home_draw", "home_away", "draw_away"], unit: "goles" },
  { key: "football.both_score", sport: "football", theme: "Goles", label: "Ambos marcan", kind: "both_score", periods: ["full"], selections: ["yes", "no"], unit: "goles" },
  { key: "football.draw_no_bet", sport: "football", theme: "Resultado", label: "Empate no válido", kind: "winner", periods: ["full"], selections: HOME_AWAY, unit: "goles" },
  { key: "football.handicap", sport: "football", theme: "Resultado", label: "Hándicap asiático", kind: "handicap", periods: ["full"], selections: HOME_AWAY, unit: "goles", quarterLines: true },
  { key: "basketball.winner", sport: "basketball", theme: "Ganador y hándicap", label: "Ganador", kind: "winner", periods: ["full"], selections: HOME_AWAY, unit: "puntos" },
  { key: "basketball.points", sport: "basketball", theme: "Puntos", label: "Puntos totales", kind: "total", periods: HALVES_AND_QUARTERS, selections: OVER_UNDER, unit: "puntos" },
  { key: "basketball.team_points", sport: "basketball", theme: "Puntos", label: "Puntos por equipo", kind: "team_total", periods: HALVES_AND_QUARTERS, selections: TEAM_OVER_UNDER, unit: "puntos" },
  { key: "basketball.handicap", sport: "basketball", theme: "Ganador y hándicap", label: "Hándicap de puntos", kind: "handicap", periods: ["full"], selections: HOME_AWAY, unit: "puntos" },
  { key: "basketball.team_rebounds", sport: "basketball", theme: "Rebotes y asistencias", label: "Rebotes por equipo", kind: "team_total", periods: ["full"], selections: TEAM_OVER_UNDER, unit: "rebotes" },
  { key: "basketball.team_assists", sport: "basketball", theme: "Rebotes y asistencias", label: "Asistencias por equipo", kind: "team_total", periods: ["full"], selections: TEAM_OVER_UNDER, unit: "asistencias" },
  { key: "basketball.player_points", sport: "basketball", theme: "Jugadores", label: "Puntos del jugador", kind: "player_total", periods: ["full"], selections: OVER_UNDER, unit: "puntos" },
  { key: "basketball.player_rebounds", sport: "basketball", theme: "Jugadores", label: "Rebotes del jugador", kind: "player_total", periods: ["full"], selections: OVER_UNDER, unit: "rebotes" },
  { key: "basketball.player_assists", sport: "basketball", theme: "Jugadores", label: "Asistencias del jugador", kind: "player_total", periods: ["full"], selections: OVER_UNDER, unit: "asistencias" },
  { key: "basketball.player_points_rebounds", sport: "basketball", theme: "Jugadores", label: "Puntos + rebotes del jugador", kind: "player_total", periods: ["full"], selections: OVER_UNDER, unit: "puntos + rebotes" },
  { key: "basketball.player_points_assists", sport: "basketball", theme: "Jugadores", label: "Puntos + asistencias del jugador", kind: "player_total", periods: ["full"], selections: OVER_UNDER, unit: "puntos + asistencias" },
  { key: "basketball.player_rebounds_assists", sport: "basketball", theme: "Jugadores", label: "Rebotes + asistencias del jugador", kind: "player_total", periods: ["full"], selections: OVER_UNDER, unit: "rebotes + asistencias" },
  { key: "basketball.player_pra", sport: "basketball", theme: "Jugadores", label: "Puntos + rebotes + asistencias del jugador", kind: "player_total", periods: ["full"], selections: OVER_UNDER, unit: "puntos + rebotes + asistencias" },
  { key: "tennis.winner", sport: "tennis", theme: "Ganador", label: "Ganador del partido", kind: "winner", periods: ["full"], selections: HOME_AWAY, unit: "sets" },
  { key: "tennis.set_winner", sport: "tennis", theme: "Ganador", label: "Ganador de set", kind: "set_winner", periods: ["set"], selections: HOME_AWAY, unit: "juegos" },
  { key: "tennis.sets", sport: "tennis", theme: "Sets", label: "Total de sets", kind: "total", periods: ["full"], selections: OVER_UNDER, unit: "sets" },
  { key: "tennis.games", sport: "tennis", theme: "Juegos", label: "Total de juegos", kind: "total", periods: FULL_AND_SET, selections: OVER_UNDER, unit: "juegos" },
  { key: "tennis.player_games", sport: "tennis", theme: "Juegos", label: "Juegos por jugador", kind: "team_total", periods: FULL_AND_SET, selections: TEAM_OVER_UNDER, unit: "juegos" },
  { key: "tennis.games_handicap", sport: "tennis", theme: "Juegos", label: "Hándicap de juegos", kind: "handicap", periods: ["full"], selections: HOME_AWAY, unit: "juegos" },
];

export function marketSpec(key: string): MarketSpec | undefined {
  return MARKETS.find((m) => m.key === key);
}

export function marketsOf(sport: Sport): MarketSpec[] {
  return MARKETS.filter((m) => m.sport === sport);
}

/** El mercado de un solo equipo de cada total que lo tiene: el "ámbito" de "Analizar mi apuesta". */
const TEAM_MARKETS: Record<string, string> = {
  "football.goals": "football.team_goals",
  "football.corners": "football.team_corners",
  "football.fouls": "football.team_fouls",
  "football.yellow_cards": "football.team_yellow_cards",
  "football.shots": "football.team_shots",
  "football.shots_on_target": "football.team_shots_on_target",
  "basketball.points": "basketball.team_points",
  "tennis.games": "tennis.player_games",
};

/** Los mercados que se eligen por su nombre: los de un equipo se eligen con el ámbito. */
export function pickableMarkets(sport: Sport): MarketSpec[] {
  const team = new Set(Object.values(TEAM_MARKETS));
  return marketsOf(sport).filter((m) => !team.has(m.key));
}

/** El total de los dos equipos al que pertenece un mercado; él mismo si no es de uno solo. */
export function baseMarket(key: string): string {
  return Object.keys(TEAM_MARKETS).find((k) => TEAM_MARKETS[k] === key) ?? key;
}

/** El mercado de un equipo de ese total; null si no lo tiene. */
export function teamMarket(key: string): MarketSpec | null {
  return marketSpec(TEAM_MARKETS[baseMarket(key)] ?? "") ?? null;
}

/** El rótulo de la línea: lo que se cuenta, "Cantidad de goles". */
export function lineLabel(key: string): string {
  const spec = marketSpec(key);
  return spec?.kind === "handicap" ? "Hándicap" : `Cantidad de ${spec?.unit ?? "la línea"}`;
}

export function marketNeedsLine(key: string): boolean {
  const kind = marketSpec(key)?.kind;
  return kind === "total" || kind === "team_total" || kind === "handicap" || kind === "player_total";
}

/** Los mercados de jugador de la NBA: van con un jugador del partido. */
export function isPlayerMarket(key: string): boolean {
  return marketSpec(key)?.kind === "player_total";
}

/** El ícono de cada tema, en el orden en que van los bloques (revisión final del cliente, p. 2 y 3). */
const THEMES: Record<string, string> = {
  Goles: "⚽",
  Resultado: "🏆",
  Córners: "🚩",
  Faltas: "✋",
  Tarjetas: "🟨",
  Tiros: "🎯",
  "Ganador y hándicap": "🏆",
  Puntos: "🏀",
  "Rebotes y asistencias": "🤝",
  Jugadores: "👤",
  Ganador: "🏆",
  Juegos: "🎾",
  Sets: "🔢",
};

const PERIODS: Period[] = ["full", "first_half", "second_half", "q1", "q2", "q3", "q4", "set"];

export function marketIcon(key: string): string {
  return THEMES[marketSpec(key)?.theme ?? ""] ?? "📊";
}

/** La posición de un bloque en la lista: por tema, después por tramo y después por mercado. */
export function blockOrder(option: Pick<SportsEvaluationItem, "market_key" | "period" | "set_number">): number {
  const index = MARKETS.findIndex((m) => m.key === option.market_key);
  const theme = Object.keys(THEMES).indexOf(MARKETS[index]?.theme ?? "");
  return theme * 1e6 + PERIODS.indexOf(option.period) * 1e4 + (option.set_number ?? 0) * 1e3 + index;
}

export function marketLabel(key: string): string {
  if (key === PARLAY) return "Combinadas";
  return marketSpec(key)?.label ?? key;
}

/**
 * De dónde sale la estimación, en una frase. Describe los modelos de
 * `backend/app/engine/sports/models/`: conteos por equipo en el fútbol, puntos
 * por equipo en el baloncesto y puntos al saque y al resto en el tenis.
 */
export function marketBasis(key: string, sport: Sport, period: Period = "full"): string {
  const spec = marketSpec(key);
  if (key === "football.fouls" && period === "first_half") {
    return "las faltas del partido completo de los dos equipos en sus partidos anteriores de la liga, y la parte que suele darse en el primer tiempo (cerca del 45 %)";
  }
  if (sport === "tennis") {
    return "los puntos ganados al saque y al resto de los dos jugadores en la superficie del partido";
  }
  if (spec?.kind === "player_total") {
    return `${withArticle(spec.unit)} y los minutos del jugador en sus partidos anteriores de la NBA, y lo que permite el rival`;
  }
  if (sport === "basketball" && (spec?.kind === "winner" || spec?.kind === "handicap")) {
    return "los resultados de los dos equipos en sus partidos anteriores de la liga";
  }
  return `${withArticle(spec?.unit ?? "datos")} de los dos equipos en sus partidos anteriores de la liga`;
}

/** "los córners", "las faltas". */
function withArticle(unit: string): string {
  return `${/^(faltas|tarjetas|asistencias)/.test(unit) ? "las" : "los"} ${unit}`;
}

/** El nombre de un bloque: un mercado con su ámbito y su tramo, "Goles por equipo primer tiempo". */
export function blockLabel(
  option: Pick<SportsEvaluationItem, "market_key" | "period" | "set_number">,
  sport: Sport,
): string {
  if (option.market_key === "football.both_score") return "Ambos equipos marcan";
  const label = marketLabel(option.market_key);
  if (option.period === "full") return option.market_key === "football.goals" ? "Goles totales" : label;
  if (option.period === "set") return `${label} · ${periodLabel(option.period, sport, option.set_number)}`;
  return `${label.replace(" totales", "")} ${periodLabel(option.period, sport).toLowerCase()}`;
}

const QUARTERS: Partial<Record<Period, string>> = {
  q1: "Primer cuarto",
  q2: "Segundo cuarto",
  q3: "Tercer cuarto",
  q4: "Último cuarto",
};

/** El período: en el fútbol los tiempos, en el baloncesto las mitades y los cuartos. */
export function periodLabel(period: Period, sport: Sport, setNumber?: number | null): string {
  if (period === "full") return "Partido completo";
  if (period === "set") return setNumber ? `Set ${setNumber}` : "Un set";
  const quarter = QUARTERS[period];
  if (quarter) return quarter;
  const second = period === "second_half";
  if (sport === "basketball") return second ? "Segunda mitad" : "Primera mitad";
  return second ? "Segundo tiempo" : "Primer tiempo";
}

/** " en el segundo tiempo", " en la primera mitad", " en el set 2"; vacío en el partido completo. */
function inPeriod(period: Period, sport: Sport, setNumber?: number | null): string {
  if (period === "full") return "";
  if (period === "set") return setNumber ? ` en el set ${setNumber}` : " en un set";
  const label = periodLabel(period, sport);
  return ` en ${label.endsWith("mitad") ? "la" : "el"} ${label.toLowerCase()}`;
}

// ---------- Números ----------

function decimal(value: number, min: number, max: number): string {
  return value.toLocaleString("es-CO", { minimumFractionDigits: min, maximumFractionDigits: max });
}

/** Cuota decimal: `2.1` → `2,10`. */
export function formatOdds(odds: number): string {
  return decimal(odds, 2, 3);
}

/** Línea: `9.5` → `9,5`; `-3` → `-3`; `-0.75` → `-0,75`. */
export function formatLine(line: number): string {
  return decimal(line, 0, 2);
}

/** Las dos líneas en que se reparte una de cuarto, `-0,75` → `[-0,5, -1]`; null si no es de cuarto. */
export function splitLine(line: number | null): [number, number] | null {
  if (line === null || Number.isInteger(line * 2)) return null;
  const [a, b] = [line - 0.25, line + 0.25];
  return Math.abs(a) < Math.abs(b) ? [a, b] : [b, a];
}

/** Línea de un hándicap, con su signo: `+5,5`, `-3`. */
export function formatSignedLine(line: number): string {
  return `${line > 0 ? "+" : ""}${formatLine(line)}`;
}

/** Probabilidad: `0.637` → `63,7 %`. */
export function formatPercent(p: number): string {
  // `+ 0`: un valor que se redondea a cero no sale como "-0,0 %".
  return `${decimal(Math.round(p * 1000) / 10 + 0, 1, 1)} %`;
}

/** Hora de Bogotá de un instante de la API, `14:05`. */
export function formatTime(iso: string): string {
  return new Date(iso).toLocaleTimeString("es-CO", {
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
    timeZone: "America/Bogota",
  });
}

/** Solo el día, en hora de Bogotá, `22 de dic de 2026`. */
export function formatDate(iso: string): string {
  return new Date(iso).toLocaleDateString("es-CO", {
    day: "numeric",
    month: "short",
    year: "numeric",
    timeZone: "America/Bogota",
  });
}

/** Un día de calendario `AAAA-MM-DD` escrito para leer, `viernes 25 de diciembre`. */
export function formatDay(day: string): string {
  return new Date(`${day}T12:00:00Z`)
    .toLocaleDateString("es-CO", { weekday: "long", day: "numeric", month: "long", timeZone: "UTC" })
    .replace(",", "");
}

/** El torneo, en el tenis; si no, la liga. */
export function competitionLabel(event: Pick<SportsEventItem, "competition" | "tournament">): string {
  return event.tournament ?? event.competition.name;
}

/** Los días del calendario, desde hoy hasta el último cargado. */
export function calendarDays(today: string, last: string): string[] {
  const days: string[] = [];
  for (const d = new Date(`${today}T12:00:00Z`); days.length < 31; d.setUTCDate(d.getUTCDate() + 1)) {
    const day = d.toISOString().slice(0, 10);
    if (day > last) break;
    days.push(day);
  }
  return days;
}

/** Fecha y hora de Bogotá, `jue 11 dic, 14:05`. */
export function formatDateTime(iso: string): string {
  return new Date(iso).toLocaleString("es-CO", {
    weekday: "short",
    day: "numeric",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
    timeZone: "America/Bogota",
  });
}

/** El día de hoy en Bogotá, `AAAA-MM-DD`: el de la API (`local_day`). */
export function todayInBogota(): string {
  return new Date().toLocaleDateString("en-CA", { timeZone: "America/Bogota" });
}

// ---------- Opciones ----------

type OptionLike = Pick<SportsEvaluationItem, "market_key" | "period" | "set_number" | "line" | "selection"> & {
  player_name?: string | null;
};
type Teams = Pick<SportsEventItem, "home" | "away" | "sport">;

/** Las opciones que solo existen en los mercados del marcador del fútbol. */
const SCORE_SELECTIONS: Record<string, (teams: Teams) => string> = {
  draw: () => "Empate",
  home_draw: (t) => `${t.home} o empate`,
  home_away: (t) => `${t.home} o ${t.away}`,
  draw_away: (t) => `Empate o ${t.away}`,
  yes: () => "Sí",
  no: () => "No",
};

/** El nombre de una opción en el selector: "Más", "Norte", "Norte: más". */
export function selectionLabel(marketKey: string, selection: string, teams: Teams): string {
  const team = (side: string) => (side.startsWith("home") ? teams.home : teams.away);
  if (selection === "over") return "Más";
  if (selection === "under") return "Menos";
  if (selection === "home" || selection === "away") return team(selection);
  const otra = SCORE_SELECTIONS[selection]?.(teams);
  if (otra) return otra;
  const [side, ou] = selection.split("_");
  return `${team(side)}: ${ou === "over" ? "más" : "menos"}`;
}

/**
 * La opción completa, como va detrás de "Apostar:": "Más de 9,5 córners",
 * "Norte: más de 112,5 puntos", "Norte -5,5 (hándicap de puntos)",
 * "Jaylen Brown: más de 24,5 puntos", "Norte o empate (doble oportunidad)",
 * "Ambos marcan: sí".
 */
export function optionLabel(option: OptionLike, teams: Teams): string {
  const spec = marketSpec(option.market_key);
  if (!spec) return `${option.market_key} ${option.selection}`;
  const line = option.line ?? 0;
  const tramo = inPeriod(option.period, teams.sport, option.set_number);
  const team = (side: string) => (side.startsWith("home") ? teams.home : teams.away);
  switch (spec.kind) {
    case "total":
      return `${option.selection === "over" ? "Más" : "Menos"} de ${formatLine(line)} ${spec.unit}${tramo}`;
    case "team_total": {
      const [side, ou] = option.selection.split("_");
      return `${team(side)}: ${ou === "over" ? "más" : "menos"} de ${formatLine(line)} ${spec.unit}${tramo}`;
    }
    case "winner":
      return `${team(option.selection)} (${spec.label.toLowerCase()})`;
    case "result":
      return option.selection === "draw" ? "Empate" : `${team(option.selection)} (ganador del partido)`;
    case "double_chance":
      return `${selectionLabel(spec.key, option.selection, teams)} (doble oportunidad)`;
    case "both_score":
      return `Ambos marcan: ${option.selection === "yes" ? "sí" : "no"}`;
    case "handicap":
      return `${team(option.selection)} ${formatSignedLine(line)} (${spec.label.toLowerCase()})`;
    case "player_total":
      return `${option.player_name ?? "Jugador"}: ${option.selection === "over" ? "más" : "menos"} de ${formatLine(line)} ${spec.unit}`;
    case "set_winner":
      return `${team(option.selection)} (ganador del set${option.set_number ? ` ${option.set_number}` : ""})`;
  }
}

// ---------- Los últimos partidos que respaldan una opción ----------

type FactsCount = Pick<SportsPlayerFacts, "games" | "hits" | "voids"> & { as_rival?: boolean };

/**
 * En cuántos partidos se cumplió la opción, dicho desde el equipo: "Más de 9,5
 * córners en 6 de 10", "Ganó en 7 de 10", "Perdió en 4 de 10". Con `as_rival`
 * se cuenta lo que hicieron sus rivales.
 */
export function factsHitText(e: OptionLike, teams: Teams, f: FactsCount): string {
  const spec = marketSpec(e.market_key);
  const line = e.line ?? 0;
  const under = e.selection.endsWith("under");
  const total = `${under ? "enos" : "ás"} de ${formatLine(line)} ${spec?.unit ?? ""}${inPeriod(e.period, teams.sport, e.set_number)}`;
  // Sin línea, lo que se devuelve es el empate (empate no válido).
  const voids = marketNeedsLine(e.market_key)
    ? `${f.voids} justo en la línea`
    : `y ${f.voids} ${f.voids === 1 ? "empate, que se devuelve" : "empates, que se devuelven"}`;
  const count = `en ${f.hits} de ${f.games}${f.voids > 0 ? ` (${voids})` : ""}`;
  switch (spec?.kind) {
    case "winner":
      return `${f.as_rival ? "Perdió" : "Ganó"} ${count}`;
    case "result":
      return `${e.selection === "draw" ? "Empató" : f.as_rival ? "Perdió" : "Ganó"} ${count}`;
    case "double_chance":
      return `${e.selection === "home_away" ? "No empató" : f.as_rival ? "Perdió o empató" : "Ganó o empató"} ${count}`;
    case "both_score":
      return `${e.selection === "yes" ? "Marcaron los dos" : "No marcaron los dos"} ${count}`;
    case "set_winner":
      return `${f.as_rival ? "Perdió" : "Ganó"} el set ${e.set_number ?? ""} ${count}`;
    case "handicap":
      return `${f.as_rival ? "Sus rivales cubrieron" : "Cubrió"} ${formatSignedLine(line)}${splitLine(line) ? ", entera o media," : ""} ${count}`;
    case "team_total":
      return `${teamVerb(spec.unit, f.as_rival === true)} m${total} ${count}`;
    case "player_total":
      return `M${total} ${count}`;
    default:
      return `${optionLabel(e, teams)} ${count}`;
  }
}

/** Lo que hizo un equipo, o sus rivales, con un dato: "Anotó", "Cometió", "Sus rivales hicieron". */
function teamVerb(unit: string, rivals: boolean): string {
  const [one, many] =
    unit === "goles" || unit === "puntos"
      ? ["Anotó", "anotaron"]
      : unit === "faltas"
        ? ["Cometió", "cometieron"]
        : unit === "tarjetas amarillas"
          ? ["Recibió", "recibieron"]
          : unit === "rebotes"
            ? ["Tomó", "tomaron"]
            : unit === "asistencias"
              ? ["Dio", "dieron"]
              : unit === "juegos"
                ? ["Ganó", "ganaron"]
                : ["Hizo", "hicieron"];
  return rivals ? `Sus rivales ${many}` : one;
}

/** Un promedio con una cifra decimal: "5,2". */
function formatAverage(value: number): string {
  return value.toLocaleString("es-CO", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
}

export const factsAverageText = {
  team: (e: OptionLike, a: SportsAverages) =>
    `Promedio de ${marketSpec(e.market_key)?.unit ?? "puntos"}${inPeriod(e.period, marketSpec(e.market_key)?.sport ?? "football", e.set_number)}: ${formatAverage(a.own)}; sus rivales, ${formatAverage(a.rival)}.`,
  venue: (side: "home" | "away", a: SportsAverages) =>
    `De ${side === "home" ? "local" : "visitante"} (${a.games}): ${formatAverage(a.own)}; sus rivales, ${formatAverage(a.rival)}.`,
  player: (e: OptionLike, f: SportsPlayerFacts) =>
    `Promedio: ${formatAverage(f.average)} ${marketSpec(e.market_key)?.unit ?? ""} en ${formatAverage(f.minutes)} minutos.`,
};

/** El árbitro y su promedio, solo en faltas y tarjetas amarillas. Null en los demás mercados. */
export function refereeText(marketKey: string, r: SportsFactsResponse["referee"]): string | null {
  if (!r) return null;
  if (r.name === null) return "Árbitro sin confirmar.";
  if (r.average === null) return `Árbitro: ${r.name}. Sin partidos suficientes en la liga para dar su promedio.`;
  const unit = marketKey.endsWith("yellow_cards") ? "tarjetas amarillas" : "faltas";
  return `Árbitro: ${r.name}. En sus últimos ${r.games} partidos de la liga hubo ${formatAverage(r.average)} ${unit} por partido, entre los dos equipos.`;
}

export function factsNote(sport: Sport): string {
  return `Cuenta los partidos más recientes ${
    sport === "tennis" ? "del circuito" : "de la liga"
  } con ese dato, hasta 10. Describe lo que ya pasó, con pocos partidos: la estimación sale del modelo estadístico, no de estas cuentas.`;
}

// ---------- Textos fijos ----------

/**
 * El aviso de la tarjeta, una sola vez por tarjeta o por mercado (ajustes de interfaz del
 * cliente, 2026-12-30). El suyo dice "no garantiza": esa palabra no va ni en negativo
 * (decidido por el usuario el 2026-12-21), así que aquí dice "no asegura".
 */
const VALUE_NOTE =
  "basada en estadísticas, no es una predicción. El valor estadístico mide qué tan favorable es la cuota frente a la probabilidad estimada de acierto, no asegura resultados. Juega con responsabilidad.";
export const RECOMMENDED_LINE = `Recomendación ${VALUE_NOTE}`;
/** Con la apuesta del usuario, o con una opción que no se recomienda. */
export const EVALUATED_LINE = `Evaluación ${VALUE_NOTE}`;

/** Las horas no se pasan a la zona de cada quien: el día de las recomendaciones es el de Bogotá. */
/** El estado de un partido que no está por jugar (uno por jugar no lleva etiqueta). */
export const EVENT_STATUS_LABELS: Record<string, string> = {
  live: "En juego",
  finished: "Terminado",
  postponed: "Aplazado",
  suspended: "Suspendido",
  cancelled: "Cancelado",
  abandoned: "Abandonado",
  retired: "Retiro",
};

/** Cuándo es o fue el partido, según cómo está. */
export function matchTime(event: Pick<SportsEventItem, "starts_at" | "status">): string {
  const at = formatDateTime(event.starts_at);
  switch (event.status) {
    case "scheduled":
      return new Date(event.starts_at).getTime() > Date.now() ? `Empieza el ${at}` : `Empezó el ${at}`;
    case "live":
      return `En juego, empezó el ${at}`;
    case "finished":
      return `Se jugó el ${at}`;
    case "retired":
      return `Se jugó el ${at} y terminó por retiro`;
    default:
      return `${EVENT_STATUS_LABELS[event.status] ?? event.status} (estaba previsto para el ${at})`;
  }
}

/** Cómo terminó el partido, `Marcador: 98-91`; null si no terminó o no hay marcador. */
export function matchScore(
  event: Pick<SportsEventItem, "sport" | "status" | "home_score" | "away_score">,
): string | null {
  if (event.status !== "finished" && event.status !== "retired") return null;
  if (event.home_score === null || event.away_score === null) return null;
  // El dato guardado del fútbol no incluye la prórroga, que tampoco cuenta para la apuesta.
  const label = event.sport === "football" ? "Marcador a los 90 minutos" : event.sport === "tennis" ? "Sets" : "Marcador";
  return `${label}: ${event.home_score}-${event.away_score}`;
}

export const TIME_NOTE = "Las fechas y las horas son de Colombia (UTC-5).";

/** El rótulo de la estimación en las tarjetas, siempre con su nota. */
export const HIT_LABEL = "Probabilidad estimada";
export const HIT_NOTE = "No asegura resultados.";

/** La nota de la estimación, con lo que se espera de vuelta. */
export function hitNote(
  e: Pick<SportsEvaluationItem, "market_key" | "period" | "set_number" | "line" | "void_probability">,
): string {
  const back = formatPercent(e.void_probability);
  if (splitLine(e.line)) {
    return `${HIT_NOTE} Con una línea de cuarto es la parte de la apuesta que se espera ganar, contando las medias ganadas${
      e.void_probability > 0 ? `; otro ${back} se espera de vuelta` : ""
    }.`;
  }
  return e.void_probability > 0 ? `${HIT_NOTE} Además, ${back} de que ${voidCase(e)} y se devuelva.` : HIT_NOTE;
}

/** Cuándo se devuelve: justo en una línea entera, un set que no se jugó o, sin línea, un empate. */
export function voidCase(e: Pick<SportsEvaluationItem, "market_key" | "period" | "set_number" | "line">): string {
  const casos = [
    // Los dos primeros sets se juegan siempre.
    e.period === "set" && (e.set_number ?? 0) > 2 ? "ese set no se juegue" : null,
    marketNeedsLine(e.market_key) && Number.isInteger(e.line) ? "termine justo en la línea" : null,
  ].filter((c) => c !== null);
  return casos.length > 0 ? casos.join(" o ") : "termine en empate";
}

/**
 * Los niveles de la pantalla. El servidor decide la banda y el motivo. "Ajustado" (la
 * cuota paga cerca de lo que justifica la estimación; pedido del cliente, 2026-12-30) y
 * "bajo" son lo que no se recomienda: "Apostar" nunca va con ellos.
 */
export type Level = "strong" | "medium" | "near" | "low";

export const LEVEL_LABELS: Record<Level, string> = {
  strong: "Valor estadístico alto",
  medium: "Valor estadístico medio",
  near: "Valor estadístico ajustado",
  low: "Valor estadístico bajo",
};

/**
 * "¿Qué dice el bot?" de "Analizar mi apuesta", con los textos del cliente (ajustes de
 * interfaz, 4.1); el motivo concreto va en el detalle. Con el capital en un límite (`stop`)
 * no dice que se recomienda: la tarjeta avisa a la vez que lo mejor es dejar de apostar.
 */
export function botText(e: Pick<SportsEvaluationItem, "band" | "edge" | "shortfall">, stop = false): string {
  const level = levelOf(e);
  if (stop && (level === "strong" || level === "medium")) {
    return `Según el análisis, la cuota ingresada presenta un valor estadístico ${level === "strong" ? "alto" : "medio"}. Recuerda que el riesgo siempre existe. Apuesta con responsabilidad.`;
  }
  switch (level) {
    case "strong":
      return "Según el análisis, la cuota ingresada presenta un valor estadístico alto, por lo que el bot recomienda esta apuesta. Sin embargo, recuerda que el riesgo siempre existe. Apuesta con responsabilidad.";
    case "medium":
      return "Según el análisis, la cuota ingresada presenta un valor estadístico medio, por lo que el bot recomienda evaluar esta apuesta con precaución. Recuerda que el riesgo siempre existe. Apuesta con responsabilidad.";
    case "near":
      if (e.shortfall === "weak_legs") {
        return "Según el análisis, ninguna de sus selecciones tiene un valor claro a favor por sí sola. La decisión es tuya.";
      }
      return "Según el análisis, la cuota paga cerca de lo que justifican las estadísticas, sin un valor claro a favor. La decisión es tuya.";
    default:
      return "Según el análisis, la cuota ingresada presenta un valor estadístico bajo, por lo que el bot no recomienda esta apuesta. Apuesta con responsabilidad.";
  }
}

/** Cómo sale el valor de la cuota (`edge`), con su cifra. */
export function valueText(edge: number, withVoid: boolean): string {
  return `Valor de la cuota: probabilidad estimada por cuota${withVoid ? ", más lo que se espera de vuelta," : ","} menos 1. Aquí, ${edge >= 0 ? "+" : ""}${formatPercent(edge)}.`;
}

/** Si el modelo de ese mercado se comparó con las cuotas de las casas. */
export function measuredText(measured: boolean, live: boolean): string {
  if (live) return "Validación: las estimaciones en vivo están sin medir contra las cuotas en vivo.";
  return measured
    ? "Validación: este mercado se midió con partidos anteriores, y el modelo no superó a las cuotas de las casas."
    : "Validación: el modelo de este mercado está sin medir contra las cuotas de las casas.";
}

/** El nivel de una opción o de una combinada; null si falta información para evaluarla. */
export function levelOf(e: Pick<SportsEvaluationItem, "band" | "edge" | "shortfall">): Level | null {
  if (e.edge === null) return null;
  if (e.band !== "none") return e.band;
  // `weak_legs`: la cuota total alcanza y ninguna de sus selecciones llega; no es una cuota baja.
  return e.shortfall === "near" || e.shortfall === "weak_legs" ? "near" : "low";
}

/**
 * El motivo del nivel, en palabras (ajustes del cliente, p. 7 y 8). Para el fuerte el
 * cliente pedía "las estadísticas favorecen esta opción": en vivo no entran, y antes del
 * partido podía contradecir a los últimos partidos de la misma tarjeta.
 */
export function levelReason(e: Pick<SportsEvaluationItem, "band" | "shortfall">, parlay = false): string {
  const cuota = parlay ? "La cuota total" : "La cuota";
  const opcion = parlay ? "esta combinada" : "esta opción";
  if (e.band === "strong") return `${cuota} paga bastante más de lo que justifica la probabilidad calculada.`;
  if (e.band === "medium") {
    // El nivel de una combinada puede venir del de sus selecciones, con una diferencia mayor.
    return `${cuota} paga ${parlay ? "" : "algo "}más de lo que justifica la probabilidad calculada: ${opcion} requiere precaución.`;
  }
  switch (e.shortfall) {
    case "near":
      return `${cuota} paga cerca de lo que justifican las estadísticas: no alcanza para recomendar ${opcion}.`;
    case "severe":
      return `${cuota} es muy baja para la probabilidad calculada: paga mucho menos de lo que justifica.`;
    case "weak_legs":
      return "Ninguna de sus selecciones se recomienda por sí sola, y al combinarlas también se multiplican los errores de la estimación.";
    default:
      return `${cuota} es baja para la probabilidad calculada. La apuesta puede acertarse, pero no se recomienda.`;
  }
}

/**
 * La línea de una opción dentro de su mercado, la misma para sus dos lados: "más" y
 * "menos de 9,5", o los dos equipos en un hándicap. Un mercado sin línea es una sola.
 */
export function lineKey(e: Pick<SportsEvaluationItem, "market_key" | "selection" | "line" | "player_id">): string {
  if (e.line === null) return "";
  const kind = marketSpec(e.market_key)?.kind;
  if (kind === "team_total") return `${e.selection.split("_")[0]}|${e.line}`;
  if (kind === "handicap") return String(e.selection === "away" ? -e.line + 0 : e.line);
  return `${e.player_id ?? ""}|${e.line}`;
}

/** Textos fijos de las cuotas (requerimientos del cliente, p. 4). */
export const AVERAGE_ODDS_NOTE = "Promedio de las casas consultadas. Puede variar según la casa.";
export const FAIR_ODDS_NOTE =
  "La cuota de equilibrio según la probabilidad que calcula nuestro modelo estadístico: por encima hay valor estadístico positivo estimado; por debajo, negativo.";

/** Por qué un partido no tiene cuotas vigentes. "Actualizando" lo dice el servidor solo si es cierto. */
export const ODDS_STATE_LABELS: Record<NonNullable<SportsEventListItem["odds_state"]>, string> = {
  pending: "Pendiente de cuotas",
  updating: "Actualizando cuotas",
  unavailable: "Cuotas no disponibles",
};

/** Lo que le faltó al análisis (`missing` de la API). */
const MISSING_LABELS: Record<string, string> = {
  historial: "suficientes partidos anteriores de la liga",
  modelo: "un modelo activo para este mercado",
  estadistica: "las estadísticas de los partidos anteriores",
  equipo: "partidos anteriores de uno de los equipos o jugadores",
  linea: "una línea que el modelo pueda evaluar",
  cuota: "una cuota de las casas",
  cuotas_previas: "las cuotas de goles de antes del partido",
  partido: "datos del partido (superficie o formato)",
  jugador: "suficientes partidos anteriores del jugador con uno de los dos equipos",
  minutos: "minutos estables del jugador (jugó poco, se perdió partidos recientes o lleva días sin jugar)",
};

export function missingLabel(code: string): string {
  return MISSING_LABELS[code] ?? code;
}

/** Por qué no se puede registrar o evaluar (`detail.code` de la API). */
/**
 * Por qué una cuenta ya no acepta montos; null si los acepta. Lo que ya se perdió
 * y lo que está en juego se dicen distinto: lo segundo puede no perderse.
 */
export function stopInfo(
  state: Pick<SportsBankrollState, "stop_reason" | "stop_by_open_bets">,
): { title: string; text: string } | null {
  const enJuego = state.stop_by_open_bets;
  switch (state.stop_reason) {
    case null:
      return null;
    case "loss_limit":
      return enJuego
        ? {
            title: "SIN MARGEN EN TU LÍMITE DE PÉRDIDA",
            text: "Si se perdiera lo que tienes en juego, llegarías a tu límite de pérdida: no se aceptan más montos.",
          }
        : {
            title: "LÍMITE DE PÉRDIDA ALCANZADO",
            text: "Lo recomendable es dejar de apostar: no se aceptan más montos.",
          };
    case "bankroll_exhausted":
      return enJuego
        ? {
            title: "CAPITAL COMPROMETIDO",
            text: "Todo lo que te queda está en juego en apuestas pendientes: no se aceptan más montos.",
          }
        : {
            title: "CAPITAL AGOTADO",
            text: "Lo recomendable es dejar de apostar: no se aceptan más montos.",
          };
    case "max_exposure":
      return {
        title: "EXPOSICIÓN MÁXIMA ALCANZADA",
        text: "Lo que tienes en juego ya llega al máximo que fijaste: no se aceptan más montos.",
      };
  }
}

/**
 * Las reglas de devolución, fijas en la tarjeta (Review Focus 1 a 3 del plan;
 * las aplica `core/sports_settlement.py`).
 */
export function refundRules(sport: Sport): string {
  const todas =
    "Devoluciones: si el partido se aplaza, se cancela o a los 7 días de su inicio sigue sin terminar, o sin el dato que hace falta para liquidarla (por ejemplo, las faltas de un partido que fue a prórroga), la recomendación y las apuestas registradas se anulan y se devuelven. Con una línea entera, si el resultado queda justo en la línea, se devuelve.";
  if (sport === "basketball") {
    return `${todas} En un mercado de jugador, si el jugador no juega, se devuelve, y la prórroga cuenta.`;
  }
  if (sport !== "tennis") return todas;
  return `${todas} Si un jugador se retira, se anula y se devuelve, salvo en un mercado que ya estaba decidido (un set terminado, en los mercados de ese set). Un partido suspendido se sigue hasta que termine, como mucho 7 días.`;
}

/**
 * Cómo se cuenta el dato de un mercado, cuando las casas lo cuentan distinto
 * (requerimientos del cliente: "no asumir que una segunda amarilla, una
 * tarjeta al banquillo o la prórroga se liquidan igual en todas las casas").
 * La prórroga en la segunda mitad y el último cuarto se dedujo de las cuotas del
 * 2026-12-26 (`apisports_basketball.py`): el proveedor no la dice.
 * Comprobado con api-sports el 2026-12-18 en 60 partidos de la Premier 2024:
 * "Yellow Cards" coincide siempre con los eventos de amarilla; la segunda
 * amarilla llega como una amarilla más y la roja aparte, y ninguna tarjeta fue
 * a alguien fuera de la alineación. Null si el mercado no tiene una regla propia.
 */
export function marketRules(option: Pick<SportsEvaluationItem, "market_key" | "period" | "line">): string | null {
  const marketKey = option.market_key;
  const spec = marketSpec(marketKey);
  if (spec?.sport === "basketball" && (option.period === "second_half" || option.period === "q4")) {
    const tramo = option.period === "q4" ? "El último cuarto" : "La segunda mitad";
    return `${tramo} se cuenta sin la prórroga; el partido completo, con ella. Tu casa puede contarla: revisa sus reglas antes de apostar.`;
  }
  if (option.period === "set") return "Si ese set no llega a jugarse, la apuesta se devuelve.";
  if (marketKey === "basketball.team_rebounds" || marketKey === "basketball.team_assists") {
    const suelto =
      marketKey === "basketball.team_rebounds"
        ? " Los rebotes que la estadística oficial da al equipo y a ningún jugador no entran."
        : "";
    return `Se cuenta la suma de los jugadores de cada equipo, con la prórroga.${suelto} Tu casa puede contarlos de otra forma: revisa sus reglas antes de apostar.`;
  }
  const partes = spec?.quarterLines ? splitLine(option.line) : null;
  const signo = spec?.kind === "handicap";
  const cuarto = partes
    ? `Con una línea de cuarto, la mitad de la apuesta va a ${partes
        .map((p) => (signo ? formatSignedLine(p) : formatLine(p)))
        .join(" y la otra mitad a ")}. Si una se decide y la otra queda justo en la línea, es media ganada (se gana la mitad) o media perdida (se devuelve la mitad del monto). `
    : "";
  if (marketKey === "football.fouls" && option.period === "first_half") {
    return "Se cuentan las faltas como las publica el proveedor de datos, que no las manda por tiempo en todos los partidos ni ligas. Si a los 7 días no hay dato, la apuesta se devuelve. Tu casa puede contarlas de otra forma: revisa sus reglas antes de apostar.";
  }
  const noventa = "Cuenta el marcador de los 90 minutos más el tiempo agregado; la prórroga y los penales, no.";
  if (marketKey === "football.handicap") return `${cuarto}${noventa}`;
  if (spec?.sport === "football" && !marketNeedsLine(marketKey)) {
    return marketKey === "football.draw_no_bet" ? `Si el partido termina en empate, se devuelve. ${noventa}` : noventa;
  }
  if (spec?.unit === "tiros") {
    return "Los tiros se cuentan como los publica el proveedor de datos: a puerta, desviados y bloqueados. Tu casa puede contarlos de otra forma: revisa sus reglas antes de apostar.";
  }
  if (spec?.unit === "tiros a puerta") {
    return "Los tiros a puerta se cuentan como los publica el proveedor de datos. Tu casa puede contarlos de otra forma: revisa sus reglas antes de apostar.";
  }
  if (spec?.unit === "tarjetas amarillas") {
    return `${cuarto}Aquí solo se cuentan amarillas: si tu casa suma las rojas, no es la misma apuesta. Se cuentan como las publica el proveedor de datos. La segunda amarilla a un jugador cuenta como una amarilla más (la roja que trae va aparte), y una roja directa no suma amarillas. En su conteo no aparecen tarjetas al cuerpo técnico. Tu casa puede contarlas de otra forma: revisa sus reglas antes de apostar.`;
  }
  return null;
}

// ---------- En vivo (solo goles de fútbol) ----------

/** Una lectura más vieja no se usa: la misma regla del servidor (`core/sports_live.MAX_AGE`). */
export const LIVE_MAX_AGE_SECONDS = 90;

/** Si falla una consulta en vivo, cuánto esperar para la siguiente. */
export const LIVE_RETRY_SECONDS = 15;

/** En cuántos segundos la lectura cumple su plazo: pedirla antes devolvería la misma. */
export function nextLiveRead(refresh: number, age: number | null): number {
  return Math.max(refresh - (age ?? 0), Math.min(5, refresh));
}

/** De qué sale la estimación con el partido en juego. */
export const LIVE_BASIS =
  "los goles que esperaban las cuotas de antes del partido, el marcador y el tiempo que falta";

export function livePhaseLabel(phase: NonNullable<SportsLiveStatus["phase"]>, minute: number | null): string {
  if (phase === "halftime") return "Descanso";
  return minute === null ? "En juego" : `Minuto ${minute}`;
}

/** Por qué no se recomienda nada ahora mismo en vivo; null si se puede. */
export function livePause(live: SportsLiveStatus, age: number | null): { title: string; text: string } | null {
  if (live.status === "unavailable" || age === null || age > LIVE_MAX_AGE_SECONDS) {
    return {
      title: "Sin datos recientes del partido",
      text: "Las cuotas en vivo cambian en segundos: no se recomienda sobre una lectura vieja.",
    };
  }
  if (live.status === "suspended") {
    return {
      title: "Apuestas suspendidas",
      text: "En este momento no hay cuotas de goles abiertas para este partido.",
    };
  }
  if (live.status === "closed") {
    return live.phase
      ? {
          title: "Ya no se recomienda en este partido",
          text: "Las recomendaciones en vivo van hasta el minuto 75.",
        }
      : { title: "El partido no está en juego", text: "Se recomienda solo durante los dos tiempos y en el descanso." };
  }
  return null;
}

/** Cómo cerró una apuesta. Las medias solo ocurren con una línea de cuarto. */
export const SETTLEMENT_LABELS: Record<SportsBetItem["status"], string> = {
  pending: "Pendiente",
  won: "Ganada",
  lost: "Perdida",
  void: "Devuelta",
  half_won: "Media ganada",
  half_lost: "Media perdida",
};

const CLOSED_LABELS: Record<string, string> = {
  live: "Partido en juego",
  finished: "Partido terminado",
  postponed: "Partido aplazado",
  suspended: "Partido suspendido",
  cancelled: "Partido cancelado",
  abandoned: "Partido abandonado",
  retired: "Partido con retiro",
};

/** Si el partido ya no se ofrece para apostar, el estado que lo dice; si no, null. */
export function closedLabel(event: Pick<SportsEventItem, "status" | "starts_at">, now: number): string | null {
  if (event.status !== "scheduled") return CLOSED_LABELS[event.status] ?? "El partido ya no se ofrece";
  return new Date(event.starts_at).getTime() <= now ? "El partido ya empezó" : null;
}

/** Lo que el menú y el inicio leen de una apuesta, sencilla o combinada. */
export type BetLike = Pick<SportsBetItem, "status" | "created_at" | "settled_at" | "profit_cents" | "currency">;

/** Lo ganado o perdido con las apuestas liquidadas en los últimos `days` días. */
export function recentProfitCents(bets: BetLike[], now: number, days = 7): number {
  const desde = now - days * 24 * 60 * 60 * 1000;
  return bets.reduce(
    (total, b) =>
      b.settled_at && b.profit_cents !== null && new Date(b.settled_at).getTime() >= desde
        ? total + b.profit_cents
        : total,
    0,
  );
}

/** Lo que no distingue a un equipo de otro: conectores y siglas de club. */
const FILLER = /^(de|del|da|do|la|las|los|el|the|of|and|y|fc|cf|sc|ac|cd|ca|fk|sk|bk|bc)$/i;

/** Las iniciales de un equipo o un jugador, para cuando no hay escudo: "Real Madrid" → "RM". */
export function initials(name: string): string {
  const words = name.split(/[^\p{L}\p{N}]+/u).filter(Boolean);
  const main = words.filter((w) => !FILLER.test(w));
  const used = main.length > 0 ? main : words;
  const letters = used.length === 1 ? used[0].slice(0, 2) : used.slice(0, 2).map((w) => w[0]).join("");
  return letters.toUpperCase();
}
