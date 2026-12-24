/**
 * Los balones de los tres deportes, con el mismo trazo que `GameIcon`. Son
 * decorativos: el nombre del deporte va siempre al lado.
 */

export type SportIconName = "futbol" | "baloncesto" | "tenis";

const PATHS: Record<SportIconName, React.ReactNode> = {
  futbol: (
    <>
      <circle cx="12" cy="12" r="9" />
      <path d="M12 8.2l3.6 2.6-1.4 4.3H9.8l-1.4-4.3z" />
      <path d="M12 8.2V3M15.6 10.8l5-1.6M14.2 15.1l3.1 4.2M9.8 15.1l-3.1 4.2M8.4 10.8l-5-1.6" />
    </>
  ),
  baloncesto: (
    <>
      <circle cx="12" cy="12" r="9" />
      <path d="M12 3v18M3 12h18" />
      <path d="M5.6 5.7c3 3.6 3 9 0 12.6M18.4 5.7c-3 3.6-3 9 0 12.6" />
    </>
  ),
  tenis: (
    <>
      <circle cx="12" cy="12" r="9" />
      <path d="M4.6 6.9c4.4 1.4 4.4 8.8 0 10.2M19.4 6.9c-4.4 1.4-4.4 8.8 0 10.2" />
    </>
  ),
};

export function SportIcon({ name, className = "h-7 w-7" }: { name: SportIconName; className?: string }) {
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
