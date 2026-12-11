"use client";

/**
 * Deportes (Fase 6, tarea 11): el menú de las tres modalidades y las dos
 * funciones complementarias (§11.3 de los requerimientos del cliente).
 */

import Link from "next/link";

import { AccessGate } from "@/components/AccessGate";
import { SportsShell } from "@/components/deportes/SportsShell";

const OPCIONES = [
  {
    href: "/deportes/dia",
    titulo: "Recomendaciones del día",
    texto: "Una sola opción del día por deporte, si alguna llega a su cuota mínima. Si ninguna llega, lo dice.",
  },
  {
    href: "/deportes/partido",
    titulo: "Analizar un partido",
    texto: "Elige un partido y revisa sus mercados: se destaca el mejor, o No apostar.",
  },
  {
    href: "/deportes/mi-apuesta",
    titulo: "Analizar mi apuesta",
    texto: "Escribe el mercado, la línea y la cuota de tu casa, y mira si la cuota paga más que la estimación.",
  },
  {
    href: "/deportes/capital",
    titulo: "Gestión de capital",
    texto: "Tu capital, la apuesta fija o proporcional y tus límites de pérdida y de exposición.",
  },
  {
    href: "/deportes/estadisticas",
    titulo: "Mis estadísticas",
    texto: "Tus apuestas registradas, el saldo y el rendimiento, con las simuladas aparte.",
  },
];

export default function DeportesPage() {
  return (
    <AccessGate>
      <SportsShell
        title="Deportes"
        intro="Análisis estadístico de partidos de fútbol, baloncesto y tenis a partir de resultados anteriores. La decisión de apostar es siempre tuya."
        back={{ href: "/dashboard", label: "Volver al menú" }}
      >
        <ul className="grid gap-3 sm:grid-cols-2">
          {OPCIONES.map((o) => (
            <li key={o.href}>
              <Link
                href={o.href}
                className="block h-full rounded-card border border-edge bg-ink-raised p-5 transition-colors hover:border-gold/60"
              >
                <span className="font-display text-2xl font-semibold leading-tight text-white">
                  {o.titulo}
                </span>
                <span className="mt-2 block text-sm leading-relaxed text-muted">{o.texto}</span>
              </Link>
            </li>
          ))}
        </ul>
      </SportsShell>
    </AccessGate>
  );
}
