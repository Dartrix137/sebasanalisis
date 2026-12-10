# Deportes (Fase 6) — Plan de construcción hasta el 15 de enero de 2027

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Entregar el 15 de enero de 2027 el módulo de deportes completo en lo funcional: fútbol, baloncesto y tenis con datos reales del proveedor; los tres modos (recomendación del día, analizar un partido, analizar mi apuesta); gestión de capital; registro y estadísticas; panel administrativo; y un informe de backtest por mercado.

**Architecture:** Un módulo de juego nuevo, `sports`, que ya está reservado en `api/game_modules.py` y `lib/game-modules.ts`. Tiene cuatro capas con contratos fijos entre ellas:
1. **Motor puro** en `backend/app/engine/sports/`, sin DB ni red, con `mypy` estricto. Lo que ya existe se conserva: `odds.py`, `events.py`, `recommendation.py`, `backtest.py` y los modelos Dixon-Coles y Elo.
2. **Proveedores de datos** detrás de un `SportsDataProvider`, como `PaymentProvider`. Hay uno simulado para los tests y Playwright.
3. **Ingesta y liquidación** con jobs programados en Dokploy, sin cola, igual que `scripts/run_renewals.py`.
4. **API y pantallas**: `/sports` en el backend y `/deportes` en el frontend.

**Tech Stack:** FastAPI, SQLAlchemy 2, Alembic, PostgreSQL, Pydantic v2, numpy/scipy, pytest; Next.js + Tailwind; Playwright; `httpx` para los proveedores.

**Spec:**
- `docs/PLATAFORMA_COMPLETA.md` §8.4 y §8.5: reglas, criterio de "supera al mercado", criterio alterno y proveedores de tenis.
- `docs/Bot_deportivo_requerimientos_final.docx`: requerimientos del cliente.
- La respuesta al cliente del 2026-12-03 (Claude Docs, "Respuesta a las observaciones de la propuesta").

## Global Constraints

- Lenguaje: en código `recommendation`, nunca `prediction` ni `forecast`. En pantalla, "pronóstico" se permite solo en deportes y nunca con palabras de certeza. Prohibidos "picks", "fijas", "tipster", "seguro", "garantizado" y "ventaja sobre la casa" (§0 de `ARQUITECTURA_Y_ESTADISTICA.md`).
- **El backtest se informa tal cual y no decide la salida** (decisión del 2026-12-03). Un mercado que no superó al mercado nunca se presenta como validado ni con ventaja.
- **El motor responde "No apostar"** cuando ninguna opción llega a su umbral, en los tres modos.
- **Gestión de capital**: apuesta fija o proporcional, sin martingala, sin dos sectores, sin Kelly y sin subir el monto después de una pérdida. Con límite de pérdida y estado de parar (§8.4 n.º 7).
- **Umbral por defecto**: `min_edge = 0.05` sobre la cuota con margen. La cuota mínima es `(1 + min_edge) / p` (criterio alterno de §8.5).
- **Montos** en centavos (`*_cents`) con la moneda explícita. Las cuotas van en `Numeric(8, 3)`, nunca `float`, en la base.
- **Calendario, resultados y estadísticas** llegan solo del proveedor. La única cuota que escribe el usuario es la de "Analizar mi apuesta". Sin IA, OCR ni lectura de pantallazos.
- **Acceso**: todo router de deportes lleva `RequireAccess`, y las rutas con un juego llevan también `RequireGameAccess`. Una ruta nueva con un id de un recurso de la cuenta necesita su caso de acceso cruzado en `tests/api/test_seguridad.py`.
- **Admin**: toda acción que toque acceso o dinero escribe en `admin_audit_log` con `core/audit.record` y un motivo.
- **Tipos**: el cliente de la API se regenera con `npm run gen:types` en el mismo commit que el cambio del backend. Los schemas heredan de `ApiModel`.
- **Migraciones**: una por cambio lógico, con un downgrade que funcione, probadas sobre una base desechable (`sebasanalisis_migtest`), nunca sobre la local. Los backfills van aparte.
- **Datos personales nuevos** (registro de apuestas y capital): piden una versión nueva de la política de datos.
- **Secretos** solo por variable de entorno. Las llaves de los proveedores van en `.env.example` sin su valor.
- **Lectura de las API**: la de cada proveedor se lee de su documentación oficial vigente y se cita en su módulo, nunca de memoria.
- **Ramas**: una por hito, desde `main`; push por HTTPS. El PR lo mezcla el usuario, y al mezclar se despliega solo.

## Decisiones que necesito antes de empezar

| # | Decisión | Quién | Hace falta para | Fecha límite |
|---|---|---|---|---|
| D1 | Contratar api-sports para fútbol y baloncesto (API-Football, API-Basketball y API-NBA), y pasar las llaves y el acceso a su documentación (su sitio no deja leerla de forma automática) | Cliente y usuario | Tareas 4 y 5 | 10 dic |
| D2 | ~~Proveedor de tenis: TennisAPI.dev Pro, o esperar la cotización de Sportradar~~ **Decidido por el usuario el 2026-12-10: TennisAPI.dev (Cito), plan Pro**, aunque no sea fuente oficial; se compra más adelante. Ver §8.5, "Proveedores de tenis" | Usuario | Tarea 6 | ~~12 dic~~ |
| D3 | Ligas del lanzamiento: fútbol y baloncesto | Cliente | Tarea 4 | 12 dic |
| D4 | Si deportes entra en los planes vigentes o en uno aparte (`plan_games`) | Usuario y cliente | Tarea 12 | 5 ene |
| D5 | Texto de la línea fija de la tarjeta, y el nombre del modo 1. Propuestas: «Recomendación generada a partir del análisis estadístico de resultados anteriores. No es una predicción.» y «Recomendación del día»; el cliente lo llama «Mejor apuesta del día», que la regla de §8.5 no usa | Usuario | Tarea 11 | 22 dic |
| D6 | Bandas por defecto del nivel de la señal, según cuánto pasa `edge` del umbral. Propuesta: débil de 0,05 a 0,08, media de 0,08 a 0,12 y fuerte desde 0,12. Editables por mercado en el admin | Usuario | Tarea 3 | 15 dic |

