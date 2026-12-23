import type { ReactNode } from "react";

/** Un desplegable de la tarjeta. */
export function Fold({
  title,
  className = "",
  open = false,
  children,
}: {
  title: string;
  className?: string;
  open?: boolean;
  children: ReactNode;
}) {
  return (
    <details open={open} className={`${className} group rounded-lg border border-edge`}>
      <summary className="flex min-h-11 cursor-pointer items-center justify-between gap-3 px-3.5 py-2.5 text-sm font-bold text-white">
        {title}
        <span aria-hidden className="text-muted transition-transform group-open:rotate-180">
          ▾
        </span>
      </summary>
      <div className="px-3.5 pb-3.5">{children}</div>
    </details>
  );
}
