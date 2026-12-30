"use client";

import { useState, type ReactNode } from "react";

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