## Review Focus

1. **Partido aplazado, suspendido o cancelado** después de recomendar o de registrar una apuesta: la recomendación y la apuesta se anulan (devolución), no se liquidan como perdidas. Test en la tarea 2 (liquidación) y la 8 (job). **En el tenis, un suspendido se sigue hasta el final** (decidido por el usuario el 2026-12-10): la ingesta lo vuelve a consultar, como mucho cada hora, y se liquida con el resultado; solo se devuelve si a los 7 días del inicio sigue suspendido (`core/sports_settlement.UNFINISHED_WAIT`). **En cualquier deporte, un partido que a los 7 días de su inicio sigue abierto** (el proveedor nunca dio el final) **se devuelve** (decidido por el usuario el 2026-12-10).
2. **Retiro en tenis** a mitad de partido: se anula, salvo que el mercado ya esté decidido (un set terminado en "ganador de set"). Regla fija y mostrada en la tarjeta. Test en la tarea 2.
3. **Línea entera** (handicap −3 o total de 22 juegos) que termina justo en la línea: devolución, no pérdida. Test en la tarea 2.
4. **Cuota que cambia** entre que se ve el análisis y se registra la apuesta: el registro guarda la cuota real que escribe el usuario, y si difiere de la analizada en más de 0,05, se vuelve a evaluar antes de guardar. Test en la tarea 9.
5. **Proveedor caído o con datos parciales** (sin faltas del primer tiempo, sin árbitro): el mercado responde "información insuficiente" con lo que falta, nunca con un número inventado o un cero. Test en la tarea 3 y la 7.

---

## Calendario

| Semana | Hito | Tareas | Rama |
|---|---|---|---|
| 8 al 14 dic | **H1: núcleo del motor y modelo de datos** | 1, 2, 3 | `deportes-h1-motor` |
| 8 al 14 dic | **H2: proveedores e ingesta** (fútbol), en paralelo a H1 en cuanto llegue D1 | 4, 7 | `deportes-h2-ingesta` |
| 15 al 21 dic | **H3: modelos por mercado y backtest** (fútbol y baloncesto) | 5, 3b | `deportes-h3-modelos` |
| 22 al 28 dic | **H4: tenis**, con 24 y 25 libres | 6 | `deportes-h4-tenis` |
| 29 dic al 4 ene | **H5: API de los tres modos, capital y registro**, con 31 y 1 libres | 8, 9, 10 | `deportes-h5-api` |
| 5 al 11 ene | **H6: pantallas y admin** | 11, 12 | `deportes-h6-pantallas` |
| 12 al 15 ene | **H7: pruebas de punta a punta, informes finales y despliegue** | 13 | `deportes-h7-entrega` |

**Riesgo del calendario:** son cinco semanas y media con dos festivos de por medio, y no hay holgura. Si algo se atrasa, se recorta en este orden sin mover la fecha:
1. Total y handicap de juegos del tenis: queda el ganador del partido y el del set.
2. Totales del primer tiempo del baloncesto.
3. Tarjetas del primer tiempo del fútbol.

Los mercados de jugadores de la NBA ya están fuera del 15 de enero y tienen su propio plan.

---

### Task 1: Catálogo de mercados y modelo de datos

**Files:**
- Create: `backend/app/engine/sports/markets.py`
- Create: `backend/app/models/sports.py`; registrar los modelos en `backend/app/models/__init__.py`
- Create: `backend/app/db/migrations/versions/<rev>_sports_tablas.py`, solo DDL
- Create: `backend/app/db/migrations/versions/<rev>_sports_juego_deportes.py`: data, crea el juego `deportes` con `module='sports'` y `status='coming_soon'` hasta el lanzamiento (decisión del usuario del 2026-12-07: el cliente ve "Próximamente"; solo el admin prueba)
- Test: `backend/tests/engine/sports/test_markets.py`, `backend/tests/api/test_sports_models.py`

**Interfaces:**
- Produces, en `engine/sports/markets.py`:
  - `class Sport(str, Enum)`: `football`, `basketball`, `tennis`.
  - `class Period(str, Enum)`: `full`, `first_half`, `set`. En el fútbol, `first_half` es el primer tiempo; en el baloncesto, la primera mitad.
  - `class MarketKind(str, Enum)`: `total`, `team_total`, `winner`, `handicap`, `set_winner`.
  - `@dataclass(frozen=True) class MarketSpec`: `key: str`, `sport: Sport`, `stat: str`, `kind: MarketKind`, `periods: tuple[Period, ...]`, `selections: tuple[str, ...]`, `needs_line: bool`.
  - `CATALOG: dict[str, MarketSpec]` con estas claves exactas:
    - `football.goals`, `football.fouls`, `football.yellow_cards`, `football.corners`: `total`, con `full` y `first_half`, selecciones `over` y `under`.
    - `basketball.winner`: `winner`, con `full`, selecciones `home` y `away`.
    - `basketball.points`: `total`, con `full` y `first_half`.
    - `basketball.team_points`: `team_total`, con `full`, selecciones `home_over`, `home_under`, `away_over` y `away_under`.
    - `basketball.handicap`: `handicap`, con `full`, selecciones `home` y `away`.
    - `tennis.winner`: `winner`, con `full`.
    - `tennis.set_winner`: `set_winner`, con `set`, selecciones `home` y `away`.
    - `tennis.games`: `total`, con `full`.
    - `tennis.games_handicap`: `handicap`, con `full`.
  - `def market(key: str) -> MarketSpec`, que lanza `KeyError` con la clave.
- Produces, tablas de `models/sports.py`:

| Tabla | Para qué | Columnas que importan |
|---|---|---|
| `sports_competitions` | Ligas y torneos | `sport`, `provider`, `provider_ref`, `name`, `country`, `season`, `enabled`; único (`provider`, `provider_ref`, `season`) |
| `sports_participants` | Equipos y jugadores | `sport`, `provider`, `provider_ref`, `name`, `kind` (`team` o `player`) |
| `sports_events` | Partidos | `competition_id`, `provider_ref`, `starts_at`, `status` (`scheduled`, `live`, `finished`, `postponed`, `cancelled`, `abandoned`, `retired`), `home_id`, `away_id`, `referee_name`, `surface`, `best_of`, `home_score`, `away_score`, `periods_json`, `updated_at` |
| `sports_event_stats` | Estadísticas por partido | `event_id`, `participant_id`, `period`, `stat`, `value`; único (`event_id`, `participant_id`, `period`, `stat`) |
| `sports_odds` | Cuotas capturadas | `event_id`, `market_key`, `period`, `line` (`Numeric(6,1)` o null), `selection`, `bookmaker`, `odds` (`Numeric(8,3)`), `captured_at` |
| `sports_market_settings` | Ajustes de cada mercado | `market_key`, `competition_id` (null = todas), `enabled`, `min_edge`, `band_medium`, `band_strong`, `active_model_version` |
| `sports_model_versions` | Versiones de cada modelo | `market_key`, `version`, `params_json`, `report_json`, `created_at` |
| `sports_recommendations` | Lo que el motor emitió | `mode` (`daily`, `match`, `user_bet`), `user_id` (solo en `user_bet`), `event_id`, `market_key`, `period`, `line`, `selection`, `model_probability`, `market_probability`, `odds`, `odds_source` (`provider` o `user`), `min_odds`, `edge`, `band`, `decision` (`RECOMMEND` o `NO_BET`), `missing_json`, `model_version`, `settlement` (`pending`, `won`, `lost`, `void`), `published_at` |
| `sports_bankrolls` | Capital del usuario | `user_id` (PK), `currency`, `initial_cents`, `stake_mode` (`fixed` o `proportional`), `stake_value`, `loss_limit_cents`, `max_exposure_cents` |
| `sports_bets` | Apuestas registradas | `user_id`, `recommendation_id` (opcional), `event_id`, `market_key`, `period`, `line`, `selection`, `odds`, `stake_cents`, `currency`, `simulated`, `status` (`pending`, `won`, `lost`, `void`), `profit_cents`, `settled_at`, `corrected_at`, `correction_reason` |

- [ ] **Step 1: Tests que fallan.**
  - `test_catalogo_tiene_los_mercados_del_lanzamiento`: `len(CATALOG) == 12`, y `market("football.fouls").periods == (Period.full, Period.first_half)`.
  - `test_clave_desconocida_da_keyerror`.
  - `test_migracion_crea_el_juego_deportes_proximamente`: `GET /admin/games` lo trae con `module == "sports"` y `status == "coming_soon"`; en `GET /games` un cliente lo ve como "Próximamente".
- [ ] **Step 2: Correrlos y ver que fallan.** `pytest tests/engine/sports/test_markets.py tests/api/test_sports_models.py -q`
- [ ] **Step 3: Implementar el catálogo, los modelos y las dos migraciones.**
- [ ] **Step 4: Probar las migraciones.** `alembic upgrade head`, `downgrade -2` y `upgrade head` sobre `sebasanalisis_migtest`; luego los tests en verde.
- [ ] **Step 5: Commit.**

> **Hecho el 2026-12-07 (rama `deportes-h1-motor`), con dos cambios de la revisión:** `sports_odds`, `sports_recommendations` y `sports_bets` llevan `set_number` (SmallInteger, obligatorio con el periodo `set` y solo con él, de 1 a 5), y `sports_events.status` admite `suspended` (devolución). La ingesta (tarea 4) debe decidir cómo mapea `awarded` y `walkover`, y guardar el marcador de los 90 minutos si entran copas.

### Task 2: Liquidación

**Files:**
- Create: `backend/app/engine/sports/settlement.py`
- Test: `backend/tests/engine/sports/test_settlement.py`

**Interfaces:**
- Consumes: `MarketSpec`, `Period` (tarea 1).
- Produces:
  - `@dataclass(frozen=True) class EventResult`: `status: str`, `home_score: int | None`, `away_score: int | None`, `stats: Mapping[tuple[str, str, str], float]` con la clave (`side`, `period`, `stat`), `sets: tuple[tuple[int, int], ...]` y `retired_in_set: int | None`.
  - `class Settlement(str, Enum)`: `won`, `lost`, `void`.
  - `def settle(spec: MarketSpec, period: Period, selection: str, line: float | None, result: EventResult, set_number: int | None = None) -> Settlement | None`. Devuelve `None` si faltan datos para liquidar, para que no quede liquidada sin poder hacerlo.
  - `def profit_cents(stake_cents: int, odds: Decimal, settlement: Settlement) -> int`, con `ROUND_HALF_UP`.

- [ ] **Step 1: Tests que fallan**, uno por regla:
  - `test_mas_de_9_5_corners_con_10_gana`.
  - `test_handicap_menos_3_con_diferencia_exacta_de_3_es_devolucion`.
  - `test_total_entero_exacto_es_devolucion`.
  - `test_partido_aplazado_es_devolucion`: los estados `postponed`, `cancelled` y `abandoned` dan `void`.
  - `test_retiro_en_tenis_anula_el_ganador`.
  - `test_retiro_en_tenis_respeta_el_set_ya_terminado`: con `set_number=1` terminado antes del retiro en el set 2, se liquida.
  - `test_faltas_del_primer_tiempo_sin_dato_no_se_liquida`: devuelve `None`.
  - `test_ganancia_redondea_al_centavo`: `profit_cents(1000, Decimal("1.855"), won) == 855`.
- [ ] **Step 2: Correrlos y ver que fallan.**
- [ ] **Step 3: Implementar.** Prórroga: el baloncesto la incluye en `full`; el fútbol no tiene prórroga en liga. La regla queda escrita en el docstring.
- [ ] **Step 4: Ver que pasan, con `mypy` estricto.**
- [ ] **Step 5: Commit.**

