# Historial automático de deportes: plan

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans. Pasos con casillas.

**Goal:** la ingesta carga sola, por partes y con tope, el historial de las ligas encendidas.

**Architecture:** el cliente de api-sports cuenta consultas y corta con `SportsBudgetExceeded`. `core/sports_history.py` recorre la lista de cada liga, salta lo guardado y anota el avance en `sports_history_loads` y el gasto en `sports_api_usage`. El script manual usa el mismo código sin tope diario.

**Tech Stack:** FastAPI, SQLAlchemy, Alembic, httpx, Next.js, Playwright.

**Spec:** `docs/superpowers/specs/2026-12-14-deportes-historial-automatico-design.md`

## Global Constraints

- Topes: 3.000 por API y día UTC (`SPORTS_HISTORY_DAILY_REQUESTS`), reserva 2.500, 150 por corrida y API. Ventana 730 días, hasta ayer.
- Migraciones solo contra `sebasanalisis_migtest`. Tests: Postgres en 5434.
- Cambio de schema: `npm run gen:types` en el mismo commit. `ApiModel`, no `BaseModel`.
- La llave nunca en un log, una URL ni un mensaje.

## Review Focus

- Se cae el proveedor a mitad de una liga: lo guardado queda y se sigue después.
- Un partido que siempre falla: no frena a la liga para siempre.
- El plan vence y quedan 100 consultas al día: la carga no gasta ninguna más.
- Se apaga y se enciende una liga meses después: se llena el hueco.
- Un fallo del historial: la ingesta normal ya terminó y no se pierde.

### Task 1: estados sin distinguir mayúsculas
**Files:** `app/sports_data/apisports_{football,basketball}.py`, sus tests.
- [ ] Tests: `"Canc"` → `cancelled` en calendario y `"ft"` → `finished` con estadísticas en `result`. Fallan; `short_status(value) -> str` en `apisports_client.py`; pasan; commit.

### Task 2: presupuesto en el cliente
**Files:** `app/sports_data/{base,apisports_client}.py`, `tests/sports_data/test_apisports_client.py`.
**Produces:** `SportsBudgetExceeded(SportsProviderError)` con `reason: "limit"|"reserve"|"day"`; `ApiSportsClient.requests_made: int`, `.day_remaining: int | None`, `.api: str`, `.limited(max_requests: int | None, reserve: int)` (context manager).
- [ ] Tests: corta al llegar al máximo (los reintentos cuentan), corta con `remaining <= reserve`, sin límite fuera del bloque, agotado el día → `reason == "day"`. Implementar; commit.

### Task 3: lista y partido del historial en los proveedores
**Files:** `base.py`, `apisports_{football,basketball,nba}.py`, `fake.py`, tests.
**Produces:** `HistoryGame(data: EventData, pending: Any)`; `history_listing(league, start, end) -> list[HistoryGame]`; `history_event(game) -> EventData`; `season_box_scores(season, games: Sequence[tuple[datetime, str, str]] | None = None)`. Sale `history` de los dos de api-sports (queda en Cito).
- [ ] Tests: la lista cuesta una consulta por liga y una por temporada; una temporada sin cobertura no tiene `pending`; con `games`, solo se piden los equipos de esos partidos. Implementar; commit.

### Task 4: tablas
**Files:** `app/models/sports.py`, migración `sports_historial_automatico`, `config.py`, `.env.example`.
**Produces:** `SportsHistoryLoad(sport, provider, provider_ref, loaded, total, completed_at, paused_at, retry_after, failed_passes)`, `SportsApiUsage(api, day, requests)`, `settings.sports_history_daily_requests`.
- [ ] `alembic upgrade head`, `check`, `downgrade -1`, `upgrade head` en `sebasanalisis_migtest`; commit.

### Task 5: cargador
**Files:** `app/core/sports_history.py`, `app/core/sports_players.py`, `tests/api/test_sports_history_auto.py`.
**Produces:** `load_pending_history(db, provider, sport, now, daily_limit, players=None) -> HistoryReport`; `load_leagues(db, provider, sport, days, now, players=None) -> HistoryReport` (manual); `reset_history(db, comp)`; `history_state(load, now)`; `missing_players(...)`, `load_player_history(db, players, events, now)`.
- [ ] Tests con el adaptador real sobre transporte simulado: por partes sin repetir; completo no vuelve a pedir; tope diario, reserva y día siguiente; partido ya guardado; fallos; reencendido; NBA con la copa. Implementar; commit.

### Task 6: los dos scripts
**Files:** `scripts/run_sports_ingest.py`, `scripts/load_sports_history.py`, tests.
- [ ] Tests: la ingesta corre todos los deportes antes del historial y un fallo de este no la tumba. Implementar; commit.

### Task 7: admin
**Files:** `schemas/admin_sports.py`, `api/v1/admin_sports.py`, `app/admin/deportes/page.tsx`, `lib/types/sports.ts`, e2e.
**Produces:** `AdminSportsHistory(status: "loading"|"complete"|"paused", loaded: int, total: int | None)` en `AdminSportsCompetition.history` (null en el tenis y en una liga apagada).
- [ ] Tests de API y Playwright; `npm run gen:types`; commit.

### Task 8: documentación, suite completa, revisión de la rama
- [ ] DESPLIEGUE, HOJA_DE_RUTA, CLAUDE.md. Suite completa. Revisor nuevo (opus). Correcciones con test. Push.
