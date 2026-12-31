import { expect, test, type APIRequestContext, type Locator, type Page } from "@playwright/test";

import {
  API_URL,
  loginViaUi,
  sportsAdmin,
  sportsBet,
  sportsCapital,
  sportsFixture,
  sportsLive,
  sportsParlay,
  type SportsFixture,
} from "./helpers";

// La línea y la opción cambian de rótulo según el mercado.
const LINEA = /^(Cantidad de|Hándicap)/;
const OPCION = /^(Opción|Más o menos)/;

// Pantallas de /deportes (Fase 6, tarea 11). El juego sigue "Próximamente":
// cada test entra con su propia cuenta administradora (helpers.sportsAdmin), y
// los partidos los siembra helpers.sportsFixture en la base de e2e.

// Las reglas de devolución, fijas en la tarjeta (Review Focus 1 a 3 del plan).
const DEVOLUCION = /si el partido se aplaza, se cancela o a los 7 días de su inicio sigue sin terminar/;
// Las horas van siempre en hora de Colombia, y la pantalla lo dice: entra gente de otros países.
const HORAS = "Las fechas y las horas son de Colombia (UTC-5).";
const NOTA_ACIERTO = /^No asegura resultados\./;
// El aviso, una sola vez por tarjeta o por mercado: uno si se recomienda y otro si no, o con la cuota del usuario.
const AVISO =
  "basada en estadísticas, no es una predicción. El valor estadístico mide qué tan favorable es la cuota frente a la probabilidad estimada de acierto, no asegura resultados. Juega con responsabilidad.";
const LINEA_FIJA = `Recomendación ${AVISO}`;
const LINEA_EVALUADA = `Evaluación ${AVISO}`;

/** Abre un bloque de "Otras opciones y mercados" y devuelve su contenido. */
async function abrirBloque(page: Page, nombre: string): Promise<Locator> {
  const opciones = page.getByRole("region", { name: "Otras opciones y mercados" });
  await opciones.getByRole("button", { name: nombre, exact: true }).click();
  return opciones.getByRole("region", { name: nombre, exact: true });
}

/** Despliega "Capital" en "Mis estadísticas". */
async function abrirCapital(page: Page) {
  await page.getByTestId("capital").getByText("Capital", { exact: true }).click();
}

async function entrar(page: Page, request: APIRequestContext) {
  const cuenta = await sportsAdmin(request);
  await loginViaUi(page, cuenta.email);
  await expect(page).toHaveURL(/\/dashboard/);
  return cuenta.headers;
}

/** Elige el partido sembrado en el buscador de partidos. */
async function elegirPartido(page: Page, partido: SportsFixture, enVivo = false) {
  const cambiar = page.getByRole("button", { name: "Cambiar partido" });
  if (await cambiar.isVisible()) await cambiar.click();
  if (enVivo) await page.getByRole("button", { name: "En vivo", exact: true }).click();
  else await page.getByLabel("Fecha").selectOption(partido.day);
  await page.getByLabel(/^(Liga|Torneo)/).selectOption({ label: partido.competition });
  await page.getByRole("button", { name: `${partido.home} vs. ${partido.away}` }).click();
}

test("el menú de deportes lleva a las cinco opciones", async ({ page, request }) => {
  await entrar(page, request);
  await page.getByTestId("juego-deportes").getByRole("link").click();
  await expect(page).toHaveURL(/\/deportes$/);
  for (const opcion of [
    "Recomendaciones del día",
    "Analizar un partido",
    "Analizar mi apuesta",
    "Gestión de capital",
    "Mis estadísticas",
  ]) {
    await expect(page.getByRole("link", { name: new RegExp(opcion) })).toBeVisible();
  }
});

test("la liga se busca en todo el calendario, y un día sin partidos dice cuándo es el próximo", async ({ page, request }) => {
  const partido = sportsFixture("favorable");
  await entrar(page, request);
  await page.goto("/deportes/partido");
  const fecha = page.getByLabel("Fecha");
  await expect(page.getByText(/^Hay calendario hasta el /)).toBeVisible();
  // Todos los días disponibles y los siete siguientes a hoy.
  await expect(fecha.locator("option")).toHaveCount(9);
  await expect(fecha).not.toHaveValue("");
  await page.getByLabel("Liga").selectOption({ label: partido.competition });
  await expect(fecha).toHaveValue("");
  const boton = page.getByRole("button", { name: `${partido.home} vs. ${partido.away}` });
  await expect(boton).toBeVisible();

  await fecha.selectOption({ index: 5 });
  await expect(page.getByText(new RegExp(`^No hay partidos de ${partido.competition} ese día\\. El próximo es el .+\\.$`))).toBeVisible();
  await page.getByRole("button", { name: "Ver todos los días" }).click();
  await expect(boton).toBeVisible();

  // Sin partidos, la liga sigue en el selector.
  sportsLive(partido.event_id, "aplazar");
  await page.reload();
  await page.getByLabel("Liga").selectOption({ label: partido.competition });
  await expect(page.getByText(new RegExp(`^No hay partidos de ${partido.competition} hasta el `))).toBeVisible();
});

test("las coincidencias salen pegadas al texto y se cierran al elegir", async ({ page, request }) => {
  const partido = sportsFixture("favorable");
  await entrar(page, request);
  await page.goto("/deportes/partido");
  await page.getByLabel("Buscar por equipo").fill(partido.home);
  const boton = page.getByRole("region", { name: "Coincidencias" }).getByRole("button", {
    name: `${partido.home} vs. ${partido.away}`,
  });
  await expect(boton).toContainText(partido.competition);
  const [resultado, fecha] = await Promise.all([boton.boundingBox(), page.getByLabel("Fecha").boundingBox()]);
  expect(resultado!.y).toBeLessThan(fecha!.y);
  await boton.click();
  await expect(page.getByRole("group", { name: "Partido elegido" })).toContainText(partido.home);
  await page.getByRole("button", { name: "Cambiar partido" }).click();
  await expect(page.getByLabel("Buscar por equipo")).toHaveValue("");
});

test("el menú separa las modalidades y muestra el saldo y las pendientes", async ({ page, request }) => {
  const partido = sportsFixture("favorable");
  const headers = await entrar(page, request);
  await page.goto("/deportes");
  await expect(page.getByTestId("dato-capital")).toHaveText("Opcional · sin configurar");

  await sportsCapital(request, headers);
  await sportsBet(request, headers, partido, { simulated: false });
  await page.reload();
  const modalidades = page.getByRole("region", { name: "Modalidades" });
  for (const o of ["Recomendaciones del día", "Analizar un partido", "Analizar mi apuesta"]) {
    await expect(modalidades.getByRole("link", { name: new RegExp(o) })).toBeVisible();
  }
  // Los textos del cliente (p. 12): qué hace cada una, y que la tercera acepta combinadas.
  await expect(modalidades).toContainText("cuando exista una opción favorable");
  await expect(modalidades).toContainText("Ingresa tu apuesta sencilla o combinada");
  // El aviso va una sola vez, en el inicio.
  await expect(page.getByText(/Apostar implica riesgo/)).toHaveCount(0);
  // En el celular las tres se ven completas sin desplazarse.
  await page.setViewportSize({ width: 390, height: 844 });
  for (const enlace of await modalidades.getByRole("link").all()) {
    await expect(enlace).toBeInViewport({ ratio: 1 });
  }
  await expect(modalidades.getByRole("link", { name: /Gestión de capital/ })).toHaveCount(0);
  await expect(page.getByTestId("dato-capital")).toContainText("Saldo");
  await expect(page.getByTestId("dato-estadisticas")).toHaveText(/^1 apuesta pendiente · Últimos 7 días: 0/);
});

test("recomendación del día muestra una o dice que no hay", async ({ page, request }) => {
  sportsFixture("favorable");
  await entrar(page, request);
  await page.goto("/deportes");
  await page.getByRole("link", { name: /Recomendaciones del día/ }).click();
  await expect(page.getByRole("heading", { name: "Recomendaciones del día", level: 1 })).toBeVisible();

  // "Todos", de entrada: la de cada deporte que tenga una.
  await expect(page.getByRole("button", { name: "Todos" })).toHaveAttribute("aria-pressed", "true");
  // Revisa la de cada deporte: la primera consulta del día puede tardar unos segundos.
  await expect(page.getByTestId("tarjeta-analisis").getByText(/^Apostar: /)).toBeVisible({ timeout: 30_000 });

  // Fútbol: hay un partido de hoy cuya cuota pasa de largo la mínima.
  await page.getByRole("button", { name: "Fútbol" }).click();
  const tarjeta = page.getByTestId("tarjeta-analisis");
  await expect(tarjeta.getByText(/^Apostar: /)).toBeVisible();
  await expect(tarjeta.getByTestId("titulo-tarjeta")).toHaveText("★ Mejor apuesta del día");
  // El título va encima de los escudos, y el aviso, una sola vez.
  const [titulo, escudo] = await Promise.all([
    tarjeta.getByTestId("titulo-tarjeta").boundingBox(),
    tarjeta.getByTestId("escudo-home").first().boundingBox(),
  ]);
  expect(titulo!.y).toBeLessThan(escudo!.y);
  await expect(page.getByText(LINEA_FIJA)).toHaveCount(1);
  await expect(page.getByText(/^Actualizado a las \d{2}:\d{2} \(hora de Colombia\)\.$/)).toBeVisible();

  // Baloncesto: ninguna liga encendida en la base de e2e, nada que recomendar.
  await page.getByRole("button", { name: "Baloncesto" }).click();
  await expect(page.getByText("Sin recomendaciones disponibles", { exact: true })).toBeVisible();
  await expect(page.getByTestId("tarjeta-analisis")).toHaveCount(0);
});

test("\"Todos\" muestra la de cada deporte que tenga una", async ({ page, request }) => {
  sportsFixture("favorable");
  await entrar(page, request);
  await page.route("**/sports/daily/overall", async (route) => {
    const response = await route.fetch();
    const json = await response.json();
    const futbol = json.sports.find((d: { sport: string }) => d.sport === "football");
    // La misma recomendación, como si el tenis tuviera la suya.
    const rec = futbol.recommendation;
    const tenis = {
      ...futbol,
      sport: "tennis",
      recommendation: { ...rec, id: "00000000-0000-4000-8000-000000000001", event: { ...rec.event, sport: "tennis", home: "Jugadora A", away: "Jugadora B" } },
    };
    const sports = json.sports.map((d: { sport: string }) => (d.sport === "tennis" ? tenis : d));
    return route.fulfill({ response, json: { ...json, sports } });
  });
  await page.goto("/deportes/dia");
  const tarjetas = page.getByTestId("tarjeta-analisis");
  await expect(tarjetas).toHaveCount(2, { timeout: 30_000 });
  await expect(page.getByTestId("titulo-tarjeta")).toHaveText(["★ Mejor apuesta del día", "★ Mejor apuesta del día"]);
  await expect(tarjetas.nth(1).getByRole("heading", { level: 2 })).toHaveText("Jugadora A vs. Jugadora B");
});

test("analizar un partido destaca el mejor mercado o No apostar", async ({ page, request }) => {
  const favorable = sportsFixture("favorable");
  const sinValor = sportsFixture("sin_valor");
  await entrar(page, request);
  await page.goto("/deportes/partido");
  await expect(page.getByRole("heading", { name: "Analizar un partido", level: 1 })).toBeVisible();
  await expect(page.getByText(HORAS)).toBeVisible();

  await elegirPartido(page, favorable);
  const tarjeta = page.getByTestId("tarjeta-analisis");
  await expect(tarjeta.getByText(/\d{2}:\d{2} \(hora de Colombia\)$/)).toBeVisible();
  await expect(tarjeta.getByText("Apostar: Más de 9,5 faltas")).toBeVisible();
  await expect(tarjeta.getByTestId("nivel").first()).toHaveText(/^Valor estadístico (alto|medio)$/);
  await expect(tarjeta.getByTestId("titulo-tarjeta")).toHaveText("★ Mejor apuesta del partido");
  // Un solo botón abre el detalle, justo debajo, y lo cierra. El respaldo va adentro.
  const datos = tarjeta.getByTestId("datos-opcion");
  const abrir = tarjeta.getByRole("button", { name: "Ver análisis detallado" });
  const cerrar = tarjeta.getByRole("button", { name: "Ocultar análisis detallado" });
  await expect(abrir).toHaveCount(1);
  await expect(datos).toBeHidden();
  await abrir.click();
  await expect(abrir).toHaveCount(0);
  await expect(datos.getByText("¿Por qué se recomienda?")).toBeVisible();
  await expect(tarjeta.getByText(/^Promedio de 2 casas, actualizada a las \d{2}:\d{2} \(hora de Colombia\)\.$/)).toBeVisible();
  await expect(tarjeta.getByText(/^Valor de la cuota: .* menos 1\. Aquí, \+\d+,\d %\.$/)).toBeVisible();
  await expect(tarjeta.getByText(/está sin medir contra las cuotas de las casas\.$/)).toBeVisible();
  // En faltas va el árbitro: este partido todavía no lo tiene.
  await expect(datos.getByText("Árbitro sin confirmar.")).toBeVisible();
  for (const equipo of [favorable.home, favorable.away]) {
    const bloque = datos.getByRole("region", { name: equipo });
    await expect(bloque.getByText("Últimos 10 partidos")).toBeVisible();
    await expect(bloque.getByText(/^Más de 9,5 faltas en \d+ de 10$/)).toBeVisible();
    await expect(bloque.getByText(/^Promedio de faltas: \d+,\d; sus rivales, \d+,\d\.$/)).toBeVisible();
  }
  // A la vista, las dos cifras; lo técnico, plegado.
  await cerrar.click();
  await expect(tarjeta.getByText("Probabilidad estimada", { exact: true })).toBeVisible();
  await expect(tarjeta.getByText(NOTA_ACIERTO)).toBeVisible();
  await expect(tarjeta.getByText("Cuota promedio")).toBeVisible();
  await expect(tarjeta.getByText("Promedio de las casas consultadas. Puede variar según la casa.")).toBeVisible();
  await expect(tarjeta.getByText("Cuota mínima", { exact: true })).toBeHidden();
  await expect(tarjeta.getByText("Cuota justa estimada")).toBeHidden();
  // En el detalle, las dos probabilidades van siempre juntas.
  await tarjeta.getByText("Ver análisis detallado").click();
  await expect(tarjeta.getByText("Estimación estadística")).toBeVisible();
  await expect(tarjeta.getByText("La cuota implica, sin el margen de las casas")).toBeVisible();
  await expect(tarjeta.getByText("Cuota justa estimada")).toBeVisible();
  await expect(tarjeta.getByText("Cuota mínima", { exact: true })).toBeVisible();
  await expect(tarjeta.getByTestId("sin-recomendacion")).toHaveCount(0);
  await expect(tarjeta.getByText(LINEA_FIJA)).toBeVisible();
  // Las reglas de devolución están siempre en la tarjeta, en su desplegable.
  await tarjeta.getByText("Reglas de devolución").click();
  await expect(tarjeta.getByText(DEVOLUCION)).toBeVisible();

  // Si nada llega al mínimo se avisa, y la mejor evaluada va sin recomendarla.
  await elegirPartido(page, sinValor);
  await expect(tarjeta.getByTestId("sin-recomendacion")).toContainText("No hay una recomendación viable en este partido");
  await expect(tarjeta.getByTestId("sin-recomendacion")).toContainText("la sugerencia es no apostar.");
  await expect(tarjeta.getByText(/^Opción evaluada: /)).toBeVisible();
  await expect(tarjeta.getByTestId("nivel").first()).toHaveText("Valor estadístico ajustado");
  await expect(tarjeta.getByTestId("motivo")).toHaveText(/^La cuota paga cerca de lo que justifican las estadísticas/);
  await expect(tarjeta.getByText(/^Apostar: /)).toHaveCount(0);
  await expect(tarjeta.getByTestId("titulo-tarjeta")).toHaveCount(0);
  await abrir.click();
  await expect(tarjeta.getByText("Estadísticas relevantes")).toBeVisible();
  await expect(tarjeta.getByText(LINEA_EVALUADA)).toBeVisible();
});

