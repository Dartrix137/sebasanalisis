"use client";

/**
 * La evolución del saldo de "Mis estadísticas": una línea, el saldo después de
 * cada apuesta liquidada, con el capital inicial de referencia (diseño del
 * 2026-12-15). Es un SVG propio, sin librería.
 *
 * Una sola serie: sin leyenda, con el último saldo rotulado al final de la
 * línea. Los puntos van a distancias iguales, uno por apuesta liquidada,
 * porque varias pueden liquidarse a la misma hora. Al pasar el puntero (o con
 * las flechas, con el foco en el gráfico) una línea vertical marca la apuesta
 * más cercana y muestra la fecha y el saldo. Los mismos datos están en la
 * tabla de "Ver los datos".
 */

import { useEffect, useRef, useState } from "react";

import { formatMoney } from "@/lib/money";
import { formatDateTime } from "@/lib/sports";
import type { SportsStatsResponse } from "@/lib/types/sports";

type SportsBalancePoint = SportsStatsResponse["evolution"][number];

/** Alto fijo: el ancho es el del contenedor, para que los rótulos no se encojan en el celular. */
const H = 200;
const PAD = { top: 24, right: 112, bottom: 24, left: 8 };
/** Separación mínima entre los dos rótulos de la derecha, en píxeles. */
const LABEL_GAP = 16;

