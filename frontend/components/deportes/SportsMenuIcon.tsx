/**
 * Íconos de las opciones del menú de deportes, con el mismo trazo que
 * `GameIcon`. Son decorativos: el título de cada tarjeta dice qué es.
 */

export type SportsMenuIconName = "dia" | "partido" | "mi-apuesta" | "capital" | "estadisticas";

const PATHS: Record<SportsMenuIconName, React.ReactNode> = {
  // Un calendario con el día marcado.
  dia: (
    <>
      <rect x="3.5" y="5" width="17" height="15" rx="2.5" />
      <path d="M3.5 9.5h17M8 3v4M16 3v4" />
      <circle cx="12" cy="14.5" r="1.6" fill="currentColor" stroke="none" />
    </>
  ),
  // Una cancha con una lupa: revisar un partido.
  partido: (
    <>
      <path d="M13 18.5H5a2 2 0 0 1-2-2v-9a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2v3" />
      <path d="M11 5.5v13" />
      <circle cx="17" cy="16" r="3" />
      <path d="M19.2 18.2L21.5 20.5" />
    </>
  ),
  // Un boleto de apuesta.
  "mi-apuesta": (
    <>
      <path d="M4 6.5h16v3.5a2 2 0 0 0 0 4v3.5H4V14a2 2 0 0 0 0-4z" />
      <path d="M14.5 7v1.5M14.5 11.25v1.5M14.5 15.5V17" />
    </>
  ),
  // Una billetera.
  capital: (
    <>
      <path d="M4 7.5a2 2 0 0 1 2-2h11.5v3" />
      <rect x="4" y="8.5" width="16.5" height="11" rx="2" />
      <path d="M20.5 12.5h-3.5a1.5 1.5 0 0 0 0 3h3.5" />
    </>
  ),
  // Barras.
  estadisticas: (
    <>
      <path d="M4 20h16" />
      <rect x="5.5" y="12" width="3" height="5.5" rx="0.8" />
      <rect x="10.5" y="7.5" width="3" height="10" rx="0.8" />
      <rect x="15.5" y="4" width="3" height="13.5" rx="0.8" />
    </>
  ),
};

export function SportsMenuIcon({
  name,
  className = "h-7 w-7",
}: {
  name: SportsMenuIconName;
  className?: string;
}) {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.6}
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className}
      aria-hidden="true"
    >
      {PATHS[name]}
    </svg>
  );
}
