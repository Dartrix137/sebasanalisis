import { expect, test, type APIRequestContext } from "@playwright/test";

import { API_URL, loginViaUi, registerViaApi, uniqueEmail } from "./helpers";

/**
 * El inicio general (correcciones del cliente, 15): saludo, membresía y un
 * acceso por juego. Las mesas viven en la página de la ruleta.
 */

async function abrirMesa(request: APIRequestContext, token: string, name: string) {
  const headers = { Authorization: `Bearer ${token}` };
  const menu = (await (await request.get(`${API_URL}/games`, { headers })).json()) as {
    items: { slug: string; variants: { id: string; name: string }[] }[];
  };
  const europea = menu.items.find((g) => g.slug === "ruleta")!.variants.find((v) => v.name === "european")!;
  const created = await request.post(`${API_URL}/sessions`, {
    headers,
    data: { game_variant_id: europea.id, name, bankroll_start: 100_000, base_bet: 1_000, table_limit: 500_000 },
  });
  expect(created.ok(), await created.text()).toBeTruthy();
  const { id } = (await created.json()) as { id: string };
  return { id, headers };
}

test("el inicio lleva saludo, membresía y accesos, sin nada de la ruleta", async ({ page, request }) => {
  const email = uniqueEmail();
  const token = await registerViaApi(request, email);
  await abrirMesa(request, token, "Mesa del inicio");
  await loginViaUi(page, email);

  await expect(page.getByRole("heading", { level: 1, name: /^¡Hola/ })).toBeVisible();
  await expect(page.getByTestId("membresia")).toContainText(/^(Membresía activa|Acceso activo)/);
  await expect(page.getByTestId("juego-ruleta").getByRole("heading", { name: "Bot de ruleta" })).toBeVisible();
  await expect(page.getByTestId("juego-deportes").getByRole("heading", { name: "Bot de apuestas deportivas" })).toBeVisible();
  await expect(page.getByText("Mesa del inicio")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Volver a la mesa" })).toHaveCount(0);

  const secciones = page.getByRole("navigation", { name: "Secciones" });
  await expect(secciones.getByRole("link")).toHaveText(["Inicio", "Historial", "Mi cuenta", "Soporte"]);
});

test("las mesas abiertas y cerradas están en la página de la ruleta, y las cerradas en el historial", async ({
  page,
  request,
}) => {
  const email = uniqueEmail();
  const token = await registerViaApi(request, email);
  const cerrada = await abrirMesa(request, token, "Mesa cerrada");
  const cierre = await request.post(`${API_URL}/sessions/${cerrada.id}/close`, { headers: cerrada.headers });
  expect(cierre.ok(), await cierre.text()).toBeTruthy();
  const abierta = await abrirMesa(request, token, "Mesa abierta");
  const giro = await request.post(`${API_URL}/sessions/${abierta.id}/spins`, {
    headers: abierta.headers,
    data: { result_value: "17" },
  });
  expect(giro.ok(), await giro.text()).toBeTruthy();

  await loginViaUi(page, email);
  await page.getByRole("link", { name: "Acceder a ruleta" }).click();
  const tuMesa = page.getByRole("region", { name: "Tu mesa abierta" });
  await expect(tuMesa).toContainText("Mesa abierta");
  await expect(tuMesa).toContainText("1 número registrado");
  await expect(page.getByRole("region", { name: "Mesas cerradas" })).toContainText("Mesa cerrada");
  await expect(page.getByText("cada giro es independiente", { exact: false })).toBeVisible();

  await page.goto("/historial");
  await expect(page.getByRole("region", { name: "Mesas cerradas" })).toContainText("Mesa cerrada");
  await expect(page.getByText("Mesa abierta")).toHaveCount(0);
  // Una cuenta que no entra a deportes no ve su historial.
  await expect(page.getByRole("link", { name: /Apuestas deportivas/ })).toHaveCount(0);

  await page.goto("/juegos/ruleta");
  await page.getByRole("button", { name: "Volver a la mesa" }).click();
  await expect(page).toHaveURL(new RegExp(`/juegos/ruleta/mesa/${abierta.id}$`));
});