### Task 3: Evaluación, bandas y selección de la mejor opción

**Files:**
- Create: `backend/app/engine/sports/evaluate.py`
- Test: `backend/tests/engine/sports/test_evaluate.py`

**Interfaces:**
- Consumes: `recommend`, `Policy` y `Candidate` de `engine/sports/recommendation.py` (ya existen; `recommend` ya acepta cualquier lista de resultados, y `over`/`under` sirven tal cual).
- Produces:
  - `class Band(str, Enum)`: `strong`, `medium`, `weak`, `none`.
  - `@dataclass(frozen=True) class BandThresholds`: `weak: float = 0.05`, `medium: float = 0.08`, `strong: float = 0.12` (D6).
  - `def band(edge: float, t: BandThresholds) -> Band`.
  - `def min_odds(p: float, min_edge: float) -> float`, que devuelve `(1 + min_edge) / p`.
  - `@dataclass(frozen=True) class Evaluation`: `market_key`, `period`, `line`, `selection`, `model_probability`, `odds`, `market_probability`, `edge`, `min_odds`, `band`, `decision`, `missing: tuple[str, ...]`.
  - `def evaluate_selection(probs: Mapping[str, float] | None, odds: Mapping[str, float], selection: str, policy: Policy, t: BandThresholds, missing: Sequence[str] = ()) -> Evaluation`. Con `probs is None`, devuelve `NO_BET` con `missing` lleno.
  - `def best_of(evaluations: Sequence[Evaluation]) -> Evaluation | None`. Elige el mayor `edge` entre los `RECOMMEND`; desempata por mayor probabilidad y después por `market_key` alfabético. Si no hay ninguno, devuelve `None`. Es la regla de los modos 1 y 2.

- [ ] **Step 1: Tests que fallan.**
  - `test_cuota_minima`: `min_odds(0.5, 0.05) == 2.1`.
  - `test_bandas_en_sus_bordes`: 0.05 da `weak`, 0.08 da `medium`, 0.12 da `strong`, 0.049 da `none`.
  - `test_sin_probabilidad_responde_informacion_insuficiente`: `missing == ("faltas del primer tiempo",)` y `decision is NO_BET`.
  - `test_mejor_de_varios_es_el_de_mayor_edge`.
  - `test_ninguno_llega_al_umbral_da_none`.
- [ ] **Steps 2 a 5:** correr y ver que fallan, implementar, ver que pasan, commit.

### Task 3b: Backtest por mercado con el criterio alterno

**Files:**
- Modify: `backend/app/engine/sports/backtest.py`, agregando el tramo A sin tocar lo existente
- Modify: `backend/scripts/backtest_sports.py`, con el subcomando `market --market <clave> --data <archivo>`
- Test: `backend/tests/engine/sports/test_backtest_market.py`

**Interfaces:**
- Produces:
  - `def baseline_rate(history: Sequence[float], line: float) -> float`: la frecuencia de "más de la línea" en la liga hasta la fecha, con un suavizado de Laplace de +1/+2.
  - `def tramo_a(rows: Sequence[MarketRow], k: int) -> TramoAReport`, con el veredicto `passed` y el intervalo al nivel `1 - 0.05 / k`. `k` sale de la tabla de §8.5: fútbol 6, baloncesto 12, tenis 3.
  - El informe en JSON se guarda en `sports_model_versions.report_json`.

- [ ] **Step 1: Tests que fallan.**
  - `test_tramo_a_falla_contra_un_modelo_que_es_la_linea_base`: datos simulados en los que el modelo es igual a la línea base, y `passed is False`.
  - `test_nivel_del_intervalo_por_k`: con `k=6`, el nivel es 0.99167 ± 1e-5.
- [ ] **Steps 2 a 5:** correr y ver que fallan, implementar, ver que pasan, commit.

> **Hecho el 2026-12-09 (tareas 3 y 3b, rama `deportes-h1-evaluacion`).** Contratos que heredan las tareas siguientes, de la revisión de la rama:
> - **Tarea 5**: con línea entera, la estimación lleva la devolución en la clave `void` (`evaluate.VOID`), y en el CSV del tramo A van `model_void` y `baseline_void`, las dos. La línea base es la de §8.5 n.º 2 (el promedio de la liga con la misma distribución que el modelo), no `baseline_rate`. Una fila por partido, con su periodo: el subcomando `market` todavía no distingue el periodo ni la línea (pendiente de la revisión). `basketball.team_points` son dos mercados en uno: la estimación y el tramo A van partidos por lado.
> - **Tarea 5, paso 6**: el informe se guarda en `sports_model_versions.report_json` con la versión `v1`. Su campo es `tramo_a_passed` y `market_verdict` dice "sin medir" hasta el tramo B.
> - **Tarea 10**: `min_edge` es el piso de la banda débil, y al guardar en el admin se valida `min_edge ≤ band_medium ≤ band_strong`, contando el valor del motor para los que van nulos; si no, la evaluación de ese mercado lanza `ValueError`.
> - **Tareas 8, 9 y 10** (decisión del usuario del 2026-12-09): `sports_competitions.has_statistics` dice si la liga trae estadísticas. En una liga con `false`, los mercados que se liquidan con estadísticas (córners, faltas, amarillas) no se ofrecen en ningún modo para sus partidos; con `null` (el proveedor no lo dice) se ofrecen. El admin muestra el dato junto a cada liga, para elegir las ligas sabiéndolo.
> - **Tarea 11**: la cuota mínima ya viene redondeada hacia arriba a tres decimales; se muestra tal cual, sin redondear al más cercano. Con `margin_removed = false`, la tarjeta dice que la probabilidad de la cuota lleva el margen de la casa.

### Task 4: Proveedor de datos, api-sports para el fútbol

