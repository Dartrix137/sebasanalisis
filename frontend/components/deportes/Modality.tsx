"use client";

/**
 * "Prepartido" o "En vivo": el selector de las tres pantallas de deportes, y el aviso de
 * lo que no se puede analizar. Qué cubre cada deporte lo dice el servidor
 * (`GET /sports/modalities`): `none` es que no hay datos o modelo, y `off`, que el
 * administrador lo apagó.
 */

import { useEffect, useState } from "react";

import { SportTabs } from "@/components/deportes/SportsShell";
import { Card } from "@/components/ui";
import { sportsApi } from "@/lib/api-client";
import { sportLabel, type Sport } from "@/lib/sports";
import { useSession } from "@/lib/session";
import type { SportsModalityItem } from "@/lib/types/sports";

export type Modality = "prematch" | "live";

const OPTIONS: { value: Modality; label: string }[] = [
  { value: "prematch", label: "Prepartido" },
  { value: "live", label: "En vivo" },
];

export function ModalityTabs({ value, onChange }: { value: Modality; onChange: (value: Modality) => void }) {
  return <SportTabs label="Modalidad" options={OPTIONS} value={value} onChange={onChange} />;
}

/** Null mientras carga o si no se pudo leer: entonces manda lo que responda cada consulta. */
export function useModalities(): SportsModalityItem[] | null {
  const { withToken } = useSession();
  const [items, setItems] = useState<SportsModalityItem[] | null>(null);
  useEffect(() => {
    withToken((t) => sportsApi.modalities(t))
      .then((r) => setItems(r.sports))
      .catch(() => undefined);
  }, [withToken]);
  return items;
}

const NO_COVERAGE: Partial<Record<Sport, string>> = {
  basketball: "No tenemos cuotas en vivo de baloncesto. Puedes analizar sus partidos antes de que empiecen.",
  tennis: "Por ahora el tenis se analiza solo antes del partido.",
};

/** Por qué no hay nada que ver de ese deporte en esa modalidad; null si se puede. */
export function modalityNotice(
  items: SportsModalityItem[] | null,
  sport: Sport,
  modality: Modality,
): { title: string; text: string } | null {
  const state = items?.find((i) => i.sport === sport)?.[modality];
  if (state === "none") return { title: "Sin cobertura en vivo", text: NO_COVERAGE[sport] ?? "" };
  if (state === "off") {
    return {
      title: "No disponible por ahora",
      text: `${sportLabel(sport)} ${modality === "live" ? "en vivo" : "antes del partido"} está en pausa. Vuelve más tarde.`,
    };
  }
  return null;
}

export function Notice({ title, text }: { title: string; text: string }) {
  return (
    <Card>
      <div role="status">
        <p className="text-2xl font-bold text-white">{title}</p>
        <p className="mt-2 text-sm text-white">{text}</p>
      </div>
    </Card>
  );
}
