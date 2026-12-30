# Deportes: revisión final del cliente — plan de construcción

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Dejar el módulo de deportes como lo pide la revisión final del cliente, para abrirlo el 15 de enero de 2027.

**Architecture:** Casi todo es presentación en `frontend/components/deportes/` sobre la API que ya existe. El servidor suma datos que hoy no manda (estado real de las cuotas, casas, partidos usados, medición, catálogo de ligas, torneo) y no cambia ni el modelo ni los umbrales. Un PR por bloque; el usuario los abre y los mezcla.

**Tech Stack:** FastAPI, SQLAlchemy, Alembic, Pydantic v2, pytest; Next.js, TypeScript, Tailwind, Playwright.

**Spec:** `docs/superpowers/specs/2026-12-30-deportes-revision-final-design.md`

**Ejecución:** directa, en la sesión (el usuario pidió empezar al aprobar el diseño, 2026-12-30).

## Global Constraints

- No cambian modelos, umbrales, niveles, orden de las opciones ni la cuota máxima de 2,50.
- "No asegura", nunca "no garantiza". Nunca "pick", "fija", "va a salir" ni "segura".
- La estimación y la probabilidad de la cuota van siempre juntas en "Ver análisis detallado".
- Un mercado sin backtest superado nunca se presenta como validado.
- El color nunca va sin su texto. Todo se comprueba a 390 px y en escritorio.
- El juego sigue `coming_soon`; lo activa el usuario.
- Todo cambio de schema o de docstring de endpoint: `npm run gen:types` en el mismo commit.
- Las migraciones se prueban en una base desechable, nunca en la local de desarrollo.
- Suite completa del backend, `ruff`, `mypy`, `tsc`, `lint` y Playwright antes de cerrar cada bloque.

## Review Focus

1. Cuenta con dirección ya guardada: se usa la suya, nunca la genérica (Tarea 1).
2. Cuotas vencidas con el proveedor caído: no puede decir "Actualizando" (Tarea 2).
3. Línea de cuarto en "¿Por qué se recomienda?": hoy el endpoint rechaza dos decimales y la sección desaparece (Tarea 4).
4. Partido con mercados evaluados y ninguna opción en el rango de cuota: los bloques lo dicen, no quedan vacíos (Tarea 7).
5. Torneo de tenis con partidos viejos sin nombre guardado: sale ATP o WTA, nunca un espacio vacío (Tarea 8).

---

### Tarea 1: facturar sin pedir la dirección (rama `facturacion-sin-direccion`)

Decidido por el usuario el 2026-12-30: con `INVOICE_ISSUER=none` no se piden dirección, departamento ni ciudad; la factura lleva la primera ciudad de la lista del país y una dirección genérica. Al encender la emisión se vuelven a pedir.

**Files:** `backend/app/billing/billing_profile.py`, `backend/app/billing/places.py`, `backend/app/core/billing_profiles.py`, `backend/app/core/invoices.py`, `backend/app/core/subscriptions.py`, `backend/app/schemas/billing.py`, `backend/app/api/v1/billing.py`, `frontend/app/planes/pagar/page.tsx`, `frontend/app/cuenta/page.tsx`, `frontend/components/billing/BillingProfileForm.tsx`, `frontend/components/admin/CustomerData.tsx`. Pruebas: `tests/billing/test_billing_profile.py`, `tests/api/test_facturacion_sin_direccion.py`, `e2e/billing-profile.spec.ts`.

**Interfaces — Produces:**
- `places.first_city(country_code: str) -> City | None`: la primera de `cities_of`.
- `billing_profile.GENERIC_ADDRESS = "Dirección no suministrada"`: dice la verdad en la factura.
- `billing_profiles.address_required() -> bool`: `invoice_issuer != "none"`.
- `billing_profiles.can_pay(db, user_id) -> bool`: con la emisión apagada basta la identidad.
- `BillingAvailabilityResponse.address_required: bool`.

- [ ] Pruebas: Colombia → `El Encanto (Amazonas)`; sin dirección y con la emisión apagada se abre el pago y la factura `pending` lleva la genérica; con dirección propia lleva la propia; con la emisión encendida, 409 `billing_profile_required`; la genérica **no** se guarda en `billing_profiles`; una renovación automática también la lleva.
- [ ] Verlas fallar. Implementar. Verlas pasar.
- [ ] Pantallas: el pago muestra nombre y documento, sin formulario; "Mi cuenta" pide solo la identidad (`PUT /billing/profile/identity`); el admin ve la ciudad y la dirección que irían en la factura, marcadas "(genérica)".
- [ ] `gen:types`, suite, documentación (§3.17 y `CLAUDE.md`), commit.

### Tarea 2: estados de las cuotas (bloque 1)

**Files:** `backend/app/core/sports_analysis.py`, `backend/app/core/sports_sync.py`, `backend/app/api/v1/sports.py`, `backend/app/schemas/sports.py`, `frontend/lib/sports.ts`, `EventPicker.tsx`, `app/deportes/partido/page.tsx`. Prueba: `tests/api/test_sports_estado_cuotas.py`.

