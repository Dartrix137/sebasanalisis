import { expect, test, type Page } from "@playwright/test";

import {
  chooseFakeCard,
  confirmEmail,
  goViaAccountMenu,
  loginViaUi,
  registerViaApi,
  uniqueEmail,
} from "./helpers";

/**
 * Datos de facturación del comprador (Fase 5, paso 5.4; §3.17 de la Fase 4,
 * "Paso 5.4", punto 8): la factura electrónica va a su nombre, así que se
 * piden antes del primer pago y se cambian en "Mi cuenta". Datos inventados.
 *
 * La API de e2e corre con la emisión apagada (`INVOICE_ISSUER=none`), y así no se pide
 * la dirección (2026-12-30). El caso con la emisión encendida se prueba cambiando solo
 * lo que dice `GET /billing/availability`.
 */

/** Como si la emisión automática estuviera encendida: la pantalla pide la dirección. */
async function conDireccion(page: Page) {
  await page.route("**/billing/availability", async (route) => {
    const response = await route.fetch();
    await route.fulfill({ response, json: { ...(await response.json()), address_required: true } });
  });
}

test("con la emisión apagada se paga sin dar la dirección", async ({ page, request }) => {
  const email = uniqueEmail();
  await registerViaApi(request, email, { access: "ninguno", facturacion: false });
  await confirmEmail(request, email);
  await loginViaUi(page, email);
  await page
    .getByRole("article", { name: "Acceso Mensual" })
    .getByRole("link", { name: "Elegir plan" })
    .click();
  const resumen = page.getByTestId("resumen-facturacion");
  await expect(resumen.getByText("Ana María Gómez Peña")).toBeVisible();
  await expect(resumen.getByText("Colombia", { exact: true })).toBeVisible();
  await page.getByRole("radio", { name: "Pago único" }).check();
  await chooseFakeCard(page);
  for (const campo of ["Departamento", "Municipio", "Dirección"]) {
    await expect(page.getByLabel(campo)).toHaveCount(0);
  }
  // Los del registro se pueden corregir en el mismo paso, y el botón los guarda.
  await page.getByTestId("resumen-facturacion").locator("..").getByRole("button", { name: "Cambiar" }).click();
  await page.getByLabel("Número de documento").fill("1.234.567");
  await expect(page.getByLabel("Dirección")).toHaveCount(0);
  await page.getByRole("button", { name: "Ir a pagar 32 EUR" }).click();
  await expect(page.getByRole("heading", { name: "Pasarela simulada" })).toBeVisible();

  await page.goto("/cuenta");
  const cuenta = page.locator("#facturacion");
  await expect(cuenta.getByText("Cédula de ciudadanía 1234567")).toBeVisible();
  await expect(cuenta.getByText(/falta la dirección/)).toHaveCount(0);
  await cuenta.getByRole("button", { name: "Cambiar" }).click();
  await expect(cuenta.getByLabel("Nombres")).toBeVisible();
  await expect(cuenta.getByLabel("Dirección")).toHaveCount(0);
});