test("un partido sin cuotas está pendiente y trae el análisis preliminar", async ({ page, request }) => {
  const partido = sportsFixture("sin_cuotas");
  await entrar(page, request);
  await page.goto("/deportes/partido");
  await page.getByLabel("Fecha").selectOption(partido.day);
  await expect(page.getByRole("button", { name: `${partido.home} vs. ${partido.away}` })).toContainText(
    "Pendiente de cuotas",
  );
  await elegirPartido(page, partido);
  const tarjeta = page.getByTestId("tarjeta-analisis");
  await expect(tarjeta.getByText("Pendiente de cuotas", { exact: true })).toBeVisible();
  await expect(tarjeta.getByText(/^Ya hay estadísticas\./)).toBeVisible();
  await expect(tarjeta.getByText(/^(Apostar: |No apostar)/)).toHaveCount(0);
  const preliminar = tarjeta.getByRole("region", { name: "Análisis preliminar" });
  await expect(preliminar).toBeHidden();
  await tarjeta.getByText("Análisis preliminar", { exact: true }).click();
  await expect(preliminar.getByRole("listitem")).toHaveCount(2);
  await expect(preliminar.getByRole("listitem").first()).toHaveText(/^Más de \d+,5 faltas\d+,\d %$/);
  await expect(preliminar.getByText(/No es una recomendación/)).toBeVisible();
  // En un estado pendiente no hay nivel, cuota mínima, reglas de devolución ni otras opciones.
  await expect(tarjeta.getByTestId("nivel")).toHaveCount(0);
  await expect(tarjeta.getByText(/cuota mínima/i)).toHaveCount(0);
  await expect(tarjeta.getByText("Reglas de devolución")).toHaveCount(0);
  await expect(page.getByRole("region", { name: "Otras opciones y mercados" })).toHaveCount(0);
  await expect(tarjeta.getByRole("button", { name: "Registrar apuesta" })).toHaveCount(0);
});

test("un partido pendiente pasa solo al análisis completo cuando llegan las cuotas", async ({ page, request }) => {
  const partido = sportsFixture("favorable");
  await entrar(page, request);
  let faltan = true;
  await page.route("**/sports/events/*/analysis", async (route) => {
    const response = await route.fetch();
    const json = await response.json();
    return route.fulfill({
      response,
      json: faltan ? { ...json, evaluations: [], best: null, closest: null, decision: "NO_BET", data_status: "pending_odds" } : json,
    });
  });
  await page.clock.install();
  await page.goto("/deportes/partido");
  await elegirPartido(page, partido);
  const tarjeta = page.getByTestId("tarjeta-analisis");
  await expect(tarjeta.getByText("Pendiente de cuotas", { exact: true })).toBeVisible();
  // Sin estadísticas tampoco hay preliminar, y el texto no dice que las haya.
  await expect(tarjeta.getByText(/^Todavía no hay cuotas de este partido\./)).toBeVisible();
  faltan = false;
  await page.clock.fastForward(181_000);
  await expect(tarjeta.getByText("Apostar: Más de 9,5 faltas")).toBeVisible();
  await expect(tarjeta.getByText("Pendiente de cuotas", { exact: true })).toHaveCount(0);
});

test("se busca por equipo en todos los días, y al elegir la lista se pliega", async ({ page, request }) => {
  const partido = sportsFixture("favorable");
  await entrar(page, request);
  await page.goto("/deportes/partido");
  // El día elegido no es el del partido: con un equipo escrito no importa.
  await page.getByLabel("Fecha").selectOption({ index: 7 });
  const buscar = page.getByLabel("Buscar por equipo");
  await buscar.fill(partido.home.toUpperCase());
  const boton = page.getByRole("button", { name: `${partido.home} vs. ${partido.away}` });
  await boton.click();
  await expect(boton).toHaveCount(0);
  await expect(page.getByRole("group", { name: "Partido elegido" })).toBeFocused();
  await expect(page.getByTestId("tarjeta-analisis")).toBeInViewport();

  await page.getByRole("button", { name: "Cambiar partido" }).click();
  await expect(buscar).toHaveValue("");
  await page.getByRole("button", { name: /^Volver a / }).click();
  await expect(boton).toHaveCount(0);

  await page.getByRole("button", { name: "Cambiar partido" }).click();
  await buscar.fill("zzzz");
  await expect(page.getByText(/No hay partidos de “zzzz”/)).toBeVisible();
});

test("los escudos los sirve nuestra API, y sin escudo van las iniciales", async ({ page, request }) => {
  const partido = sportsFixture("favorable");
  const ajenas: string[] = [];
  page.on("request", (r) => {
    if (/api-sports|citoapi/.test(r.url())) ajenas.push(r.url());
  });
  await entrar(page, request);
  await page.goto("/deportes/partido");
  await page.getByLabel("Fecha").selectOption(partido.day);
  await page.getByLabel("Liga").selectOption({ label: partido.competition });

  const boton = page.getByRole("button", { name: `${partido.home} vs. ${partido.away}` });
  /** La imagen del local se ve de verdad (la CSP la deja pasar), y el visitante va con sus iniciales. */
  async function escudos(lugar: Locator) {
    const local = lugar.getByTestId("escudo-home").locator("img");
    await expect(local).toHaveAttribute("src", new RegExp(`^${API_URL}/images/sports/`));
    await expect.poll(() => local.evaluate((img: HTMLImageElement) => img.naturalWidth)).toBe(64);
    await expect(lugar.getByTestId("escudo-away")).toHaveText(/^S/);
  }
  await escudos(boton);
  await boton.click();
  await escudos(page.getByRole("group", { name: "Partido elegido" }));
  const tarjeta = page.getByTestId("tarjeta-analisis");
  await escudos(tarjeta);
  await expect(tarjeta.getByTestId("logo-liga")).toBeVisible();
  // Un lector de pantalla oye el partido una vez: los escudos son un adorno.
  await expect(tarjeta.getByRole("heading", { level: 2 })).toHaveText(`${partido.home} vs. ${partido.away}`);
  expect(ajenas).toEqual([]);
});

test("un escudo que no carga deja las iniciales", async ({ page, request }) => {
  const partido = sportsFixture("favorable");
  await page.route(`${API_URL}/images/sports/**`, (route) => route.fulfill({ status: 404 }));
  await entrar(page, request);
  await page.goto("/deportes/partido");
  await elegirPartido(page, partido);
  const tarjeta = page.getByTestId("tarjeta-analisis");
  await expect(tarjeta.getByTestId("escudo-home")).toHaveText(/^N/);
  await expect(tarjeta.locator("img")).toHaveCount(0);
});

test("otras opciones: un bloque por mercado, con dos, y se registran con valor bajo", async ({ page, request }) => {
  // Cinco líneas de faltas, con sus dos lados: diez opciones, todas de valor bajo.
  const partido = sportsFixture("sin_valor");
  const headers = await entrar(page, request);
  await sportsCapital(request, headers);
  await page.goto("/deportes/partido");
  await elegirPartido(page, partido);
  const principal = await page.getByTestId("tarjeta-analisis").getByText(/^Opción evaluada: /).innerText();
  const opciones = page.getByRole("region", { name: "Otras opciones y mercados" });
  const filas = opciones.locator("li[aria-label]");
  await expect(filas).toHaveCount(0);
  const faltas = await abrirBloque(page, "Faltas");
  // Dos además de la principal, y cada una de una línea distinta.
  await expect(filas).toHaveCount(2);
  const linea = (texto: string) => /de (\d+,\d)/.exec(texto)?.[1];
  const nombres = await filas.evaluateAll((items) => items.map((i) => i.getAttribute("aria-label") ?? ""));
  expect(new Set([principal, ...nombres].map(linea)).size).toBe(3);

  // Lo que no se pudo evaluar, al final y con su motivo.
  await opciones.getByText("Mercados no evaluados").click();
  await expect(
    opciones.getByRole("region", { name: "Sin cuotas disponibles" }).getByRole("listitem").filter({ hasText: "Tarjetas amarillas por equipo" }),
  ).toBeVisible();

  await opciones.getByRole("button", { name: "Otro rango" }).click();
  await opciones.getByLabel("Cuota desde").fill("50");
  await expect(opciones.getByText("Ninguna otra opción de este partido tiene una cuota en ese rango.")).toBeVisible();
  await opciones.getByRole("button", { name: "Todas" }).click();

  // La misma tarjeta de la principal: nivel, cifras, últimos partidos y detalle.
  const fila = faltas.getByRole("listitem", { name: nombres[0], exact: true });
  await expect(fila.getByText("Valor estadístico bajo")).toBeVisible();
  await expect(fila.getByText(`Opción evaluada: ${nombres[0]}`)).toBeVisible();
  await expect(fila.getByText("Probabilidad estimada", { exact: true })).toBeVisible();
  // El aviso va una vez por mercado, no en cada opción.
  await expect(faltas.getByText(LINEA_EVALUADA)).toHaveCount(1);
  await expect(fila.getByText(LINEA_EVALUADA)).toHaveCount(0);
  await expect(fila.getByTestId("motivo")).toHaveText(/^La cuota es (muy )?baja/);
  await fila.getByText("Ver análisis detallado").click();
  await expect(fila.getByTestId("datos-opcion")).toBeVisible();
  await expect(fila.getByText("Estimación estadística")).toBeVisible();
  await expect(fila.getByText("La cuota implica, sin el margen de las casas")).toBeVisible();
  await expect(fila.getByText("Cuota mínima", { exact: true })).toBeVisible();
  await fila.getByRole("button", { name: "Registrar apuesta" }).click();
  await fila.getByLabel("Apuesta simulada, sin dinero real").check();
  await fila.getByRole("button", { name: "Guardar apuesta" }).click();
  await expect(fila.getByText(/^Apuesta simulada registrada/)).toBeVisible();
});

test("abrir un bloque de mercado cierra el anterior", async ({ page, request }) => {
  const partido = sportsFixture("resultado");
  await entrar(page, request);
  await page.goto("/deportes/partido");
  await elegirPartido(page, partido);
  const primero = await abrirBloque(page, "Ganador del partido (1X2)");
  await expect(primero).toBeVisible();
  // El título tocado no salta en la pantalla, aunque se cierre el de arriba.
  await page.setViewportSize({ width: 390, height: 844 });
  const boton = page.getByRole("button", { name: "Doble oportunidad", exact: true });
  await boton.scrollIntoViewIfNeeded();
  const antes = (await boton.boundingBox())!.y;
  const segundo = await abrirBloque(page, "Doble oportunidad");
  expect(Math.abs((await boton.boundingBox())!.y - antes)).toBeLessThan(2);
  await expect(segundo).toBeVisible();
  await expect(primero).toBeHidden();
  const abiertos = page.getByTestId("bloque").locator("> button[aria-expanded=true]");
  await expect(abiertos).toHaveCount(1);
  // Tocar el mismo lo cierra.
  await boton.click();
  await expect(abiertos).toHaveCount(0);
});

