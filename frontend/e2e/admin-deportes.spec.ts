import { readFileSync } from "node:fs";

import { expect, test, type Page } from "@playwright/test";

import { ADMIN_EMAIL, ADMIN_PASSWORD, loginViaUi, sportsAdmin, sportsFixture, type SportsFixture } from "./helpers";

/**
 * Admin de deportes (Fase 6, tarea 12): ajustes de los mercados, versiones del
 * modelo, ligas y desempeño. Cada test siembra su propia liga
 * (helpers.sportsFixture) y toca solo el ajuste de esa liga, no el general del
 * mercado, que comparten las demás pruebas.
 */

const MOTIVO = "Prueba del admin de deportes";

async function entrar(page: Page, request: Parameters<typeof sportsAdmin>[0]) {
  const cuenta = await sportsAdmin(request);
  await loginViaUi(page, cuenta.email);
  await expect(page).toHaveURL(/\/dashboard/);
}

/** La fila del ajuste de faltas de la liga sembrada. */
async function ajusteDeLaLiga(page: Page, partido: SportsFixture) {
  await page.goto("/admin/deportes");
  await expect(page.getByRole("heading", { name: "Deportes", level: 1 })).toBeVisible();
  await page.getByLabel("Buscar liga").fill(partido.competition);
  const fila = page.getByTestId("ajuste").filter({ hasText: partido.competition });
  await expect(fila).toHaveCount(1);
  return fila;
}

test("suspender un mercado con motivo lo saca de los modos 1 y 2", async ({ page, request }) => {
  const partido = sportsFixture("favorable");
  await entrar(page, request);

  const fila = await ajusteDeLaLiga(page, partido);
  await expect(fila.getByText("Faltas")).toBeVisible();
  await expect(fila.getByText("Encendido")).toBeVisible();
  await fila.getByRole("button", { name: "Editar" }).click();
  await fila.getByLabel("Encendido").uncheck();
  // Sin motivo no se guarda.
  await fila.getByRole("button", { name: "Guardar" }).click();
  await expect(fila.getByRole("alert")).toContainText("motivo");
  await fila.getByLabel("Motivo").fill(MOTIVO);
  await fila.getByRole("button", { name: "Guardar" }).click();
  await expect(fila.getByText("Suspendido")).toBeVisible();

  // En "Analizar un partido" el mercado ya no aparece: no queda nada que recomendar.
  await page.goto("/deportes/partido");
  await page.getByLabel("Fecha").selectOption(partido.day);
  await page.getByLabel("Liga").selectOption({ label: partido.competition });
  await page.getByRole("button", { name: `${partido.home} vs. ${partido.away}` }).click();
  const tarjeta = page.getByTestId("tarjeta-analisis");
  await expect(tarjeta.getByText("No apostar este partido")).toBeVisible();
  await expect(tarjeta.getByText(/^Apostar: /)).toHaveCount(0);

  await page.goto("/admin/auditoria");
  const entrada = page.getByRole("listitem").filter({ hasText: "Cambió los ajustes de un mercado de deportes" });
  await expect(entrada.first()).toContainText(`Motivo: ${MOTIVO}`);
});