test("el pago pide la dirección en el mismo paso, con lo del registro ya puesto, y queda en la cuenta", async ({
  page,
  request,
}) => {
  await conDireccion(page);
  const email = uniqueEmail();
  await registerViaApi(request, email, { access: "ninguno", facturacion: false });
  await confirmEmail(request, email);
  await loginViaUi(page, email);
  await expect(page).toHaveURL(/\/planes/);
  await page
    .getByRole("article", { name: "Acceso Mensual" })
    .getByRole("link", { name: "Elegir plan" })
    .click();

  // Van en el mismo paso, sin un botón de guardar aparte (D4).
  const form = page.getByTestId("datos-de-facturacion");
  await expect(page.getByRole("heading", { name: "Datos de tu factura" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Guardar datos de facturación" })).toHaveCount(0);
  await page.getByRole("radio", { name: "Pago único" }).check();
  await chooseFakeCard(page);
  const pagar = page.getByRole("button", { name: "Ir a pagar 32 EUR" });

  // El nombre, el documento y el país llegaron con el registro: solo se ven.
  const identidad = form.getByTestId("identidad-de-facturacion");
  await expect(identidad.getByText("Ana María Gómez Peña")).toBeVisible();
  await expect(identidad.getByText("Cédula de ciudadanía 1020304050 · Colombia")).toBeVisible();
  await expect(form.getByLabel("Nombres")).toHaveCount(0);
  // "Cambiar" los abre.
  await form.getByRole("button", { name: "Cambiar" }).click();
  await expect(form.getByLabel("País")).toHaveValue("Co");
  await expect(form.getByLabel("Tipo de documento")).toHaveValue("13");
  await form.getByLabel("Número de documento").fill("12");
  await form.getByLabel("Departamento").selectOption({ label: "Antioquia" });
  await form.getByLabel("Municipio").selectOption({ label: "Medellín" });
  await form.getByLabel("Dirección").fill("Calle 50 # 40-20");
  await pagar.click();

  // Con un dato mal no se abre ningún pago. El servidor dice qué campo está mal.
  await expect(form.getByText("La cédula lleva de 3 a 13 dígitos.")).toBeVisible();
  await form.getByLabel("Número de documento").fill("1.234.567");
  await pagar.click();

  // El mismo botón los guardó y abrió el pago.
  await expect(page.getByRole("heading", { name: "Pasarela simulada" })).toBeVisible();
  await expect(page.getByText("Monto: 32.00 EUR")).toBeVisible();
  await page.getByRole("button", { name: "Rechazar el pago" }).click();
  await expect(page.getByText("El pago no se completó")).toBeVisible();

  // Al volver ya no los pide: solo se ven.
  await page.getByRole("link", { name: "Volver a los planes" }).click();
  await page
    .getByRole("article", { name: "Acceso Mensual" })
    .getByRole("link", { name: "Elegir plan" })
    .click();
  const resumen = page.getByTestId("resumen-facturacion");
  await expect(resumen.getByText("Ana María Gómez Peña")).toBeVisible();
  await expect(resumen.getByText("Cédula de ciudadanía 1234567")).toBeVisible();
  await expect(resumen.getByText("Calle 50 # 40-20, Medellín (Antioquia), Colombia")).toBeVisible();
  await page.getByRole("radio", { name: "Pago único" }).check();
  await chooseFakeCard(page);
  await expect(pagar).toBeEnabled();

  // En la cuenta se ven y se cambian.
  await goViaAccountMenu(page, "Mi cuenta");
  const cuenta = page.locator("#facturacion");
  await expect(cuenta.getByText("Ana María Gómez Peña")).toBeVisible();
  await cuenta.getByRole("button", { name: "Cambiar" }).click();
  await cuenta.getByTestId("datos-de-facturacion").getByRole("button", { name: "Cambiar" }).click();
  await cuenta.getByLabel("País").selectOption({ label: "España" });
  // Fuera de Colombia, el tipo por defecto es el documento de identificación extranjero.
  await expect(cuenta.getByLabel("Tipo de documento")).toHaveValue("42");
  await cuenta.getByLabel("Tipo de documento").selectOption({ label: "Pasaporte" });
  await cuenta.getByLabel("Número de documento").fill("pa 998877");
  await cuenta.getByLabel("Estado o región").selectOption({ label: "Comunidad de Madrid" });
  await cuenta.getByLabel("Ciudad").selectOption({ label: "Madrid" });
  await cuenta.getByLabel("Dirección").fill("Calle Mayor 1");
  await cuenta.getByRole("button", { name: "Guardar datos de facturación" }).click();
  await expect(cuenta.getByText("Datos de facturación guardados.")).toBeVisible();
  await expect(cuenta.getByText("Pasaporte PA998877")).toBeVisible();
  await expect(cuenta.getByText("Calle Mayor 1, Madrid (Comunidad de Madrid), España")).toBeVisible();
});
