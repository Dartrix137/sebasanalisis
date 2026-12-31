import { expect, test } from "@playwright/test";

import { API_URL, loginViaUi, registerViaApi, sportsAdmin, uniqueEmail } from "./helpers";

/**
 * Guías de la ruleta (2026-11-12): la ventana sale una sola vez en el inicio, y
 * después los videos y el PDF siguen en `/juegos/ruleta/guias`.
 *
 * La API de los tests corre con `GUIDES_ENABLED=false` (`start-api.mjs`), así que
 * aquí se simula la respuesta de las guías. YouTube no se carga: su marco se
 * responde con una página vacía, para no salir a la red.
 */

const GUIAS = {
  videos: [
    { title: "Parte 1", youtube_id: "AbCdEfGhIj1", seconds: 713, text: "" },
    { title: "Parte 2", youtube_id: "AbCdEfGhIj2", seconds: 60, text: "" },
  ],
  pdfs: [
    {
      title: "la guía (PDF)",
      url: "https://res.cloudinary.com/demo/image/upload/fl_attachment/guia.pdf",
    },
  ],
};

test("la ventana de las guías sale una vez y después quedan en Guías", async ({
  page,
  request,
}) => {
  await page.route(`${API_URL}/games/*/guides`, (route) => route.fulfill({ json: GUIAS }));
  await page.route("https://www.youtube-nocookie.com/**", (route) =>
    route.fulfill({ contentType: "text/html", body: "<!doctype html><title>video</title>" }),
  );

  const email = uniqueEmail();
  await registerViaApi(request, email, { guias: "pendiente" });
  await loginViaUi(page, email);
  await expect(page).toHaveURL(/\/dashboard/);

  // La ventana: el primer video, el paso al segundo y el PDF.
  const ventana = page.getByTestId("guias-ventana");
  await expect(ventana).toBeVisible();
  await expect(ventana.getByText("Video 1 de 2: Parte 1")).toBeVisible();
  await expect(ventana.locator('iframe[src*="youtube-nocookie.com/embed/AbCdEfGhIj1"]')).toBeAttached();
  await ventana.getByRole("button", { name: "Siguiente: Parte 2" }).click();
  await expect(ventana.getByText("Video 2 de 2: Parte 2")).toBeVisible();
  await expect(ventana.locator('iframe[src*="youtube-nocookie.com/embed/AbCdEfGhIj2"]')).toBeAttached();
  await expect(ventana.getByTestId("guia-pdf")).toHaveAttribute("href", GUIAS.pdfs[0].url);

  // Al cerrarla queda anotada en el servidor y no vuelve a salir.
  const anotada = page.waitForResponse(
    (r) => r.url().endsWith("/auth/me/guides-seen") && r.request().method() === "POST",
  );
  await ventana.getByRole("button", { name: "Cerrar" }).click();
  expect((await anotada).ok()).toBeTruthy();
  await expect(ventana).toBeHidden();
  await page.reload();
  await expect(page.getByRole("heading", { name: /^¡Hola/ })).toBeVisible();
  await expect(page.getByTestId("guias-ventana")).toHaveCount(0);

  // Siguen en el apartado "Guías" de la ruleta.
  await page.getByRole("link", { name: "Acceder a ruleta" }).click();
  await page.getByTestId("guias-enlace").click();
  await expect(page).toHaveURL(/\/juegos\/ruleta\/guias$/);
  await expect(page.getByRole("heading", { name: "Parte 1" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Parte 2" })).toBeVisible();
  await expect(page.locator('iframe[src*="youtube-nocookie.com/embed/"]')).toHaveCount(2);
  await expect(page.getByTestId("guia-pdf")).toHaveAttribute("href", GUIAS.pdfs[0].url);
});

test("con las guías ya vistas, el inicio no muestra la ventana", async ({ page, request }) => {
  await page.route(`${API_URL}/games/*/guides`, (route) => route.fulfill({ json: GUIAS }));
  const email = uniqueEmail();
  await registerViaApi(request, email);
  await loginViaUi(page, email);
  await expect(page.getByRole("heading", { name: /^¡Hola/ })).toBeVisible();
  await expect(page.getByTestId("guias-ventana")).toHaveCount(0);
});

test("los videotutoriales del inicio dicen su duración, y sin videos de un bot no hay tarjeta", async ({ page, request }) => {
  await page.route(`${API_URL}/games/*/guides`, (route) =>
    route.fulfill({ json: route.request().url().includes("/ruleta/") ? GUIAS : { videos: [], pdfs: [] } }),
  );
  let youtube = 0;
  await page.route("https://www.youtube-nocookie.com/**", (route) => {
    youtube += 1;
    return route.fulfill({ contentType: "text/html", body: "<!doctype html><title>video</title>" });
  });
  const { email } = await sportsAdmin(request);
  await loginViaUi(page, email);
  const videos = page.getByRole("region", { name: "Videotutoriales" });
  await expect(videos.getByRole("link")).toHaveCount(1);
  await expect(videos.getByRole("link", { name: /Cómo utilizar ruleta.*Ver tutorial · 2 videos, 12:53/ })).toBeVisible();
  // El inicio no carga YouTube: eso ocurre al abrir la guía.
  expect(youtube).toBe(0);

  await page.goto("/deportes");
  await expect(page.getByRole("heading", { name: "Tu cuenta" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Ayuda", exact: true })).toHaveCount(0);
});

test("los manuales de deportes salen en su ayuda y en \"Ayuda y tutoriales\", y se descargan de nuestro sitio", async ({ page, request }) => {
  const pdfs = [
    { title: "la guía rápida de deportes (PDF)", url: "/guias/guia-rapida.pdf" },
    { title: "el manual de deportes (PDF)", url: "/guias/manual-de-deportes.pdf" },
  ];
  await page.route(`${API_URL}/games/*/guides`, (route) =>
    route.fulfill({ json: { videos: [], pdfs: route.request().url().includes("/deportes/") ? pdfs : [] } }),
  );
  const { email } = await sportsAdmin(request);
  await loginViaUi(page, email);
  await expect(page).toHaveURL(/\/dashboard/);
  // En el inicio solo van los videos.
  await expect(page.getByRole("region", { name: "Manuales" })).toHaveCount(0);
  await page.goto("/deportes");
  const ayuda = page.getByRole("region", { name: "Ayuda" });
  await expect(ayuda.getByTestId("guia-pdf")).toHaveCount(2);
  await expect(ayuda.getByRole("listitem")).toHaveCount(0);

  await page.goto("/soporte");
  const manuales = page.getByRole("region", { name: "Manuales" });
  await expect(manuales.getByRole("heading", { level: 3 })).toHaveText(["Bot de apuestas deportivas"]);
  for (const pdf of pdfs) {
    const descarga = page.waitForEvent("download");
    await manuales.getByRole("link", { name: new RegExp(pdf.title.replace(/[()]/g, "\\$&")) }).click();
    expect((await descarga).suggestedFilename()).toBe(pdf.url.split("/").pop());
  }
  await expect(page.getByRole("heading", { level: 2, name: "Soporte" })).toBeVisible();
});

test("la ayuda de deportes lleva al video de cada función, que no empieza solo", async ({ page, request }) => {
  const deportes = {
    videos: [
      { title: "La mejor apuesta del día", youtube_id: "AbCdEfGhIj3", seconds: 95, text: "Filtros por deporte y modalidad." },
      { title: "Analizar un partido", youtube_id: "AbCdEfGhIj4", seconds: 130, text: "Buscar, elegir mercado y leer datos." },
    ],
    pdfs: [],
  };
  await page.route(`${API_URL}/games/*/guides`, (route) => route.fulfill({ json: deportes }));
  await page.route("https://www.youtube-nocookie.com/**", (route) =>
    route.fulfill({ contentType: "text/html", body: "<!doctype html><title>video</title>" }),
  );
  const { email } = await sportsAdmin(request);
  await loginViaUi(page, email);
  await expect(page).toHaveURL(/\/dashboard/);
  await page.goto("/deportes");
  const ayuda = page.getByRole("region", { name: "Ayuda" });
  await expect(ayuda.getByRole("link")).toHaveCount(2);
  await ayuda.getByRole("link", { name: /Analizar un partido.*2:10/ }).click();
  await expect(page).toHaveURL(/\/juegos\/deportes\/guias#video-AbCdEfGhIj4$/);
  const video = page.locator('iframe[title="Analizar un partido"]');
  await expect(video).toBeAttached();
  await expect(video).not.toHaveAttribute("src", /autoplay/);
  await expect(page.getByText("Duración: 2:10")).toBeVisible();
  await expect(page.getByRole("button", { name: "¿No carga? Reintentar" })).toHaveCount(2);
  await expect(page.getByRole("link", { name: "Volver al juego" })).toHaveAttribute("href", "/deportes");
});
