"use client";

/**
 * Registrar en vivo: la opción que se está registrando queda aunque la recomendación
 * cambie, y la nueva se ofrece cuando la anterior ya se guardó. Un gol retira la
 * recomendación, pero no el formulario de una apuesta que el usuario ya hizo en su casa.
 */

import type { ReactNode } from "react";

import { BetForm } from "@/components/deportes/BetForm";
import { optionLabel } from "@/lib/sports";
import type { SportsBankrollResponse, SportsEvaluationItem, SportsEventItem } from "@/lib/types/sports";

/** Una recomendación en vivo ya guardada, con su partido. */
export interface LiveOption {
  id: string;
  event: SportsEventItem;
  option: SportsEvaluationItem;
}

/** La que el usuario está registrando. */
export interface Held extends LiveOption {
  registered: boolean;
}

export function LiveRegister({
  current,
  held,
  onHold,
  bankroll,
  onRegistered,
}: {
  current: LiveOption | null;
  held: Held | null;
  onHold: (held: Held) => void;
  bankroll: SportsBankrollResponse | null;
  onRegistered: () => void;
}) {
  const actual: Held | null = current ? { ...current, registered: false } : null;
  const items: Held[] = [];
  if (held) items.push(held);
  if (actual && (!held || (held.registered && held.id !== actual.id))) items.push(actual);

  return items.map((item): ReactNode => {
    const cambio = held === item && !item.registered && actual?.id !== item.id;
    return (
      <div key={item.id} className="mb-3 space-y-2">
        {cambio ? (
          <p className="text-sm text-white">
            La recomendación ya cambió. Registra esta apuesta solo si la hiciste en tu casa:{" "}
            <span className="font-bold">{optionLabel(item.option, item.event)}</span> ({item.event.home} vs.{" "}
            {item.event.away}).
          </p>
        ) : null}
        <BetForm
          event={item.event}
          option={item.option}
          analyzedOdds={item.option.odds}
          recommendationId={item.id}
          bankroll={bankroll}
          onOpen={() => onHold(item)}
          onRegistered={() => {
            onHold({ ...item, registered: true });
            onRegistered();
          }}
        />
      </div>
    );
  });
}
