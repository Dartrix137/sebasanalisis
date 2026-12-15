# Diseño general de deportes: plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Objetivo:** el inicio muestra también las apuestas deportivas. Deportes
tiene un ícono propio. El menú de `/deportes` tiene jerarquía. "Mis
estadísticas" muestra tres cifras, un gráfico y el detalle plegado.

**Arquitectura:** solo frontend (Next.js + Tailwind). Los datos salen de los
endpoints que ya existen: `sportsApi.bankroll`, `sportsApi.bets`,
`sportsApi.stats` y `gamesApi.list`. No hay backend nuevo, ni schema, ni
gen:types. El gráfico es un SVG propio. Los tests son de Playwright (el
frontend no tiene runner de unidades y no se agrega uno).

**Stack:** Next.js 16, React 19, TypeScript, Tailwind 3, Playwright 1.63.

**Spec:** `docs/superpowers/specs/2026-12-15-deportes-diseno-general-design.md`

## Restricciones globales

- Sin dependencias nuevas en `package.json`.
- Sin cambios en `backend/`, en `frontend/lib/api/openapi.json` ni en `schema.d.ts`.
- Un cliente no pide datos de deportes mientras el juego no sea jugable para
  él (activo con acceso, o administrador).
- Las ganadas van siempre junto a "esperables por las cuotas".
- Copy no predictivo: se revisa con la skill `terminologia-no-predictiva`.
  Nada de "picks", "fijas" ni "tipster". En el texto de deportes "pronóstico"
  se permite, pero aquí no hace falta.
- Se conservan los `data-testid` `total-apuestas`, `historial`, `juego-<slug>`
  y `tarjeta-analisis`.
- Antes de cada commit: `npm run lint` y `npm run typecheck` en `frontend/`.
- Playwright corre con el Postgres de Docker (puerto 5434):
  `cd frontend && npx playwright test e2e/<archivo> --project=chromium`.

## Puntos de revisión

1. **Cuenta sin capital configurado** (`bankroll.settings === null`): el menú
   dice "Sin capital configurado" y el inicio no rompe. Lo prueba la tarea 1.
2. **La API de deportes responde un error** (403 de un cliente, o una caída):
   el inicio sigue y simplemente no muestra la sección de deportes. Lo prueba
   la tarea 3 (cliente con el juego "Próximamente").
3. **Un solo punto de saldo, o ninguno**: no se dibuja el gráfico (un punto
   no es una línea). Lo prueba la tarea 2.
4. **Saldo plano** (todos los puntos iguales): la escala no divide por cero y
   la línea sale horizontal. Se pide en el paso del gráfico. Si no se prueba
   en e2e, se revisa en la verificación manual de la tarea 2.
5. **Un filtro del historial que queda vacío**: dice "No hay apuestas con ese
   estado." y no deja una lista vacía muda. Lo prueba la tarea 2.

---

### Tarea 1: Ícono de deportes y menú de `/deportes`

**Archivos:**
- Modificar: `frontend/components/GameIcon.tsx` (solo la entrada `deportes`)
- Crear: `frontend/components/deportes/SportsMenuIcon.tsx`
- Modificar: `frontend/app/deportes/page.tsx`
- Modificar: `frontend/e2e/helpers.ts` (dos ayudantes nuevos)
- Test: `frontend/e2e/deportes.spec.ts`

**Interfaces:**
- Produce `sportsCapital(request: APIRequestContext, headers: { Authorization: string }): Promise<void>`
  en `e2e/helpers.ts`: un `PUT /sports/bankroll` con
  `{currency: "COP", initial_cents: 10_000_000, stake_mode: "fixed", stake_value: 500_000}`.
- Produce `sportsBet(request, headers, partido: SportsFixture, opts: { simulated: boolean; status?: "won" | "lost" }): Promise<string>`
  en `e2e/helpers.ts`: un `POST /sports/bets` con
  `{event_id: partido.event_id, market_key: "football.corners", period: "full", line: 9.5, selection: "over", odds: 1.9, stake_cents: 500_000, simulated}`.
  Con `status`, después hace un `PATCH /sports/bets/{id}` con `{status, reason: "Resultado de prueba (e2e)"}`
  (la corrección la liquida). Devuelve el id.
