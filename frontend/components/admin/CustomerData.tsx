"use client";

/**
 * Los datos del cliente en el detalle de `/admin/usuarios` (requerimientos del
 * cliente, punto 1; 2026-12-18): nombres, documento, país y correo, que pide
 * el registro, y la dirección y la ciudad, que pide el pago si la factura
 * electrónica está encendida. Apagada, el administrador factura a mano con ellos y,
 * si faltan, con la ciudad y la dirección genéricas que lleva esa factura.
 *
 * Son datos personales: se muestran aquí y en el detalle del pago, y no se
 * copian a ningún otro lado.
 */

import type { AdminUserDetailResponse } from "@/lib/types/admin";

export function CustomerData({ detail }: { detail: AdminUserDetailResponse }) {
  const profile = detail.billing_profile;
  // Con la emisión automática apagada no se le piden: en la factura van estas.
  const generic = detail.generic_address;
  return (
    <section data-testid="datos-del-cliente">
      <h3 className="text-sm font-bold text-white">Datos del cliente</h3>
      {profile ? (
        <dl className="mt-2 grid gap-x-6 gap-y-2 text-sm sm:grid-cols-2">
          <Row label="Nombre completo" value={`${profile.first_names} ${profile.last_names}`} />
          <Row label="Documento" value={`${profile.id_type_name} ${profile.id_number}`} />
          <Row label="País" value={profile.country} />
          <Row label="Correo" value={detail.user.email} />
          <Row
            label="Ciudad"
            value={
              generic
                ? `${generic.city} · genérica`
                : profile.city
                  ? `${profile.city} (${profile.state})`
                  : "Sin dar: se pide al pagar"
            }
          />
          <Row
            label="Dirección"
            value={generic ? `${generic.address} · genérica` : (profile.address ?? "Sin dar: se pide al pagar")}
          />
        </dl>
      ) : (
        <p className="mt-1 text-sm text-muted">
          {detail.user.role === "admin"
            ? "Un administrador no da datos de cliente."
            : "Todavía no los ha dado: se le piden la próxima vez que entre a un juego."}{" "}
          Correo: {detail.user.email}
        </p>
      )}
    </section>
  );
}

function Row({ label, value }: { label: string; value: string }) {
  return (
    <div className="min-w-0">
      <dt className="text-xs text-muted">{label}</dt>
      <dd className="break-words text-white">{value}</dd>
    </div>
  );
}
