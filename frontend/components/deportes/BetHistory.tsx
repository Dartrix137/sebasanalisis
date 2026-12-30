"use client";

/**
 * El historial de "Mis estadísticas": las apuestas sencillas y las combinadas juntas, la
 * más reciente primero, con filtros por estado, deporte y mercado que se combinan. Cada una
 * lleva los escudos, la selección, la cuota, la fecha y el resultado, y se corrige con
 * motivo (`PATCH /sports/bets/{id}` y `/sports/parlays/{id}`).
 */

import { useState } from "react";

import { BetCorrectionForm } from "@/components/deportes/BetCorrectionForm";
import { registeredStake } from "@/components/deportes/BetForm";
import { EventCrests } from "@/components/deportes/Crest";
import { SportTabs } from "@/components/deportes/SportsShell";
import { Button, Card, CardHeader } from "@/components/ui";
import { sportsApi } from "@/lib/api-client";
import { formatMoney } from "@/lib/money";
import {
  SETTLEMENT_LABELS,
  SPORTS,
  baseMarket,
  competitionLabel,
  formatDateTime,
  formatOdds,
  marketLabel,
  matchScore,
  matchTime,
  optionLabel,
  splitLine,
  sportLabel,
} from "@/lib/sports";
import { useSession } from "@/lib/session";
import type { SportsBetItem, SportsParlayCorrection, SportsParlayItem } from "@/lib/types/sports";

type Filtro = "todas" | "pending" | "won" | "lost" | "void";

/** Filas del historial a la vista; el resto, con "Ver más". */
const HISTORIAL_A_LA_VISTA = 10;

/** Lo que se apostó: la apuesta, o cada selección de una combinada. */
type Opcion = Pick<SportsBetItem, "event" | "market_key">;

const opciones = (f: Fila): Opcion[] => (f.kind === "bet" ? [f.bet] : f.parlay.legs);

/** El color va siempre con su texto. */
const COLOR: Record<SportsBetItem["status"], string> = {
  pending: "text-signal-caution",
  won: "text-signal-strong",
  half_won: "text-signal-strong",
  lost: "text-table-red",
  half_lost: "text-table-red",
  void: "text-muted",
};

type Fila = { kind: "bet"; bet: SportsBetItem } | { kind: "parlay"; parlay: SportsParlayItem };

export function BetHistory({
  bets,
  parlays,
  conEtapa,
  askCurrency,
  onCorrected,
}: {
  bets: SportsBetItem[];
  parlays: SportsParlayItem[];
  /** Con todas las etapas a la vez, cada saldo dice de cuál es. */
  conEtapa: boolean;
  /** La cuenta no tiene moneda: agregar el primer monto la pide. */
  askCurrency: boolean;
  onCorrected: () => void;
}) {
  const [filtro, setFiltro] = useState<Filtro>("todas");
  const [deporte, setDeporte] = useState("");
  const [mercado, setMercado] = useState("");
  const [visibles, setVisibles] = useState(HISTORIAL_A_LA_VISTA);
  // Las sencillas y las combinadas juntas, de la más reciente a la más vieja.
  const todas: Fila[] = [
    ...bets.map((bet): Fila => ({ kind: "bet", bet })),
    ...parlays.map((parlay): Fila => ({ kind: "parlay", parlay })),
  ].sort((a, b) => {
    const at = a.kind === "bet" ? a.bet.created_at : a.parlay.created_at;
    const bt = b.kind === "bet" ? b.bet.created_at : b.parlay.created_at;
    return new Date(bt).getTime() - new Date(at).getTime();
  });
  // En el filtro, una media ganada va con las ganadas y una media perdida con las perdidas.
  const estado = (f: Fila): Filtro => {
    const s = f.kind === "bet" ? f.bet.status : f.parlay.status;
    return s === "half_won" ? "won" : s === "half_lost" ? "lost" : s;
  };
  // Una combinada está en un filtro si lo está alguna de sus selecciones.
  const conDeporte = (o: Opcion) => !deporte || o.event.sport === deporte;
  const conMercado = (o: Opcion) => !mercado || baseMarket(o.market_key) === mercado;
  const deportes = SPORTS.filter((d) => todas.some((f) => opciones(f).some((o) => o.event.sport === d.value)));
  const mercados = [
    ...new Set(todas.flatMap((f) => opciones(f).filter(conDeporte).map((o) => baseMarket(o.market_key)))),
  ].sort((a, b) => marketLabel(a).localeCompare(marketLabel(b), "es"));
  const lista = todas.filter(
    (f) => (filtro === "todas" || estado(f) === filtro) && opciones(f).some((o) => conDeporte(o) && conMercado(o)),
  );
  const restantes = lista.length - visibles;

  return (
    <Card>
      <CardHeader title="Historial" />
      <SportTabs
        label="Filtrar historial"
        options={[
          { value: "todas", label: "Todas" },
          { value: "pending", label: "Pendientes" },
          { value: "won", label: "Ganadas" },
          { value: "lost", label: "Perdidas" },
          { value: "void", label: "Devueltas" },
        ]}
        value={filtro}
        onChange={(f) => {
          setFiltro(f);
          setVisibles(HISTORIAL_A_LA_VISTA);
        }}
      />
      <div className="mt-3 grid gap-3 sm:grid-cols-2">
        <Filtrar
          label="Deporte"
          value={deporte}
          options={deportes}
          onChange={(v) => {
            setDeporte(v);
            setMercado("");
            setVisibles(HISTORIAL_A_LA_VISTA);
          }}
        />
        <Filtrar
          label="Mercado"
          value={mercado}
          options={mercados.map((m) => ({ value: m, label: marketLabel(m) }))}
          onChange={(v) => {
            setMercado(v);
            setVisibles(HISTORIAL_A_LA_VISTA);
          }}
        />
      </div>
      {lista.length === 0 ? (
        <p className="mt-4 text-sm text-muted">No hay apuestas con esos filtros.</p>
      ) : (
        <ul data-testid="historial" className="mt-4 space-y-3">
          {lista.slice(0, visibles).map((f) =>
            f.kind === "bet" ? (
              <BetRow key={f.bet.id} bet={f.bet} conEtapa={conEtapa} askCurrency={askCurrency} onCorrected={onCorrected} />
            ) : (
              <ParlayRow key={f.parlay.id} parlay={f.parlay} conEtapa={conEtapa} askCurrency={askCurrency} onCorrected={onCorrected} />
            ),
          )}
        </ul>
      )}
      {restantes > 0 ? (
        <Button
          variant="ghost"
          className="mt-3 w-full sm:w-auto"
          onClick={() => setVisibles((v) => v + HISTORIAL_A_LA_VISTA)}
        >
          Ver más ({restantes})
        </Button>
      ) : null}
    </Card>
  );
}

