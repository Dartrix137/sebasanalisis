import { expect, test } from "@playwright/test";
import type { Browser, Page } from "@playwright/test";

import {
  ADMIN_EMAIL,
  ADMIN_PASSWORD,
  PASSWORD,
  linkFromEmail,
  loginViaUi,
  registerViaApi,
  uniqueEmail,
} from "./helpers";

/**
 * El admin por secciones (paso 6 de la Fase 4, entrega 2; §4.1, §4.2 y §4.7):
 * navegación lateral, resumen, forzar el restablecimiento de la contraseña y
 * reenviar el correo de confirmación.
 */

async function adminPanel(browser: Browser): Promise<{ panel: Page; close: () => Promise<void> }> {
  const context = await browser.newContext();
  const panel = await context.newPage();
  await loginViaUi(panel, ADMIN_EMAIL, ADMIN_PASSWORD);
  await expect(panel).toHaveURL(/\/dashboard/);
  return { panel, close: () => context.close() };
}

async function openAccount(panel: Page, email: string) {
  await panel.goto("/admin/usuarios");
  await panel.getByLabel("Buscar por correo o nombre").fill(email);
  await panel.getByRole("button", { name: "Buscar" }).click();
  const fila = panel.locator("li", { hasText: email });
  await fila.getByRole("button", { name: "Ver" }).click();
  return fila;
}

test("el administrador entra al resumen y recorre las secciones por la navegación", async ({
  browser,
}) => {
  const { panel, close } = await adminPanel(browser);
  // El administrador sembrado no ha aceptado los documentos: la mesa le pide
  // aceptarlos y esa pantalla no lleva el encabezado. El resumen no los pide.
  await panel.goto("/admin");

  await expect(panel.getByRole("heading", { level: 1, name: "Resumen" })).toBeVisible();
  await expect(panel.getByText(/frente al mismo tramo del mes anterior/)).toBeVisible();
  await expect(panel.getByText("Ingreso recurrente mensual")).toBeVisible();
  await expect(panel.getByText("Altas", { exact: true })).toBeVisible();
  await expect(panel.getByText("Cobrado, neto de reembolsos")).toBeVisible();

  const nav = panel.getByRole("navigation", { name: "Administración" });
  await expect(nav.getByRole("link", { name: "Resumen" })).toHaveAttribute("aria-current", "page");
  for (const [link, heading] of [
    ["Usuarios", "Usuarios"],
    ["Suscripciones", "Suscripciones"],
    ["Pagos", "Pagos"],
    ["Planes", "Planes"],
    ["Juegos", "Juegos"],
    ["Motor", "Motor"],
    ["Bitácora", "Bitácora"],
  ] as const) {
    await nav.getByRole("link", { name: link }).click();
    await expect(panel.getByRole("heading", { level: 1, name: heading })).toBeVisible();
    await expect(nav.getByRole("link", { name: link })).toHaveAttribute("aria-current", "page");
  }
  await close();
});

test("una cuenta que no es administradora no ve el admin", async ({ page, request }) => {
  const email = uniqueEmail();
  await registerViaApi(request, email);
  await loginViaUi(page, email);
  await expect(page).toHaveURL(/\/dashboard/);
  await page.goto("/admin");
  await expect(page).toHaveURL(/\/dashboard/);
  await expect(page.getByRole("navigation", { name: "Administración" })).toHaveCount(0);
});

