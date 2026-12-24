import { GameIcon } from "@/components/GameIcon";
import { SportIcon } from "@/components/SportIcon";
import { gameTitle } from "@/lib/game-modules";
import type { PlanResponse, PublicGameResponse } from "@/lib/types/billing";

/**
 * Qué incluye un plan (correcciones del cliente, 14). Sale de los juegos del
 * plan y de su estado real (D8): uno que todavía no abre dice "Próximamente",
 * para que nadie pague creyendo que ya puede entrar.
 *
 * `games` es null si el estado no se pudo leer: entonces solo se nombra lo que
 * trae el plan, si tiene lista propia (§7.4).
 */
export function PlanGames({
  plan,
  games,
}: {
  plan: PlanResponse;
  games: PublicGameResponse[] | null;
}) {
  if (games === null) {
    return !plan.all_games && plan.games.length > 0 ? (
      <p className="mt-4 text-sm text-white">Incluye: {plan.games.map((g) => g.name).join(", ")}</p>
    ) : null;
  }
  const included = plan.all_games
    ? games
    : games.filter((g) => plan.games.some((own) => own.id === g.id));
  if (included.length === 0) return null;
  return (
    <ul aria-label="Qué incluye" className="mt-4 space-y-3">
      {included.map((game) => {
        const soon = game.status !== "active";
        const sports = game.module === "sports";
        return (
          <li key={game.id} className="flex items-center gap-3">
            <span className={soon ? "text-muted" : "text-gold"}>
              {sports ? <SportIcon name="futbol" /> : <GameIcon icon={game.icon} />}
            </span>
            <span className="min-w-0 text-sm">
              <span className="block font-bold text-white">
                {gameTitle(game)}
                {soon ? <span className="font-normal text-muted"> · Próximamente</span> : null}
              </span>
              {sports ? (
                <span className="block text-xs text-muted">Fútbol, baloncesto y tenis</span>
              ) : null}
            </span>
          </li>
        );
      })}
    </ul>
  );
}
