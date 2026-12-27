import { expect, test, type Page } from "@playwright/test";

import {
  adminAuth,
  API_URL,
  checkRegisterConsents,
  chooseFakeCard,
  expectEmail,
  fillRegisterIdentity,
  goViaAccountMenu,
  linkFromEmail,
  PASSWORD,
  sportsFixture,
  uniqueEmail,
  type SportsFixture,
} from "./helpers";

/**
 * El recorrido completo de un cliente nuevo en un celular (requerimientos del
 * cliente, 16, y la lista de aceptación de sus ajustes finales): registro, plan,
 * pago, comprobante, inicio con los dos bots, tutoriales, las tres funciones de
 * deportes, el historial y la cuenta.
 *
 * Corre en el proyecto `serial`: pone Deportes como activo, que en paralelo
 * cambiaría el inicio de las demás pruebas, y al terminar lo deja como estaba.
 */

test.use({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });

const GUIAS = {
  videos: [{ title: "Parte 1", youtube_id: "AbCdEfGhIj1", seconds: 713, text: "" }],
  pdf: null,
};

/** Ninguna pantalla se desborda a los lados. */
async function cabe(page: Page) {
  expect(await page.evaluate(() => document.documentElement.scrollWidth), page.url()).toBeLessThanOrEqual(390);
}

async function elegirPartido(page: Page, partido: SportsFixture) {
  await page.getByLabel("Fecha").fill(partido.day);
  await page.getByLabel("Liga").selectOption({ label: partido.competition });
  await page.getByRole("button", { name: `${partido.home} vs. ${partido.away}` }).click();
}