**Files:**
- Create: `backend/app/sports_data/__init__.py`, `base.py`, `fake.py`, `apisports_football.py`
- Modify: `backend/app/core/config.py` (agregar `SPORTS_PROVIDER` y `APISPORTS_KEY`) y `.env.example`
- Test: `backend/tests/sports_data/test_apisports_football.py`, sobre un transporte HTTP simulado como `tests/api/tipster_sandbox.py`

**Interfaces:**
- Produces, en `sports_data/base.py`:
  - `class SportsDataProvider(Protocol)` con:
    - `def competitions(self, sport: Sport) -> list[CompetitionData]`
    - `def fixtures(self, competition_ref: str, season: str, start: date, end: date) -> list[EventData]`
    - `def result(self, event_ref: str) -> EventData`, con el estado, el marcador y las estadísticas por periodo que traiga
    - `def odds(self, event_ref: str) -> list[OddsData]`
  - Los cuatro `*Data` son dataclasses congeladas con los campos de las tablas de la tarea 1, más `provider_ref`.
  - `def get_provider(sport: Sport) -> SportsDataProvider`: devuelve `fake` si `SPORTS_PROVIDER=fake`, y el real por deporte en otro caso.

- [ ] **Step 0: Leer la documentación oficial de API-Football** que pase el usuario (D1): endpoints de partidos, estadísticas (y si las da por mitad), árbitro, cuotas y su paginación, límites y códigos de error. Anotar en el docstring del módulo la URL y la fecha de lectura. **Sin la documentación no se escribe el adaptador.**
- [ ] **Step 1: Tests que fallan**, con respuestas grabadas de la documentación.
  - `test_traduce_estado_aplazado`: `PST` da `postponed`, o el código que diga la documentación.
  - `test_estadisticas_del_primer_tiempo_si_vienen`.
  - `test_sin_estadisticas_por_mitad_no_inventa_ceros`.
  - `test_cuota_decimal_se_guarda_como_decimal`.
  - `test_error_429_reintenta_con_espera`.
- [ ] **Steps 2 a 5:** correr y ver que fallan, implementar, ver que pasan, commit.

### Task 5: Modelos del fútbol y del baloncesto

**Files:**
- Create: `backend/app/engine/sports/models/counts.py` (conteos por equipo con factor del árbitro)
- Create: `backend/app/engine/sports/models/basketball_points.py`
- Create: `backend/app/engine/sports/probabilities.py`, que une un `MarketSpec` con su modelo
- Test: `backend/tests/engine/sports/test_counts.py`, `test_basketball_points.py`, `test_probabilities.py`

**Interfaces:**
- Consumes: `Event` (ya existe, con `stats` agregadas para estos modelos), `MarketSpec`.
- Produces:
  - `class CountModel`: `fit(history: Sequence[StatRow], stat: str, period: Period, as_of: date) -> FittedCount`. Es binomial negativa con tasa de ataque, tasa en contra y localía; el `rho` del árbitro se encoge hacia 1 con su número de partidos (`k_ref = 10`).
  - `FittedCount.total_distribution(home: str, away: str, referee: str | None) -> Sequence[float] | None`, del 0 al 60.
  - `def over_under(dist: Sequence[float], line: float) -> dict[str, float]`, que reparte la masa exacta en la línea entera como devolución.
  - `class PointsModel`: la ofensiva y la defensiva de cada equipo por posesión, con el ritmo y la localía. Devuelve una normal de los puntos de cada equipo, con la covarianza estimada en el ajuste. Da el total, el total por equipo y el handicap. El ganador sigue saliendo de `Elo`.
  - `def probabilities(spec: MarketSpec, period: Period, line: float | None, ctx: EventContext) -> dict[str, float] | None`, que devuelve `None` si falta un dato y deja el motivo en `ctx.missing`.
- Los goles usan el `DixonColes` existente, por mitad con su propio ajuste.

- [ ] **Step 1: Tests que fallan.**
  - `test_distribucion_suma_1`.
  - `test_over_under_con_linea_entera_reparte_la_devolucion`.
  - `test_arbitro_con_pocos_partidos_se_acerca_a_1`.
  - `test_sin_arbitro_usa_factor_1`.
  - `test_puntos_total_y_handicap_coherentes`: con equipos iguales, P(local −0.5) es 0.5 más la localía.
  - `test_falta_estadistica_devuelve_none_con_motivo`.
- [ ] **Steps 2 a 5:** correr y ver que fallan, implementar, ver que pasan, commit.
- [ ] **Step 6: Correr el tramo A** de cada mercado del fútbol con football-data (las columnas HF/AF, HY/AY y HC/AC; el primer tiempo solo en goles, con HTHG/HTAG), y del baloncesto con la historia que dé api-sports. Guardar cada informe en `sports_model_versions` como versión `v1`. El resultado se informa tal cual.

> **Hecho el 2026-12-09 (rama `deportes-h3-modelos`).** Resultados en `docs/HOJA_DE_RUTA.md` §5, "Fase 6". Contratos para las tareas siguientes:
> - **Tarea 8**: los modelos se ajustan con `sports_model_versions` (versión 1, `params_json.by_period`), con el historial de la liga desde `sports_events` y `sports_event_stats` como `StatRow`. Las faltas, los córners y las amarillas del primer tiempo no tienen modelo (football-data no trae el dato): `probabilities` responde `MISSING_STAT` y la tarjeta dice "información insuficiente".
> - **Tarea 8**: `basketball.team_points` se evalúa por lado (`probabilities(..., side=)`): las opciones de un lado suman 1.
> - El baloncesto va por partido (opción (a)); con el plan pago se agregan las posesiones y se mide otra versión.
> - El adaptador del baloncesto (API-Basketball) no estaba en ninguna tarea: lo pidió el usuario el 2026-12-10 y está en `sports_data/apisports_basketball.py`, con la carga de su historial (`load_sports_history.py basketball`, solo de las ligas encendidas).
> - Goles del partido: el tramo A mezcló 2,5 (Italia, España) y 3,5. Más/Menos 2,5 tiene cuotas en football-data y le toca el criterio con cuotas; sus temporadas 2024/25 y 2025/26 ya no están intactas para Dixon-Coles.