test("desde el partido se pasa a \"Analizar mi apuesta\" con él ya elegido", async ({ page, request }) => {
  const partido = sportsFixture("favorable");
  await entrar(page, request);
  await page.goto("/deportes/partido");
  await elegirPartido(page, partido);
  const otro = page.getByRole("region", { name: "Analizar otro mercado" });
  await expect(otro.getByText("¿No encuentras el mercado que buscas?")).toBeVisible();
  await otro.getByRole("link", { name: "Analizar mi apuesta" }).click();
  await expect(page).toHaveURL(new RegExp(`/deportes/mi-apuesta\\?partido=${partido.event_id}$`));
  await expect(page.getByRole("group", { name: "Partido elegido" })).toContainText(`${partido.home} vs. ${partido.away}`);
  await page.getByLabel("Mercado").selectOption({ label: "Faltas" });
  await expect(page.getByLabel(LINEA)).toBeVisible();
  // También entra como primera selección de una combinada.
  await page.getByRole("button", { name: "Combinada", exact: true }).click();
  await expect(page.getByTestId("seleccion-1")).toContainText(`${partido.home} vs. ${partido.away}`);
});

test("la del día se actualiza sola: analizando, una vigente y sin ninguna", async ({ page, request }) => {
  sportsFixture("favorable");
  await entrar(page, request);
  let paso: "pending" | "published" | "empty" = "pending";
  await page.route("**/sports/daily/overall", async (route) => {
    const response = await route.fetch();
    const json = await response.json();
    if (paso === "published") return route.fulfill({ response, json });
    return route.fulfill({
      response,
      json: { ...json, status: paso, decision: "NO_BET", sport: null, recommendation: null, sports: json.sports.map((d: object) => ({ ...d, recommendation: null })), ...(paso === "pending" ? { updated_at: null } : {}) },
    });
  });
  await page.clock.install();
  await page.goto("/deportes/dia");
  await expect(page.getByText("Analizando los partidos del día", { exact: true })).toBeVisible({ timeout: 30_000 });
  await expect(page.getByText(/^Actualizado a las/)).toHaveCount(0);

  paso = "published";
  await page.clock.fastForward(31_000);
  await expect(page.getByTestId("tarjeta-analisis").getByText(/^Apostar: /)).toBeVisible({ timeout: 30_000 });

  paso = "empty";
  await page.clock.fastForward(121_000);
  await expect(page.getByText("Sin recomendaciones disponibles", { exact: true })).toBeVisible();
  await expect(page.getByText("Por ahora no hay partidos con una opción válida. Consulta más tarde.")).toBeVisible();
  await expect(page.getByTestId("tarjeta-analisis")).toHaveCount(0);
  await expect(page.getByText(/^No apostar/)).toHaveCount(0);
});

test("una cuota muy alta lleva su nivel en los dos análisis, sin nombrar un tope", async ({ page, request }) => {
  const partido = sportsFixture("cuota_alta");
  await entrar(page, request);
  await page.goto("/deportes/partido");
  await elegirPartido(page, partido);
  const tarjeta = page.getByTestId("tarjeta-analisis");
  await expect(tarjeta.getByText("Apostar: Más de 9,5 faltas")).toBeVisible();
  await expect(tarjeta.getByTestId("nivel").first()).toHaveText("Valor estadístico alto");
  await expect(tarjeta.getByText(/cuota máxima/)).toHaveCount(0);

  await page.goto("/deportes/mi-apuesta");
  await elegirPartido(page, partido);
  await page.getByLabel("Mercado").selectOption({ label: "Faltas" });
  await page.getByLabel(OPCION).selectOption({ label: "Más" });
  await page.getByLabel(LINEA).fill("9.5");
  await page.getByLabel("Cuota de tu casa").fill("6.00");
  await page.getByRole("button", { name: "Evaluar mi apuesta" }).click();
  await expect(tarjeta.getByText("Tu apuesta: Más de 9,5 faltas")).toBeVisible();
  await expect(tarjeta.getByText(/^Apostar: /)).toHaveCount(0);
  await expect(tarjeta.getByTestId("titulo-tarjeta")).toHaveText("Evaluación de tu apuesta");
  await expect(tarjeta.getByTestId("nivel").first()).toHaveText("Valor estadístico alto");
  await expect(tarjeta.getByTestId("motivo")).toHaveText(
    "Según el análisis, la cuota ingresada presenta un valor estadístico alto, por lo que el bot recomienda esta apuesta. Sin embargo, recuerda que el riesgo siempre existe. Apuesta con responsabilidad.",
  );
  await expect(tarjeta.getByText(LINEA_EVALUADA)).toHaveCount(1);
  await expect(tarjeta.getByText("Ingresada por ti.")).toBeVisible();
  await expect(tarjeta.getByText(/cuota máxima/)).toHaveCount(0);

  // Con una cuota muy mala, el bot lo dice, y el motivo concreto va en el detalle.
  await page.getByLabel("Cuota de tu casa").fill("1.05");
  await page.getByRole("button", { name: "Evaluar mi apuesta" }).click();
  await expect(tarjeta.getByText("Tu apuesta: Más de 9,5 faltas")).toBeVisible();
  await expect(tarjeta.getByText("¿Qué dice el bot?").first()).toBeVisible();
  await expect(tarjeta.getByTestId("motivo")).toHaveText(
    "Según el análisis, la cuota ingresada presenta un valor estadístico bajo, por lo que el bot no recomienda esta apuesta. Apuesta con responsabilidad.",
  );
  await expect(tarjeta.getByText(/^La cuota es muy baja para la probabilidad calculada/)).toBeAttached();
  await expect(tarjeta.getByTestId("sin-recomendacion")).toHaveCount(0);
});

test("una cuota cerca de la justa es de valor ajustado, y no se recomienda", async ({ page, request }) => {
  const partido = sportsFixture("favorable");
  await entrar(page, request);
  await page.goto("/deportes/mi-apuesta");
  await elegirPartido(page, partido);
  await page.getByLabel("Mercado").selectOption({ label: "Faltas" });
  await page.getByLabel(OPCION).selectOption({ label: "Más" });
  await page.getByLabel(LINEA).fill("7.5");
  await page.getByLabel("Cuota de tu casa").fill("1.05");
  await page.getByRole("button", { name: "Evaluar mi apuesta" }).click();
  const tarjeta = page.getByTestId("tarjeta-analisis");
  await expect(tarjeta.getByTestId("nivel").first()).toHaveText("Valor estadístico bajo");

  // La cuota justa que dice el detalle, escrita como la de la casa.
  await tarjeta.getByText("Ver análisis detallado").click();
  const justa = await tarjeta.locator("div", { has: page.locator("> dt", { hasText: "Cuota justa estimada" }) }).last().locator("dd").first().innerText();
  await page.getByLabel("Cuota de tu casa").fill(justa.replace(",", "."));
  await page.getByRole("button", { name: "Evaluar mi apuesta" }).click();
  await expect(tarjeta.getByTestId("nivel").first()).toHaveText("Valor estadístico ajustado");
  await expect(tarjeta.getByTestId("motivo")).toHaveText(/^Según el análisis, la cuota paga cerca de lo que justifican las estadísticas/);
  await expect(tarjeta.getByText(/^Apostar: /)).toHaveCount(0);
  await expect(tarjeta.getByRole("button", { name: "Registrar apuesta" })).toBeVisible();
});

test("las faltas del primer tiempo se analizan con la cuota del usuario", async ({ page, request }) => {
  const partido = sportsFixture("favorable");
  await entrar(page, request);
  await page.goto("/deportes/mi-apuesta");
  await elegirPartido(page, partido);
  await page.getByLabel("Mercado").selectOption({ label: "Faltas" });
  await page.getByLabel("Tiempo de juego").selectOption({ label: "Primer tiempo" });
  await page.getByLabel(OPCION).selectOption({ label: "Más" });
  await page.getByLabel(LINEA).fill("4.5");
  await page.getByLabel("Cuota de tu casa").fill("1.90");
  await page.getByRole("button", { name: "Evaluar mi apuesta" }).click();
  const tarjeta = page.getByTestId("tarjeta-analisis");
  await expect(tarjeta.getByText(/^Tu apuesta: Más de 4,5 faltas/)).toContainText("primer tiempo");
  await expect(tarjeta.getByText("Probabilidad estimada", { exact: true })).toBeVisible();
  // Se dice que sale de las del partido completo, que no está medida y qué pasa sin el dato.
  await tarjeta.getByText("Ver análisis detallado").click();
  await expect(tarjeta.getByText(/la parte que suele darse en el primer tiempo/)).toBeVisible();
  await expect(tarjeta.getByText(/está sin medir contra las cuotas de las casas/)).toBeVisible();
  await tarjeta.getByText("Reglas de devolución").click();
  await expect(tarjeta.getByText(/no las manda por tiempo en todos los partidos ni ligas/)).toBeVisible();
});

test("un partido en vivo se actualiza solo, y un gol retira la recomendación", async ({ page, request }) => {
  const partido = sportsFixture("en_vivo");
  await entrar(page, request);
  await page.goto("/deportes/partido");
  await elegirPartido(page, partido, true);
  const tarjeta = page.getByTestId("tarjeta-analisis");
  const enVivo = tarjeta.getByTestId("partido-en-vivo");
  await expect(enVivo).toContainText(`${partido.home} 0 - 0 ${partido.away}`);
  await expect(enVivo).toContainText("Minuto 60");
  await expect(enVivo).toContainText(/Leído hace \d+ s/);
  await expect(tarjeta.getByText("Apostar: Más de 0,5 goles")).toBeVisible();
  await tarjeta.getByText("Ver análisis detallado").click();
  await expect(tarjeta.getByText("Estimación estadística")).toBeVisible();
  await expect(tarjeta.getByText("La cuota implica, sin el margen de las casas")).toBeVisible();
  await expect(tarjeta.getByText(/La de la tuya puede ser otra, y cambia en segundos/)).toBeVisible();
  await expect(tarjeta.getByText(LINEA_FIJA)).toBeVisible();

  // El usuario está anotando su apuesta cuando cae el gol: la recomendación cambia sola,
  // y el formulario de la apuesta que ya hizo en su casa sigue ahí.
  await tarjeta.getByRole("button", { name: "Registrar apuesta" }).click();
  sportsLive(partido.event_id, "gol");
  await expect(enVivo).toContainText(`${partido.home} 1 - 0 ${partido.away}`);
  await expect(tarjeta.getByText("Apostar: Más de 1,5 goles")).toBeVisible();
  await expect(tarjeta.getByText(/La recomendación ya cambió/)).toContainText("Más de 0,5 goles");
  // Simulada, después del gol, no: la inflaría.
  await tarjeta.getByLabel("Apuesta simulada, sin dinero real").check();
  await tarjeta.getByRole("button", { name: "Guardar apuesta" }).click();
  await expect(tarjeta.getByRole("alert")).toBeVisible();
  await tarjeta.getByLabel("Apuesta simulada, sin dinero real").uncheck();
  await tarjeta.getByRole("button", { name: "Guardar apuesta" }).click();
  await expect(tarjeta.getByText(/^Apuesta registrada/)).toBeVisible();
  // Y la recomendación nueva se puede registrar.
  await expect(tarjeta.getByRole("button", { name: "Registrar apuesta" })).toBeVisible();

  sportsLive(partido.event_id, "suspender");
  await expect(tarjeta.getByText("Apuestas suspendidas")).toBeVisible();
  await expect(tarjeta.getByText(/^Apostar: /)).toHaveCount(0);
});

