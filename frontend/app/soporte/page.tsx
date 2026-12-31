/**
 * Ayuda y tutoriales (correcciones del cliente, 15; ajustes finales, p. 3).
 * Pública: el soporte lo necesita también quien no puede entrar a su cuenta. Los
 * tutoriales y los manuales en PDF solo salen a la cuenta con acceso.
 */

import { AppHeader } from "@/components/AppHeader";
import { HelpTutorials } from "@/components/guides/HelpTutorials";
import { SUPPORT_TELEGRAM } from "@/lib/support";

export default function SoportePage() {
  return (
    <>
      <AppHeader />
      <main className="mx-auto flex w-full max-w-2xl flex-1 flex-col px-4 pb-12 pt-8 sm:px-6">
        <h1 className="font-display text-4xl font-semibold leading-none tracking-tight">
          Ayuda y tutoriales
        </h1>
        <HelpTutorials manuals />
        <h2 className="mt-8 font-display text-2xl font-semibold leading-tight">Soporte</h2>
        <p className="mt-2 max-w-prose text-sm leading-relaxed text-muted">
          Escríbenos por Telegram para una duda, un problema con tu cuenta o tu pago, o una
          petición, queja o reclamo. Dinos el correo de tu cuenta y qué pasó.
        </p>
        <ul className="mt-4 grid gap-3 sm:grid-cols-2">
          {SUPPORT_TELEGRAM.map((usuario) => (
            <li key={usuario}>
              <a
                href={`https://t.me/${usuario}`}
                target="_blank"
                rel="noopener noreferrer"
                className="flex min-h-16 items-center justify-between gap-3 rounded-card border border-edge bg-ink-raised px-5 py-4 transition-colors hover:border-gold/60"
              >
                <span>
                  <span className="block text-xs text-muted">Telegram</span>
                  <span className="block font-bold text-white">@{usuario}</span>
                </span>
                <span aria-hidden className="text-muted">
                  ›
                </span>
              </a>
            </li>
          ))}
        </ul>
        <p className="mt-5 max-w-prose text-xs leading-relaxed text-muted">
          No compartas tu contraseña ni los datos de tu tarjeta por el chat.
        </p>
      </main>
    </>
  );
}
