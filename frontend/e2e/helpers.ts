import { spawnSync } from "node:child_process";
import { existsSync } from "node:fs";
import { readdir, readFile } from "node:fs/promises";
import path from "node:path";

import { expect, type APIRequestContext, type Page } from "@playwright/test";

export const API_URL = process.env.E2E_API_URL ?? "";
export const EMAIL_DIR = process.env.E2E_EMAIL_DIR ?? "";
export const PASSWORD = "clave-de-prueba-e2e-123";

/** Cada test usa su propio usuario: no comparten estado. */
export function uniqueEmail(): string {
  return `e2e-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@ejemplo.com`;
}

/** Las credenciales del administrador que siembra `e2e/start-api.mjs`. */
export const ADMIN_EMAIL = "admin-e2e@ejemplo.com";
export const ADMIN_PASSWORD = "clave-del-admin-e2e-789";

let adminToken: string | null = null;

/** Access token del administrador sembrado. Se pide una vez por worker. */
export async function adminAuth(request: APIRequestContext): Promise<{ Authorization: string }> {
  if (!adminToken) {
    const login = await request.post(`${API_URL}/auth/login`, {
      data: { email: ADMIN_EMAIL, password: ADMIN_PASSWORD },
    });
    expect(login.ok()).toBeTruthy();
    adminToken = ((await login.json()) as { access_token: string }).access_token;
  }
  return { Authorization: `Bearer ${adminToken}` };
}

/**
 * Le da acceso a la mesa a una cuenta, como lo hace un administrador: una
 * cuenta nueva nace sin acceso (§2 de la Fase 4).
 */
export async function grantAccess(request: APIRequestContext, email: string): Promise<void> {
  const headers = await adminAuth(request);
  const found = await request.get(`${API_URL}/admin/users`, { headers, params: { query: email } });
  expect(found.ok()).toBeTruthy();
  const { items } = (await found.json()) as { items: { id: string; email: string }[] };
  const user = items.find((u) => u.email === email);
  expect(user, `cuenta ${email}`).toBeTruthy();
  const granted = await request.patch(`${API_URL}/admin/users/${user!.id}/access`, {
    headers,
    data: { access_type: "invited", reason: "Acceso para un test de punta a punta" },
  });
  expect(granted.ok()).toBeTruthy();
}

/**
 * Registra una cuenta por la API, con los consentimientos que exige el registro
 * (§6.3), y devuelve su access token.
 *
 * Por defecto la deja lista para usar la mesa, que es lo que casi todos los
 * tests necesitan: con acceso otorgado por el administrador y con la pantalla
 * de bienvenida anotada como leída. El test que trata de una de esas dos cosas
 * pasa `access: "ninguno"` u `onboarding: "pendiente"`.
 */
export async function registerViaApi(
  request: APIRequestContext,
  email: string,
  options: {
    onboarding?: "leido" | "pendiente";
    /** La ventana de las guías del inicio. Por defecto, ya cerrada. */
    guias?: "vistas" | "pendiente";
    access?: "otorgado" | "ninguno";
    /**
     * La dirección y la ciudad que pide el pago (§3.17, "Paso 5.4"); el nombre,
     * el documento y el país llegan siempre con el registro. Por defecto, sí.
     */
    facturacion?: boolean;
  } = {},
): Promise<string> {
  const required = await request.get(`${API_URL}/legal/required`);
  expect(required.ok()).toBeTruthy();
  const documents = (await required.json()) as { id: string }[];

  const response = await request.post(`${API_URL}/auth/register`, {
    data: {
      email,
      password: PASSWORD,
      accepted_document_ids: documents.map((d) => d.id),
      adult_confirmed: true,
      loss_risk_acknowledged: true,
      ...REGISTER_IDENTITY,
    },
  });
  expect(response.ok()).toBeTruthy();
  const token = ((await response.json()) as { access_token: string }).access_token;

  if (options.onboarding !== "pendiente") {
    const done = await request.post(`${API_URL}/auth/me/onboarding`, {
      headers: { Authorization: `Bearer ${token}` },
    });
    expect(done.ok()).toBeTruthy();
  }
  if (options.guias !== "pendiente") {
    const seen = await request.post(`${API_URL}/auth/me/guides-seen`, {
      headers: { Authorization: `Bearer ${token}` },
    });
    expect(seen.ok()).toBeTruthy();
  }
  if (options.access !== "ninguno") await grantAccess(request, email);
  if (options.facturacion !== false) await saveBillingProfile(request, token);
  return token;
}

