"use client";

/**
 * Quién es el cliente: nombres, apellidos, país y documento (requerimientos
 * del cliente, punto 1; 2026-12-18). Se piden al crear la cuenta, a las
 * cuentas anteriores antes de entrar a un juego y, si se cambian, al pagar.
 *
 * El tipo de documento depende del país: cédula (o cédula de extranjería) en
 * Colombia; documento extranjero, pasaporte o NIT de otro país fuera. Los
 * países salen de la lista de Siigo (`GET /billing/places/countries`, pública).
 * Quien valida es el servidor; aquí solo se muestran sus errores campo por campo.
 *
 * Son datos personales: van a la API y no se guardan en el navegador.
 */

import { useEffect, useState } from "react";
import type { ReactNode } from "react";

import { Field } from "@/components/ui";
import { billingApi } from "@/lib/api-client";
import type { CountryResponse } from "@/lib/types/billing-profile";

const SELECT =
  "min-h-12 w-full rounded-lg border bg-ink-sunken px-3 py-2.5 text-base text-white outline-none sm:text-sm";
export const COLOMBIA = "Co";

export type IdentityValues = {
  first_names: string;
  last_names: string;
  country_code: string;
  id_type: string;
  id_number: string;
};

export function emptyIdentity(): IdentityValues {
  return { first_names: "", last_names: "", country_code: COLOMBIA, id_type: "13", id_number: "" };
}

/** La lista de países, o el error si no llegó. */
export function useCountries(): { countries: CountryResponse[] | null; error: string | null } {
  const [countries, setCountries] = useState<CountryResponse[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let cancelled = false;
    billingApi
      .billingCountries()
      .then((list) => {
        if (!cancelled) setCountries(list);
      })
      .catch(() => {
        if (!cancelled) setError("No se pudo cargar la lista de países. Recarga la página.");
      });
    return () => {
      cancelled = true;
    };
  }, []);
  return { countries, error };
}

export function SelectField({
  label,
  name,
  value,
  onChange,
  disabled,
  error,
  hint,
  children,
}: {
  label: string;
  name: string;
  value: string;
  onChange: (value: string) => void;
  disabled?: boolean;
  error?: string;
  hint?: string;
  children: ReactNode;
}) {
  const message = error ?? hint;
  const messageId = `${name}-mensaje`;
  return (
    <label className="block">
      <span className="mb-1.5 block text-sm font-bold text-white">{label}</span>
      <select
        name={name}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        disabled={disabled}
        aria-invalid={error ? true : undefined}
        aria-describedby={message ? messageId : undefined}
        className={`${SELECT} ${error ? "border-table-red/70" : "border-edge focus:border-gold/60"}`}
      >
        {children}
      </select>
      {message ? (
        <span
          id={messageId}
          className={`mt-1 block text-xs ${error ? "font-bold text-table-red" : "text-muted"}`}
        >
          {message}
        </span>
      ) : null}
    </label>
  );
}

/**
 * Los cuatro datos. `onChange` recibe los valores nuevos; al cambiar de país
 * el tipo de documento pasa al que ese país propone primero.
 */
export function IdentityFields({
  countries,
  values,
  onChange,
  errors,
  disabled,
}: {
  countries: CountryResponse[];
  values: IdentityValues;
  onChange: (next: IdentityValues, changed: keyof IdentityValues) => void;
  errors: Record<string, string>;
  disabled?: boolean;
}) {
  const current = countries.find((c) => c.code === values.country_code) ?? null;

  function set<K extends keyof IdentityValues>(key: K, value: IdentityValues[K]) {
    onChange({ ...values, [key]: value }, key);
  }

  function chooseCountry(code: string) {
    const next = countries.find((c) => c.code === code);
    onChange(
      { ...values, country_code: code, id_type: next?.default_id_type ?? values.id_type },
      "country_code",
    );
  }

  return (
    <div className="space-y-4">
      <div className="grid gap-4 sm:grid-cols-2">
        <Field
          label="Nombres"
          name="first_names"
          autoComplete="given-name"
          value={values.first_names}
          maxLength={50}
          required
          disabled={disabled}
          onChange={(e) => set("first_names", e.target.value)}
          error={errors.first_names}
        />
        <Field
          label="Apellidos"
          name="last_names"
          autoComplete="family-name"
          value={values.last_names}
          maxLength={50}
          required
          disabled={disabled}
          onChange={(e) => set("last_names", e.target.value)}
          error={errors.last_names}
        />
      </div>

      <SelectField
        label="País"
        name="country_code"
        value={values.country_code}
        onChange={chooseCountry}
        disabled={disabled}
        error={errors.country_code}
      >
        {countries.map((c) => (
          <option key={c.code} value={c.code}>
            {c.name}
          </option>
        ))}
      </SelectField>

      <div className="grid gap-4 sm:grid-cols-2">
        <SelectField
          label="Tipo de documento"
          name="id_type"
          value={values.id_type}
          onChange={(v) => set("id_type", v)}
          disabled={disabled}
          error={errors.id_type}
        >
          {(current?.id_types ?? []).map((t) => (
            <option key={t.code} value={t.code}>
              {t.name}
            </option>
          ))}
        </SelectField>
        <Field
          label="Número de documento"
          name="id_number"
          autoComplete="off"
          inputMode={values.id_type === "13" ? "numeric" : undefined}
          value={values.id_number}
          maxLength={30}
          required
          disabled={disabled}
          onChange={(e) => set("id_number", e.target.value)}
          error={errors.id_number}
        />
      </div>
    </div>
  );
}
