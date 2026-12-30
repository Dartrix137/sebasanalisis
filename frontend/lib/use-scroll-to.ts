"use client";

import { useEffect, useRef } from "react";

/** Baja la pantalla al elemento cuando aparece un resultado nuevo (`id`). */
export function useScrollTo(id: string | undefined) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (id) ref.current?.scrollIntoView({ block: "start", behavior: "smooth" });
  }, [id]);
  return ref;
}