/** Los datos que pide el registro (nombres, documento y país), inventados. */
export const REGISTER_IDENTITY = {
  first_names: "Ana María",
  last_names: "Gómez Peña",
  country_code: "Co",
  id_type: "13",
  id_number: "1020304050",
};

/** Llena los datos del cliente en el formulario de registro. */
export async function fillRegisterIdentity(page: Page): Promise<void> {
  await page.getByLabel("Nombres").fill(REGISTER_IDENTITY.first_names);
  await page.getByLabel("Apellidos").fill(REGISTER_IDENTITY.last_names);
  await page.getByLabel("Número de documento").fill(REGISTER_IDENTITY.id_number);
}

/** Datos de facturación de un cliente inventado, como los guardaría la pantalla de pago. */
export async function saveBillingProfile(request: APIRequestContext, token: string): Promise<void> {
  const saved = await request.put(`${API_URL}/billing/profile`, {
    headers: { Authorization: `Bearer ${token}` },
    data: {
      first_names: "Cliente",
      last_names: "De Prueba",
      country_code: "Co",
      id_type: "13",
      id_number: "1234567890",
      address: "Calle 1 # 2-3",
      state_code: "11",
      city_code: "11001",
    },
  });
  expect(saved.ok()).toBeTruthy();
}

/** Confirma el correo de una cuenta con el enlace que le llegó, sin pasar por la pantalla. */
export async function confirmEmail(request: APIRequestContext, email: string): Promise<void> {
  const link = await linkFromEmail(email, "Confirma tu correo");
  const token = new URL(link).searchParams.get("token");
  const confirmed = await request.post(`${API_URL}/auth/verify-email`, { data: { token } });
  expect(confirmed.ok()).toBeTruthy();
}

/** Crea un cupón de porcentaje como lo hace un administrador y devuelve su código. */
export async function createPercentCoupon(
  request: APIRequestContext,
  percent: number,
): Promise<string> {
  const code = `E2E${Math.random().toString(36).slice(2, 10).toUpperCase()}`;
  const created = await request.post(`${API_URL}/admin/coupons`, {
    headers: await adminAuth(request),
    data: {
      code,
      kind: "percent",
      value: percent,
      duration: "once",
      reason: "Cupón para un test de punta a punta",
    },
  });
  expect(created.ok()).toBeTruthy();
  return code;
}

/** Marca las casillas de consentimiento del formulario de registro. */
export async function checkRegisterConsents(page: Page): Promise<void> {
  await page.getByRole("checkbox", { name: /Acepto los Términos y Condiciones/ }).check();
  await page
    .getByRole("checkbox", { name: /Autorizo el tratamiento de mis datos personales/ })
    .check();
  await page.getByRole("checkbox", { name: /Declaro que soy mayor de edad/ }).check();
  await page.getByRole("checkbox", { name: /riesgo de pérdida de dinero/ }).check();
}

/**
 * Abre el menú de la cuenta del encabezado y sigue uno de sus enlaces ("Mi
 * cuenta", "Planes", "Administración"...). Desde el 2026-10-20 esos enlaces
 * viven en el menú, no sueltos en el encabezado.
 */
export async function goViaAccountMenu(page: Page, link: string): Promise<void> {
  await page.getByRole("button", { name: "Menú de la cuenta" }).click();
  await page.getByRole("banner").getByRole("link", { name: link, exact: true }).click();
}

export async function loginViaUi(page: Page, email: string, password = PASSWORD): Promise<void> {
  await page.goto("/login");
  await page.getByLabel("Correo electrónico").fill(email);
  await page.locator("#password").fill(password);
  await page.locator("form").getByRole("button", { name: "Entrar" }).click();
}

interface StoredEmail {
  to: string;
  subject: string;
  html: string;
  text: string;
}

/**
 * El enlace del correo más reciente enviado a `to` cuyo asunto contiene
 * `subjectPart`. La API corre con EMAIL_BACKEND=file y deja cada correo como un
 * JSON en EMAIL_DIR; el envío va en segundo plano, así que se espera a que
 * aparezca.
 */
export async function linkFromEmail(to: string, subjectPart: string): Promise<string> {
  let link = "";
  await expect
    .poll(
      async () => {
        const files = (await readdir(EMAIL_DIR)).filter((f) => f.endsWith(".json")).sort();
        for (const file of files.reverse()) {
          const email = JSON.parse(
            await readFile(path.join(EMAIL_DIR, file), "utf8"),
          ) as StoredEmail;
          if (email.to !== to || !email.subject.includes(subjectPart)) continue;
          link = email.text.match(/https?:\/\/\S+token=\S+/)?.[0] ?? "";
          return link !== "";
        }
        return false;
      },
      { message: `correo "${subjectPart}" para ${to}`, timeout: 15_000 },
    )
    .toBe(true);
  return link;
}

