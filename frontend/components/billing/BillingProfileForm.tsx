"use client";

/**
 * Los datos de facturación del comprador (§3.17 de la Fase 4, "Paso 5.4",
 * punto 8): la factura electrónica va a su nombre, con su documento, su
 * dirección y su ciudad.
 *
 * Los países, los departamentos y las ciudades salen de la lista de Siigo
 * (`GET /billing/places/*`): Siigo rechaza un código que no está en ella, así
 * que la ciudad se elige, no se escribe. El tipo de documento depende del país:
 * cédula (o cédula de extranjería) en Colombia; NIT de otro país, pasaporte o
 * documento extranjero fuera. Quien valida es el servidor; aquí solo se
 * muestran sus errores campo por campo.
 *
 * Con la emisión automática apagada no se piden la dirección ni la ciudad
 * (`addressRequired`, de `GET /billing/availability`; decidido por el usuario el
 * 2026-12-30): basta la identidad, y se guarda por su propia ruta.
 *
 * Son datos personales: van a la API y de ahí a Siigo. No se guardan en el
 * navegador.
 */

import { useEffect, useMemo, useState } from "react";
import type { FormEvent } from "react";

import { Button, ErrorBox, Field } from "@/components/ui";
import { ApiError, billingApi } from "@/lib/api-client";
import { useSession } from "@/lib/session";
import type { BillingProfileResponse, CityResponse } from "@/lib/types/billing-profile";

import {
  COLOMBIA,
  IdentityFields,
  type IdentityValues,
  SelectField,
  useCountries,
} from "./IdentityFields";

type Values = IdentityValues & {
  address: string;
  state_code: string;
  city_code: string;
};

function initialValues(profile: BillingProfileResponse | null): Values {
  return {
    first_names: profile?.first_names ?? "",
    last_names: profile?.last_names ?? "",
    country_code: profile?.country_code ?? COLOMBIA,
    id_type: profile?.id_type ?? "13",
    id_number: profile?.id_number ?? "",
    address: profile?.address ?? "",
    state_code: profile?.state_code ?? "",
    city_code: profile?.city_code ?? "",
  };
}

/**
 * Con los datos del registro ya dados, el nombre, el documento y el país se
 * muestran en resumen y el formulario pide solo la dirección y la ciudad;
 * "Cambiar" los vuelve a abrir.
 *
 * Con `formId` va dentro de otro paso, el del pago: no trae botón de guardar, lo
 * envía el botón de afuera (`<button type="submit" form={formId}>`), y `onSaved`
 * sigue con el pago. Así se piden una sola vez y sin un guardado aparte (D4).
 */