test("prepartido y en vivo van por separado, y sin cobertura se dice", async ({ page, request }) => {
  const partido = sportsFixture("en_vivo");
  await entrar(page, request);
  await page.goto("/deportes/partido");
  const boton = page.getByRole("button", { name: `${partido.home} vs. ${partido.away}` });
  await page.getByLabel("Buscar por equipo").fill(partido.home);
  await expect(page.getByText(/^No hay partidos de/)).toBeVisible();
  await expect(boton).toHaveCount(0);

  await page.getByRole("button", { name: "En vivo", exact: true }).click();
  await expect(page.getByLabel("Fecha")).toHaveCount(0);
  await expect(boton).toContainText("Minuto 60 · 0 - 0");
  await expect(page.getByText(/^Datos leídos a las \d{2}:\d{2} \(hora de Colombia\)\.$/)).toBeVisible();
  await page.getByRole("button", { name: "Baloncesto" }).click();
  await expect(page.getByText("Sin cobertura en vivo")).toBeVisible();
  await page.getByRole("button", { name: "Prepartido" }).click();
  await expect(page.getByLabel("Fecha")).toBeVisible();

  // La combinada es solo de partidos sin empezar.
  await page.goto("/deportes/mi-apuesta");
  await expect(page.getByRole("button", { name: "En vivo", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Combinada" }).click();
  await expect(page.getByTestId("seleccion-1")).toBeVisible();
  await expect(page.getByRole("button", { name: "En vivo", exact: true })).toHaveCount(0);
});

test("la mejor recomendación en vivo cambia sola y no pierde la apuesta que se está anotando", async ({ page, request }) => {
  const partido = sportsFixture("mejor_en_vivo");
  await entrar(page, request);
  await page.goto("/deportes/dia");
  await page.getByRole("button", { name: "En vivo", exact: true }).click();
  await expect(page.getByRole("region", { name: "Mejor apuesta en vivo" })).toBeVisible();
  const tarjeta = page.getByTestId("tarjeta-analisis");
  await expect(tarjeta.getByTestId("partido-en-vivo")).toContainText(`${partido.home} 0 - 0 ${partido.away}`);
  await expect(tarjeta.getByText("Apostar: Más de 0,5 goles")).toBeVisible();
  await expect(tarjeta.getByText(LINEA_FIJA)).toBeVisible();
  await expect(page.getByText(/^Solo goles de fútbol, hasta el minuto 75/)).toBeVisible();

  await page.getByRole("button", { name: "Registrar apuesta" }).click();
  sportsLive(partido.event_id, "suspender");
  // Puede pasar al partido de otra prueba, o no quedar ninguna.
  await expect(tarjeta.getByText(partido.home)).toHaveCount(0, { timeout: 40_000 });
  await expect(page.getByText(/La recomendación ya cambió/)).toContainText(`${partido.home} vs. ${partido.away}`);
  await page.getByRole("button", { name: "Guardar apuesta" }).click();
  await expect(page.getByText(/^Apuesta registrada/)).toBeVisible();

  for (const deporte of ["Baloncesto", "Tenis"]) {
    await page.getByRole("button", { name: deporte }).click();
    await expect(page.getByText("Sin cobertura en vivo")).toBeVisible();
  }
});

test("una página abierta antes del partido pasa sola a en vivo cuando empieza", async ({ page, request }) => {
  test.slow(); // Espera el inicio de verdad.
  await entrar(page, request);
  const partido = sportsFixture("por_empezar");
  await page.goto("/deportes/partido");
  await elegirPartido(page, partido);
  const tarjeta = page.getByTestId("tarjeta-analisis");
  // Tiene cuotas de goles, y la liga no tiene historial.
  await expect(tarjeta.getByText("Pendiente de análisis", { exact: true })).toBeVisible();
  await expect(tarjeta.getByTestId("partido-en-vivo")).toHaveCount(0);
  await expect(tarjeta.getByTestId("partido-en-vivo")).toBeVisible({ timeout: 40_000 });
  await expect(tarjeta.getByText("Apostar: Más de 0,5 goles")).toBeVisible();
});

test("una recomendación de antes del partido se retira sola cuando empieza", async ({ page, request }) => {
  const partido = sportsFixture("favorable");
  await entrar(page, request);
  await page.clock.install();
  await page.goto("/deportes/partido");
  await elegirPartido(page, partido);
  const tarjeta = page.getByTestId("tarjeta-analisis");
  await expect(tarjeta.getByText("Apostar: Más de 9,5 faltas")).toBeVisible();
  await page.clock.fastForward(3 * 3600_000 + 5_000);
  await expect(tarjeta.getByText("El partido ya empezó")).toBeVisible();
  await expect(tarjeta.getByText(/^Apostar: /)).toHaveCount(0);
});

test("una lectura vieja se retira aunque la API no responda", async ({ page, request }) => {
  const partido = sportsFixture("en_vivo");
  await entrar(page, request);
  await page.clock.install();
  await page.goto("/deportes/partido");
  await elegirPartido(page, partido, true);
  const tarjeta = page.getByTestId("tarjeta-analisis");
  await expect(tarjeta.getByText("Apostar: Más de 0,5 goles")).toBeVisible();
  await page.route("**/analysis", (route) => route.abort());
  await page.clock.fastForward(91_000);
  await expect(tarjeta.getByText("Sin datos recientes del partido")).toBeVisible();
  await expect(tarjeta.getByText(/^Apostar: /)).toHaveCount(0);
});

test("analizar mi apuesta con el partido en juego", async ({ page, request }) => {
  const partido = sportsFixture("en_vivo");
  await entrar(page, request);
  await page.goto("/deportes/mi-apuesta");
  await elegirPartido(page, partido, true);
  await page.getByLabel("Mercado").selectOption({ label: "Goles" });
  await page.getByLabel(OPCION).selectOption({ label: "Más" });
  await page.getByLabel(LINEA).fill("0.5");
  await page.getByLabel("Cuota de tu casa").fill("1.30");
  await page.getByRole("button", { name: "Evaluar mi apuesta" }).click();
  const tarjeta = page.getByTestId("tarjeta-analisis");
  await expect(tarjeta.getByTestId("partido-en-vivo")).toContainText("Minuto 60");
  await expect(tarjeta.getByText("Tu apuesta: Más de 0,5 goles")).toBeVisible();
  await expect(tarjeta.getByTestId("datos-opcion")).toHaveCount(0);

  // Con el partido en juego solo se analizan los goles.
  await page.getByLabel("Mercado").selectOption({ label: "Faltas" });
  await page.getByLabel(LINEA).fill("9.5");
  await page.getByRole("button", { name: "Evaluar mi apuesta" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "solo se analizan los goles" })).toBeVisible();
});

test("un partido aplazado no se ofrece para apostar", async ({ page, request }) => {
  const aplazado = sportsFixture("favorable");
  await entrar(page, request);
  await page.goto("/deportes/partido");
  // Se aplaza con la lista ya abierta: después no sale en ella.
  await page.getByRole("button", { name: `${aplazado.home} vs. ${aplazado.away}` }).waitFor();
  sportsLive(aplazado.event_id, "aplazar");
  await page.getByRole("button", { name: `${aplazado.home} vs. ${aplazado.away}` }).click();
  const tarjeta = page.getByTestId("tarjeta-analisis");
  await expect(tarjeta.getByText("Partido aplazado", { exact: true })).toBeVisible();
  await expect(tarjeta.getByText(/^Apostar: /)).toHaveCount(0);
  await expect(tarjeta.getByRole("button", { name: "Registrar apuesta" })).toHaveCount(0);
  await tarjeta.getByText("Reglas de devolución").click();
  await expect(tarjeta.getByText(DEVOLUCION)).toBeVisible();

  await page.reload();
  await page.getByLabel("Buscar por equipo").fill(aplazado.home);
  await expect(page.getByText(/^No hay partidos de “/)).toBeVisible();
});

test("analizar mi apuesta con un mercado incompatible lo explica", async ({ page, request }) => {
  const partido = sportsFixture("favorable");
  await entrar(page, request);
  await page.goto("/deportes/mi-apuesta");
  await elegirPartido(page, partido);

  await page.getByLabel("Mercado").selectOption({ label: "Faltas" });
  await page.getByLabel(OPCION).selectOption({ label: "Más" });
  await page.getByLabel(LINEA).fill("9.3");
  await page.getByLabel("Cuota de tu casa").fill("2.10");
  await page.getByRole("button", { name: "Evaluar mi apuesta" }).click();
  await expect(
    page.getByRole("alert").filter({ hasText: "La línea va de medio en medio" }),
  ).toBeVisible();
  await expect(page.getByTestId("tarjeta-analisis")).toHaveCount(0);

  // Con la línea corregida la evalúa, con la línea y la cuota del usuario.
  await page.getByLabel(LINEA).fill("9.5");
  await page.getByRole("button", { name: "Evaluar mi apuesta" }).click();
  const tarjeta = page.getByTestId("tarjeta-analisis");
  await expect(tarjeta.getByText("Más de 9,5 faltas").first()).toBeVisible();
  await expect(tarjeta.getByText("Tu cuota", { exact: true })).toBeVisible();
  await expect(tarjeta.getByText("2,10", { exact: true })).toBeVisible();
  await expect(tarjeta.getByText(SEGUNDA_AMARILLA)).toHaveCount(0);

  // Las amarillas llevan en la tarjeta cómo se cuentan: las casas no las cuentan igual.
  await page.getByLabel("Mercado").selectOption({ label: "Tarjetas amarillas" });
  await page.getByLabel(OPCION).selectOption({ label: "Más" });
  // Admiten línea de cuarto: 3,6 no lo es.
  await page.getByLabel(LINEA).fill("3.6");
  await page.getByRole("button", { name: "Evaluar mi apuesta" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "Esa línea va de cuarto en cuarto (por ejemplo 2,5, 2,75 o 3)." })).toBeVisible();
  await page.getByLabel(LINEA).fill("3.75");
  // Esta liga no tiene tarjetas guardadas: falta información, y no hay nivel ni reglas que mostrar.
  await page.getByRole("button", { name: "Evaluar mi apuesta" }).click();
  await expect(tarjeta.getByText("Pendiente de análisis: Más de 3,75 tarjetas amarillas")).toBeVisible();
  await expect(tarjeta.getByTestId("motivo")).toHaveText(/^Todavía no hay datos suficientes para evaluarla\. Falta: /);
  await expect(tarjeta.getByTestId("nivel")).toHaveCount(0);
  await expect(tarjeta.getByText("Reglas de devolución")).toHaveCount(0);
  await page.route("**/sports/evaluate", async (route) => {
    const response = await route.fetch();
    const json = await response.json();
    const evaluation = { ...json.evaluation, missing: [], edge: -0.1, model_probability: 0.45, market_probability: 0.5 };
    return route.fulfill({ response, json: { ...json, evaluation } });
  });
  await page.getByRole("button", { name: "Evaluar mi apuesta" }).click();
  await tarjeta.getByText("Reglas de devolución").click();
  await expect(tarjeta.getByText(SEGUNDA_AMARILLA)).toBeVisible();
  await expect(tarjeta.getByText(/la mitad de la apuesta va a 3,5 y la otra mitad a 4\./)).toBeVisible();
});

test("1X2, doble oportunidad, ambos marcan y empate no válido", async ({ page, request }) => {
  const partido = sportsFixture("resultado");
  await entrar(page, request);
  await page.goto("/deportes/partido");
  await elegirPartido(page, partido);

  // La recomendación es de un mercado sin línea, y dice qué pasa con el empate.
  const tarjeta = page.getByTestId("tarjeta-analisis");
  await expect(tarjeta.getByText(`Apostar: ${partido.home} (empate no válido)`)).toBeVisible();
  await expect(tarjeta.getByText(/ Además, \d+,\d % de que termine en empate y se devuelva\.$/)).toBeVisible();
  await expect(tarjeta.getByText("Si hay empate, se devuelve la apuesta.")).toBeVisible();
  await tarjeta.getByText("Ver análisis detallado").first().click();
  const respaldo = tarjeta.getByTestId("datos-opcion");
  await expect(respaldo.getByText(/^Ganó en \d+ de 10 \(y \d+ empates?, que se devuelven?\)$/)).toBeVisible();
  await expect(respaldo.getByText(/^Perdió en \d+ de 10/)).toBeVisible();
  await expect(tarjeta.getByText(/^Estimación de que termine en empate y se devuelva: \d+,\d %\.$/)).toBeVisible();
  await tarjeta.getByText("Reglas de devolución").click();
  await expect(tarjeta.getByText(/Si el partido termina en empate, se devuelve\. Cuenta el marcador/)).toBeVisible();

  // De un mercado sin línea va una sola opción, con su nombre completo; el de la principal no se repite.
  const opciones = page.getByRole("region", { name: "Otras opciones y mercados" });
  const esperado: Record<string, RegExp> = {
    "Ganador del partido (1X2)": /^(Empate|.+ \(ganador del partido\))$/,
    "Doble oportunidad": /^.+ o .+ \(doble oportunidad\)$/,
    "Ambos equipos marcan": /^Ambos marcan: (sí|no)$/,
  };
  // Un bloque por mercado, cerrados al entrar.
  await expect(opciones.locator("li[aria-label]")).toHaveCount(0);
  for (const [mercado, nombre] of Object.entries(esperado)) {
    const bloque = await abrirBloque(page, mercado);
    await expect(bloque.getByRole("listitem", { name: nombre })).toHaveCount(1);
  }
  await expect(opciones.getByRole("button", { name: "Empate no válido" })).toHaveCount(0);

  // En "Analizar mi apuesta" no piden línea.
  await page.goto("/deportes/mi-apuesta");
  await elegirPartido(page, partido);
  await page.getByLabel("Mercado").selectOption({ label: "Doble oportunidad" });
  await expect(page.getByLabel(LINEA)).toHaveCount(0);
  await page.getByLabel(OPCION).selectOption({ label: `Empate o ${partido.away}` });
  await page.getByLabel("Cuota de tu casa").fill("1,60");
  await page.getByRole("button", { name: "Evaluar mi apuesta" }).click();
  await expect(tarjeta.getByText(`Empate o ${partido.away} (doble oportunidad)`).first()).toBeVisible();
  await tarjeta.getByText("Ver análisis detallado").click();
  await expect(tarjeta.getByText(/^Ganó o empató en \d+ de 10$/)).toBeVisible();
  await expect(tarjeta.getByText(/^Perdió o empató en \d+ de 10$/)).toBeVisible();
});

test("goles de un equipo en el segundo tiempo: ámbito, período y línea por separado", async ({ page, request }) => {
  const partido = sportsFixture("resultado");
  await entrar(page, request);
  await page.goto("/deportes/partido");
  await elegirPartido(page, partido);
  const grupo = await abrirBloque(page, "Goles por equipo segundo tiempo");
  await expect(grupo.getByRole("listitem").first()).toHaveAccessibleName(/(más|menos) de 0,5 goles en el segundo tiempo$/);

  await page.goto("/deportes/mi-apuesta");
  await elegirPartido(page, partido);
  // Un mercado por equipo no está en la lista: se elige con el ámbito.
  const mercado = page.getByLabel("Mercado");
  await expect(mercado.locator("option", { hasText: "por equipo" })).toHaveCount(0);
  await mercado.selectOption({ label: "Goles" });
  await page.getByLabel("Tiempo de juego").selectOption({ label: "Segundo tiempo" });
  await page.getByLabel(OPCION).selectOption({ label: "Menos" });
  await page.getByLabel("Equipo(s)").selectOption({ label: `Equipo local: ${partido.home}` });
  // Cambiar el ámbito conserva el período y la opción.
  await expect(page.getByLabel("Tiempo de juego")).toHaveValue("second_half");
  await expect(page.getByLabel(OPCION)).toHaveValue("home_under");
  await page.getByLabel(LINEA).fill("1,5");
  await page.getByLabel("Cuota de tu casa").fill("1,30");
  await page.getByRole("button", { name: "Evaluar mi apuesta" }).click();
  const tarjeta = page.getByTestId("tarjeta-analisis");
  await expect(tarjeta.getByText(`${partido.home}: menos de 1,5 goles en el segundo tiempo`).first()).toBeVisible();
  await expect(tarjeta.getByText("Mercado analizado: Goles por equipo segundo tiempo")).toBeAttached();

  // Los córners por equipo también van por tiempo, con la cuota de la casa del usuario.
  await mercado.selectOption({ label: "Córners" });
  await page.getByLabel("Tiempo de juego").selectOption({ label: "Primer tiempo" });
  await page.getByLabel("Equipo(s)").selectOption({ label: `Equipo visitante: ${partido.away}` });
  await expect(page.getByLabel("Tiempo de juego")).toHaveValue("first_half");
  await expect(page.getByLabel(OPCION)).toHaveValue("away_over");
});

test("tiros: el total con cuotas del proveedor, y los de un equipo por tiempo con la del usuario", async ({ page, request }) => {
  const partido = sportsFixture("tiros");
  await entrar(page, request);
  await page.goto("/deportes/partido");
  await elegirPartido(page, partido);
  const tarjeta = page.getByTestId("tarjeta-analisis");
  await expect(tarjeta).toBeVisible();
  // El principal es de uno de los dos mercados de tiros; el otro va en su bloque.
  const bloque = page.getByTestId("bloque").getByRole("button", { name: /^Tiros (totales|a puerta)$/ }).first();
  await bloque.click();
  await expect(
    page.getByTestId("bloque").getByRole("listitem", { name: /(Más|Menos) de (25,5 tiros|9,5 tiros a puerta)$/ }).first(),
  ).toBeVisible();

  await page.goto("/deportes/mi-apuesta");
  await elegirPartido(page, partido);
  await page.getByLabel("Mercado").selectOption({ label: "Tiros a puerta" });
  await page.getByLabel("Tiempo de juego").selectOption({ label: "Segundo tiempo" });
  await page.getByLabel("Equipo(s)").selectOption({ label: `Equipo local: ${partido.home}` });
  await page.getByLabel(OPCION).selectOption({ label: "Más" });
  await page.getByLabel(LINEA).fill("1,5");
  await page.getByLabel("Cuota de tu casa").fill("2,10");
  await page.getByRole("button", { name: "Evaluar mi apuesta" }).click();
  await expect(tarjeta.getByText(`${partido.home}: más de 1,5 tiros a puerta en el segundo tiempo`).first()).toBeVisible();
  await expect(tarjeta.getByTestId("nivel")).toBeVisible();
  await expect(tarjeta.getByText(/^Hizo más de 1,5 tiros a puerta en el segundo tiempo en \d+ de 10$/)).toBeAttached();
  await expect(tarjeta.getByText(/^Sus rivales hicieron más de 1,5 tiros a puerta/)).toBeAttached();
  await tarjeta.getByText("Reglas de devolución").click();
  await expect(tarjeta.getByText(/Los tiros a puerta se cuentan como los publica el proveedor/)).toBeVisible();
});

test("puntos por cuarto: el último se cuenta sin la prórroga y la tarjeta lo dice", async ({ page, request }) => {
  const partido = sportsFixture("cuartos");
  await entrar(page, request);
  await page.goto("/deportes/mi-apuesta");
  await page.getByRole("button", { name: "Baloncesto" }).click();
  await elegirPartido(page, partido);
  await page.getByLabel("Mercado").selectOption({ label: "Puntos totales" });
  await page.getByLabel("Tiempo de juego").selectOption({ label: "Último cuarto" });
  await page.getByLabel(LINEA).fill("41,5");
  await page.getByLabel("Cuota de tu casa").fill("1,90");
  await page.getByRole("button", { name: "Evaluar mi apuesta" }).click();
  const tarjeta = page.getByTestId("tarjeta-analisis");
  await expect(tarjeta.getByText("Más de 41,5 puntos en el último cuarto").first()).toBeVisible();
  const sinProrroga = tarjeta.getByText(/^El último cuarto se cuenta sin la prórroga/);
  await tarjeta.getByText("Reglas de devolución").click();
  await expect(sinProrroga).toBeVisible();

  await page.getByLabel("Tiempo de juego").selectOption({ label: "Primer cuarto" });
  await page.getByLabel("Equipo(s)").selectOption({ label: `Equipo visitante: ${partido.away}` });
  await page.getByLabel(LINEA).fill("20,5");
  await page.getByRole("button", { name: "Evaluar mi apuesta" }).click();
  await expect(tarjeta.getByText(`${partido.away}: más de 20,5 puntos en el primer cuarto`).first()).toBeVisible();
  await expect(sinProrroga).toHaveCount(0);
});

test("la combinada también avisa de la prórroga en la segunda mitad", async ({ page, request }) => {
  const futbol = sportsFixture("favorable");
  const basket = sportsFixture("cuartos");
  await entrar(page, request);
  await abrirCombinada(page);
  await llenarSeleccion(page, 1, futbol, "2.40");
  const bloque = page.getByTestId("seleccion-2");
  await bloque.getByRole("button", { name: "Baloncesto" }).click();
  await bloque.getByLabel("Fecha").selectOption(basket.day);
  await bloque.getByLabel("Liga").selectOption({ label: basket.competition });
  await bloque.getByRole("button", { name: `${basket.home} vs. ${basket.away}` }).click();
  await bloque.getByLabel("Mercado").selectOption({ label: "Puntos totales" });
  await bloque.getByLabel("Tiempo de juego").selectOption({ label: "Segunda mitad" });
  await bloque.getByLabel(LINEA).fill("83,5");
  await bloque.getByLabel("Cuota de tu casa").fill("1,90");
  await page.getByRole("button", { name: "Analizar la combinada" }).click();
  const tarjeta = page.getByTestId("tarjeta-combinada");
  await tarjeta.getByText("Reglas de devolución").last().click();
  await expect(tarjeta.getByText(/^La segunda mitad se cuenta sin la prórroga/).last()).toBeVisible();
});

const SEGUNDA_AMARILLA = /La segunda amarilla a un jugador cuenta como una amarilla más/;

test("analizar mi apuesta de un jugador de la NBA", async ({ page, request }) => {
  const partido = sportsFixture("nba");
  await entrar(page, request);
  await page.goto("/deportes/mi-apuesta");
  await page.getByRole("button", { name: "Baloncesto" }).click();
  await elegirPartido(page, partido);

  await page.getByLabel("Mercado").selectOption({ label: "Puntos del jugador" });
  const jugador = page.getByRole("combobox", { name: "Jugador", exact: true });
  await expect(jugador.locator("option")).toHaveCount(2);
  const nombre = (await jugador.locator("option").nth(1).textContent())?.split(" (")[0] ?? "";
  await jugador.selectOption({ index: 1 });
  await page.getByLabel(OPCION).selectOption({ label: "Más" });
  await page.getByLabel(LINEA).fill("22.5");
  await page.getByLabel("Cuota de tu casa").fill("1.90");
  await page.getByRole("button", { name: "Evaluar mi apuesta" }).click();

  const tarjeta = page.getByTestId("tarjeta-analisis");
  await expect(tarjeta.getByText(`${nombre}: más de 22,5 puntos`).first()).toBeVisible();
  const respaldo = tarjeta.getByTestId("datos-opcion");
  await expect(respaldo).toContainText(/Más de 22,5 puntos en \d+ de 10/);
  await expect(respaldo).toContainText(/Promedio: \d+,\d puntos en 34,0 minutos\./);
  await tarjeta.getByText("Reglas de devolución").click();
  await expect(tarjeta.getByText(/si el jugador no juega, se devuelve/)).toBeVisible();
  await expect(tarjeta.getByText(/o sin el dato que hace falta para liquidarla/)).toBeVisible();
  await expect(tarjeta.getByText(LINEA_EVALUADA)).toBeVisible();
});

test("registrar una apuesta simulada y verla en estadísticas separada de las reales", async ({
  page,
  request,
}) => {
  const partido = sportsFixture("favorable");
  await entrar(page, request);

  await page.goto("/deportes/capital");
  // No se pide ni un tipo de apuesta ni un monto fijo.
  await expect(page.getByLabel("Tipo de apuesta")).toHaveCount(0);
  await expect(page.getByLabel("Monto de cada apuesta")).toHaveCount(0);
  await page.getByLabel("Capital inicial").fill("100000");
  await page.getByRole("button", { name: "Guardar el capital" }).click();
  await expect(page.getByText("Capital guardado")).toBeVisible();

  await page.goto("/deportes/partido");
  await elegirPartido(page, partido);
  const tarjeta = page.getByTestId("tarjeta-analisis");
  await expect(tarjeta.getByText("Apostar: Más de 9,5 faltas")).toBeVisible();
  await tarjeta.getByRole("button", { name: "Registrar apuesta" }).click();
  // El monto es opcional y viene vacío: no hay ninguno sugerido.
  await expect(tarjeta.getByLabel("Monto (opcional)")).toHaveValue("");
  await tarjeta.getByLabel("Monto (opcional)").fill("5000");
  await tarjeta.getByLabel("Apuesta simulada, sin dinero real").check();
  await tarjeta.getByRole("button", { name: "Guardar apuesta" }).click();
  await expect(tarjeta.getByText("Apuesta simulada registrada")).toBeVisible();

  await page.goto("/deportes/estadisticas");
  await expect(page.getByRole("heading", { name: "Mis estadísticas", level: 1 })).toBeVisible();
  await expect(page.getByText("Todavía no registraste apuestas reales.")).toBeVisible();
  await page.getByRole("button", { name: "Simuladas" }).click();
  const historial = page.getByTestId("historial");
  await expect(historial.getByText(`${partido.home} vs. ${partido.away}`)).toBeVisible();
  await expect(historial.getByText("Pendiente")).toBeVisible();
  await expect(page.getByTestId("total-apuestas")).toHaveText("1");
  // Con una sola apuesta pendiente no hay línea de saldo que dibujar.
  await expect(page.getByTestId("grafico-saldo")).toHaveCount(0);

  // Corregir el monto deja la corrección en el historial, con el antes y el después.
  await historial.getByRole("button", { name: "Corregir" }).click();
  await historial.getByLabel("Monto correcto").fill("4000");
  await historial.getByLabel("Motivo").fill("Aposté 4.000");
  await historial.getByRole("button", { name: "Guardar la corrección" }).click();
  await historial.getByText("Corregida una vez").click();
  const correcciones = historial.getByTestId("correcciones");
  await expect(correcciones).toContainText("monto");
  await expect(correcciones).toContainText("Motivo: Aposté 4.000");
});

test("estadísticas: conteos primero, el capital plegado y los filtros del historial", async ({ page, request }) => {
  const partido = sportsFixture("favorable");
  const headers = await entrar(page, request);
  await sportsCapital(request, headers);
  await sportsBet(request, headers, partido, { simulated: false, status: "won" });
  await sportsBet(request, headers, partido, { simulated: false, status: "lost" });
  await sportsBet(request, headers, partido, { simulated: false });

  await page.goto("/deportes/estadisticas");
  await expect(page.getByTestId("total-apuestas")).toHaveText("3");
  for (const dato of ["ganadas", "perdidas", "pendientes"]) {
    await expect(page.getByTestId(`total-${dato}`)).toHaveText("1");
  }
  await expect(page.getByTestId("total-devueltas")).toHaveText("0");
  // El dinero, plegado.
  await expect(page.getByTestId("resumen-neto")).toBeHidden();
  await abrirCapital(page);
  await expect(page.getByTestId("resumen-neto")).toBeVisible();
  await expect(page.getByTestId("resumen-efectividad")).toContainText("50,0 %");
  await expect(page.getByTestId("resumen-efectividad")).toContainText("1 ganada de 2");
  await expect(page.getByTestId("resumen-efectividad")).toContainText("esperables por las cuotas");
  await expect(page.getByTestId("capital")).toContainText("Calculados sobre 2 apuestas con monto");
  await expect(page.getByTestId("grafico-saldo")).toBeVisible();
  // El eje del dinero: el saldo más alto y el más bajo de la línea.
  await expect(page.getByTestId("eje-max")).toHaveText(/104\.500/);
  await expect(page.getByTestId("eje-min")).toHaveText(/99\.500/);
  // En el celular, un dedo sobre el gráfico sigue moviendo la página.
  expect(await page.getByTestId("grafico-saldo").evaluate((el) => getComputedStyle(el).touchAction)).toBe("pan-y");

  const porMercado = page.getByTestId("por-mercado");
  await expect(porMercado).not.toHaveAttribute("open", "");
  await porMercado.getByText("Por deporte y mercado").click();
  await expect(porMercado.getByRole("cell", { name: /Faltas/ })).toBeVisible();

  const historial = page.getByTestId("historial");
  await page.getByRole("button", { name: "Ganadas" }).click();
  await expect(historial.getByText("Ganada", { exact: true })).toHaveCount(1);
  await expect(historial.getByText("Perdida", { exact: true })).toHaveCount(0);
  await page.getByRole("button", { name: "Devueltas" }).click();
  await expect(page.getByText("No hay apuestas con esos filtros.")).toBeVisible();
  // Los filtros se combinan.
  await page.getByRole("button", { name: "Perdidas" }).click();
  await page.getByLabel("Deporte").selectOption({ label: "Fútbol" });
  await page.getByLabel("Mercado").selectOption({ label: "Faltas" });
  await expect(historial.getByRole("listitem")).toHaveCount(1);
  await expect(historial.getByTestId("escudo-home")).toBeVisible();
});

test("el historial dice cuándo es el partido, la liga y cómo terminó", async ({ page, request }) => {
  const partido = sportsFixture("favorable");
  const headers = await entrar(page, request);
  await sportsCapital(request, headers);
  await sportsBet(request, headers, partido, { simulated: false });
  // Lo que responde la API, con el partido como lo pida cada paso.
  let cambio: Record<string, unknown> = {};
  await page.route("**/sports/bets?*", async (route) => {
    const res = await route.fetch();
    const json = await res.json();
    Object.assign(json.bets[0].event, cambio);
    await route.fulfill({ response: res, json });
  });
  const info = page.getByTestId("info-partido");
  const ver = async (event: Record<string, unknown>) => {
    cambio = event;
    await page.goto("/deportes/estadisticas");
    await expect(info).toContainText(`Fútbol · ${partido.competition}`);
  };

  await ver({ status: "scheduled", starts_at: "2030-01-15T19:05:00Z" });
  await expect(info).toContainText(/Empieza el mar,? 15 (de )?ene,? 14:05/);
  await expect(page.getByTestId("historial")).toContainText("Registrada el");
  await ver({ status: "scheduled", starts_at: "2026-01-15T19:05:00Z" });
  await expect(info).toContainText("Empezó el jue");
  await ver({ status: "finished", starts_at: "2026-01-15T19:05:00Z", home_score: 2, away_score: 0 });
  await expect(info).toContainText("Se jugó el jue");
  await expect(info).toContainText("Marcador a los 90 minutos: 2-0");
  await ver({ status: "postponed", starts_at: "2026-01-15T19:05:00Z", home_score: null, away_score: null });
  await expect(info).toContainText("Aplazado (estaba previsto para el jue");
});

test("el rótulo del saldo no se encima con el del capital inicial", async ({ page, request }) => {
  const partido = sportsFixture("favorable");
  const headers = await entrar(page, request);
  await sportsCapital(request, headers);
  // +4.500 y −4.500: el saldo vuelve justo al capital inicial.
  await sportsBet(request, headers, partido, { simulated: false, status: "won", stake_cents: 500_000 });
  await sportsBet(request, headers, partido, { simulated: false, status: "lost", stake_cents: 450_000 });

  await page.goto("/deportes/estadisticas");
  const ultimo = await page.getByTestId("rotulo-ultimo").boundingBox();
  const capital = await page.getByTestId("rotulo-capital").boundingBox();
  const seEnciman =
    ultimo!.x < capital!.x + capital!.width &&
    capital!.x < ultimo!.x + ultimo!.width &&
    ultimo!.y < capital!.y + capital!.height &&
    capital!.y < ultimo!.y + ultimo!.height;
  expect(seEnciman).toBe(false);
});

test("el gráfico cabe en un celular angosto y se recorre con el teclado", async ({ page, request }) => {
  const partido = sportsFixture("favorable");
  const headers = await entrar(page, request);
  await sportsCapital(request, headers);
  await sportsBet(request, headers, partido, { simulated: false, status: "won" });
  await sportsBet(request, headers, partido, { simulated: false, status: "lost" });

  await page.setViewportSize({ width: 320, height: 800 });
  await page.goto("/deportes/estadisticas");
  await abrirCapital(page);
  const grafico = page.getByTestId("grafico-saldo");
  await expect(grafico).toBeVisible();
  const cabe = await grafico.evaluate(
    (el) => el.getBoundingClientRect().width <= el.parentElement!.getBoundingClientRect().width + 0.5,
  );
  expect(cabe).toBe(true);

  // Con el foco en el gráfico, las flechas recorren los puntos y una región
  // siempre presente anuncia el saldo de cada uno.
  const lectura = page.getByTestId("lectura-grafico");
  await expect(lectura).toHaveCount(1);
  await page.getByRole("group", { name: /Evolución del saldo/ }).focus();
  await page.keyboard.press("ArrowLeft");
  await expect(lectura).toContainText("104.500");
});

test("al llegar al límite de pérdida el análisis sigue y se registra sin monto", async ({ page, request }) => {
  const partido = sportsFixture("favorable");
  const headers = await entrar(page, request);

  // Capital de 100.000 con límite de pérdida de 10.000; una
  // apuesta real perdida lo alcanza (corregida a "perdida", como si ya se hubiera
  // liquidado).
  const capital = await request.put(`${API_URL}/sports/bankroll`, {
    headers,
    data: {
      currency: "COP",
      initial_cents: 10_000_000,
      loss_limit_cents: 1_000_000,
    },
  });
  expect(capital.ok()).toBeTruthy();
  const opcion = {
    event_id: partido.event_id,
    market_key: "football.fouls",
    period: "full",
    line: 9.5,
    selection: "over",
    odds: 2.5,
  };
  const evaluada = await request.post(`${API_URL}/sports/evaluate`, { headers, data: opcion });
  expect(evaluada.ok()).toBeTruthy();
  const { id: recommendation_id } = (await evaluada.json()) as { id: string };
  const apuesta = await request.post(`${API_URL}/sports/bets`, {
    headers,
    data: { ...opcion, stake_cents: 1_000_000, recommendation_id },
  });
  expect(apuesta.ok()).toBeTruthy();
  const { id: betId } = (await apuesta.json()) as { id: string };
  const perdida = await request.patch(`${API_URL}/sports/bets/${betId}`, {
    headers,
    data: { reason: "La apuesta se perdió (e2e)", status: "lost" },
  });
  expect(perdida.ok()).toBeTruthy();

  await page.goto("/deportes/partido");
  await elegirPartido(page, partido);
  const tarjeta = page.getByTestId("tarjeta-analisis");
  // Como en la ruleta: el análisis sigue completo, sin decir "Apostar", con el aviso.
  await expect(tarjeta.getByTestId("aviso-limite")).toContainText("LÍMITE DE PÉRDIDA ALCANZADO");
  await expect(tarjeta.getByText(/^Apostar: /)).toHaveCount(0);
  await expect(tarjeta.getByText("Más de 9,5 faltas", { exact: true })).toBeVisible();
  await expect(tarjeta.getByTestId("nivel").first()).toBeVisible();
  await expect(tarjeta.getByText("Probabilidad estimada", { exact: true })).toBeVisible();
  await expect(tarjeta.getByText("¿Por qué se recomienda?")).toHaveCount(0);
  await tarjeta.getByRole("button", { name: "Registrar apuesta" }).click();
  await expect(tarjeta.getByLabel("Monto (opcional)")).toHaveCount(0);
  await tarjeta.getByRole("button", { name: "Guardar apuesta" }).click();
  await expect(tarjeta.getByText(/^Apuesta registrada: sin monto a/)).toBeVisible();

  await page.goto("/deportes/capital");
  await expect(page.getByText("LÍMITE DE PÉRDIDA ALCANZADO").first()).toBeVisible();
});

test("sin capital se registra sin monto, y el primer monto pide la moneda", async ({ page, request }) => {
  const partido = sportsFixture("favorable");
  await entrar(page, request);
  await page.goto("/deportes/partido");
  await elegirPartido(page, partido);
  const tarjeta = page.getByTestId("tarjeta-analisis");
  await expect(tarjeta.getByText("Apostar: Más de 9,5 faltas")).toBeVisible();
  await expect(tarjeta.getByText(/[Cc]onfigura tu capital/)).toHaveCount(0);
  await tarjeta.getByRole("button", { name: "Registrar apuesta" }).click();
  await expect(tarjeta.getByLabel("Moneda")).toHaveCount(0);
  await tarjeta.getByRole("button", { name: "Guardar apuesta" }).click();
  await expect(tarjeta.getByText(/^Apuesta registrada: sin monto a/)).toBeVisible();

  // Ganada y sin monto: hay efectividad y no hay ROI ni resultado en dinero.
  await page.goto("/deportes/estadisticas");
  const historial = page.getByTestId("historial");
  await expect(historial).toContainText("sin monto");
  await historial.getByRole("button", { name: "Corregir" }).click();
  await historial.getByLabel("Resultado").selectOption("won");
  await historial.getByLabel("Motivo").fill("Se ganó");
  await historial.getByRole("button", { name: "Guardar la corrección" }).click();
  await expect(page.getByTestId("resumen-efectividad")).toContainText("100,0 %");
  await expect(page.getByTestId("resumen-efectividad")).toContainText("1 ganada de 1");
  await expect(page.getByTestId("resumen-roi")).toContainText("—");
  await expect(page.getByTestId("resumen-neto")).toHaveText("—");

  // Agregar el monto después: pide la moneda, y entonces sí hay ROI.
  await historial.getByRole("button", { name: "Corregir" }).click();
  await historial.getByLabel("Agregar el monto").fill("5000");
  await expect(historial.getByLabel("Moneda")).toHaveValue("COP");
  await historial.getByLabel("Motivo").fill("Faltaba el monto");
  await historial.getByRole("button", { name: "Guardar la corrección" }).click();
  await expect(page.getByTestId("capital")).toContainText("Calculados sobre 1 apuesta con monto");
  await expect(page.getByTestId("resumen-neto")).toContainText("COP");
  await historial.getByText("Corregida 2 veces").click();
  await expect(historial.getByTestId("correcciones")).toContainText("monto sin indicar → 5.000 COP");

  // El menú y el capital siguen sin exigir nada, y el capital ya va en esa moneda.
  await page.goto("/deportes/capital");
  await expect(page.getByLabel("Moneda")).toHaveValue("COP");
  await page.getByLabel("Capital inicial").fill("100000");
  await page.getByRole("button", { name: "Guardar el capital" }).click();
  await expect(page.getByTestId("cuenta-real").getByTestId("saldo-actual")).toHaveText("100.000 COP");
  // Lo de antes no está en la etapa, y se encuentra con "Todas".
  await page.goto("/deportes/estadisticas");
  await expect(page.getByLabel("Período de registro")).toHaveValue("todas");
  await expect(page.getByTestId("historial")).toContainText("Sin capital");
});

test("un monto que pasa el límite se rechaza y ofrece registrar sin él", async ({ page, request }) => {
  const partido = sportsFixture("favorable");
  const headers = await entrar(page, request);
  const capital = await request.put(`${API_URL}/sports/bankroll`, {
    headers,
    data: { currency: "COP", initial_cents: 10_000_000, loss_limit_cents: 1_000_000 },
  });
  expect(capital.ok()).toBeTruthy();
  await page.goto("/deportes/partido");
  await elegirPartido(page, partido);
  const tarjeta = page.getByTestId("tarjeta-analisis");
  await tarjeta.getByRole("button", { name: "Registrar apuesta" }).click();
  await expect(tarjeta.getByText(/Tus límites permiten hasta 10\.000 COP/)).toBeVisible();
  await tarjeta.getByLabel("Monto (opcional)").fill("20000");
  await tarjeta.getByRole("button", { name: "Guardar apuesta" }).click();
  await expect(tarjeta.getByText("Esa apuesta podría pasar tu límite de pérdida.")).toBeVisible();
  await tarjeta.getByRole("button", { name: "Registrar sin monto" }).click();
  await expect(tarjeta.getByText(/^Apuesta registrada: sin monto a/)).toBeVisible();
});

test("la efectividad y el ROI van separados", async ({ page, request }) => {
  const partido = sportsFixture("favorable");
  const headers = await entrar(page, request);
  await sportsCapital(request, headers);
  await sportsBet(request, headers, partido, { simulated: false, status: "lost" });
  await sportsBet(request, headers, partido, { simulated: false, status: "won", stake_cents: null });
  await sportsBet(request, headers, partido, { simulated: false, status: "won", stake_cents: null });
  await sportsBet(request, headers, partido, { simulated: false, stake_cents: null });

  await page.goto("/deportes/estadisticas");
  await expect(page.getByTestId("resumen-efectividad")).toContainText("66,7 %");
  await expect(page.getByTestId("resumen-efectividad")).toContainText("2 ganadas de 3");
  await expect(page.getByTestId("resumen-roi")).toContainText("-100,0 %");
  await expect(page.getByTestId("capital")).toContainText("Calculados sobre 1 apuesta con monto");
  await expect(page.getByTestId("resumen-neto")).toContainText("-5.000 COP");
});

// ---------- Capital por etapas ----------

test("retirar cambia el saldo y no el resultado, y anularlo lo devuelve", async ({ page, request }) => {
  const headers = await entrar(page, request);
  await sportsCapital(request, headers);
  await page.goto("/deportes/capital");
  const real = page.getByTestId("cuenta-real");
  await expect(real.getByRole("button", { name: "Cambiar el capital inicial" })).toBeVisible();
  await expect(page.getByText(HORAS)).toBeVisible();

  await real.getByRole("button", { name: "Retirar" }).click();
  await expect(real.getByText(/Sebasanálisis no mueve dinero/)).toBeVisible();
  await real.getByLabel("Monto del retiro").fill("20000");
  await real.getByRole("button", { name: "Anotar el retiro" }).click();
  await expect(real.getByTestId("saldo-actual")).toHaveText("80.000 COP");
  await expect(real.getByTestId("resultado-etapa")).toHaveText("0 COP");
  await expect(real.getByTestId("movimientos-etapa")).toHaveText("-20.000 COP");
  await expect(page.getByTestId("cuenta-simulada").getByTestId("saldo-actual")).toHaveText("100.000 COP");

  await real.getByRole("button", { name: "Anular: Retiro de 20.000 COP" }).click();
  await expect(real.getByTestId("saldo-actual")).toHaveText("100.000 COP");
  await expect(real.getByTestId("movimientos").getByText("Anulado")).toBeVisible();
  // Con un movimiento, aunque esté anulado, el capital inicial ya no se cambia.
  await expect(real.getByRole("button", { name: "Empezar una etapa nueva" })).toBeVisible();
});

test("una etapa nueva empieza de cero y la anterior queda guardada, también en las estadísticas", async ({
  page,
  request,
}) => {
  const partido = sportsFixture("favorable");
  const headers = await entrar(page, request);
  await sportsCapital(request, headers);
  await sportsBet(request, headers, partido, { simulated: false, status: "lost" });
  const retiro = await request.post(`${API_URL}/sports/bankroll/movements`, {
    headers,
    data: { simulated: false, kind: "withdrawal", amount_cents: 1_000_000 },
  });
  expect(retiro.ok()).toBeTruthy();

  // Con una sola etapa no hay nada que elegir.
  await page.goto("/deportes/estadisticas");
  await abrirCapital(page);
  await expect(page.getByTestId("grafico-saldo")).toBeVisible();
  await expect(page.getByLabel("Período de registro")).toHaveCount(0);

  await page.goto("/deportes/capital");
  const real = page.getByTestId("cuenta-real");
  await expect(real.getByTestId("saldo-actual")).toHaveText("85.000 COP");
  await real.getByRole("button", { name: "Empezar una etapa nueva" }).click();
  await expect(real.getByText(/no borra ni recupera lo perdido, y no se puede deshacer/)).toBeVisible();
  await real.getByLabel("Capital de la etapa nueva").fill("50000");
  await real.getByRole("button", { name: "Cerrar esta etapa y empezar otra" }).click();
  await expect(real.getByTestId("saldo-actual")).toHaveText("50.000 COP");
  await expect(real.getByTestId("resultado-etapa")).toHaveText("0 COP");
  const anteriores = real.getByTestId("etapas-anteriores");
  await expect(anteriores).toContainText("100.000 COP → 85.000 COP");
  await expect(anteriores).toContainText("-5.000 COP");
  await expect(real.getByTestId("resultado-todas")).toContainText("-5.000 COP");

  await page.goto("/deportes/estadisticas");
  // De entrada, todas: lo de antes de la etapa nueva sigue a la vista.
  const etapa = page.getByLabel("Período de registro");
  await expect(etapa).toHaveValue("todas");
  await expect(page.getByTestId("total-apuestas")).toHaveText("1");
  await etapa.selectOption("2");
  await expect(page.getByText("Esta etapa no tiene apuestas.")).toBeVisible();
  await etapa.selectOption({ label: "Etapa 1" });
  await expect(page.getByTestId("total-apuestas")).toHaveText("1");
  await abrirCapital(page);
  await expect(page.getByTestId("punto-movimiento")).toHaveCount(1);
  await page.getByText("Ver los datos").click();
  await expect(page.getByRole("cell", { name: "Retiro" })).toBeVisible();
  await etapa.selectOption({ label: "Todas" });
  await expect(page.getByText("Elige un período de registro para ver el saldo y su evolución.")).toBeVisible();
  await expect(page.getByTestId("grafico-saldo")).toHaveCount(0);
  await expect(page.getByText(/Capital inicial/)).toHaveCount(0);
  await expect(page.getByTestId("resumen-neto")).toHaveText("-5.000 COP");
});

test("si una etapa no carga, el selector sigue ahí y se puede reintentar", async ({ page, request }) => {
  const partido = sportsFixture("favorable");
  const headers = await entrar(page, request);
  await sportsCapital(request, headers);
  await sportsBet(request, headers, partido, { simulated: false, status: "won" });
  const nueva = await request.post(`${API_URL}/sports/bankroll/stages`, {
    headers,
    data: { simulated: false, stage_number: 1, stage_unused: false, initial_cents: 5_000_000 },
  });
  expect(nueva.ok()).toBeTruthy();

  await page.goto("/deportes/estadisticas");
  const etapa = page.getByLabel("Período de registro");
  await expect(etapa).toHaveValue("todas");
  await page.route("**/sports/stats?*stage=1", (route) => route.abort());
  await etapa.selectOption({ label: "Etapa 1" });
  const reintentar = page.getByRole("button", { name: "Reintentar" });
  await expect(reintentar).toBeVisible();
  await expect(etapa).toHaveValue("1");

  await page.unroute("**/sports/stats?*stage=1");
  await reintentar.click();
  await expect(page.getByTestId("total-apuestas")).toHaveText("1");
  await expect(reintentar).toHaveCount(0);
});

test("corregir el capital inicial no cierra la etapa si ya se apostó desde otra pestaña", async ({
  page,
  request,
}) => {
  const partido = sportsFixture("favorable");
  const headers = await entrar(page, request);
  await sportsCapital(request, headers);
  await page.goto("/deportes/capital");
  const real = page.getByTestId("cuenta-real");
  await real.getByRole("button", { name: "Cambiar el capital inicial" }).click();
  await sportsBet(request, headers, partido, { simulated: false });

  await real.getByLabel("Capital inicial").fill("70000");
  await real.getByRole("button", { name: "Guardar" }).click();
  await expect(real.getByText("Tu etapa ya cambió: revisa el capital de nuevo")).toBeVisible();
  // La pantalla ya muestra lo de ahora, y ofrece la acción que sí corresponde.
  await expect(real.getByRole("button", { name: "Empezar una etapa nueva" })).toBeVisible();
  await expect(real.getByText("Saldo actual · etapa 1")).toBeVisible();
  await expect(real.getByTestId("saldo-actual")).toHaveText("100.000 COP");
});

// ---------- Combinadas ----------

const LINEA_DEVOLUCIONES =
  "Si una selección se devuelve (partido aplazado, cancelado o sin terminar a los 7 días, un jugador que no juega o un empate en «Empate no válido»), sale de la combinada y la cuota se recalcula sin ella; si todas se devuelven, se devuelve el monto.";

const LINEA_COMBINADA =
  "Una combinada multiplica también el margen de la casa: la cuota total sube, y la probabilidad de acertarla baja.";

/** Llena una selección de la combinada: partido, faltas, más de 9,5 y la cuota. */
async function llenarSeleccion(page: Page, n: number, partido: SportsFixture, cuota: string) {
  const bloque = page.getByTestId(`seleccion-${n}`);
  await bloque.getByLabel("Fecha").selectOption(partido.day);
  await bloque.getByLabel("Liga").selectOption({ label: partido.competition });
  await bloque.getByRole("button", { name: `${partido.home} vs. ${partido.away}` }).click();
  await bloque.getByLabel("Mercado").selectOption({ label: "Faltas" });
  await bloque.getByLabel(OPCION).selectOption({ label: "Más" });
  await bloque.getByLabel(LINEA).fill("9.5");
  await bloque.getByLabel("Cuota de tu casa").fill(cuota);
}

async function abrirCombinada(page: Page) {
  await page.goto("/deportes/mi-apuesta");
  await page.getByRole("button", { name: "Combinada", exact: true }).click();
  await expect(page.getByTestId("seleccion-1")).toBeVisible();
  await expect(page.getByTestId("seleccion-2")).toBeVisible();
  await expect(page.getByTestId("seleccion-3")).toHaveCount(0);
}

test("analizar y registrar una combinada simulada", async ({ page, request }) => {
  const a = sportsFixture("favorable");
  const b = sportsFixture("favorable");
  const headers = await entrar(page, request);
  await sportsCapital(request, headers);
  await abrirCombinada(page);
  await llenarSeleccion(page, 1, a, "2.40");
  await llenarSeleccion(page, 2, b, "2.30");
  await page.getByRole("button", { name: "Analizar la combinada" }).click();

  const tarjeta = page.getByTestId("tarjeta-combinada");
  await expect(tarjeta.getByText("Tu cuota total", { exact: true })).toBeVisible();
  await expect(tarjeta.getByText("5,52", { exact: true })).toBeVisible();
  await expect(tarjeta.getByText("Probabilidad estimada", { exact: true }).first()).toBeVisible();
  await expect(tarjeta.getByText("¿Qué dice el bot?").first()).toBeVisible();
  // El primero de cada uno es de una selección: el del conjunto va al final.
  await tarjeta.getByText("Ver análisis detallado").last().click();
  await expect(tarjeta.getByText(LINEA_COMBINADA)).toBeVisible();
  await tarjeta.getByText("Reglas de devolución").last().click();
  await expect(tarjeta.getByText(LINEA_DEVOLUCIONES)).toBeVisible();
  await tarjeta.getByTestId("fila-seleccion-1").locator("summary").first().click();
  await tarjeta.getByTestId("fila-seleccion-2").locator("summary").first().click();
  // Cada selección lleva sus cifras y su detalle; el veredicto es uno, el del conjunto.
  await expect(tarjeta.getByText("¿Qué dice el bot?")).toHaveCount(1);
  for (const n of [1, 2]) {
    const seleccion = tarjeta.getByTestId(`fila-seleccion-${n}`);
    await expect(seleccion.getByText("Probabilidad estimada", { exact: true })).toBeVisible();
    await seleccion.getByText("Ver análisis detallado").click();
    await expect(seleccion.getByText("Estimación estadística")).toBeVisible();
    await expect(seleccion.getByText(/^Valor de la cuota: /)).toBeVisible();
  }
  await expect(tarjeta.getByText(LINEA_EVALUADA)).toHaveCount(1);

  await tarjeta.getByRole("button", { name: "Registrar combinada" }).click();
  await tarjeta.getByLabel("Apuesta simulada, sin dinero real").check();
  await tarjeta.getByRole("button", { name: "Guardar combinada" }).click();
  await expect(tarjeta.getByText("Combinada simulada registrada")).toBeVisible();
});

test("la combinada se evalúa como conjunto y dice qué selección no llega por sí sola", async ({ page, request }) => {
  const a = sportsFixture("favorable");
  const b = sportsFixture("cuota_alta");
  await entrar(page, request);
  await abrirCombinada(page);
  await llenarSeleccion(page, 1, a, "1.20");
  await llenarSeleccion(page, 2, b, "6.00");
  await page.getByRole("button", { name: "Analizar la combinada" }).click();

  // Una selección baja no la rechaza, y se nombra.
  const tarjeta = page.getByTestId("tarjeta-combinada");
  await expect(tarjeta.getByTestId("veredicto-combinada")).toHaveText("Tu combinada: 2 selecciones");
  await expect(tarjeta.getByTestId("nivel").first()).toHaveText("Valor estadístico alto");
  await expect(tarjeta.getByText(/La selección 1 no se recomendaría por sí sola/)).toBeVisible();
  await expect(tarjeta.getByTestId("fila-seleccion-1").getByTestId("nivel")).toHaveText("Valor estadístico bajo");
  await expect(tarjeta.getByTestId("fila-seleccion-2").getByTestId("nivel")).toHaveText("Valor estadístico alto");
  await expect(tarjeta.getByText(/cuota máxima/)).toHaveCount(0);

  // Con las dos cuotas bajas, no se recomienda, y se puede registrar igual.
  await page.getByTestId("seleccion-2").getByRole("button", { name: "Editar" }).click();
  await page.getByTestId("seleccion-2").getByLabel("Cuota de tu casa").fill("1.18");
  await page.getByRole("button", { name: "Analizar la combinada" }).click();
  await expect(tarjeta.getByTestId("veredicto-combinada")).toHaveText("Tu combinada: 2 selecciones");
  await expect(tarjeta.getByTestId("nivel").first()).toHaveText("Valor estadístico bajo");
  await expect(tarjeta.getByTestId("motivo").first()).toHaveText(/presenta un valor estadístico bajo, por lo que el bot no recomienda esta apuesta/);
  await expect(tarjeta.getByText(/^La cuota total es (muy )?baja para la probabilidad calculada/)).toBeAttached();
  await expect(tarjeta.getByRole("button", { name: "Registrar combinada" })).toBeVisible();
});

test("una selección completa se resume en una fila, y se edita o se quita", async ({ page, request }) => {
  const a = sportsFixture("favorable");
  await entrar(page, request);
  await abrirCombinada(page);
  await llenarSeleccion(page, 1, a, "2.40");
  const primera = page.getByTestId("seleccion-1");
  await primera.getByRole("button", { name: "Listo" }).click();
  await expect(primera).toContainText("Más de 9,5 faltas · Cuota 2,40");
  await expect(primera.getByLabel("Mercado")).toHaveCount(0);
  await primera.getByRole("button", { name: "Editar" }).click();
  await expect(primera.getByLabel("Cuota de tu casa")).toHaveValue("2.40");
  // Con la cuota mal escrita no se resume y dice qué falta.
  await primera.getByLabel("Cuota de tu casa").fill("1");
  await primera.getByRole("button", { name: "Listo" }).click();
  await expect(primera.getByRole("alert")).toContainText("Escribe la cuota decimal");
  await primera.getByLabel("Cuota de tu casa").fill("2.40");
  await primera.getByRole("button", { name: "Listo" }).click();
  // Con solo dos, quitarla la deja vacía.
  await primera.getByRole("button", { name: "Quitar" }).click();
  await expect(primera.getByLabel("Buscar por equipo")).toBeVisible();
  await expect(page.getByTestId("seleccion-2")).toBeVisible();
});

test("el mismo partido dos veces lo rechaza y marca la selección", async ({ page, request }) => {
  const a = sportsFixture("favorable");
  await entrar(page, request);
  await abrirCombinada(page);
  await llenarSeleccion(page, 1, a, "2.40");
  await llenarSeleccion(page, 2, a, "2.30");
  await page.getByRole("button", { name: "Analizar la combinada" }).click();

  await expect(
    page.getByTestId("seleccion-2").getByRole("alert").filter({ hasText: "Dos selecciones son del mismo partido" }),
  ).toBeVisible();
  await expect(page.getByTestId("tarjeta-combinada")).toHaveCount(0);
  // Al editar esa selección, el aviso se va.
  await page.getByTestId("seleccion-2").getByLabel("Cuota de tu casa").fill("2.20");
  await expect(page.getByTestId("seleccion-2").getByRole("alert")).toHaveCount(0);
});

test("la combinada admite de 2 a 6 selecciones", async ({ page, request }) => {
  await entrar(page, request);
  await abrirCombinada(page);
  await expect(page.getByRole("button", { name: "Quitar" })).toHaveCount(0);
  for (let n = 3; n <= 6; n++) await page.getByRole("button", { name: "Agregar selección" }).click();
  await expect(page.getByTestId("seleccion-6")).toBeVisible();
  await expect(page.getByRole("button", { name: "Agregar selección" })).toHaveCount(0);
  await page.getByTestId("seleccion-6").getByRole("button", { name: "Quitar" }).click();
  await expect(page.getByTestId("seleccion-6")).toHaveCount(0);
});

test("con el límite de pérdida alcanzado, el análisis de la combinada sigue y lleva el aviso", async ({ page, request }) => {
  const a = sportsFixture("favorable");
  const b = sportsFixture("favorable");
  const headers = await entrar(page, request);
  const capital = await request.put(`${API_URL}/sports/bankroll`, {
    headers,
    data: {
      currency: "COP",
      initial_cents: 10_000_000,
      loss_limit_cents: 1_000_000,
    },
  });
  expect(capital.ok()).toBeTruthy();
  await sportsBet(request, headers, a, { simulated: false, status: "lost", stake_cents: 1_000_000 });

  await abrirCombinada(page);
  await llenarSeleccion(page, 1, a, "2.40");
  await llenarSeleccion(page, 2, b, "2.30");
  await page.getByRole("button", { name: "Analizar la combinada" }).click();
  const tarjeta = page.getByTestId("tarjeta-combinada");
  await expect(tarjeta.getByTestId("veredicto-combinada")).toHaveText("Tu combinada: 2 selecciones");
  await expect(tarjeta.getByTestId("aviso-limite").first()).toContainText("LÍMITE DE PÉRDIDA ALCANZADO");
  await expect(tarjeta.getByText("5,52", { exact: true })).toBeVisible();
  await expect(tarjeta.getByText("¿Qué dice el bot?").first()).toBeVisible();
  await tarjeta.getByRole("button", { name: "Registrar combinada" }).click();
  await tarjeta.getByRole("button", { name: "Guardar combinada" }).click();
  await expect(tarjeta.getByText(/^Combinada registrada: sin monto a cuota total 5,52/)).toBeVisible();
});

test("una combinada real pendiente cuenta en el menú", async ({ page, request }) => {
  const partidos = [sportsFixture("favorable"), sportsFixture("favorable")];
  const headers = await entrar(page, request);
  await sportsCapital(request, headers);
  await sportsParlay(request, headers, partidos, { simulated: false });

  await page.goto("/deportes");
  await expect(page.getByTestId("dato-estadisticas")).toHaveText(/^1 apuesta pendiente · Últimos 7 días: 0/);
});

test("las combinadas salen en estadísticas: fila, filtro e historial con sus selecciones", async ({
  page,
  request,
}) => {
  const partidos = [sportsFixture("favorable"), sportsFixture("favorable")];
  const headers = await entrar(page, request);
  await sportsCapital(request, headers);
  await sportsParlay(request, headers, partidos, { simulated: false });

  await page.goto("/deportes/estadisticas");
  const porMercado = page.getByTestId("por-mercado");
  await porMercado.getByText("Por deporte y mercado").click();
  await expect(porMercado.getByRole("cell", { name: "Combinadas" })).toBeVisible();

  await page.getByRole("button", { name: "Pendientes" }).click();
  await expect(page.getByTestId("historial").getByText("Combinada · 2 selecciones")).toBeVisible();
});

test("una combinada simulada se ve en el historial, con sus selecciones y su corrección", async ({
  page,
  request,
}) => {
  const partidos = [sportsFixture("favorable"), sportsFixture("favorable")];
  const headers = await entrar(page, request);
  await sportsCapital(request, headers);
  await sportsParlay(request, headers, partidos, { simulated: true });

  await page.goto("/deportes/estadisticas");
  await page.getByRole("button", { name: "Simuladas" }).click();
  const historial = page.getByTestId("historial");
  await expect(historial.getByText("Combinada · 2 selecciones")).toBeVisible();
  await expect(historial.getByText("cuota 5,52")).toBeVisible();
  await historial.getByText("Ver las selecciones").click();
  for (const p of partidos) {
    await expect(historial.getByText(`${p.home} vs. ${p.away}`)).toBeVisible();
  }
  await expect(historial.getByText(/Más de 9,5 faltas/)).toHaveCount(2);

  await historial.getByRole("button", { name: "Corregir" }).click();
  await historial.getByLabel("Resultado").selectOption("lost");
  await historial.getByLabel("Motivo").fill("Una selección perdió");
  await historial.getByRole("button", { name: "Guardar la corrección" }).click();
  await expect(historial.getByText("Perdida", { exact: true })).toBeVisible();
  await historial.getByText("Corregida una vez").click();
  await expect(historial.getByTestId("correcciones")).toContainText("Motivo: Una selección perdió");
});

test("el historial junta sencillas y combinadas, de la más reciente a la más vieja", async ({ page, request }) => {
  test.slow(); // Siembra varios partidos y entra con una cuenta nueva: bajo carga pasa de 30 s.
  const partidos = [sportsFixture("favorable"), sportsFixture("favorable")];
  const suelto = sportsFixture("favorable");
  const headers = await entrar(page, request);
  await sportsCapital(request, headers);
  await sportsBet(request, headers, suelto, { simulated: false });
  await sportsParlay(request, headers, partidos, { simulated: false });

  await page.goto("/deportes/estadisticas");
  const filas = page.getByTestId("historial").locator("> li");
  await expect(filas).toHaveCount(2);
  await expect(filas.nth(0)).toContainText("Combinada · 2 selecciones");
  await expect(filas.nth(1)).toContainText(`${suelto.home} vs. ${suelto.away}`);
});

test("corregir la cuota total de una combinada la cambia y queda en la bitácora", async ({ page, request }) => {
  test.slow(); // Siembra varios partidos y entra con una cuenta nueva: bajo carga pasa de 30 s.
  const partidos = [sportsFixture("favorable"), sportsFixture("favorable")];
  const headers = await entrar(page, request);
  await sportsCapital(request, headers);
  await sportsParlay(request, headers, partidos, { simulated: false });

  await page.goto("/deportes/estadisticas");
  const fila = page.getByTestId("fila-combinada");
  await expect(fila).toContainText("cuota 5,52");
  await fila.getByRole("button", { name: "Corregir" }).click();
  await fila.getByLabel("Cuota total correcta").fill("6,10");
  await fila.getByLabel("Motivo").fill("La casa pagó otra cuota");
  await fila.getByRole("button", { name: "Guardar la corrección" }).click();
  await expect(fila).toContainText("cuota 6,10");
  await fila.getByText("Corregida una vez").click();
  await expect(fila.getByTestId("correcciones")).toContainText("cuota 5,52 → 6,10");
  await expect(fila.getByTestId("correcciones")).toContainText("Motivo: La casa pagó otra cuota");
});

/** Elige el mercado y sus campos en "Analizar mi apuesta", y la evalúa. */
async function evaluar(page: Page, campos: Record<string, string>, linea: string, cuota: string) {
  for (const [campo, valor] of Object.entries(campos)) {
    await page.getByRole("combobox", { name: campo, exact: true }).selectOption({ label: valor });
  }
  await page.getByLabel(LINEA).fill(linea);
  await page.getByLabel("Cuota de tu casa").fill(cuota);
  await page.getByRole("button", { name: "Evaluar mi apuesta" }).click();
}

test("hándicap asiático: la línea de cuarto se explica, se registra y puede quedar media ganada", async ({ page, request }) => {
  const partido = sportsFixture("resultado");
  await entrar(page, request);
  await page.goto("/deportes/partido");
  await elegirPartido(page, partido);
  const opciones = await abrirBloque(page, "Hándicap asiático");
  await expect(opciones.getByRole("listitem", { name: /-0,25|\+0,25|-0,5|\+0,5/ }).first()).toBeVisible();

  await page.goto("/deportes/mi-apuesta");
  await elegirPartido(page, partido);
  await evaluar(page, { Mercado: "Hándicap asiático", Opción: partido.home }, "-0,6", "1,95");
  await expect(page.getByRole("alert").filter({ hasText: "va de cuarto en cuarto" })).toBeVisible();
  await evaluar(page, {}, "-0,75", "1,95");
  const tarjeta = page.getByTestId("tarjeta-analisis");
  await expect(tarjeta.getByText(`${partido.home} -0,75 (hándicap asiático)`).first()).toBeVisible();
  await expect(tarjeta.getByText(/es la parte de la apuesta que se espera ganar, contando las medias ganadas/)).toBeVisible();
  // Con una línea de cuarto también salen los últimos partidos.
  await tarjeta.getByText("Ver análisis detallado").click();
  await expect(tarjeta.getByTestId("datos-opcion").getByRole("region")).toHaveCount(2);
  await tarjeta.getByText("Reglas de devolución").click();
  await expect(tarjeta.getByText(/la mitad de la apuesta va a -0,5 y la otra mitad a -1\./)).toBeVisible();

  // Se registra sin monto y se corrige: solo una línea de cuarto ofrece las medias.
  await tarjeta.getByRole("button", { name: "Registrar apuesta" }).click();
  await tarjeta.getByRole("button", { name: "Guardar apuesta" }).click();
  await expect(tarjeta.getByText("Apuesta registrada")).toBeVisible();
  await page.goto("/deportes/estadisticas");
  const historial = page.getByTestId("historial");
  await historial.getByRole("button", { name: "Corregir" }).click();
  await historial.getByLabel("Resultado").selectOption({ label: "Media ganada" });
  await historial.getByLabel("Motivo").fill("Ganó por un gol");
  await historial.getByRole("button", { name: "Guardar la corrección" }).click();
  await expect(historial.getByText("Media ganada", { exact: true })).toBeVisible();
});

test("una línea de cuarto no va en una combinada", async ({ page, request }) => {
  const partido = sportsFixture("resultado");
  const otro = sportsFixture("favorable");
  await entrar(page, request);
  await abrirCombinada(page);
  await llenarSeleccion(page, 2, otro, "2.40");
  const bloque = page.getByTestId("seleccion-1");
  await bloque.getByLabel("Fecha").selectOption(partido.day);
  await bloque.getByLabel("Liga").selectOption({ label: partido.competition });
  await bloque.getByRole("button", { name: `${partido.home} vs. ${partido.away}` }).click();
  await bloque.getByLabel("Mercado").selectOption({ label: "Hándicap asiático" });
  await bloque.getByLabel(LINEA).fill("-0,75");
  await bloque.getByLabel("Cuota de tu casa").fill("1,95");
  await page.getByRole("button", { name: "Analizar la combinada" }).click();
  await expect(page.getByText("Una línea de cuarto va solo en una apuesta sencilla").first()).toBeVisible();
});

test("rebotes de un equipo de la NBA, y juegos de un tenista en el partido y en un set", async ({ page, request }) => {
  const nba = sportsFixture("nba_equipo");
  const tenis = sportsFixture("tenis");
  await entrar(page, request);
  await page.goto("/deportes/mi-apuesta");
  await page.getByRole("button", { name: "Baloncesto" }).click();
  await elegirPartido(page, nba);
  await evaluar(page, { Mercado: "Rebotes por equipo", Opción: `${nba.home}: más` }, "43,5", "1,90");
  const tarjeta = page.getByTestId("tarjeta-analisis");
  await expect(tarjeta.getByText(`${nba.home}: más de 43,5 rebotes`).first()).toBeVisible();
  await expect(tarjeta.getByTestId("nivel")).toBeVisible();
  await expect(tarjeta.getByText(/^Tomó más de 43,5 rebotes en \d+ de 10$/)).toBeAttached();
  await tarjeta.getByText("Reglas de devolución").click();
  await expect(tarjeta.getByText(/^Se cuenta la suma de los jugadores de cada equipo/)).toBeVisible();

  await page.getByRole("button", { name: "Cambiar partido" }).click();
  await page.getByRole("button", { name: "Tenis" }).click();
  await elegirPartido(page, tenis);
  await evaluar(page, { Mercado: "Total de juegos", "Jugador(es)": tenis.home, "Más o menos": "Más" }, "12,5", "1,90");
  await expect(tarjeta.getByText(`${tenis.home}: más de 12,5 juegos`).first()).toBeVisible();
  await expect(tarjeta.getByTestId("nivel")).toBeVisible();
  await evaluar(page, { "Jugador(es)": "Los dos jugadores", "Tiempo de juego": "Un set", Set: "Set 3" }, "9,5", "1,90");
  await expect(tarjeta.getByText("Tu apuesta: Más de 9,5 juegos en el set 3")).toBeVisible();
  await tarjeta.getByText("Reglas de devolución").click();
  await expect(tarjeta.getByText("Si ese set no llega a jugarse, la apuesta se devuelve.")).toBeVisible();
});

test("con las cuotas vencidas lo dice, y al llegar unas nuevas se recupera", async ({ page, request }) => {
  // Siembra datos dos veces, y con la suite en paralelo no le alcanzan los 30 segundos.
  test.slow();
  const partido = sportsFixture("vencidas");
  await entrar(page, request);
  // Sin registro de la ingesta no se dice que se estén actualizando.
  let actualizando = false;
  await page.route("**/sports/events/*/analysis", async (route) => {
    const response = await route.fetch();
    const json = await response.json();
    return route.fulfill({ response, json: actualizando ? { ...json, odds_state: "updating" } : json });
  });
  await page.clock.install();
  await page.goto("/deportes/partido");
  await page.getByLabel("Fecha").selectOption(partido.day);
  await expect(page.getByRole("button", { name: `${partido.home} vs. ${partido.away}` })).toContainText(
    "Cuotas no disponibles",
  );
  await elegirPartido(page, partido);
  const tarjeta = page.getByTestId("tarjeta-analisis");
  await expect(tarjeta.getByText("Cuotas no disponibles", { exact: true })).toBeVisible();
  actualizando = true;
  await page.clock.fastForward("03:05");
  await expect(tarjeta.getByText("Actualizando cuotas", { exact: true })).toBeVisible();
  await expect(tarjeta.getByText(/^(Apostar: |No apostar)/)).toHaveCount(0);
  await expect(tarjeta.getByTestId("nivel")).toHaveCount(0);
  await expect(tarjeta.getByRole("button", { name: "Registrar apuesta" })).toHaveCount(0);

  // Llega una consulta nueva: a los tres minutos la pantalla pasa sola al análisis.
  sportsLive(partido.event_id, "renovar");
  await page.clock.fastForward("03:05");
  await expect(tarjeta.getByText("Apostar: Más de 9,5 faltas")).toBeVisible();
});