test("la recomendación del día se revisa una por una en el admin", async ({ page, request }) => {
  sportsFixture("favorable");
  await entrar(page, request);
  // La primera consulta del día la publica (o ya la publicó otro test: la del día es una sola).
  // "Todos" publica la de cada deporte, y la primera puede tardar unos segundos.
  await page.goto("/deportes/dia");
  await expect(page.getByTestId("tarjeta-analisis").getByText(/^Apostar: /)).toBeVisible({ timeout: 30_000 });

  await page.goto("/admin/motor");
  await page.getByRole("navigation", { name: "Motor" }).getByRole("link", { name: "Deportes" }).click();
  const lista = page.getByRole("table").filter({ hasText: "Cuota sin margen" });
  const fila = lista.getByRole("row").filter({ hasText: "Más de 9,5 faltas" }).first();
  await expect(fila).toContainText("Más de 9,5 faltas");
  await expect(fila).toContainText("Apostar");
  await expect(fila).toContainText("Pendiente");

  // El desempeño, con sus filtros.
  const desempeno = page.getByTestId("desempeno");
  const filas = desempeno.getByRole("table").last().getByRole("row");
  await expect(filas.filter({ hasText: "Fútbol · Faltas" })).toHaveCount(1);
  await page.getByLabel("Cuota desde").fill("1");
  await expect(page.getByText("Escribe cuotas mayores que 1")).toBeVisible();
  await page.getByLabel("Cuota desde").fill("900");
  await expect(page.getByText("No hay nada con esos filtros.")).toBeVisible();
  await page.getByRole("button", { name: "Quitar filtros" }).click();
  await page.getByRole("combobox", { name: /^Mercado/ }).selectOption({ label: "Fútbol · Faltas" });
  await page.getByRole("combobox", { name: /^Período/ }).selectOption({ label: "Partido completo" });
  await expect(filas.filter({ hasText: "Fútbol · Faltas" })).toHaveCount(1);

  const descarga = page.waitForEvent("download");
  await desempeno.getByRole("button", { name: "Descargar en Excel" }).click();
  const archivo = await descarga;
  expect(archivo.suggestedFilename()).toMatch(/^deportes-daily-\d{4}-\d\d-\d\d\.xlsx$/);
  // Un .xlsx es un ZIP.
  expect(readFileSync(await archivo.path()).subarray(0, 2).toString()).toBe("PK");

  // La foto se mide de un mercado a la vez.
  await page.getByRole("combobox", { name: /^Qué se mide/ }).selectOption({ label: "Foto antes del partido" });
  await page.getByRole("combobox", { name: /^Mercado/ }).selectOption("");
  await expect(page.getByText("Elige un mercado para ver la foto.")).toBeVisible();
});

test("los umbrales se escriben en porcentaje, y el estado de las API está a la vista", async ({ page, request }) => {
  const partido = sportsFixture("favorable");
  await entrar(page, request);
  const fila = await ajusteDeLaLiga(page, partido);
  await expect(page.getByTestId("estado-api")).toContainText("Partidos por volver a pedir");
  await expect(page.getByTestId("cuotas-de-hoy")).toContainText("Cuotas de los partidos que faltan hoy");
  const minimo = fila.getByLabel("Se recomienda y es nivel medio desde (%)");
  await fila.getByRole("button", { name: "Editar" }).click();
  await fila.getByLabel("Motivo").fill(MOTIVO);
  // Lo que antes era 5 % ya no se toma como 0,05 %.
  await minimo.fill("0,05");
  await fila.getByRole("button", { name: "Guardar" }).click();
  await expect(fila.getByRole("alert")).toContainText("escribe un porcentaje");
  await minimo.fill("6,5");
  await fila.getByRole("button", { name: "Guardar" }).click();
  await expect(fila.getByText("6,5 %")).toBeVisible();
  await fila.getByRole("button", { name: "Editar" }).click();
  await expect(minimo).toHaveValue("6,5");
});

test("la cuota máxima de un mercado se edita con motivo", async ({ page, request }) => {
  const partido = sportsFixture("favorable");
  await entrar(page, request);
  const fila = await ajusteDeLaLiga(page, partido);
  await expect(fila.getByTestId("cuota-maxima")).toContainText("2,50 (del");
  await fila.getByRole("button", { name: "Editar" }).click();
  await fila.getByLabel("Motivo").fill(MOTIVO);
  await fila.getByLabel("Cuota máxima").fill("1");
  await fila.getByRole("button", { name: "Guardar" }).click();
  await expect(fila.getByRole("alert")).toContainText("Cuota máxima");
  await fila.getByLabel("Cuota máxima").fill("3,2");
  await fila.getByRole("button", { name: "Guardar" }).click();
  await expect(fila.getByTestId("cuota-maxima")).toHaveText("3,20");
});

