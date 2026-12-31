"use client";

import { useId, useState, type ReactNode } from "react";

/** Un desplegable de la tarjeta. Con `lazy`, lo de adentro se monta la primera vez que se abre. */
export function Fold({
  title,
  className = "",
  open = false,
  lazy = false,
  onToggle,
  children,
}: {
  title: string;
  className?: string;
  open?: boolean;
  lazy?: boolean;
  onToggle?: (open: boolean) => void;
  children: ReactNode;
}) {
  const [mounted, setMounted] = useState(open || !lazy);
  return (
    <details
      open={open}
      onToggle={(e) => {
        if (e.currentTarget.open) setMounted(true);
        onToggle?.(e.currentTarget.open);
      }}
      className={`${className} rounded-lg border border-edge`}
    >
      <summary className="flex min-h-11 cursor-pointer items-center justify-between gap-3 px-3.5 py-2.5 text-sm font-bold text-white">
        <span>{title}</span>
        <span aria-hidden className="text-muted transition-transform [[open]>summary>&]:rotate-180">
          ▾
        </span>
      </summary>
      {mounted ? <div className="px-3.5 pb-3.5">{children}</div> : null}
    </details>
  );
}

/**
 * "Ver análisis detallado" de una tarjeta: el mismo botón abre lo de adentro justo debajo y
 * lo cierra. Uno solo por opción, cerrado al entrar.
 */
export function DetailToggle({ children }: { children: ReactNode }) {
  const [open, setOpen] = useState(false);
  const id = useId();
  return (
    <div className="mt-4">
      <button
        type="button"
        aria-expanded={open}
        aria-controls={id}
        onClick={() => setOpen(!open)}
        className="flex min-h-11 w-full items-center justify-center gap-2 rounded-lg border border-edge bg-ink-sunken px-3.5 py-2.5 text-sm font-bold text-white transition-colors hover:border-gold/50"
      >
        {open ? "Ocultar análisis detallado" : "Ver análisis detallado"}
        <span aria-hidden>{open ? "▲" : "▼"}</span>
      </button>
      <div id={id} hidden={!open} className="mt-2 rounded-lg border border-edge px-3.5 py-3.5">
        {children}
      </div>
    </div>
  );
}

/** Las reglas de devolución, detrás de un enlace discreto. */
export function RulesToggle({ children }: { children: ReactNode }) {
  const [open, setOpen] = useState(false);
  const id = useId();
  return (
    <div className="mt-1">
      <button
        type="button"
        aria-expanded={open}
        aria-controls={id}
        onClick={() => setOpen(!open)}
        className="min-h-11 text-left text-xs text-muted underline decoration-muted/40 underline-offset-4 transition-colors hover:text-white"
      >
        Consultar reglas de devolución
      </button>
      <div id={id} hidden={!open} className="space-y-2 pb-1 text-xs leading-relaxed text-muted">
        {children}
      </div>
    </div>
  );
}