function Filtrar({
  label,
  value,
  options,
  onChange,
}: {
  label: string;
  value: string;
  options: { value: string; label: string }[];
  onChange: (value: string) => void;
}) {
  return (
    <label className="block">
      <span className="mb-1.5 block text-sm font-bold text-white">{label}</span>
      <select
        value={value}
        onChange={(e) => onChange(e.target.value)}
        className="min-h-12 w-full rounded-lg border border-edge bg-ink-sunken px-3.5 py-2.5 text-base text-white outline-none focus:border-gold/60 sm:text-sm"
      >
        <option value="">Todos</option>
        {options.map((o) => (
          <option key={o.value} value={o.value}>
            {o.label}
          </option>
        ))}
      </select>
    </label>
  );
}

/** Lo que cambió en una corrección, campo por campo: "cuota 2,00 → 2,10". */
function cambios(c: SportsBetItem["corrections"][number], currency: string | null): string[] {
  const lista: string[] = [];
  if (c.odds_before !== null && c.odds_after !== null) {
    lista.push(`cuota ${formatOdds(c.odds_before)} → ${formatOdds(c.odds_after)}`);
  }
  if (c.stake_after_cents !== null && currency !== null) {
    lista.push(`monto ${c.stake_before_cents === null ? "sin indicar" : formatMoney(c.stake_before_cents, currency)} → ${formatMoney(c.stake_after_cents, currency)}`);
  }
  if (c.status_before !== null && c.status_after !== null) {
    lista.push(`resultado ${SETTLEMENT_LABELS[c.status_before].toLowerCase()} → ${SETTLEMENT_LABELS[c.status_after].toLowerCase()}`);
  }
  return lista;
}

function BetRow({
  bet: b,
  conEtapa,
  askCurrency,
  onCorrected,
}: {
  bet: SportsBetItem;
  conEtapa: boolean;
  askCurrency: boolean;
  onCorrected: () => void;
}) {
  const { withToken } = useSession();
  const [open, setOpen] = useState(false);

  return (
    <li className="border-t border-edge pt-3 first:border-0 first:pt-0">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <div className="mb-1.5">
            <EventCrests event={b.event} />
          </div>
          <p className="text-sm font-bold text-white">
            {b.event.home} vs. {b.event.away}
          </p>
          <InfoPartido event={b.event} />
          <p className="mt-1 text-xs text-muted">
            {optionLabel(b, b.event)} · cuota {formatOdds(b.odds)} · {registeredStake(b)}
          </p>
          <p className="text-xs text-muted">Registrada el {formatDateTime(b.created_at)}</p>
          <Correcciones item={b} />
        </div>
        <Resultado item={b} conEtapa={conEtapa} />
      </div>
      {open ? (
        <BetCorrectionForm
          hasStake={b.stake_cents !== null}
          askCurrency={askCurrency}
          submit={(body) => withToken((t) => sportsApi.correctBet(t, b.id, body))}
          onDone={() => {
            setOpen(false);
            onCorrected();
          }}
          onCancel={() => setOpen(false)}
          quarterLine={splitLine(b.line) !== null}
          failure="No se pudo corregir la apuesta"
        />
      ) : (
        <CorregirBoton onClick={() => setOpen(true)} />
      )}
    </li>
  );
}