export function BalanceChart({
  points,
  initialCents,
  currency,
}: {
  points: SportsBalancePoint[];
  initialCents: number | null;
  currency: string;
}) {
  const [active, setActive] = useState<number | null>(null);
  const box = useRef<HTMLDivElement>(null);
  const [W, setW] = useState(640);
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const ro = new ResizeObserver(([e]) => setW(Math.max(280, Math.round(e.contentRect.width))));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  if (points.length < 2) return null;
  const first = points[0];
  const last = points[points.length - 1];

  const values = points.map((p) => p.balance_cents);
  if (initialCents !== null) values.push(initialCents);
  let min = Math.min(...values);
  let max = Math.max(...values);
  if (min === max) {
    // Saldo plano: un margen alrededor del valor para no dividir por cero.
    const pad = min === 0 ? 1 : Math.abs(min) * 0.01;
    min -= pad;
    max += pad;
  }
  const innerW = W - PAD.left - PAD.right;
  const innerH = H - PAD.top - PAD.bottom;
  const x = (i: number) => PAD.left + (innerW * i) / (points.length - 1);
  const y = (v: number) => PAD.top + innerH * (1 - (v - min) / (max - min));

  // Los rótulos de la derecha (capital inicial y último saldo) caen a la misma
  // x: si quedan muy cerca en altura, se separan, cada uno hacia su lado.
  const yLast = y(last.balance_cents);
  let labelLast = yLast;
  let labelCap = initialCents !== null ? y(initialCents) : 0;
  if (initialCents !== null && Math.abs(labelLast - labelCap) < LABEL_GAP) {
    const mid = (labelLast + labelCap) / 2;
    const lastUp = last.balance_cents >= initialCents;
    labelLast = mid + (lastUp ? -LABEL_GAP / 2 : LABEL_GAP / 2);
    labelCap = mid + (lastUp ? LABEL_GAP / 2 : -LABEL_GAP / 2);
  }

  const path = points.map((p, i) => `${i === 0 ? "M" : "L"}${x(i)},${y(p.balance_cents)}`).join(" ");
  const label = `Evolución del saldo: de ${formatMoney(first.balance_cents, currency)} a ${formatMoney(last.balance_cents, currency)}`;

  function nearest(clientX: number, rect: DOMRect): number {
    const sx = ((clientX - rect.left) / rect.width) * W;
    const i = Math.round(((sx - PAD.left) / innerW) * (points.length - 1));
    return Math.min(points.length - 1, Math.max(0, i));
  }

  function onKey(e: React.KeyboardEvent) {
    if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
    e.preventDefault();
    const step = e.key === "ArrowRight" ? 1 : -1;
    setActive((a) => Math.min(points.length - 1, Math.max(0, (a ?? points.length - 1) + step)));
  }

  const punto = active !== null ? points[active] : null;

  return (
    <div>
      <div className="relative" ref={box}>
        <svg
          viewBox={`0 0 ${W} ${H}`}
          width={W}
          height={H}
          className="block touch-pan-y outline-none focus-visible:ring-2 focus-visible:ring-gold/60"
          role="img"
          aria-label={label}
          data-testid="grafico-saldo"
          tabIndex={0}
          onPointerMove={(e) => setActive(nearest(e.clientX, e.currentTarget.getBoundingClientRect()))}
          onPointerLeave={() => setActive(null)}
          onFocus={() => setActive((a) => a ?? points.length - 1)}
          onBlur={() => setActive(null)}
          onKeyDown={onKey}
        >
          {/* El eje del dinero: el máximo y el mínimo de la escala, con su línea tenue. */}
          <g className="text-muted">
            <line x1={PAD.left} x2={W - PAD.right} y1={y(max)} y2={y(max)} stroke="currentColor" strokeWidth={1} opacity={0.15} />
            <line x1={PAD.left} x2={W - PAD.right} y1={y(min)} y2={y(min)} stroke="currentColor" strokeWidth={1} opacity={0.15} />
            <text x={PAD.left} y={y(max) - 6} fill="currentColor" fontSize={11} data-testid="eje-max">
              {formatMoney(Math.round(max), currency)}
            </text>
            <text x={PAD.left} y={y(min) + 14} fill="currentColor" fontSize={11} data-testid="eje-min">
              {formatMoney(Math.round(min), currency)}
            </text>
          </g>
          {initialCents !== null ? (
            <g className="text-muted">
              <line
                x1={PAD.left}
                x2={W - PAD.right}
                y1={y(initialCents)}
                y2={y(initialCents)}
                stroke="currentColor"
                strokeWidth={1}
                strokeDasharray="4 4"
                opacity={0.6}
              />
              <text
                x={W - PAD.right + 8}
                y={labelCap}
                dominantBaseline="middle"
                fill="currentColor"
                fontSize={12}
                data-testid="rotulo-capital"
              >
                Capital inicial
              </text>
            </g>
          ) : null}
          <path d={path} fill="none" className="text-gold" stroke="currentColor" strokeWidth={2} strokeLinejoin="round" />
          <circle cx={x(points.length - 1)} cy={yLast} r={4} className="fill-gold" />
          <text
            x={x(points.length - 1) + 8}
            y={labelLast}
            dominantBaseline="middle"
            fontSize={13}
            fontWeight={700}
            fill="#ffffff"
            data-testid="rotulo-ultimo"
          >
            {formatMoney(last.balance_cents, currency)}
          </text>
          {punto && active !== null ? (
            <g>
              <line
                x1={x(active)}
                x2={x(active)}
                y1={PAD.top}
                y2={H - PAD.bottom}
                stroke="#8d9ab4"
                strokeWidth={1}
              />
              <circle cx={x(active)} cy={y(punto.balance_cents)} r={5} className="fill-gold stroke-ink-raised" strokeWidth={2} />
            </g>
          ) : null}
        </svg>
        {punto && active !== null ? (
          <div
            className="pointer-events-none absolute top-0 rounded-lg border border-edge bg-ink-sunken px-3 py-2 text-xs shadow-lg"
            style={{
              left: `${(x(active) / W) * 100}%`,
              transform: active > (points.length - 1) / 2 ? "translateX(-105%)" : "translateX(5%)",
            }}
            aria-live="polite"
          >
            <p className="font-bold tabular-nums text-white">{formatMoney(punto.balance_cents, currency)}</p>
            <p className="text-muted">{formatDateTime(punto.at)}</p>
          </div>
        ) : null}
      </div>
      <div className="mt-1 flex justify-between text-xs text-muted">
        <span>{formatDateTime(first.at)}</span>
        <span>{formatDateTime(last.at)}</span>
      </div>
      <details className="mt-3 text-sm">
        <summary className="cursor-pointer text-xs font-bold text-gold hover:text-gold-soft">Ver los datos</summary>
        <table className="mt-2 w-full text-left text-sm">
          <thead className="text-xs text-muted">
            <tr>
              <th className="py-1 font-normal">Fecha</th>
              <th className="py-1 text-right font-normal">Saldo</th>
            </tr>
          </thead>
          <tbody>
            {points.map((p, i) => (
              <tr key={`${p.at}-${i}`} className="border-t border-edge">
                <td className="py-1 text-muted">{formatDateTime(p.at)}</td>
                <td className="py-1 text-right font-bold tabular-nums text-white">
                  {formatMoney(p.balance_cents, currency)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </div>
  );
}
