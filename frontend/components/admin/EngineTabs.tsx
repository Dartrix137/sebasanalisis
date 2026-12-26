"use client";

/** Motor: la ruleta y los deportes se miden por separado, cada uno en su página. */

import Link from "next/link";
import { usePathname } from "next/navigation";

const TABS = [
  { href: "/admin/motor", label: "Ruleta" },
  { href: "/admin/motor/deportes", label: "Deportes" },
] as const;

export function EngineTabs() {
  const pathname = usePathname();
  return (
    <nav aria-label="Motor" className="mt-4 flex gap-2">
      {TABS.map((t) => (
        <Link
          key={t.href}
          href={t.href}
          aria-current={pathname === t.href ? "page" : undefined}
          className={`inline-flex min-h-11 items-center rounded-lg border px-4 text-sm font-bold ${
            pathname === t.href
              ? "border-gold/60 bg-gold/15 text-gold"
              : "border-edge bg-ink-sunken text-muted hover:text-white"
          }`}
        >
          {t.label}
        </Link>
      ))}
    </nav>
  );
}