test("volver a la versión anterior de un modelo queda en la bitácora", async ({ page, request }) => {
  const partido = sportsFixture("favorable");
  await entrar(page, request);

  let fila = await ajusteDeLaLiga(page, partido);
  const enUso = (await fila.getByTestId("version-en-uso").textContent())?.trim() ?? "";
  expect(enUso).toMatch(/^\d+$/);

  // Pasa a la versión 1 del mercado...
  await fila.getByRole("button", { name: "Editar" }).click();
  await fila.getByLabel("Versión del modelo").selectOption("1");
  await fila.getByLabel("Motivo").fill(`${MOTIVO}: a la 1`);
  await fila.getByRole("button", { name: "Guardar" }).click();
  await expect(fila.getByTestId("version-en-uso")).toHaveText("1");

  // ...y vuelve a la que tenía.
  fila = await ajusteDeLaLiga(page, partido);
  await fila.getByRole("button", { name: "Editar" }).click();
  await fila.getByLabel("Versión del modelo").selectOption(enUso);
  await fila.getByLabel("Motivo").fill(`${MOTIVO}: de vuelta`);
  await fila.getByRole("button", { name: "Guardar" }).click();
  await expect(fila.getByTestId("version-en-uso")).toHaveText(enUso);

  await page.goto("/admin/auditoria");
  const vuelta = page.getByRole("listitem").filter({ hasText: `Motivo: ${MOTIVO}: de vuelta` });
  await expect(vuelta).toHaveCount(1);
  await expect(vuelta).toContainText("Cambió los ajustes de un mercado de deportes");
  await expect(vuelta).toContainText(`active_model_version: 1`);
  await expect(vuelta).toContainText(`active_model_version: ${enUso}`);
});

test("los informes se muestran con su veredicto tal cual y una liga se suspende con motivo", async ({
  page,
  request,
}) => {
  const partido = sportsFixture("favorable");
  await entrar(page, request);
  await page.goto("/admin/deportes");

  await page.getByLabel("Informes del mercado").selectOption("football.goals");
  const informe = page.getByTestId("informe").filter({ hasText: "Versión 1" });
  await expect(informe).toContainText("sin medir");

  await page.getByLabel("Buscar en las ligas").fill(partido.competition);
  const liga = page.getByTestId("liga").filter({ hasText: partido.competition });
  await expect(liga.getByText("Encendida")).toBeVisible();
  await expect(liga.getByTestId("historial")).toHaveText("Historial cargando: 320 de 760 partidos");
  await liga.getByLabel("Motivo").fill(MOTIVO);
  await liga.getByRole("button", { name: "Suspender" }).click();
  await expect(liga.getByText("Suspendida")).toBeVisible();
  await expect(liga.getByTestId("historial")).toHaveCount(0);

  // Con el catálogo ya cargado: antes de cargar, la lista tampoco la trae.
  const catalogo = page.waitForResponse("**/sports/competitions?*");
  await page.goto("/deportes/partido");
  await catalogo;
  await expect(page.getByLabel("Liga").locator("option", { hasText: partido.competition })).toHaveCount(0);
});

