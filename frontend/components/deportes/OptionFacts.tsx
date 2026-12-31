"use client";

/**
 * Los últimos partidos de los dos equipos, o del jugador, y en cuántos se cumplió la
 * opción, con sus promedios: "¿Por qué se recomienda?" o, si no se recomienda,
 * "Estadísticas relevantes". Van dentro de "Ver análisis detallado" (ajustes de interfaz
 * del cliente, 2026-12-30).
 *
 * Todo sale de `GET /sports/events/{id}/facts`, que lo cuenta con la misma regla con la
 * que se liquidan las apuestas. Sin datos suficientes, o si la consulta falla, no se
 * muestra nada: la tarjeta no depende de esto.
 *
 * Son datos que ya pasaron: se muestran igual cuando van en contra de la recomendación, y
 * la nota aclara que la estimación no sale de estas cuentas.
 */

import { useEffect, useState } from "react";

import { sportsApi } from "@/lib/api-client";
import { useSession } from "@/lib/session";
import { factsAverageText, factsHitText, factsNote, refereeText } from "@/lib/sports";
import type { SportsEvaluationItem, SportsEventItem, SportsFactsResponse } from "@/lib/types/sports";

/** Los datos de una opción; null mientras cargan, si no hay suficientes o con `skip`. */
export function useFacts(
  event: SportsEventItem,
  e: SportsEvaluationItem | null,
  skip: boolean,
): SportsFactsResponse | null {
  const { withToken } = useSession();
  const [loaded, setLoaded] = useState<{ key: string; facts: SportsFactsResponse } | null>(null);
  let key = "";
  if (e && !skip) {
    const query = new URLSearchParams({ market_key: e.market_key, selection: e.selection, period: e.period });
    if (e.line !== null) query.set("line", String(e.line));
    if (e.set_number !== null) query.set("set_number", String(e.set_number));
    if (e.player_id !== null) query.set("player_id", e.player_id);
    key = `${event.id}?${query}`;
  }

  useEffect(() => {
    if (!key) return;
    let vigente = true;
    const [id, search] = key.split("?");
    withToken((t) => sportsApi.facts(t, id, search))
      .then((facts) => {
        if (vigente) setLoaded({ key, facts });
      })
      .catch(() => {
        // Es un respaldo: sin él, la tarjeta sigue completa.
      });
    return () => {
      vigente = false;
    };
  }, [key, withToken]);

  const facts = key && loaded?.key === key ? loaded.facts : null;
  return facts && (facts.teams.length > 0 || facts.player) ? facts : null;
}

/** Los últimos partidos, vayan a favor o en contra. */
export function OptionFacts({
  event,
  evaluation: e,
  facts,
  recommended,
}: {
  event: SportsEventItem;
  evaluation: SportsEvaluationItem;
  facts: SportsFactsResponse;
  recommended: boolean;
}) {
  const referee = refereeText(e.market_key, facts.referee);
  return (
    <section data-testid="datos-opcion">
      <h3 className="mb-2 text-sm font-bold text-white">
        {recommended ? "¿Por qué se recomienda?" : "Estadísticas relevantes"}
      </h3>
      {facts.player ? (
        <Bloque
          title={e.player_name ?? "Jugador"}
          games={facts.player.games}
          hit={factsHitText(e, event, facts.player)}
          lines={[factsAverageText.player(e, facts.player)]}
        />
      ) : (
        <div className="grid gap-4 sm:grid-cols-2">
          {facts.teams.map((team) => (
            <Bloque
              key={team.side}
              title={team.side === "home" ? event.home : event.away}
              games={team.games}
              hit={factsHitText(e, event, team)}
              lines={[
                team.averages ? factsAverageText.team(e, team.averages) : null,
                team.venue ? factsAverageText.venue(team.side, team.venue) : null,
              ]}
            />
          ))}
        </div>
      )}
      {referee ? <p className="mt-3 text-sm text-white">{referee}</p> : null}
      <p className="mt-3 text-xs leading-relaxed text-muted">{factsNote(event.sport)}</p>
    </section>
  );
}

function Bloque({ title, games, hit, lines }: { title: string; games: number; hit: string; lines: (string | null)[] }) {
  return (
    <section aria-label={title}>
      <h4 className="text-sm font-bold text-white">{title}</h4>
      <p className="text-xs text-muted">Últimos {games} partidos</p>
      <p className="mt-1.5 text-sm text-white">{hit}</p>
      {lines.map((line) =>
        line ? (
          <p key={line} className="mt-1 text-sm tabular-nums text-muted">
            {line}
          </p>
        ) : null,
      )}
    </section>
  );
}