**Interfaces — Produces:**
- `sports_sync.odds_failing(db, provider: str, sport: str) -> bool`: `failing_since` no es null en el paso `odds`.
- `OddsState = Literal["pending", "updating", "unavailable"]` y `sports_analysis.odds_state(status: DataStatus, checked_at: datetime | None, failing: bool) -> OddsState | None`: `pending_odds` sin consulta → `pending`; `pending_odds` con consulta → `unavailable`; `stale_odds` → `unavailable` si falla, si no `updating`; lo demás, `None`.
- `odds_state: OddsState | None` en `SportsEventListItem` y `SportsAnalysisResponse`.
- `ODDS_STATE_LABELS` en `lib/sports.ts`: "Pendiente de cuotas", "Actualizando cuotas", "Cuotas no disponibles".

- [ ] Pruebas de los cuatro casos en la función y en las dos respuestas de la API; ver fallar, implementar, ver pasar.
- [ ] Pantallas: la lista y la tarjeta usan `ODDS_STATE_LABELS`. "Pendiente de análisis" queda solo para `pending_stats`.
- [ ] e2e de cuotas vencidas y sin cuotas actualizados; `gen:types`; commit.

### Tarea 3: partidos de hoy con cuotas vencidas, en el admin

**Files:** `backend/app/core/sports_status.py`, su schema y router de admin, `frontend/app/admin/deportes/`. Prueba: `tests/api/test_admin_sports_status.py`.

**Interfaces — Produces:** `sports_status.stale_today(db, now) -> dict[str, tuple[int, int]]`: por deporte, (con cuotas vencidas, por jugar hoy con cuotas).

- [ ] Prueba: tres partidos de hoy, dos vencidos → `{"football": (2, 3)}`; uno de mañana no cuenta. Implementar, mostrar, commit.

### Tarea 4: lo que la tarjeta necesita del servidor

**Files:** `backend/app/engine/sports/markets.py`, `backend/app/engine/sports/fitting.py`, `backend/app/core/sports_analysis.py`, `sports_daily.py`, `sports_live.py`, `backend/app/api/v1/sports.py`, `backend/app/schemas/sports.py`. Pruebas: `tests/engine/sports/test_measurement.py`, `tests/api/test_sports_evaluacion_detalle.py`.

**Interfaces — Produces:** en `SportsEvaluationItem`:
- `bookmakers: int | None`: las casas promediadas; null con la cuota del usuario. En la del día se guarda en `review_json["bookmakers"]`.
- `history_matches: int | None`: partidos anteriores con los que se ajustó el modelo. También en `review_json`.
- `measurement: Literal["not_beating_market", "unmeasured"]`, de `markets.MEASUREMENT: dict[str, Measurement]`. No superan: `football.result`, `football.handicap`. Los demás: sin medir.
- `GET /sports/events/{id}/facts` acepta `line` con dos decimales.

- [ ] Pruebas: todo mercado de `CATALOG` está en `MEASUREMENT`; dos casas → `bookmakers == 2`; cuota del usuario → null; una fila del día de antes del cambio → null, sin error; `facts` con `line=-0.75` responde 200. Ver fallar, implementar, ver pasar, `gen:types`, commit.

### Tarea 5: la tarjeta única (bloque 2)

**Files:** `AnalysisCard.tsx`, `Level.tsx`, `OptionFacts.tsx`, `BetForm.tsx`, `frontend/lib/sports.ts`, `tailwind.config.ts`, `app/deportes/{dia,partido,mi-apuesta}/page.tsx`. Prueba: `e2e/deportes.spec.ts`.

**Interfaces — Produces:** `OptionBody({ event, evaluation, oddsSource, oddsCapturedAt, recommended, stop, live })`: todo lo que va debajo del encabezado del partido; lo reutilizan los bloques de la Tarea 7. `LEVEL_LABELS` = "Valor estadístico alto / medio / bajo".

- [ ] Actualizar los e2e a los textos exactos del diseño (títulos, líneas, "Probabilidad estimada", "Cuota promedio", "Tu cuota · Ingresada por ti", "¿Por qué se recomienda?", "Estadísticas relevantes") y verlos fallar.
- [ ] Implementar. Amarillo de nivel medio `#f5d020`, texto oscuro; "Apostar:" en `text-gold`, opción en blanco; botón "Registrar apuesta" dorado y a todo el ancho.
- [ ] Capturas a 390 px y 1280 px, revisadas a ojo. Commit.

### Tarea 6: la combinada con la misma tarjeta

**Files:** `ParlayCard.tsx`, `lib/sports.ts`. Prueba: e2e de combinadas.

- [ ] Nivel y cifras del conjunto primero; cada selección plegada, con `OptionBody`; "Tu combinada:". Conserva la advertencia del margen y el nombre de las selecciones bajas. e2e, commit.

### Tarea 7: un bloque por mercado (bloque 3)

**Files:** crear `frontend/components/deportes/MarketBlocks.tsx` y `frontend/lib/sports-blocks.ts`; retirar `ReviewedOptions.tsx`. Prueba: e2e.