### Task 6: Tenis (proveedor y modelos)

**Files:**
- Create: `backend/app/sports_data/<proveedor_de_tenis>.py` (según D2)
- Create: `backend/app/engine/sports/models/tennis.py`
- Test: `backend/tests/engine/sports/test_tennis.py`, `backend/tests/sports_data/test_<proveedor>.py`

**Interfaces:**
- Produces:
  - `def serve_probabilities(history, player: str, surface: str, as_of: date) -> float | None`: los puntos ganados con el saque, encogidos hacia el promedio del circuito y la superficie (`k = 300` puntos).
  - `def match_distribution(p_a: float, p_b: float, best_of: int) -> TennisDistribution`. Es una cadena de Markov por punto, juego, tie-break y set. Da `p_match`, `p_set[n]`, la distribución del total de juegos y la de la diferencia de juegos.
  - El ganador del partido tiene dos modelos: `Elo` por superficie (el existente, con un `Elo` por superficie) y el de Markov. El backtest del ganador (criterio de §8.5, con cuotas históricas del proveedor) elige uno, y el otro queda como versión alternativa.
- [ ] **Step 0: Leer la documentación oficial del proveedor elegido** (D2), igual que en la tarea 4.
- [ ] **Step 1: Tests que fallan.**
  - `test_jugadores_iguales_dan_0_5`.
  - `test_al_mejor_de_5_amplifica_la_ventaja`.
  - `test_distribucion_de_juegos_suma_1`.
  - `test_retiro_se_lee_del_proveedor`.
- [ ] **Steps 2 a 5:** correr y ver que fallan, implementar, ver que pasan, commit. **Step 6:** correr los backtests.

> **Hecho el 2026-12-10 (rama `deportes-h4-tenis`), con el Step 6 descartado por el plan (versión 1 sin medir).** Proveedor: Cito (`sports_data/cito_tennis.py`, `CITO_API_KEY`, con `SPORTS_PROVIDER=apisports`). Contratos para las tareas siguientes:
> - Las ligas del tenis son los circuitos `ATP` y `WTA` por año (`provider_ref` = circuito, `season` = año del partido). El jugador 1 es el local. Los jugadores se guardan con `kind='player'`.
> - `periods_json` = `{"sets": [[local, visitante], ...]}`, más `"retired_in_set"` en un retiro (los sets terminados + 1; Cito manda el set en curso si el retiro fue en el primero, y el adaptador lo quita: un set termina con 6 y dos de ventaja, 7-5 o 7-6). Si el resultado llega con los jugadores al revés que el partido guardado, la ingesta lo da vuelta; con otros jugadores, lo rechaza (`core/sports_ingest._aligned`). `home_score`/`away_score` = sets ganados. El saque va como estadísticas del partido: `service_points_played` y `service_points_won`.
> - Modelos en `sports_model_versions`: `tennis_markov` (`k`, `window_days`, `min_matches`) para los cuatro mercados, y `tennis_elo` (`k`, `initial`, `min_games`, `window_days`) solo para el ganador. `min_history` cuenta los partidos con marcador de sets. **Versión 1 sin medir** (migración `e7a3c9d1f254`): los cuatro mercados con `tennis_markov` y los parámetros por defecto, `min_history` 100, y `report_json.market_verdict` "sin medir". **El Step 6 no se corre** (decidido por el usuario el 2026-12-10): el Pro mensual da 2.500 créditos al mes para lo de hace más de 90 días, que no alcanza para el criterio fijado, y el anual no se compra por ahora. Cito pone al ganador como jugador 1 al terminar (confirmado): un backtest futuro no puede tomar el jugador 1 como local.
> - Falta de superficie o de `best_of` = motivo nuevo `partido` (`probabilities.MISSING_EVENT`); la tarea 11 lo traduce.
> - El handicap se agrupa y se modela con la línea del local; cada opción se guarda y se evalúa con la suya (`core/sports_analysis._home_line`). Vale también para el baloncesto.
> - El ganador de un set va con `set_number` hasta el motor (`probabilities(..., set_number=)`, `Analyzer.evaluate_user(..., set_number)`).

### Task 7: Ingesta y liquidación programadas

**Files:**
- Create: `backend/app/core/sports_ingest.py`, `backend/app/core/sports_settlement.py`
- Create: `backend/scripts/run_sports_ingest.py`, cada 15 minutos en Dokploy, y `backend/scripts/run_sports_settlement.py`, cada hora
- Test: `backend/tests/api/test_sports_ingest.py`, con el proveedor `fake`

**Interfaces:**
- Consumes: `SportsDataProvider` (tarea 4), `settle` (tarea 2).
- Produces:
  - `def ingest(db, provider, sport: Sport, now: datetime) -> IngestReport`. Trae partidos de hoy a +3 días, resultados de los terminados en las últimas 48 h y cuotas de los que empiezan en menos de 24 h. Es idempotente por (`provider`, `provider_ref`) y usa un candado de Postgres, como `core/renewals.py`.
  - `def settle_pending(db, now) -> int`: liquida `sports_recommendations` y `sports_bets` de partidos terminados. Las que no se pueden liquidar quedan `pending` y se anotan en el log.
- [ ] **Step 1: Tests que fallan.**
  - `test_dos_corridas_no_duplican`.
  - `test_aplazado_anula_recomendacion_y_apuesta`.
  - `test_sin_estadistica_queda_pendiente`.
  - `test_candado_impide_dos_corridas_a_la_vez`.
- [ ] **Steps 2 a 5:** correr y ver que fallan, implementar, ver que pasan, commit. Anotar los dos jobs en `docs/DESPLIEGUE.md`.

### Task 8: API de los tres modos

> **Regla de publicación (2026-12-07):** todo router de `/sports` le responde a un cliente `404` si el juego `deportes` está `hidden` y `409` si está `coming_soon`; un administrador pasa en los dos (como `_check_game_open` en `sessions.py`). Test: un cliente con acceso recibe `409` en cada ruta de `/sports` mientras el juego esté `coming_soon`, recorriendo el OpenAPI como `test_seguridad.py`.

