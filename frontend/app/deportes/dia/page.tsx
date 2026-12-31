"use client";

/**
 * Recomendaciones del día (modo 1). Una sola por deporte, o ninguna: la **vigente**, que el
 * servidor revisa cada 15 minutos (`GET /sports/daily`). "Todos" muestra la de cada deporte
 * que tenga una, sin elegir entre ellas (`GET /sports/daily/overall`; ajustes de interfaz
 * del cliente, 2026-12-30). Sin ninguna se dice que no hay, sin ofrecer otra a cambio. La
 * pantalla se actualiza sola. Nunca "picks", "fijas" ni "tipster".
 *
 * "En vivo" es otra recomendación, que se mide aparte: la mejor entre los partidos de
 * fútbol en juego (`LiveBest`). Los otros deportes dicen que no tienen cobertura.
 */

import { useCallback, useEffect, useState } from "react";

import { AccessGate } from "@/components/AccessGate";
import { AnalysisCard } from "@/components/deportes/AnalysisCard";
import { BetForm } from "@/components/deportes/BetForm";
import { LiveBest } from "@/components/deportes/LiveBest";
import { ModalityTabs, Notice, modalityNotice, useModalities, type Modality } from "@/components/deportes/Modality";
import { SportTabs, SportsShell } from "@/components/deportes/SportsShell";
import { ErrorBox } from "@/components/ui";
import { ApiError, sportsApi } from "@/lib/api-client";
import { SPORTS, formatTime, type Sport } from "@/lib/sports";
import { useSession } from "@/lib/session";
import type { SportsBankrollResponse, SportsDailyRecommendation, SportsDailyResponse } from "@/lib/types/sports";

type Alcance = Sport | "all";

const ALCANCES: { value: Alcance; label: string; icon: string }[] = [
  { value: "all", label: "Todos", icon: "⭐" },
  ...SPORTS,
];

/** Cada cuánto se vuelve a mirar: la revisión corre cada 15 minutos. */
const VIGENTE_MS = 2 * 60_000;
const PENDIENTE_MS = 30_000;

/** Lo que muestra la pantalla, sea de un deporte o de todos. */
type Vista = {
  status: SportsDailyResponse["status"];
  recs: { rec: SportsDailyRecommendation; oddsCapturedAt: string | null }[];
  /** La revisión más vieja de las que se muestran. */
  updatedAt: string | null;
};

/** Las recomendaciones de unos deportes, con la hora que vale para todas. */
function vistaDe(status: Vista["status"], sports: SportsDailyResponse[], updatedAt: string | null): Vista {
  const con = sports.filter((s) => s.recommendation !== null);
  const horas = con.flatMap((s) => s.updated_at ?? []).sort((a, b) => Date.parse(a) - Date.parse(b));
  return {
    status,
    recs: con.flatMap((s) => (s.recommendation ? { rec: s.recommendation, oddsCapturedAt: s.odds_captured_at } : [])),
    updatedAt: horas[0] ?? updatedAt,
  };
}

export default function DiaPage() {
  return (
    <AccessGate>
      <SportsShell
        title="Recomendaciones del día"
        gold
      >
        <Dia />
      </SportsShell>
    </AccessGate>
  );
}

function Dia() {
  const { withToken } = useSession();
  const [modality, setModality] = useState<Modality>("prematch");
  const [bankroll, setBankroll] = useState<SportsBankrollResponse | null>(null);

  const loadBankroll = useCallback(() => {
    withToken((t) => sportsApi.bankroll(t))
      .then(setBankroll)
      .catch(() => setBankroll(null));
  }, [withToken]);

  useEffect(loadBankroll, [loadBankroll]);

  return (
    <div className="space-y-5">
      <ModalityTabs value={modality} onChange={setModality} />
      {modality === "prematch" ? (
        <Prepartido bankroll={bankroll} onRegistered={loadBankroll} />
      ) : (
        <EnVivo bankroll={bankroll} onRegistered={loadBankroll} />
      )}
    </div>
  );
}

type Cuenta = { bankroll: SportsBankrollResponse | null; onRegistered: () => void };