/** Deporte, liga, cuándo es o fue el partido y cómo terminó. */
function InfoPartido({ event }: { event: SportsBetItem["event"] }) {
  const score = matchScore(event);
  return (
    <p className="text-xs text-muted" data-testid="info-partido">
      {sportLabel(event.sport)} · {competitionLabel(event)}
      <span className="block">{matchTime(event)}</span>
      {score ? <span className="block">{score}</span> : null}
    </p>
  );
}

function CorregirBoton({ onClick }: { onClick: () => void }) {
  return (
    <button type="button" onClick={onClick} className="mt-1 text-xs font-bold text-gold hover:text-gold-soft">
      Corregir
    </button>
  );
}

type Registro = Pick<
  SportsBetItem,
  "status" | "profit_cents" | "balance_after_cents" | "stage_number" | "currency" | "corrections" | "corrected_at" | "correction_reason"
>;

/** Lo que se corrigió, con el detalle plegado si hubo más de una corrección. */
function Correcciones({ item: b }: { item: Registro }) {
  if (b.corrections.length > 0) {
    return (
      <details className="mt-1 text-xs text-muted">
        <summary className="cursor-pointer">
          Corregida {b.corrections.length === 1 ? "una vez" : `${b.corrections.length} veces`}
        </summary>
        <ol className="mt-1 space-y-1" data-testid="correcciones">
          {b.corrections.map((c, i) => (
            <li key={`${c.at}-${i}`}>
              {formatDateTime(c.at)}: {cambios(c, b.currency).join("; ")}. Motivo: {c.reason}
            </li>
          ))}
        </ol>
      </details>
    );
  }
  return b.corrected_at ? <p className="text-xs text-muted">Corregida: {b.correction_reason}</p> : null;
}

/** El estado, la ganancia y el saldo de después, a la derecha de la fila. */
function Resultado({ item: b, conEtapa }: { item: Registro; conEtapa: boolean }) {
  return (
    <div className="ml-auto text-right">
      <p className={`text-sm font-bold ${COLOR[b.status]}`}>{SETTLEMENT_LABELS[b.status]}</p>
      {conEtapa ? <p className="text-xs text-muted">{b.stage_number === null ? "Sin capital" : `Etapa ${b.stage_number}`}</p> : null}
      {b.profit_cents !== null && b.currency !== null ? (
        <p className="text-xs tabular-nums text-muted">
          {b.profit_cents >= 0 ? "+" : ""}
          {formatMoney(b.profit_cents, b.currency)}
          {b.balance_after_cents !== null ? ` · saldo ${formatMoney(b.balance_after_cents, b.currency)}` : ""}
        </p>
      ) : null}
    </div>
  );
}

function ParlayRow({
  parlay: p,
  conEtapa,
  askCurrency,
  onCorrected,
}: {
  parlay: SportsParlayItem;
  conEtapa: boolean;
  askCurrency: boolean;
  onCorrected: () => void;
}) {
  const { withToken } = useSession();
  const [open, setOpen] = useState(false);
  const vigente = p.effective_odds !== null && p.effective_odds !== p.total_odds;

  return (
    <li className="border-t border-edge pt-3 first:border-0 first:pt-0" data-testid="fila-combinada">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="text-sm font-bold text-white">Combinada · {p.legs.length} selecciones</p>
          <p className="text-xs text-muted">
            cuota {formatOdds(p.total_odds)}
            {vigente && p.effective_odds !== null ? ` · cuota vigente ${formatOdds(p.effective_odds)}` : ""} ·{" "}
            {registeredStake(p)}
          </p>
          <p className="text-xs text-muted">Registrada el {formatDateTime(p.created_at)}</p>
          <details className="mt-1 text-xs text-muted">
            <summary className="cursor-pointer">Ver las selecciones</summary>
            <ol className="mt-1 space-y-2">
              {p.legs.map((l) => (
                <li key={l.event.id}>
                  <span className="mb-1 block">
                    <EventCrests event={l.event} />
                  </span>
                  <span className="font-bold text-white">
                    {l.event.home} vs. {l.event.away}
                  </span>
                  : {optionLabel(l, l.event)} · cuota {formatOdds(l.odds)} · {SETTLEMENT_LABELS[l.status].toLowerCase()}
                  <InfoPartido event={l.event} />
                </li>
              ))}
            </ol>
          </details>
          <Correcciones item={p} />
        </div>
        <Resultado item={p} conEtapa={conEtapa} />
      </div>
      {open ? (
        <BetCorrectionForm
          totalOdds
          hasStake={p.stake_cents !== null}
          askCurrency={askCurrency}
          hasVoidedLeg={p.legs.some((l) => l.status === "void")}
          // Las medias son solo de una línea de cuarto, que no va en combinadas: el formulario no las ofrece aquí.
          submit={(body) => withToken((t) => sportsApi.correctParlay(t, p.id, body as SportsParlayCorrection))}
          onDone={() => {
            setOpen(false);
            onCorrected();
          }}
          onCancel={() => setOpen(false)}
          failure="No se pudo corregir la combinada"
        />
      ) : (
        <CorregirBoton onClick={() => setOpen(true)} />
      )}
    </li>
  );
}