**Files:**
- Create: `backend/app/api/v1/sports.py`; registrar el módulo `sports` en `api/game_modules.py` con su router
- Create: `backend/app/schemas/sports.py`
- Test: `backend/tests/api/test_sports_modes.py`; agregar los casos a `test_seguridad.py`

**Interfaces:**
- Consumes: tareas 3, 5, 6 y 7.
- Produces:
  - `GET /sports/events?sport=&date=&competition=` → `SportsEventListResponse`.
  - `GET /sports/events/{event_id}/analysis` → `SportsAnalysisResponse`. Es el modo 2: todas las `Evaluation` del partido y `best` (`best_of`, o `null` con "No apostar").
  - `GET /sports/daily?sport=` → `SportsDailyResponse`. Es el modo 1: una sola recomendación, o ninguna, con el alcance de la revisión (partidos y mercados revisados) y la hora de las cuotas. Se congela al publicarse: la primera consulta del día por deporte la guarda en `sports_recommendations` (`mode='daily'`) y las siguientes la leen.
  - `POST /sports/evaluate` con `SportsEvaluateRequest(event_id, market_key, period, line, selection, odds: Decimal)` → `SportsEvaluationResponse`. Es el modo 3: valida que el mercado, el periodo y la selección existan en `CATALOG` (si no, 422 con el motivo), no cambia la línea del usuario y guarda la fila `user_bet`.
  - Un mercado con `enabled=false` en `sports_market_settings` no aparece en los modos 1 y 2, y en el 3 responde "mercado no disponible".
- [ ] **Step 1: Tests que fallan.**
  - `test_dia_sin_oportunidades_lo_dice`.
  - `test_dia_queda_congelado`.
  - `test_analisis_trae_no_apostar_si_ninguno_llega`.
  - `test_evaluar_mercado_incompatible_da_422`.
  - `test_evaluar_no_cambia_la_linea`.
  - `test_mercado_suspendido_no_aparece`.
  - `test_sin_suscripcion_da_403`.
- [ ] **Steps 2 a 5:** correr y ver que fallan, implementar, ver que pasan, `gen:types`, commit.

> **Hecho el 2026-12-09 (rama `deportes-h5-api`).** Contratos para las tareas siguientes:
> - **Tarea 9**: "Analizar mi apuesta" deja la fila `user_bet` y devuelve su `id`: el registro de la apuesta puede apuntar a ella (`sports_bets.recommendation_id`). La reevaluación por cuota distinta (foco 4) usa `core/sports_analysis.Analyzer.evaluate_user`.
> - **Tarea 11**: los errores de `/sports/evaluate` llevan `detail.code` (`unknown_market`, `wrong_sport`, `invalid_period`, `invalid_selection`, `line_required`, `line_not_allowed`, `invalid_line`, `set_number`, `event_started`, `market_unavailable`). Una opción con `missing` no vacío es "información insuficiente" (`historial`, `modelo`, `estadistica`, `equipo`, `linea`, `cuota`).
> - **Tarea 12**: un mercado se apaga con `sports_market_settings.enabled` en la fila de la liga o en la general; la versión activa, con `active_model_version`.

### Task 9: Gestión de capital y registro de apuestas

**Files:**
- Create: `backend/app/engine/sports/bankroll.py`, puro
- Modify: `backend/app/api/v1/sports.py`
- Test: `backend/tests/engine/sports/test_sports_bankroll.py`, `backend/tests/api/test_sports_bets.py`

**Interfaces:**
- Produces:
  - `def stake_cents(mode: str, value: Decimal, balance_cents: int) -> int`. Con `fixed` devuelve `value` en centavos; con `proportional`, `balance × value`. Nunca depende de la última pérdida.
  - `def stop_reason(balance_cents, initial_cents, loss_limit_cents, open_exposure_cents, max_exposure_cents, next_stake_cents) -> str | None`: devuelve `"bankroll_exhausted"`, `"loss_limit"` o `"max_exposure"`.
  - `GET` y `PUT /sports/bankroll`.
  - `POST /sports/bets`, con `simulated: bool`. Si la cuota escrita difiere de la analizada en más de 0,05, responde 409 con la evaluación nueva, y el cliente confirma con `confirm_new_odds=true`.
  - `GET /sports/bets?simulated=`.
  - `PATCH /sports/bets/{bet_id}`: corrección con `reason` obligatorio; guarda `corrected_at` y `correction_reason`.
  - `GET /sports/stats?simulated=`: por deporte y mercado, con operaciones, ganadas y perdidas, ROI, resultado neto y la evolución del saldo. Las simuladas y las reales nunca se mezclan.
- [ ] **Step 1: Tests que fallan.**
  - `test_proporcional_no_sube_tras_perdida`.
  - `test_limite_de_perdida_bloquea_nuevas_apuestas`.
  - `test_aviso_al_80_por_ciento_del_limite`.
  - `test_cuota_distinta_pide_reevaluar`.
  - `test_simuladas_y_reales_separadas`.
  - `test_correccion_pide_motivo`.
  - `test_apuesta_de_otra_cuenta_da_404`: va en `test_seguridad.py`.
- [ ] **Steps 2 a 5:** correr y ver que fallan, implementar, ver que pasan, `gen:types`, commit.

