"use client";

/**
 * La mejor recomendación en vivo (`GET /sports/live/best`): una sola entre los partidos de
 * fútbol en juego, solo de goles, o ninguna. Se vuelve a consultar sola mientras la
 * pestaña esté a la vista. Que no haya partidos en juego y que no haya datos recientes se
 * dicen distinto. Si una consulta falla, la tarjeta sigue y su lectura envejece
 * (`livePause`).
 */

import { useEffect, useState } from "react";

import { AnalysisCard } from "@/components/deportes/AnalysisCard";
import { LiveRegister, type Held } from "@/components/deportes/LiveRegister";
import { Notice } from "@/components/deportes/Modality";
import { ErrorBox } from "@/components/ui";
import { ApiError, sportsApi } from "@/lib/api-client";
import { LIVE_RETRY_SECONDS, formatTime, nextLiveRead } from "@/lib/sports";
import { useSession } from "@/lib/session";
import type { SportsBankrollResponse, SportsLiveBestResponse } from "@/lib/types/sports";

const AVISO =
  "Solo goles de fútbol, hasta el minuto 75. Las cuotas en vivo cambian en segundos: compara la de tu casa antes de apostar.";

export function LiveBest({
  bankroll,
  onRegistered,
}: {
  bankroll: SportsBankrollResponse | null;
  onRegistered: () => void;
}) {
  const { withToken } = useSession();
  const [best, setBest] = useState<SportsLiveBestResponse | null>(null);
  const [receivedAt, setReceivedAt] = useState(0);
  const [held, setHeld] = useState<Held | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let vigente = true;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let proxima = 0;

    function programar(segundos: number) {
      clearTimeout(timer);
      proxima = Date.now() + segundos * 1000;
      timer = setTimeout(consultar, segundos * 1000);
    }

    function consultar() {
      if (document.hidden) return; // Al volver a la pestaña se consulta (`alVolver`).
      withToken((t) => sportsApi.liveBest(t))
        .then((r) => {
          if (!vigente) return;
          setReceivedAt(Date.now());
          setBest(r);
          setError(null);
          programar(nextLiveRead(r.refresh_seconds, r.live?.age_seconds ?? null));
        })
        .catch((e) => {
          if (!vigente) return;
          setError(e instanceof ApiError ? e.message : "No se pudo cargar la recomendación en vivo");
          programar(LIVE_RETRY_SECONDS);
        });
    }

    function alVolver() {
      if (Date.now() >= proxima && !document.hidden) consultar();
    }

    consultar();
    document.addEventListener("visibilitychange", alVolver);
    return () => {
      vigente = false;
      clearTimeout(timer);
      document.removeEventListener("visibilitychange", alVolver);
    };
  }, [withToken]);

  const rec = best?.recommendation ?? null;

  return (
    <section aria-labelledby="mejor-en-vivo" className="space-y-5">
      <h2 id="mejor-en-vivo" className="font-display text-2xl font-semibold leading-tight">
        Mejor recomendación en vivo
      </h2>
      {error ? <ErrorBox message={error} /> : null}
      {best === null && !error ? <p className="text-sm text-muted">Cargando…</p> : null}
      {best && rec ? (
        <AnalysisCard
          key={rec.event.id}
          event={rec.event}
          evaluation={rec.evaluation}
          oddsSource="market"
          oddsCapturedAt={best.read_at}
          bankroll={bankroll}
          live={best.live}
          receivedAt={receivedAt}
        />
      ) : null}
      {best && !rec ? <Notice {...sinRecomendacion(best)} /> : null}
      {/* Fuera de la tarjeta: si la recomendación pasa a otro partido, el formulario abierto no se pierde. */}
      <div>
        <LiveRegister
          current={rec ? { id: rec.id, event: rec.event, option: rec.evaluation } : null}
          held={held}
          onHold={setHeld}
          bankroll={bankroll}
          onRegistered={onRegistered}
        />
      </div>
      {best ? (
        <div className="space-y-1 text-xs leading-relaxed text-muted">
          {best.read_at ? <p>Datos leídos a las {formatTime(best.read_at)} (hora de Colombia).</p> : null}
          <p>{AVISO}</p>
        </div>
      ) : null}
    </section>
  );
}

function sinRecomendacion(best: SportsLiveBestResponse): { title: string; text: string } {
  const sola = "Esta pantalla se actualiza sola.";
  if (best.status === "unavailable") {
    return { title: "Sin datos en vivo recientes", text: `No se recomienda sobre una lectura vieja. ${sola}` };
  }
  if (best.status === "no_matches") {
    return {
      title: "No hay partidos en vivo",
      text: `Ahora no hay partidos de fútbol en juego que se puedan analizar. ${sola}`,
    };
  }
  const partidos = best.matches === 1 ? "Hay un partido en juego" : `Hay ${best.matches} partidos en juego`;
  return {
    title: "Sin recomendación en vivo",
    text: `${partidos} y ninguna opción se recomienda ahora: la sugerencia es no apostar. ${sola}`,
  };
}