/** Espera a que exista un correo para `to` cuyo asunto contenga `subjectPart`. */
export async function expectEmail(to: string, subjectPart: string): Promise<void> {
  await expect
    .poll(
      async () => {
        const files = (await readdir(EMAIL_DIR)).filter((f) => f.endsWith(".json"));
        for (const file of files) {
          const email = JSON.parse(
            await readFile(path.join(EMAIL_DIR, file), "utf8"),
          ) as StoredEmail;
          if (email.to === to && email.subject.includes(subjectPart)) return true;
        }
        return false;
      },
      { message: `correo "${subjectPart}" para ${to}`, timeout: 15_000 },
    )
    .toBe(true);
}

/**
 * En la pantalla de pago, con la pasarela simulada: "Otro país" y la tarjeta
 * simulada, que no pide datos del comprador (paso 5.3 de la Fase 5).
 */
export async function chooseFakeCard(page: Page): Promise<void> {
  await page.getByLabel("País desde el que pagas").selectOption("otro");
  await page.getByRole("radio", { name: "Tarjeta simulada" }).check();
}

// ---------- Deportes (Fase 6, tarea 11) ----------

const BACKEND_DIR = path.resolve(__dirname, "..", "..", "backend");

/** El Python del backend, como lo elige `e2e/start-api.mjs`. */
function backendPython(): string {
  const venv = [
    path.join(BACKEND_DIR, ".venv", "Scripts", "python.exe"),
    path.join(BACKEND_DIR, ".venv", "bin", "python"),
  ].find(existsSync);
  return venv ?? "python";
}

/** Un partido sembrado por `backend/scripts/e2e_sports_fixture.py`. */
export interface SportsFixture {
  event_id: string;
  competition_id: string;
  competition: string;
  /** El día del partido en Bogotá, `AAAA-MM-DD`. */
  day: string;
  home: string;
  away: string;
}

/**
 * Siembra en la base de e2e una liga de fútbol propia con su historial y un
 * partido de hoy con cuotas de faltas. `favorable`: la cuota de "más de 9,5"
 * paga mucho más que la estimación; `sin_valor`: ninguna opción llega;
 * `cuota_alta`: paga mucho más, y pasa de la cuota máxima de la recomendación del día (2,50).
 * `vencidas`: las cuotas de `favorable`, de hace ocho horas.
 * `tenis`: un circuito con el saque y los sets de sus jugadores, sin cuotas.
 * `cuartos`: una liga de baloncesto con el marcador de cada cuarto, sin cuotas.
 * `por_empezar`: el de `en_vivo`, pero empieza 20 segundos después de sembrarlo.
 * `en_vivo`: un partido de goles en el minuto 60, 0-0, con "más de 0,5" a 2,00.
 * `mejor_en_vivo`: el mismo, a 2,40: la mejor entre los que van en juego en otras pruebas.
 */
export function sportsFixture(scenario: "favorable" | "sin_valor" | "cuota_alta" | "sin_cuotas" | "vencidas" | "resultado" | "tiros" | "nba" | "nba_equipo" | "tenis" | "cuartos" | "en_vivo" | "mejor_en_vivo" | "por_empezar"): SportsFixture {
  return runSportsFixture([scenario]) as SportsFixture;
}

/**
 * Cambia un partido sembrado: con `en_vivo`, un gol del local o las apuestas suspendidas;
 * con cualquiera, que quede aplazado o que sus cuotas estén recién consultadas.
 */
export function sportsLive(eventId: string, change: "gol" | "suspender" | "aplazar" | "renovar"): void {
  runSportsFixture([change, "--event", eventId]);
}

function runSportsFixture(args: string[]): unknown {
  const run = spawnSync(backendPython(), [path.join("scripts", "e2e_sports_fixture.py"), ...args], {
    cwd: BACKEND_DIR,
    env: { ...process.env, DATABASE_URL: process.env.E2E_DATABASE_URL },
    encoding: "utf8",
  });
  if (run.status !== 0) throw new Error(`e2e_sports_fixture.py falló: ${run.stderr}`);
  const last = run.stdout.trim().split("\n").pop() ?? "";
  return JSON.parse(last);
}

