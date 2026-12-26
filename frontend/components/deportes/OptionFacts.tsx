"use client";

/**
 * "¿Por qué recomendamos esta apuesta?": los últimos partidos de los dos
 * equipos, o del jugador, y en cuántos se cumplió la opción.
 *
 * Todo sale de `GET /sports/events/{id}/facts`, que lo cuenta con la misma regla
 * con la que se liquidan las apuestas. Sin datos suficientes, o si la consulta
 * falla, no se muestra nada: la tarjeta no depende de esto.
 *
 * Son datos que ya pasaron: se muestran igual cuando van en contra de la
 * recomendación, y la nota aclara que la estimación no sale de estas cuentas.
 */

import { useEffect, useState } from "react";

import { Fold } from "@/components/deportes/Fold";
import { sportsApi } from "@/lib/api-client";
import { useSession } from "@/lib/session";
import { factsAverageText, factsHitText, factsNote } from "@/lib/sports";
import type { SportsEvaluationItem, SportsEventItem, SportsFactsResponse } from "@/lib/types/sports";

export function OptionFacts({
  event,
  evaluation: e,
  recommended = false,
  open = recommended,
  className = "mt-3",
}: {
  event: SportsEventItem;
  evaluation: SportsEvaluationItem;
  recommended?: boolean;
  open?: boolean;
  className?: string;
}) {
  const { withToken } = useSession();
  const query = new URLSearchParams({ market_key: e.market_key, selection: e.selection, period: e.period });
  if (e.line !== null) query.set("line", String(e.line));
  if (e.set_number !== null) query.set("set_number", String(e.set_number));
  if (e.player_id !== null) query.set("player_id", e.player_id);
  const key = `${event.id}?${query}`;
  const [loaded, setLoaded] = useState<{ key: string; facts: SportsFactsResponse } | null>(null);

  useEffect(() => {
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

  const facts = loaded?.key === key ? loaded.facts : null;
  if (!facts || (facts.teams.length === 0 && !facts.player)) return null;
  const title = recommended
    ? "¿Por qué recomendamos esta apuesta?"
    : facts.player
      ? "Últimos partidos del jugador"
      : event.sport === "tennis"
        ? "Últimos partidos de los dos jugadores"
        : "Últimos partidos de los dos equipos";
  return (
    <Fold title={title} className={className} open={open}>
      <div data-testid="datos-opcion">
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
        <p className="mt-3 text-xs leading-relaxed text-muted">{factsNote(event.sport)}</p>
      </div>
    </Fold>
  );
}

function Bloque({ title, games, hit, lines }: { title: string; games: number; hit: string; lines: (string | null)[] }) {
  return (
    <section aria-label={title}>
      <h3 className="text-sm font-bold text-white">{title}</h3>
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