export function BillingProfileForm({
  profile,
  addressRequired,
  onSaved,
  onCancel,
  formId,
  onBusy,
}: {
  profile: BillingProfileResponse | null;
  /** Si hacen falta la dirección y la ciudad. */
  addressRequired: boolean;
  onSaved: (profile: BillingProfileResponse) => void;
  onCancel?: () => void;
  formId?: string;
  /** Avisa a quien trae el botón que se está guardando. */
  onBusy?: (busy: boolean) => void;
}) {
  const { withToken } = useSession();
  const [values, setValues] = useState<Values>(() => initialValues(profile));
  const [editingIdentity, setEditingIdentity] = useState(profile === null || !addressRequired);
  const { countries, error: countriesError } = useCountries();
  // Las ciudades del último país que se cargó: si no son del elegido, aún no llegan.
  const [loaded, setLoaded] = useState<{ country: string; list: CityResponse[] } | null>(null);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const country = values.country_code;
  useEffect(() => {
    if (!addressRequired) return;
    let cancelled = false;
    withToken((t) => billingApi.billingCities(t, country))
      .then((list) => {
        if (!cancelled) setLoaded({ country, list });
      })
      .catch(() => {
        if (!cancelled) setError("No se pudo cargar la lista de ciudades.");
      });
    return () => {
      cancelled = true;
    };
  }, [withToken, country, addressRequired]);

  const cities = loaded?.country === country ? loaded.list : null;
  const states = useMemo(() => {
    const seen = new Map<string, string>();
    for (const c of cities ?? []) if (!seen.has(c.state_code)) seen.set(c.state_code, c.state);
    return [...seen.entries()];
  }, [cities]);
  const citiesOfState = (cities ?? []).filter((c) => c.state_code === values.state_code);
  const colombia = country === COLOMBIA;
  // Un error en un dato de identidad tiene que verse: abre esos campos.
  const identityError = ["first_names", "last_names", "country_code", "id_type", "id_number"].some(
    (k) => errors[k],
  );
  const showIdentity = editingIdentity || identityError;

  function set<K extends keyof Values>(key: K, value: Values[K]) {
    setValues((v) => ({ ...v, [key]: value }));
    setErrors((e) => {
      const next = { ...e };
      delete next[key];
      if (key === "city_code") delete next.city;
      return next;
    });
  }

  function changeIdentity(next: IdentityValues, changed: keyof IdentityValues) {
    if (changed === "country_code") {
      setValues((v) => ({ ...v, ...next, state_code: "", city_code: "" }));
      setErrors({});
      return;
    }
    setValues((v) => ({ ...v, ...next }));
    setErrors((e) => {
      const rest = { ...e };
      delete rest[changed];
      return rest;
    });
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    setError(null);
    setErrors({});
    setSaving(true);
    onBusy?.(true);
    try {
      const { address, state_code, city_code, ...identity } = values;
      const saved = await withToken((t) =>
        addressRequired
          ? billingApi.saveBillingProfile(t, { ...identity, address, state_code, city_code })
          : billingApi.saveBillingIdentity(t, identity),
      );
      onSaved(saved);
    } catch (e) {
      if (e instanceof ApiError && e.fieldErrors) setErrors(e.fieldErrors);
      setError(e instanceof ApiError ? e.message : "No se pudieron guardar los datos.");
    } finally {
      setSaving(false);
      onBusy?.(false);
    }
  }

  if (!countries) {
    return countriesError ? (
      <ErrorBox message={countriesError} />
    ) : (
      <p className="text-sm text-muted">Cargando…</p>
    );
  }
  const countryName = countries.find((c) => c.code === values.country_code)?.name;

  return (
    <form id={formId} onSubmit={submit} className="space-y-4" data-testid="datos-de-facturacion">
      {showIdentity ? (
        <IdentityFields
          countries={countries}
          values={values}
          onChange={changeIdentity}
          errors={errors}
          disabled={saving}
        />
      ) : (
        <div className="flex flex-wrap items-start justify-between gap-3 rounded-lg border border-edge p-3.5">
          <dl className="space-y-1 text-sm" data-testid="identidad-de-facturacion">
            <div>
              <dt className="sr-only">Nombre</dt>
              <dd className="font-bold text-white">
                {values.first_names} {values.last_names}
              </dd>
            </div>
            <div>
              <dt className="sr-only">Documento y país</dt>
              <dd className="text-muted">
                {profile?.id_type_name} {values.id_number} · {countryName ?? values.country_code}
              </dd>
            </div>
          </dl>
          <Button
            type="button"
            variant="ghost"
            onClick={() => setEditingIdentity(true)}
            disabled={saving}
          >
            Cambiar
          </Button>
        </div>
      )}

      {addressRequired ? (
        <>
          <div className="grid gap-4 sm:grid-cols-2">
            <SelectField
              label={colombia ? "Departamento" : "Estado o región"}
              name="state_code"
              value={values.state_code}
              onChange={(v) => setValues((s) => ({ ...s, state_code: v, city_code: "" }))}
              disabled={saving || !cities}
            >
              <option value="" disabled>
                {cities ? "Elige uno" : "Cargando…"}
              </option>
              {states.map(([code, name]) => (
                <option key={code} value={code}>
                  {name}
                </option>
              ))}
            </SelectField>
            <SelectField
              label={colombia ? "Municipio" : "Ciudad"}
              name="city_code"
              value={values.city_code}
              onChange={(v) => set("city_code", v)}
              disabled={saving || !values.state_code}
              error={errors.city}
            >
              <option value="" disabled>
                Elige una
              </option>
              {citiesOfState.map((c) => (
                <option key={c.city_code} value={c.city_code}>
                  {c.city}
                </option>
              ))}
            </SelectField>
          </div>
          {colombia ? null : (
            <p className="-mt-2 text-xs leading-relaxed text-muted">
              La lista de ciudades de fuera de Colombia es corta. Si la tuya no está, elige la más
              cercana y escribe tu ciudad en la dirección.
            </p>
          )}

          <Field
            label="Dirección"
            name="address"
            autoComplete="street-address"
            value={values.address}
            maxLength={256}
            required
            onChange={(e) => set("address", e.target.value)}
            error={errors.address}
          />
        </>
      ) : null}

      <p className="text-xs leading-relaxed text-muted">
        Son los datos de tu factura electrónica: va a tu nombre y te llega al correo de tu cuenta.
        Los usamos solo para facturar.
      </p>

      {error ? <ErrorBox message={error} /> : null}
      <div className="flex flex-wrap items-center gap-3 empty:hidden">
        {formId ? null : (
          <Button type="submit" disabled={saving || (addressRequired && !cities)}>
            {saving ? "Guardando…" : "Guardar datos de facturación"}
          </Button>
        )}
        {onCancel ? (
          <Button type="button" variant="ghost" onClick={onCancel} disabled={saving}>
            Cancelar
          </Button>
        ) : null}
      </div>
    </form>
  );
}

/** Los datos guardados, en pocas líneas. */
export function BillingProfileSummary({
  profile,
  addressRequired,
}: {
  profile: BillingProfileResponse;
  addressRequired: boolean;
}) {
  return (
    <dl className="space-y-1 text-sm" data-testid="resumen-facturacion">
      <div>
        <dt className="sr-only">Nombre</dt>
        <dd className="font-bold text-white">
          {profile.first_names} {profile.last_names}
        </dd>
      </div>
      <div>
        <dt className="sr-only">Documento</dt>
        <dd className="text-muted">
          {profile.id_type_name} {profile.id_number}
        </dd>
      </div>
      <div>
        <dt className="sr-only">Dirección</dt>
        <dd className="text-muted">
          {profile.complete
            ? `${profile.address}, ${profile.city} (${profile.state}), ${profile.country}`
            : `${profile.country}${addressRequired ? " · falta la dirección: se pide al pagar" : ""}`}
        </dd>
      </div>
    </dl>
  );
}