test("forzar el restablecimiento cierra la sesión y la contraseña anterior deja de servir", async ({
  page,
  request,
  browser,
}) => {
  const email = uniqueEmail();
  const nueva = "clave-nueva-tras-el-admin-321";
  await registerViaApi(request, email);
  await loginViaUi(page, email);
  await expect(page).toHaveURL(/\/dashboard/);

  const { panel, close } = await adminPanel(browser);
  const fila = await openAccount(panel, email);
  const forma = fila.getByRole("form", { name: "Forzar el restablecimiento de la contraseña" });
  await forma.getByLabel("Motivo del restablecimiento").fill(`Acceso sospechoso (${email})`);
  const boton = forma.getByRole("button", { name: "Forzar el restablecimiento" });
  await expect(boton).toBeDisabled();
  await forma.getByRole("checkbox").check();
  await boton.click();
  await expect(forma.getByText(/sus sesiones se cerraron/)).toBeVisible();
  await expect(fila.getByText("Forzó el restablecimiento de la contraseña")).toBeVisible();
  await close();

  // Su sesión quedó cerrada y la contraseña de siempre ya no entra.
  await page.reload();
  await expect(page).toHaveURL(/\/login/);
  await loginViaUi(page, email, PASSWORD);
  await expect(page.getByText("Correo o contraseña incorrectos")).toBeVisible();

  // Con el enlace del correo elige una nueva y entra.
  await page.goto(await linkFromEmail(email, "Elige una contraseña nueva"));
  await page.locator("#new-password").fill(nueva);
  await page.getByRole("button", { name: "Guardar contraseña" }).click();
  await expect(page.getByRole("status")).toContainText("Tu contraseña cambió");
  await loginViaUi(page, email, nueva);
  await expect(page).toHaveURL(/\/dashboard/);
});

test("reenviar el correo de confirmación desde el detalle de la cuenta", async ({
  request,
  browser,
}) => {
  const email = uniqueEmail();
  await registerViaApi(request, email);

  const { panel, close } = await adminPanel(browser);
  const fila = await openAccount(panel, email);
  await fila.getByRole("button", { name: "Reenviar el correo de confirmación" }).click();
  await expect(fila.getByText(`Le enviamos el correo de confirmación a ${email}`)).toBeVisible();
  await expect(fila.getByText("Reenvió el correo de confirmación")).toBeVisible();
  await close();

  // Le llegó el enlace y confirma el correo con él.
  const enlace = await linkFromEmail(email, "Confirma tu correo");
  const token = new URL(enlace).searchParams.get("token");
  const API = process.env.E2E_API_URL ?? "";
  const confirmado = await request.post(`${API}/auth/verify-email`, { data: { token } });
  expect(confirmado.ok()).toBeTruthy();
});

test("el detalle de una cuenta muestra sus mesas y, al abrir una, cada número con la respuesta del motor", async ({
  request,
  browser,
}) => {
  // Nació del caso del 2026-12-07: dos usuarios veían siempre "No apostar" y el
  // admin no mostraba de sus mesas más que cuántas había.
  const API = process.env.E2E_API_URL ?? "";
  const email = uniqueEmail();
  const token = await registerViaApi(request, email);
  const headers = { Authorization: `Bearer ${token}` };
  const menu = (await (await request.get(`${API}/games`, { headers })).json()) as {
    items: { slug: string; variants: { id: string; name: string }[] }[];
  };
  const europea = menu.items
    .find((g) => g.slug === "ruleta")!
    .variants.find((v) => v.name === "european")!;
  const created = await request.post(`${API}/sessions`, {
    headers,
    data: { game_variant_id: europea.id, bankroll_start: 100_000, base_bet: 1_000, table_limit: 500_000 },
  });
  expect(created.ok()).toBeTruthy();
  const { id } = (await created.json()) as { id: string };
  const cargados = await request.post(`${API}/sessions/${id}/spins/bulk`, {
    headers,
    data: {
      values: ["7", "12", "0", "33", "21", "5", "18", "29", "1", "14", "36", "9"],
      order: "most_recent_last",
    },
  });
  expect(cargados.ok()).toBeTruthy();

  const { panel, close } = await adminPanel(browser);
  const fila = await openAccount(panel, email);
  await expect(fila.getByRole("heading", { name: "Mesas" })).toBeVisible();
  const mesa = fila.getByRole("button", { name: /12 números/ });
  await expect(mesa).toBeVisible();
  await mesa.click();
  await expect(fila.getByTestId("numero-de-mesa")).toHaveCount(12);
  await expect(
    fila.getByTestId("numero-de-mesa").filter({ hasText: /No apostar|Recomendó/ }).first(),
  ).toBeVisible();
  await close();
});
