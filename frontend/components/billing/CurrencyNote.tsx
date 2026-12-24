import { CURRENCY_NOTE, CURRENCY_SUMMARY } from "@/lib/money";

/** La síntesis de la moneda, siempre a la vista, y el detalle para quien lo
 * quiera (correcciones del cliente, 14). */
export function CurrencyNote({ className = "" }: { className?: string }) {
  return (
    <div className={`text-xs leading-relaxed text-muted ${className}`}>
      <p>{CURRENCY_SUMMARY}</p>
      <details>
        <summary className="inline-flex min-h-11 cursor-pointer items-center font-bold text-gold hover:text-gold-soft">
          Ver detalle de monedas
        </summary>
        <p className="max-w-prose">{CURRENCY_NOTE}</p>
      </details>
    </div>
  );
}