- Produce `SportsMenuIcon({ name, className }: { name: "dia" | "partido" | "mi-apuesta" | "capital" | "estadisticas"; className?: string })`,
  con el mismo `<svg>` base que `GameIcon` (viewBox 24, trazo 1.6, `currentColor`, `aria-hidden`).

- [ ] **Paso 1: Escribir los tests que fallan.** En `deportes.spec.ts`, el test
  "el menú de deportes lleva a las cinco opciones" sigue tal cual. Se agregan
  dos:

```ts
test("el menú separa las modalidades y muestra el saldo y las pendientes", async ({ page, request }) => {
  const partido = sportsFixture("favorable");
  const headers = await entrar(page, request);
  await page.goto("/deportes");
  await expect(page.getByTestId("dato-capital")).toHaveText("Sin capital configurado");

  await sportsCapital(request, headers);
  await sportsBet(request, headers, partido, { simulated: false });
  await page.reload();
  const modalidades = page.getByRole("region", { name: "Modalidades" });
  for (const o of ["Recomendaciones del día", "Analizar un partido", "Analizar mi apuesta"]) {
    await expect(modalidades.getByRole("link", { name: new RegExp(o) })).toBeVisible();
  }
  await expect(modalidades.getByRole("link", { name: /Gestión de capital/ })).toHaveCount(0);
  await expect(page.getByTestId("dato-capital")).toContainText("Saldo");
  await expect(page.getByTestId("dato-estadisticas")).toHaveText("1 apuesta pendiente");
});
```

- [ ] **Paso 2: Correrlo y ver que falla.** Hay que ver un fallo en
  `dato-capital` (no existe todavía), no un error de importación de los ayudantes.
- [ ] **Paso 3: Implementar.**
  - `GameIcon`, entrada `deportes`: una cancha vista desde arriba. Es un
    rectángulo horizontal redondeado (`x=3 y=5.5 w=18 h=13 rx=2`), la línea
    central vertical y un círculo central de r≈2.5. No se toca ningún otro ícono.
  - `SportsMenuIcon`: un ícono por opción. Son trazos simples y quien construye
    los elige (por ejemplo, calendario para el día, cancha con lupa para el
    partido, boleto para mi apuesta, billetera para capital, barras para
    estadísticas).
  - `app/deportes/page.tsx`:
    - Arriba va un `<section aria-label="Modalidades">` con las tres
      modalidades en tarjetas grandes: ícono de 40 px en dorado, título
      `font-display` y una línea de texto. Se acortan los textos actuales a una
      frase. En `lg` van en 3 columnas y en el celular en una.
    - Debajo va un `<section>` con el título visible "Tu cuenta" y las dos
      tarjetas pequeñas (Gestión de capital y Mis estadísticas), en 2 columnas.
      Cada una lleva su ícono, el título y un dato:
      - `data-testid="dato-capital"`: "Saldo {formatMoney(real.balance_cents, settings.currency)}",
        o "Sin capital configurado" si `settings` es null.
      - `data-testid="dato-estadisticas"`: "{n} apuesta pendiente" o "{n}
        apuestas pendientes", contando las apuestas reales con estado
        `pending`. Si no hay ninguna: "Sin apuestas pendientes".
    - Los datos se piden con `withToken` a `sportsApi.bankroll` y
      `sportsApi.bets(t, false)`. Si fallan, la tarjeta sale sin dato y el menú
      no muestra error. Mientras cargan, tampoco hay dato.
- [ ] **Paso 4: Correr `npx playwright test e2e/deportes.spec.ts --project=chromium -g "menú"`**:
  pasan los dos tests del menú.
- [ ] **Paso 5: lint, typecheck y commit** (`git add -- <archivos>` y luego
  `git commit -- <archivos>`), con un mensaje en español sin tildes, como los
  anteriores.