function EnVivo({ bankroll, onRegistered }: Cuenta) {
  const [sport, setSport] = useState<Sport>("football");
  const notice = modalityNotice(useModalities(), sport, "live");
  return (
    <div className="space-y-5">
      <SportTabs label="Deporte" options={SPORTS} value={sport} onChange={setSport} />
      {notice ? <Notice {...notice} /> : sport === "football" ? <LiveBest bankroll={bankroll} onRegistered={onRegistered} /> : null}
    </div>
  );
}

function Prepartido({ bankroll, onRegistered }: Cuenta) {
  const { withToken } = useSession();
  const [alcance, setAlcance] = useState<Alcance>("all");
  const [vista, setVista] = useState<Vista | null>(null);
  const [error, setError] = useState<string | null>(null);
  const modalities = useModalities();
  const notice = alcance === "all" ? null : modalityNotice(modalities, alcance, "prematch");

  useEffect(() => {
    let vigente = true;
    let cargando = false;
    let ultima = 0;
    let siguiente: ReturnType<typeof setTimeout> | undefined;

    async function pedir(): Promise<Vista> {
      if (alcance !== "all") {
        const d = await withToken((t) => sportsApi.daily(t, alcance));
        return vistaDe(d.status, [d], d.updated_at);
      }
      const d = await withToken((t) => sportsApi.dailyOverall(t));
      return vistaDe(d.status, d.sports, d.updated_at);
    }

    async function cargar() {
      if (cargando) return;
      cargando = true;
      clearTimeout(siguiente);
      let espera = VIGENTE_MS;
      try {
        const v = await pedir();
        if (!vigente) return;
        setVista(v);
        setError(null);
        if (v.status === "pending") espera = PENDIENTE_MS;
      } catch (e) {
        if (!vigente) return;
        // Lo que se veía puede ser de un partido que ya empezó: no se deja a la vista.
        setVista(null);
        setError(e instanceof ApiError ? e.message : "No se pudo cargar la recomendación del día");
      } finally {
        cargando = false;
        ultima = Date.now();
      }
      siguiente = setTimeout(cargar, espera);
    }

    // Al volver a la pestaña, enseguida: en segundo plano los temporizadores se atrasan.
    function alVolver() {
      if (document.visibilityState === "visible" && Date.now() - ultima > PENDIENTE_MS) void cargar();
    }

    setVista(null);
    setError(null);
    void cargar();
    document.addEventListener("visibilitychange", alVolver);
    return () => {
      vigente = false;
      clearTimeout(siguiente);
      document.removeEventListener("visibilitychange", alVolver);
    };
  }, [withToken, alcance]);

  return (
    <div className="space-y-5">
      <SportTabs label="Deporte" options={ALCANCES} value={alcance} onChange={setAlcance} />
      {error ? <ErrorBox message={error} /> : null}
      {vista === null && !error ? <p className="text-sm text-muted">Cargando…</p> : null}

      {vista?.recs.map(({ rec, oddsCapturedAt }) => (
        <AnalysisCard
          key={rec.id}
          event={rec.event}
          evaluation={rec.evaluation}
          oddsSource="market"
          oddsCapturedAt={oddsCapturedAt}
          bankroll={bankroll}
          headline="Mejor apuesta del día"
        >
          <BetForm
            event={rec.event}
            option={rec.evaluation}
            analyzedOdds={rec.evaluation.odds}
            recommendationId={rec.id}
            bankroll={bankroll}
            onRegistered={onRegistered}
          />
        </AnalysisCard>
      ))}

      {vista && vista.recs.length === 0 ? (
        notice ? (
          <Notice {...notice} />
        ) : vista.status === "pending" ? (
          <Notice
            title="Analizando los partidos del día"
            text="Estamos buscando la oportunidad más destacada entre los partidos disponibles."
          />
        ) : (
          <Notice
            title="Sin recomendaciones disponibles"
            text="Por ahora no hay partidos con una opción válida. Consulta más tarde."
          />
        )
      ) : null}

      {vista?.updatedAt ? (
        <p className="text-xs text-muted">Actualizado a las {formatTime(vista.updatedAt)} (hora de Colombia).</p>
      ) : null}
    </div>
  );
}