> **Hecho el 2026-12-10 (rama `deportes-h5-capital`).** Contratos para las tareas siguientes:
> - **Tarea 11**: `GET /sports/bankroll` trae `real` y `simulated` (saldo, en juego, `next_stake_cents`, `next_stake_fits`, `max_stake_cents`, `stop_reason`, `near_loss_limit`). `stop_reason` solo cuando no cabe ninguna apuesta (`max_stake_cents` en 0): con él la pantalla cambia la tarjeta por el estado de parar, como la ruleta (el servidor solo frena el registro); si la configurada no cabe pero una menor sí, `next_stake_fits` es falso y se muestra el máximo. Una apuesta real se anota aunque el partido haya empezado; una simulada, solo antes (409 `event_started`). Los errores de `POST /sports/bets` llevan `detail.code`: los de `/sports/evaluate`, más `bankroll_not_configured`, `recommendation_mismatch`, `bankroll_exhausted`, `loss_limit`, `max_exposure` (con `max_stake_cents`) y `odds_changed` (con `evaluation`); la confirmación va con `confirm_new_odds`. Para registrar desde "Analizar un partido" se pasa antes por `/sports/evaluate` (el modo 2 no guarda filas). `PATCH` responde 422 `nothing_to_correct`; `PUT /sports/bankroll`, 409 `currency_locked`.
> - **Tarea 12**: la política de datos necesita una versión nueva por el capital y las apuestas (decisión del usuario).

### Task 10: Informes y versiones del modelo en el admin (API)

**Files:**
- Create: `backend/app/api/v1/admin_sports.py`
- Test: `backend/tests/api/test_admin_sports.py`

**Interfaces:**
- Produces:
  - `GET /admin/sports/markets`: cada mercado con su ajuste, su versión activa y el veredicto de su último informe.
  - `PATCH /admin/sports/markets/{setting_id}`, con `enabled`, `min_edge`, `band_medium`, `band_strong` y `active_model_version`. Pide motivo y deja fila en la bitácora.
  - `GET /admin/sports/reports/{market_key}`: los informes por versión.
  - `PATCH /admin/sports/competitions/{competition_id}` (`enabled`), con motivo y bitácora.
  - `GET /admin/sports/performance`: ROI, ganadas y perdidas por mercado de las recomendaciones emitidas. Aquí se permiten "aciertos" y "fallos".
- [ ] **Steps 1 a 5:** tests de los permisos, la bitácora, la vuelta a una versión anterior y que suspender una liga la saca de los modos 1 y 2. Correr y ver que fallan, implementar, ver que pasan, `gen:types`, commit.

### Task 11: Pantallas de `/deportes`

> **Regla de publicación (2026-12-07):** la tarjeta del menú de un juego `sports` no depende de tener variantes; mientras esté `coming_soon`, solo el administrador entra, y el cliente ve el aviso de "Próximamente".

**Files:**
- Create: `frontend/app/deportes/` con las páginas `page.tsx` (menú de las cinco opciones), `dia/`, `partido/`, `mi-apuesta/`, `capital/` y `estadisticas/`
- Create: `frontend/components/deportes/AnalysisCard.tsx`, `EventPicker.tsx`, `BetForm.tsx`, `StakePanel.tsx`
- Modify: `frontend/lib/game-modules.ts`. `sports` deja de ser `null`: el juego `deportes` abre `/deportes`, no una mesa.
- Modify: `frontend/lib/csp.ts`, solo si el navegador habla con un origen nuevo; no debería, porque todo pasa por nuestra API.
- Test: `frontend/e2e/deportes.spec.ts`, con `SPORTS_PROVIDER=fake`

**Interfaces:**
- Consumes: los endpoints de las tareas 8 y 9.
- `AnalysisCard` muestra, en este orden:
  1. Evento, mercado, periodo, selección y línea.
  2. La probabilidad estimada y la de la cuota sin margen, siempre las dos juntas.
  3. La cuota consultada, con su casa y su hora, y la cuota mínima.
  4. La banda, con la línea «El nivel mide cuánto supera la cuota a la estimación, no la probabilidad de acertar.».
  5. Los factores principales del análisis y lo que falta, si falta algo.
  6. El monto que permiten los límites.
  7. Al pie, la línea fija de D5.
- [ ] **Step 1: Tests de punta a punta que fallan.**
  - `recomendación del día muestra una o dice que no hay`.
  - `analizar un partido destaca el mejor mercado o No apostar`.
  - `analizar mi apuesta con un mercado incompatible lo explica`.
  - `registrar una apuesta simulada y verla en estadísticas separada de las reales`.
  - `al llegar al límite de pérdida no se ofrecen más montos`.
- [ ] **Steps 2 a 5:** correr y ver que fallan, implementar, ver que pasan, y correr `npm run lint` y `npx tsc --noEmit`. Pasar todo texto nuevo por la skill `terminologia-no-predictiva`. Commit.

### Task 12: Admin de deportes, planes y política de datos

**Files:**
- Create: `frontend/app/admin/deportes/page.tsx`; agregarlo a la navegación de `AdminShell.tsx`
- Modify: `frontend/components/admin/PlanGamesPanel.tsx`, solo si D4 pide un plan aparte
- Test: `frontend/e2e/admin-deportes.spec.ts`

- [ ] **Step 1: Tests de punta a punta que fallan.**
  - `suspender un mercado con motivo lo saca de los modos 1 y 2`.
  - `volver a la versión anterior de un modelo queda en la bitácora`.
- [ ] **Steps 2 a 5:** correr y ver que fallan, implementar, ver que pasan, commit.
- [ ] **Step 6: Borrador de la versión nueva de la política de datos.** Cubre el registro de apuestas, el capital y el proveedor de datos deportivos como tercero (no recibe datos personales). Se publica desde `/admin/legal` y se marca como no revisada por un abogado.

### Task 13: Entrega

- [ ] **Paso 1:** suite completa del backend (`pytest -q`), `ruff`, `mypy` y Playwright completo.
- [ ] **Paso 2:** informes de backtest de cada mercado, guardados y visibles en el admin, con su veredicto tal cual.
- [ ] **Paso 3:** prueba con datos reales en el VPS, con el juego todavía `coming_soon` y una cuenta administradora: los tres modos en los tres deportes, un partido aplazado y un retiro de tenis si los hay en esos días.
- [ ] **Paso 4:** el usuario pasa el juego a `active` en `/admin/juegos` y actualiza `docs/HOJA_DE_RUTA.md` §5, "Fase 6".