### Tarea 2: "Mis estadísticas" más simple

**Archivos:**
- Crear: `frontend/components/deportes/BalanceChart.tsx`
- Modificar: `frontend/app/deportes/estadisticas/page.tsx`
- Test: `frontend/e2e/deportes.spec.ts`

**Interfaces:**
- Consume `sportsBet` y `sportsCapital` de la tarea 1.
- Produce `BalanceChart({ points, initialCents, currency }: { points: SportsBalancePoint[]; initialCents: number | null; currency: string }): JSX.Element | null`.
  Devuelve `null` con menos de 2 puntos.

- [ ] **Paso 1: Escribir los tests que fallan.**
  - En el test existente "registrar una apuesta simulada…", después de
    `total-apuestas`, se agrega:
    `await expect(page.getByTestId("grafico-saldo")).toHaveCount(0);`
    (con una sola apuesta pendiente no hay línea).
  - Un test nuevo:

```ts
test("estadísticas: tres cifras, gráfico, detalle plegado y filtro", async ({ page, request }) => {
  const partido = sportsFixture("favorable");
  const headers = await entrar(page, request);
  await sportsCapital(request, headers);
  await sportsBet(request, headers, partido, { simulated: false, status: "won" });
  await sportsBet(request, headers, partido, { simulated: false, status: "lost" });
  await sportsBet(request, headers, partido, { simulated: false });

  await page.goto("/deportes/estadisticas");
  await expect(page.getByTestId("total-apuestas")).toHaveText("3");
  await expect(page.getByTestId("resumen-neto")).toBeVisible();
  await expect(page.getByTestId("resumen-rendimiento")).toBeVisible();
  await expect(page.getByTestId("resumen-ganadas")).toContainText("1");
  await expect(page.getByTestId("resumen-ganadas")).toContainText("esperables por las cuotas");
  await expect(page.getByTestId("grafico-saldo")).toBeVisible();

  const porMercado = page.getByTestId("por-mercado");
  await expect(porMercado).not.toHaveAttribute("open", "");
  await porMercado.getByText("Por deporte y mercado").click();
  await expect(porMercado.getByRole("cell", { name: /Córners/ })).toBeVisible();

  const historial = page.getByTestId("historial");
  await page.getByRole("button", { name: "Ganadas" }).click();
  await expect(historial.getByText("Ganada", { exact: true })).toHaveCount(1);
  await expect(historial.getByText("Perdida", { exact: true })).toHaveCount(0);
  await page.getByRole("button", { name: "Devueltas" }).click();
  await expect(page.getByText("No hay apuestas con ese estado.")).toBeVisible();
});
```

- [ ] **Paso 2: Correrlos y ver que fallan**: falla en `resumen-neto` o en
  `grafico-saldo`.
- [ ] **Paso 3: Implementar `BalanceChart`.** Leer antes la skill `dataviz`.
  - Una línea del saldo en el orden de `points`, con el capital inicial como
    línea de referencia punteada y etiquetada, y el último saldo rotulado al
    final de la línea.
  - En el eje del dinero, solo el mínimo y el máximo, con `formatMoney`.
  - `viewBox` fijo con ancho al 100 %, `data-testid="grafico-saldo"`,
    `role="img"` y `aria-label` "Evolución del saldo: de {primero} a {último}".
  - Si el máximo y el mínimo son iguales, la escala usa un rango de ±1 % del
    valor (o ±1 si es 0), para que no divida por cero.
  - Colores del sistema: línea en dorado y referencia en `muted`.