/**
 * Una cuenta administradora propia para los tests de deportes: el juego sigue
 * "Próximamente" y solo un administrador entra (decisión del 2026-12-07). Cada
 * test tiene la suya, así que su capital y sus apuestas no se cruzan con las de
 * otro. Devuelve el correo y un token nuevo (el de antes del cambio de rol).
 */
export async function sportsAdmin(
  request: APIRequestContext,
): Promise<{ email: string; headers: { Authorization: string } }> {
  const email = uniqueEmail();
  await registerViaApi(request, email);
  const admin = await adminAuth(request);
  const found = await request.get(`${API_URL}/admin/users`, {
    headers: admin,
    params: { query: email },
  });
  expect(found.ok()).toBeTruthy();
  const { items } = (await found.json()) as { items: { id: string; email: string }[] };
  const user = items.find((u) => u.email === email);
  expect(user, `cuenta ${email}`).toBeTruthy();
  const promoted = await request.patch(`${API_URL}/admin/users/${user!.id}/role`, {
    headers: admin,
    data: { role: "admin", reason: "Probar deportes antes de publicarlo (e2e)" },
  });
  expect(promoted.ok()).toBeTruthy();
  const login = await request.post(`${API_URL}/auth/login`, {
    data: { email, password: PASSWORD },
  });
  expect(login.ok()).toBeTruthy();
  const token = ((await login.json()) as { access_token: string }).access_token;
  return { email, headers: { Authorization: `Bearer ${token}` } };
}

type AuthHeaders = { Authorization: string };

/** Configura el capital de deportes de la cuenta: 100.000 COP, sin límites. */
export async function sportsCapital(request: APIRequestContext, headers: AuthHeaders): Promise<void> {
  const res = await request.put(`${API_URL}/sports/bankroll`, {
    headers,
    data: { currency: "COP", initial_cents: 10_000_000 },
  });
  expect(res.ok(), await res.text()).toBeTruthy();
}

/**
 * Registra por la API una apuesta a "más de 9,5 faltas" del partido sembrado.
 * Con `status`, la liquida con una corrección (es lo que hace el usuario a mano).
 */
export async function sportsBet(
  request: APIRequestContext,
  headers: AuthHeaders,
  partido: SportsFixture,
  opts: { simulated: boolean; status?: "won" | "lost"; stake_cents?: number | null },
): Promise<string> {
  const res = await request.post(`${API_URL}/sports/bets`, {
    headers,
    data: {
      event_id: partido.event_id,
      market_key: "football.fouls",
      period: "full",
      line: 9.5,
      selection: "over",
      odds: 1.9,
      // `null`: sin monto.
      stake_cents: opts.stake_cents === undefined ? 500_000 : opts.stake_cents,
      simulated: opts.simulated,
    },
  });
  expect(res.ok(), await res.text()).toBeTruthy();
  const { id } = (await res.json()) as { id: string };
  if (opts.status) {
    const fix = await request.patch(`${API_URL}/sports/bets/${id}`, {
      headers,
      data: { status: opts.status, reason: "Resultado de prueba (e2e)" },
    });
    expect(fix.ok(), await fix.text()).toBeTruthy();
  }
  return id;
}

/**
 * Analiza y registra por la API una combinada de "más de 9,5 faltas" en cada
 * partido sembrado (cuotas de 2,40 y 2,30, total 5,52). Devuelve el id de la combinada.
 */
export async function sportsParlay(
  request: APIRequestContext,
  headers: AuthHeaders,
  partidos: SportsFixture[],
  opts: { simulated: boolean; stake_cents?: number },
): Promise<string> {
  const cuotas = [2.4, 2.3, 2.2, 2.1, 2.0, 1.9];
  const analysis = await request.post(`${API_URL}/sports/parlays/evaluate`, {
    headers,
    data: {
      legs: partidos.map((p, i) => ({
        event_id: p.event_id,
        market_key: "football.fouls",
        period: "full",
        line: 9.5,
        selection: "over",
        odds: cuotas[i] ?? 1.9,
      })),
    },
  });
  expect(analysis.ok(), await analysis.text()).toBeTruthy();
  const { id: analysisId } = (await analysis.json()) as { id: string };
  const res = await request.post(`${API_URL}/sports/parlays`, {
    headers,
    data: { analysis_id: analysisId, stake_cents: opts.stake_cents ?? 500_000, simulated: opts.simulated },
  });
  expect(res.ok(), await res.text()).toBeTruthy();
  return ((await res.json()) as { id: string }).id;
}