test("un cliente nuevo, del registro a su historial, en un celular", async ({ page, request }) => {
  test.setTimeout(120_000);
  const partido = sportsFixture("favorable");
  const headers = await adminAuth(request);
  const menu = (await (await request.get(`${API_URL}/admin/games`, { headers })).json()) as {
    items: { id: string; slug: string; status: string }[];
  };
  const deportes = menu.items.find((g) => g.slug === "deportes")!;
  const estado = async (status: string) => {
    const res = await request.patch(`${API_URL}/admin/games/${deportes.id}`, {
      headers,
      data: { status, reason: "Recorrido de un cliente en un celular (e2e)" },
    });
    expect(res.ok(), await res.text()).toBeTruthy();
  };
  // El menú de producción: sin los dados que dejan otras pruebas en la base.
  await page.route((url) => url.href.startsWith(`${API_URL}/games?`), async (route) => {
    const res = await route.fetch();
    if (!res.ok() || route.request().method() !== "GET") return route.fulfill({ response: res });
    const lista = (await res.json()) as { items: { slug: string }[] };
    return route.fulfill({
      response: res,
      json: { ...lista, items: lista.items.filter((g) => !g.slug.startsWith("dados")) },
    });
  });
  await page.route(`${API_URL}/games/ruleta/guides`, (route) => route.fulfill({ json: GUIAS }));
  await page.route("https://www.youtube-nocookie.com/**", (route) =>
    route.fulfill({ contentType: "text/html", body: "<!doctype html><title>video</title>" }),
  );
  await estado("active");
  try {
    // Registro y correo.
    const email = uniqueEmail();
    await page.goto("/register");
    await cabe(page);
    await fillRegisterIdentity(page);
    await page.getByLabel("Correo electrónico").fill(email);
    await page.locator("#password").fill(PASSWORD);
    await checkRegisterConsents(page);
    await page.getByRole("button", { name: "Crear mi cuenta" }).click();
    await expect(page).toHaveURL(/\/planes/);
    await page.goto(await linkFromEmail(email, "Confirma tu correo"));
    await expect(page.getByText("Tu correo quedó confirmado")).toBeVisible();

    // Plan y pago.
    await page.goto("/planes");
    await cabe(page);
    await page.getByRole("article", { name: "Acceso Mensual" }).getByRole("link", { name: "Elegir plan" }).click();
    await expect(page.getByRole("heading", { level: 1, name: "Confirma tu pago" })).toBeVisible();
    await page.getByLabel("Dirección").fill("Calle 1 # 2-3");
    await page.getByLabel("Departamento").selectOption("11");
    await page.getByLabel(/Ciudad|Municipio/).selectOption("11001");
    await page.getByRole("radio", { name: "Pago único" }).check();
    await chooseFakeCard(page);
    await cabe(page);
    await page.getByRole("button", { name: /^Ir a pagar/ }).click();
    await page.getByRole("button", { name: "Aprobar el pago" }).click();
    await expect(page.getByText("¡Pago exitoso!")).toBeVisible();
    await expectEmail(email, "Recibo de tu pago en Sebasanálisis");
    await cabe(page);
    await page.getByRole("link", { name: "Acceder a la plataforma" }).click();

    // La primera entrada muestra una vez las guías.
    const ventana = page.getByTestId("guias-ventana");
    await expect(ventana).toBeVisible();
    await ventana.getByRole("button", { name: "Cerrar" }).click();

    // Inicio: los dos bots, sin mesas, y los tutoriales debajo.
    await expect(page.getByTestId("juego-ruleta")).toBeVisible();
    await expect(page.getByTestId("juego-deportes")).toBeVisible();
    await expect(page.getByRole("button", { name: /abrir mesa/i })).toHaveCount(0);
    await expect(page.getByRole("link", { name: /Cómo utilizar ruleta/ })).toBeVisible();
    await cabe(page);
    await page.getByRole("link", { name: /Cómo utilizar ruleta/ }).click();
    await expect(page.getByText("Duración: 11:53")).toBeVisible();
    await cabe(page);

    // Las tres funciones. "Próximamente" ya no sale para el cliente.
    await page.goto("/dashboard");
    await page.getByRole("link", { name: "Acceder a deportivas" }).click();
    await expect(page.getByText(/Próximamente/)).toHaveCount(0);
    await cabe(page);
    await page.getByRole("link", { name: /Recomendaciones del día/ }).click();
    await expect(page.getByRole("heading", { level: 1, name: "La mejor apuesta del día" })).toBeVisible();
    await cabe(page);

    await page.goto("/deportes/partido");
    await elegirPartido(page, partido);
    const tarjeta = page.getByTestId("tarjeta-analisis");
    await expect(tarjeta.getByText("Apostar: Más de 9,5 faltas")).toBeVisible();
    await expect(tarjeta.getByText("Probabilidad de acertar", { exact: true }).first()).toBeVisible();
    await cabe(page);

    await page.goto("/deportes/mi-apuesta");
    await elegirPartido(page, partido);
    await page.getByLabel("Mercado").selectOption({ label: "Faltas" });
    await page.getByLabel("Línea").fill("9,5");
    await page.getByLabel("Tu cuota").fill("3,10");
    await page.getByRole("button", { name: "Evaluar mi apuesta" }).click();
    await expect(tarjeta.getByText("Más de 9,5 faltas").first()).toBeVisible();
    await tarjeta.getByRole("button", { name: "Registrar apuesta" }).click();
    await tarjeta.getByRole("button", { name: "Guardar apuesta" }).click();
    await expect(tarjeta.getByText("Apuesta registrada")).toBeVisible();
    await cabe(page);

    // Historial y cuenta.
    await page.goto("/deportes/estadisticas");
    await expect(page.getByTestId("historial").getByText(`${partido.home} vs. ${partido.away}`)).toBeVisible();
    await cabe(page);
    await page.goto("/deportes/capital");
    await cabe(page);
    await goViaAccountMenu(page, "Mi suscripción");
    await expect(page.getByRole("heading", { name: "Suscripción", exact: true })).toBeVisible();
    await cabe(page);
  } finally {
    await estado(deportes.status);
  }
});