- [ ] **Paso 4: Implementar la página.**
  - **Resumen** (una `Card`): tres casillas grandes.
    - `resumen-neto`: resultado neto con signo, en verde si es positivo y en
      rojo si es negativo.
    - `resumen-rendimiento`: el ROI con `formatPercent`, o "—".
    - `resumen-ganadas`: "{won} ganadas", y debajo, en pequeño, "{x}
      esperables por las cuotas" (con 1 decimal, `es-CO`).
    - Debajo, una línea en `muted`: "<span data-testid="total-apuestas">{bets}</span>
      apuestas · {void} devueltas · {pending} pendientes", y la línea del
      capital inicial y el saldo que ya existe.
  - **Gráfico** (una `Card` "Evolución del saldo") con `BalanceChart`. La card
    no sale si el componente devuelve null (calcularlo con `points.length >= 2`).
  - **Por mercado**: `<details data-testid="por-mercado">`, cerrado, con el
    summary "Por deporte y mercado". Adentro va una `<table>` con estas
    columnas: Mercado ("Fútbol · Córners"), Apuestas, Ganadas (con las
    esperables entre paréntesis), Neto y Rendimiento. En el celular, con
    scroll horizontal.
  - **Historial**: un `SportTabs` con la etiqueta "Filtrar historial" y las
    opciones Todas, Pendientes, Ganadas, Perdidas y Devueltas. Muestra 10
    filas y luego un botón "Ver más ({restantes})". Si el filtro queda vacío,
    dice "No hay apuestas con ese estado.". `BetRow` y la corrección no cambian.
  - Se borran `Totales` y `Dato`, que quedan sin uso. Se mantienen las
    pestañas Reales y Simuladas y el `TIME_NOTE`.
- [ ] **Paso 5: Correr `npx playwright test e2e/deportes.spec.ts --project=chromium -g "estadísticas"`**:
  pasan los dos.
- [ ] **Paso 6: Verificación manual del gráfico.** Con la skill `run`, abrir
  `/deportes/estadisticas` con el caso del test y mirar la captura. Se
  comprueba que la línea, la referencia y los rótulos se leen en el celular
  (390 px) y en escritorio.
- [ ] **Paso 7: lint, typecheck y commit.**

### Tarea 3: El inicio con las apuestas deportivas

**Archivos:**
- Modificar: `frontend/components/GameMenu.tsx` (exportar la regla de jugable)
- Crear: `frontend/components/deportes/SportsSummary.tsx`
- Modificar: `frontend/lib/sports.ts` (dos funciones puras)
- Modificar: `frontend/app/dashboard/page.tsx`
- Test: `frontend/e2e/deportes.spec.ts`, `frontend/e2e/multijuego.spec.ts`

**Interfaces:**
- Consume `sportsBet` y `sportsCapital` de la tarea 1.
- Produce `gamePlayable(game: GameMenuItem, isAdmin: boolean): boolean` en
  `components/GameMenu.tsx`. Es la regla de `jugable` que hoy está dentro de
  `GameCard`, que pasa a usarla.
- Produce `recentProfitCents(bets: SportsBetItem[], now: number, days = 7): number`
  en `lib/sports.ts`: la suma de `profit_cents` de las apuestas con
  `settled_at` dentro de los últimos `days` días.
- Produce `latestBetAt(bets: SportsBetItem[]): string | null` en
  `lib/sports.ts`: el `created_at` más reciente.
- Produce `SportsSummary({ bets, bankroll, hero }: { bets: SportsBetItem[]; bankroll: SportsBankrollResponse | null; hero: boolean })`,
  con `data-testid="resumen-deportes"`.

- [ ] **Paso 1: Escribir los tests que fallan.**
  - En `deportes.spec.ts`:

```ts
test("el inicio muestra las apuestas deportivas arriba si son lo último", async ({ page, request }) => {
  const partido = sportsFixture("favorable");
  const headers = await entrar(page, request);
  await expect(page.getByTestId("resumen-deportes")).toHaveCount(0);

  await sportsCapital(request, headers);
  await sportsBet(request, headers, partido, { simulated: false });
  await page.reload();
  const resumen = page.getByTestId("resumen-deportes");
  await expect(resumen.getByRole("heading", { name: "Tus apuestas deportivas" })).toBeVisible();
  await expect(resumen).toContainText("1 pendiente");
  await expect(resumen).toContainText("Últimos 7 días");
  // Sin mesa abierta, va antes del menú de juegos.
  const antes = await resumen.evaluate((el) => {
    const menu = document.getElementById("juegos")!;
    return Boolean(el.compareDocumentPosition(menu) & Node.DOCUMENT_POSITION_FOLLOWING);
  });
  expect(antes).toBe(true);
  await resumen.getByRole("link", { name: "Ir a deportes" }).click();
  await expect(page).toHaveURL(/\/deportes$/);
});
```

  - En `multijuego.spec.ts`, en "deportes se anuncia como próximamente y un
    cliente no entra", antes de `page.goto("/juegos/deportes")`, se agrega:
    `await expect(page.getByTestId("resumen-deportes")).toHaveCount(0);` y
    `await expect(page.getByRole("alert")).toHaveCount(0);`. Antes hay que
    comprobar que `ErrorBox` lleva `role="alert"`; si no, se usa su texto.
  - Se buscan con grep en `frontend/e2e` las menciones a "Mesas cerradas" y se
    cambian a "Mesas de ruleta cerradas".
- [ ] **Paso 2: Correrlos y ver que fallan**: el de deportes falla en
  `resumen-deportes`. El de multijuego puede pasar ya: es un test de no
  regresión, y se deja anotado.
- [ ] **Paso 3: Implementar.**
  - `GameMenu.tsx`: extraer `gamePlayable` (misma lógica, sin cambiar el
    comportamiento) y usarla en `GameCard`.
  - `SportsSummary`: el título "Tus apuestas deportivas" (h2) y tres cifras:
    - pendientes ("{n} pendiente" o "{n} pendientes");
    - el saldo real (si no hay capital, "Sin capital configurado");
    - "Últimos 7 días", con `recentProfitCents` con signo y color.
    - Al final, el enlace "Ir a deportes" a `/deportes`.
    - Con `hero`, usa el estilo de `OpenTableHero` (card con el filo dorado a
      la izquierda). Sin `hero`, va como sección normal con `SectionTitle`.
    - Sale solo si hay al menos una apuesta real (`bets.length > 0`).
  - `dashboard/page.tsx`:
    - En `load`, después de `gamesApi.list`: si hay un juego con
      `module === "sports"` y `gamePlayable(juego, user.role === "admin")`, se
      piden a la vez `sportsApi.bets(t, false)` y `sportsApi.bankroll(t)`, cada
      uno con `.catch(() => null)`. Un error de deportes nunca llega a `setError`.
    - Arriba de todo, decide la que sea más reciente entre
      `latestBetAt(bets)` y `principal.started_at`. Si gana deportes, o no hay
      mesa abierta, `SportsSummary hero` va antes de `OpenTableHero`. Si gana
      la mesa, `SportsSummary` (sin hero) va después de "Mesas de ruleta
      cerradas".
    - El subtítulo bajo el saludo, cuando no hay mesa abierta pero hay
      apuestas, dice "Revisa tus apuestas deportivas o abre una mesa.".
    - "Mesas cerradas" pasa a "Mesas de ruleta cerradas". El aviso de
      independencia de los giros se queda solo dentro de esa sección, como hoy.
- [ ] **Paso 4: Correr
  `npx playwright test e2e/deportes.spec.ts e2e/multijuego.spec.ts e2e/diseno.spec.ts --project=chromium`**:
  todo pasa (`diseno.spec.ts` revisa el inicio).
- [ ] **Paso 5: lint, typecheck y commit.**

### Tarea 4: Cierre

- [ ] **Paso 1: Suite completa de Playwright**:
  `cd frontend && npx playwright test`. Todo verde, y si algo falla se copia
  la salida tal cual.
- [ ] **Paso 2: Revisión del copy nuevo** con la skill `terminologia-no-predictiva`
  (menú, inicio y estadísticas).
- [ ] **Paso 3: `docs/HOJA_DE_RUTA.md`**: una línea en la sección de la Fase 6
  sobre el diseño general (inicio, ícono, menú y estadísticas). Commit.
- [ ] **Paso 4: Push** por HTTPS de la rama `deportes-diseno-general` a
  `https://github.com/Dartrix137/sebasanalisis.git`. El PR lo abre el usuario.
