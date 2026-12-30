"use client";

/**
 * La mejor apuesta del día (modo 1; el acceso del menú se llama "Recomendaciones del
 * día"). Una sola por deporte, o ninguna: la **vigente**, que el servidor revisa cada 15
 * minutos (`GET /sports/daily`). "Todos" muestra la mejor de las de cada deporte, elegida
 * con la misma regla (`GET /sports/daily/overall`). Sin ninguna se dice que no hay, sin
 * ofrecer otra a cambio. La pantalla se actualiza sola. Nunca "picks", "fijas" ni "tipster".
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

const AVISO =
  "Recomendaciones basadas en análisis estadístico. No aseguran resultados. Apuesta con responsabilidad.";

/** Lo que muestra la pantalla, sea de un deporte o de todos. */
type Vista = {
  status: SportsDailyResponse["status"];
  rec: SportsDailyRecommendation | null;
  oddsCapturedAt: string | null;
  updatedAt: string | null;
};

export default function DiaPage() {
  return (
    <AccessGate>
      <SportsShell
        title="La mejor apuesta del día"
        gold
        intro="Descubre la recomendación más destacada del día según nuestro análisis estadístico."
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
        return { status: d.status, rec: d.recommendation, oddsCapturedAt: d.odds_captured_at, updatedAt: d.updated_at };
      }
      const d = await withToken((t) => sportsApi.dailyOverall(t));
      const elegida = d.sports.find((x) => x.sport === d.sport);
      return {
        status: d.status,
        rec: d.recommendation,
        oddsCapturedAt: elegida?.odds_captured_at ?? null,
        updatedAt: d.updated_at,
      };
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

      {vista?.rec ? (
        <AnalysisCard
          key={vista.rec.id}
          event={vista.rec.event}
          evaluation={vista.rec.evaluation}
          oddsSource="market"
          oddsCapturedAt={vista.oddsCapturedAt}
          bankroll={bankroll}
        >
          <BetForm
            event={vista.rec.event}
            option={vista.rec.evaluation}
            analyzedOdds={vista.rec.evaluation.odds}
            recommendationId={vista.rec.id}
            bankroll={bankroll}
            onRegistered={onRegistered}
          />
        </AnalysisCard>
      ) : null}

      {vista && !vista.rec ? (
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

      {vista ? (
        <div className="space-y-1 text-xs leading-relaxed text-muted">
          {vista.updatedAt ? <p>Actualizado a las {formatTime(vista.updatedAt)} (hora de Colombia).</p> : null}
          <p>{AVISO}</p>
        </div>
      ) : null}
    </div>
  );
}