**Interfaces — Produces:** `marketBlocks(analysis, filter): Block[]`, con `Block = { key; icon; label; options: SportsEvaluationItem[] }`; `missingBlocks(analysis): { label: string; reason: string }[]`.

- [ ] Pruebas: abrir uno cierra el anterior; dos opciones, y la tercera solo si se recomienda; una por línea; sin la principal; aviso si el rango no deja ninguna; "Mercados sin cuotas en este partido" al final. Implementar, commit.

### Tarea 8: catálogo de ligas y torneo del tenis (bloque 4, servidor)

**Files:** migración `sports_events.tournament` (`String(120)`, null), `sports_data/cito_tennis.py`, `sports_data/base.py`, `core/sports_ingest.py`, `api/v1/sports.py`, `schemas/sports.py`. Prueba: `tests/api/test_sports_competitions.py`, `tests/sports_data/test_cito_tennis.py`.

**Interfaces — Produces:**
- `GET /sports/competitions?sport=` → `[{ id, name, country, image, upcoming: int, next_at: datetime | null }]`, todas las encendidas; en el tenis, además, `tournaments: string[]`.
- `GET /sports/events` acepta `all_days: bool` y `tournament: str`; tope de 200 filas.
- `SportsEventItem.tournament: str | None`.

- [ ] Pruebas: una liga sin partidos sale con `upcoming = 0` y su `next_at`; una apagada no sale; un partido viejo sin torneo no rompe nada. Migración arriba y abajo en base desechable. Commit.

### Tarea 9: buscador y formulario (bloque 4, pantalla)

**Files:** `EventPicker.tsx`, `LegFields.tsx`, `ParlayBuilder.tsx`, `lib/sports.ts`, páginas de `partido` y `mi-apuesta`. Prueba: e2e.

- [ ] Coincidencias pegadas al texto; liga del catálogo; "Todos los días"; "Torneo"; "No hay partidos de … ese día. El próximo es el …"; etiquetas nuevas; selección completa resumida con "Editar" y "Quitar"; la pantalla baja a la tarjeta al evaluar. e2e, commit.

### Tarea 10: Mis estadísticas (bloque 5)

**Files:** `app/deportes/estadisticas/page.tsx`, crear `components/deportes/BetHistory.tsx`. Prueba: e2e.

- [ ] Conteos y efectividad primero; "Todas" por defecto; "Período de registro"; "Capital" plegado; historial con escudos, color y texto; filtros por estado, deporte y mercado, que se combinan. e2e, commit.

### Tarea 11: "Eliminar mesa" (bloque 6)

**Files:** migración `game_sessions.hidden_at`, `models/game_session.py`, `api/v1/sessions.py`, `schemas/sessions.py`, `TableLists.tsx`, `app/juegos/[slug]/page.tsx`. Prueba: `tests/api/test_eliminar_mesa.py`, `tests/api/test_seguridad.py`.

**Interfaces — Produces:** `POST /sessions/{session_id}/hide` → 204: si está abierta la cierra, y pone `hidden_at`. `GET /sessions` acepta `include_hidden: bool = false`; `/historial` lo pide en `true`.

- [ ] Pruebas: no sale en la lista y sí en el historial; conserva giros y apuestas; repetirlo no falla; otra cuenta recibe 404. Implementar, confirmación en pantalla, commit.

### Tarea 12: textos y títulos (bloque 6)

**Files:** `app/dashboard/page.tsx`, `SportsShell.tsx`, `lib/support.ts`, `lib/game-modules.ts`, `app/deportes/page.tsx`. Prueba: `e2e/inicio.spec.ts`, `e2e/acabado.spec.ts`.

- [ ] Aviso único en Inicio, dorados, soporte solo `@analista_spg`, frase de la ruleta. e2e, commit.

### Tarea 13: árbitro (bloque 7)

**Files:** `core/sports_facts.py`, `engine/sports/facts.py`, `schemas/sports.py`, `OptionFacts.tsx`. Prueba: `tests/engine/sports/test_facts.py`.

**Interfaces — Produces:** `SportsFactsResponse.referee: { name: str; games: int; average: float } | None`, solo en faltas y amarillas, con cinco partidos o más.

- [ ] Pruebas con 4 y con 5 partidos y sin árbitro; implementar; commit.

### Tarea 14: amarillas con línea de cuarto (bloque 7)

**Files:** `engine/sports/markets.py`, `engine/sports/settlement.py`, `lib/sports.ts`. Prueba: `tests/engine/sports/test_settlement.py`.

- [ ] `quarter_lines` en `football.yellow_cards`, solo con la cuota del usuario. Pruebas: más de 2,25 con 2 tarjetas → `half_lost`; más de 2,75 con 3 → `half_won`; con 4 → `won`; menos de 2,25 con 2 → `half_won`. Las cuotas de cuarto del proveedor en este mercado se siguen descartando. Revisión estadística antes de cerrar. Commit.

### Tarea 15: cierre

- [ ] Recorrido con una cuenta normal, `docs/deportes/`, guiones de los videos, `CLAUDE.md`, §8.5 y hoja de ruta.
