import { expect, test, type APIRequestContext } from "@playwright/test";

import { API_URL, goViaAccountMenu, loginViaUi, registerViaApi, uniqueEmail } from "./helpers";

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
  await expect(page.getByTestId("aviso-inicio")).toHaveText(
    "Herramientas de análisis estadístico · +18. No son predicciones ni aseguran aciertos o ganancias. Apostar implica riesgo de perder dinero. Juega con responsabilidad.",
  );
  await expect(page.getByTestId("juego-ruleta")).toContainText(
    "Los giros anteriores no permiten anticipar el siguiente giro de una ruleta justa.",
  );
  await expect(page.getByText("Mesa del inicio")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Volver a la mesa" })).toHaveCount(0);

  const secciones = page.getByRole("navigation", { name: "Secciones" });
  await expect(secciones.getByRole("link")).toHaveText(["Inicio", "Mi historial", "Mi cuenta", "Ayuda y tutoriales"]);
});

test("\"Mis herramientas\" lleva a los dos bots, sin las mesas", async ({ page, request }) => {
  const email = uniqueEmail();
  const token = await registerViaApi(request, email);
  await abrirMesa(request, token, "Mesa de herramientas");
  await loginViaUi(page, email);
  await expect(page).toHaveURL(/\/dashboard/);

  await goViaAccountMenu(page, "Mis herramientas");
  await expect(page).toHaveURL(/\/juegos$/);
  await expect(page.getByRole("heading", { level: 1, name: "Mis herramientas" })).toBeVisible();
  await expect(page.getByTestId("juego-deportes").getByRole("heading", { name: "Bot de apuestas deportivas" })).toBeVisible();
  await expect(page.getByText("Mesa de herramientas")).toHaveCount(0);
  await page.getByTestId("juego-ruleta").getByRole("link", { name: "Acceder a ruleta" }).click();
  await expect(page.getByRole("region", { name: "Tu mesa abierta" })).toContainText("Mesa de herramientas");
});

test("\"Mi suscripción\" abre su sección de la cuenta, también al recargar", async ({ page, request }) => {
  const email = uniqueEmail();
  await registerViaApi(request, email);
  await loginViaUi(page, email);
  await expect(page).toHaveURL(/\/dashboard/);
  await goViaAccountMenu(page, "Mi suscripción");
  await expect(page).toHaveURL(/\/cuenta#suscripcion$/);
  const titulo = page.getByRole("heading", { name: "Suscripción", exact: true });
  await expect(titulo).toBeInViewport();
  await page.setViewportSize({ width: 390, height: 500 });
  await page.reload();
  await expect(titulo).toBeInViewport();
});

test("la ayuda lleva a los tutoriales de la cuenta con acceso, y sin sesión queda el soporte", async ({ page, request }) => {
  await page.goto("/soporte");
  await expect(page.getByRole("heading", { level: 1, name: "Ayuda y tutoriales" })).toBeVisible();
  await expect(page.getByRole("heading", { level: 2, name: "Soporte" })).toBeVisible();
  await expect(page.getByRole("region", { name: "Videotutoriales" })).toHaveCount(0);

  const email = uniqueEmail();
  await registerViaApi(request, email);
  await loginViaUi(page, email);
  await expect(page).toHaveURL(/\/dashboard/);
  await page.route(`${API_URL}/games/ruleta/guides`, (route) =>
    route.fulfill({ json: { videos: [{ title: "Parte 1", youtube_id: "cZ0VoSNrKUM", seconds: 713, text: "" }], pdf: null } }),
  );
  await goViaAccountMenu(page, "Ayuda y tutoriales");
  const tutoriales = page.getByRole("region", { name: "Videotutoriales" });
  await expect(tutoriales.getByRole("link")).toHaveCount(1);
  await expect(tutoriales.getByRole("link", { name: /Cómo utilizar ruleta/ })).toHaveAttribute("href", "/juegos/ruleta/guias");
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
  await expect(page.getByRole("heading", { level: 1, name: "Mi historial" })).toBeVisible();
  await expect(page.getByRole("region", { name: "Mesas cerradas" })).toContainText("Mesa cerrada");
  await expect(page.getByText("Mesa abierta")).toHaveCount(0);
  // Una cuenta que no entra a deportes no ve su historial.
  await expect(page.getByRole("link", { name: /Apuestas deportivas/ })).toHaveCount(0);

  await page.goto("/juegos/ruleta");
  await page.getByRole("button", { name: "Volver a la mesa" }).click();
  await expect(page).toHaveURL(new RegExp(`/juegos/ruleta/mesa/${abierta.id}$`));
});

test("eliminar una mesa la quita de la ruleta y la deja en el historial", async ({ page, request }) => {
  const email = uniqueEmail();
  const token = await registerViaApi(request, email);
  await abrirMesa(request, token, "Mesa que se queda");
  await abrirMesa(request, token, "Mesa que se va");
  await loginViaUi(page, email);
  await expect(page).toHaveURL(/\/dashboard/);
  await page.goto("/juegos/ruleta");

  await page.getByRole("button", { name: "Eliminar mesa: Mesa que se va" }).click();
  const confirmar = page.getByRole("group", { name: "Confirmar: eliminar Mesa que se va" });
  await expect(confirmar).toContainText("La mesa se cierra y deja de salir en esta lista.");
  await expect(confirmar).toContainText("quedan en «Mi historial»");
  await confirmar.getByRole("button", { name: "Cancelar" }).click();
  await expect(page.getByText("Mesa que se va")).toBeVisible();

  await page.getByRole("button", { name: "Eliminar mesa: Mesa que se va" }).click();
  await confirmar.getByRole("button", { name: "Sí, eliminar" }).click();
  await expect(page.getByText("Mesa que se va")).toHaveCount(0);
  await page.reload();
  await expect(page.getByRole("region", { name: "Tu mesa abierta" })).toContainText("Mesa que se queda");
  await expect(page.getByText("Mesa que se va")).toHaveCount(0);

  await page.goto("/historial");
  await expect(page.getByRole("region", { name: "Mesas cerradas" })).toContainText("Mesa que se va");
  await expect(page.getByRole("button", { name: /Eliminar mesa/ })).toHaveCount(0);
});