test("encender una liga pone a cargar su historial, y se ve cuándo termina o queda en pausa", async ({
  page,
  request,
}) => {
  const partido = sportsFixture("favorable");
  await entrar(page, request);
  await page.goto("/admin/deportes");
  await page.getByLabel("Buscar en las ligas").fill(partido.competition);
  const liga = page.getByTestId("liga").filter({ hasText: partido.competition });
  for (const [boton, estado] of [
    ["Suspender", "Suspendida"],
    ["Encender", "Encendida"],
  ]) {
    await liga.getByLabel("Motivo").fill(MOTIVO);
    await liga.getByRole("button", { name: boton }).click();
    await expect(liga.getByText(estado, { exact: true })).toBeVisible();
    await expect(liga.getByLabel("Motivo")).toHaveValue("");
  }
  await expect(liga.getByTestId("historial")).toHaveText(
    "Historial cargando: empieza en la próxima corrida de la ingesta",
  );

  // Los otros estados, con la misma respuesta de la API y solo el historial cambiado.
  const estados = [
    [{ status: "complete", loaded: 760, total: 760, retry_at: null }, "Historial completo: 760 partidos"],
    [
      { status: "paused", loaded: 320, total: 760, retry_at: null },
      "Historial en pausa por el tope del día: 320 de 760 partidos. Sigue después de las 7:00 p. m. (hora de Colombia)",
    ],
    [
      { status: "waiting", loaded: 758, total: 760, retry_at: "2026-12-14T20:00:00Z" },
      /^Historial en espera por un fallo: 758 de 760 partidos\. Se reintenta solo después del 14 .*2026/,
    ],
    [
      { status: "off", loaded: 320, total: 760, retry_at: null },
      "Carga del historial apagada: 320 de 760 partidos",
    ],
  ] as const;
  for (const [history, texto] of estados) {
    await page.route("**/admin/sports/competitions?*", async (route) => {
      const respuesta = await route.fetch();
      const cuerpo = (await respuesta.json()) as { competitions: { history: unknown }[] };
      for (const c of cuerpo.competitions) c.history = history;
      await route.fulfill({ response: respuesta, json: cuerpo });
    });
    await page.reload();
    await page.getByLabel("Buscar en las ligas").fill(partido.competition);
    await expect(liga.getByTestId("historial")).toHaveText(texto);
    await page.unroute("**/admin/sports/competitions?*");
  }
});

test("apagar un deporte lo saca de las pantallas, y encenderlo lo devuelve", async ({ page, request }) => {
  await entrar(page, request);
  await page.goto("/admin/deportes");
  // El tenis no lo usan las demás pruebas, que corren a la vez.
  const fila = page.getByTestId("modalidad-tennis-prematch");
  await expect(page.getByTestId("modalidad-tennis-live")).toContainText("Sin cobertura en vivo");
  await expect(page.getByTestId("modalidad-tennis-live").getByRole("button")).toHaveCount(0);
  await fila.getByRole("button", { name: "Apagar" }).click();
  await expect(page.getByText("Escribe el motivo del cambio.")).toBeVisible();
  await page.getByLabel("Motivo del cambio").fill(MOTIVO);
  await fila.getByRole("button", { name: "Apagar" }).click();
  await expect(fila).toContainText("Apagado");
  try {
    await page.goto("/deportes/partido");
    await page.getByRole("button", { name: "Tenis" }).click();
    await expect(page.getByText("No disponible por ahora")).toBeVisible();
  } finally {
    await page.goto("/admin/deportes");
    await page.getByLabel("Motivo del cambio").fill(MOTIVO);
    await fila.getByRole("button", { name: "Encender" }).click();
    await expect(fila).toContainText("Encendido");
  }
});

test("con un documento legal por aceptar, el panel de deportes sigue abriendo", async ({ page }) => {
  // El administrador sembrado no aceptó ningún documento: así queda uno real al publicar una versión nueva.
  await loginViaUi(page, ADMIN_EMAIL, ADMIN_PASSWORD);
  await expect(page.getByRole("heading", { level: 1, name: "Antes de continuar" })).toBeVisible();
  await page.goto("/admin/deportes");
  await expect(page.getByTestId("modalidad-football-prematch").getByRole("button")).toBeVisible();
  await expect(page.getByText(/debes aceptar la versión vigente/)).toHaveCount(0);
});

test("con un documento legal por aceptar, el administrador sigue viendo los interruptores", async ({ page }) => {
  // El administrador sembrado no tiene consentimientos, como cualquiera al publicar una política nueva.
  await loginViaUi(page, ADMIN_EMAIL, ADMIN_PASSWORD);
  await expect(page).toHaveURL(/\/dashboard/);
  await page.goto("/admin/deportes");
  await expect(page.getByTestId("modalidad-football-live")).toBeVisible();
  await expect(page.getByText(/debes aceptar la versión vigente/)).toHaveCount(0);
});
