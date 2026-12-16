# Apuestas combinadas: plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Objetivo:** en "Analizar mi apuesta", el usuario arma una combinada de 2 a 6
selecciones de partidos distintos, la analiza (opción A: "Apostar" solo si cada
selección pasa por sí sola) y la registra. La combinada cuenta en el capital,
se liquida sola y sale en el historial y en "Mis estadísticas".

**Arquitectura:**
- La cuenta y la liquidación van en un módulo puro nuevo,
  `engine/sports/parlay.py`.
- La base de datos suma cinco tablas nuevas: el análisis, sus selecciones, la
  combinada registrada, sus selecciones y sus correcciones. Las apuestas
  sencillas no se tocan.
- La API agrega analizar, registrar y corregir. El historial y las
  estadísticas suman las combinadas como un `BetRecord` más.
- La pantalla es un modo "Combinada" dentro de `/deportes/mi-apuesta`.

**Stack:** FastAPI, SQLAlchemy, Alembic, Postgres, pytest; Next.js, TypeScript, Playwright.

**Spec:** `docs/superpowers/specs/2026-12-15-deportes-combinadas-design.md`

## Restricciones globales

- Selecciones: `MIN_LEGS = 2`, `MAX_LEGS = 6`, cada una de un partido distinto
  y de un partido que no ha empezado al analizar.
- Veredicto: `Decision.recommend` solo si todas las selecciones lo son. Si no,
  `Decision.no_bet` con los índices de las que fallan. El tope de cuota (2,50
  por defecto) es por selección. Nunca hay un umbral ni un tope para la
  combinada entera.
- Cifras de la combinada:
  - `edge = Π(1 + edge_i) − 1`
  - `model_probability = Π p_i`
  - `market_probability = Π q_i`
  - Si una selección no tiene estimación, las tres son `None`.
  - Sin banda para la combinada.
- Cuota total = producto de las cuotas del usuario, redondeado a 3 decimales
  con `ROUND_HALF_UP`.
- Liquidación:
  - Una selección perdida pierde la combinada.
  - Una devuelta sale: la cuota vigente es la total entre el producto de las
    cuotas de las devueltas, redondeada a 3 decimales `ROUND_HALF_UP` antes de
    la ganancia.
  - Si todas se devuelven, la combinada queda devuelta.
  - La ganancia sale de `settlement.profit_cents` con la cuota vigente.
- Una corrección del resultado deja la combinada fuera de la liquidación
  automática, porque ya no está pendiente. Una corrección de la cuota total
  reemplaza la cuota registrada.
- Errores que rechazan el análisis entero llevan `detail.leg` (índice desde 0)
  con el código de la sencilla: `event_started`, `market_unavailable`,
  `not_evaluable`, el de jugador. Uno nuevo: `same_event`.
- Las combinadas entran a las estadísticas con deporte y mercado `"parlay"`
  (`PARLAY = "parlay"`), y la pantalla las llama "Combinadas".
- Las rutas nuevas van bajo `/sports`, con la misma regla de "Próximamente":
  la dependencia del router ya la aplica. Cada ruta con `{parlay_id}` tiene su
  caso de otra cuenta en `tests/api/test_seguridad.py`.
- Schema o endpoint que cambia: `npm run gen:types` en el mismo commit (skill
  `api-schema-sync`).
- Migración: solo en `sebasanalisis_migtest` (`upgrade head`, `check`,
  `downgrade -1`, `upgrade head`), nunca en la base local.
- Tests con el Postgres de Docker (puerto 5434). `ruff check .` y `mypy` en
  limpio. El motor, con mypy estricto.
- Lenguaje: "Combinada", "selección", "Apostar", "No apostar", "paga más que
  la estimación". Nunca "parley", "segura", "fija" ni `prediction`. Se revisa
  con la skill `terminologia-no-predictiva`.

## Puntos de revisión

1. **Un partido duplicado al ingerir datos.** `_renumber` borra la fila de un
   partido duplicado si no tiene nada que dependa de ella. Una selección de una
   combinada tiene que contar como algo que depende. Lo prueba la tarea 2.
2. **Una combinada con una selección perdida y otras sin jugar** queda perdida
   de inmediato, y su monto deja de contar en lo que está en juego. Lo prueban
   las tareas 1 y 5.
3. **Analizar, registrar y que después empiece un partido:** una combinada real
   se registra igual; una simulada se rechaza con `event_started`. Lo prueba
   la tarea 4.
4. **El mismo análisis registrado dos veces** da dos combinadas, cada una con
   su monto en el capital. Lo prueba la tarea 4.
5. **Una corrección de la cuota total seguida de una selección devuelta:** la
   cuota vigente es la corregida entre la devuelta. Lo prueban las tareas 1 y 5.

---

### Task 1: El motor de la combinada

**Files:**
- Create: `backend/app/engine/sports/parlay.py`
- Test: `backend/tests/engine/sports/test_parlay.py`

**Interfaces:**
- Produce (todo en `app/engine/sports/parlay.py`):
  - `PARLAY: str = "parlay"`, `MIN_LEGS: int = 2`, `MAX_LEGS: int = 6`
  - `total_odds(odds: Sequence[Decimal]) -> Decimal`: producto, 3 decimales, `ROUND_HALF_UP`.
  - `@dataclass(frozen=True) class ParlayEvaluation`, con estos campos:
    `decision: Decision`, `model_probability: float | None`,
    `market_probability: float | None`, `edge: float | None`,
    `failing: tuple[int, ...]`.
  - `combine(legs: Sequence[Evaluation]) -> ParlayEvaluation`.
  - `@dataclass(frozen=True) class ParlayOutcome`: `status: Settlement` y
    `effective_odds: Decimal`.
  - `settle_parlay(total: Decimal, legs: Sequence[tuple[Decimal, Settlement | None]]) -> ParlayOutcome | None`.
    Cada selección va como `(cuota, resultado)`; `None` es una selección
    pendiente. Devuelve `None` si todavía no se puede decidir: alguna
    pendiente y ninguna perdida.
- Consume: `Evaluation` y `Decision` de `engine/sports/evaluate.py`, y
  `Settlement` de `engine/sports/settlement.py`.

- [ ] **Paso 1: Tests que fallan** en `test_parlay.py`. Una ayuda
  `_ev(p, odds, *, q=None, edge=None, decision=Decision.recommend, p_void=0.0, missing=())`
  arma un `Evaluation` (`market_key="football.corners"`, `period=Period.full`).
  - `test_cuota_total_es_el_producto_redondeado`:
    `total_odds([Decimal("1.5"), Decimal("2.25")]) == Decimal("3.375")` y
    `total_odds([Decimal("1.333"), Decimal("1.777")]) == Decimal("2.369")`
    (2,368741 sube a 2,369).
  - `test_todas_pasan_apostar_y_el_edge_se_multiplica`: piernas `edge` 0,2
    (p .6, q .5) y 0,1 (p .55, q .5) dan `decision is Decision.recommend`,
    `edge == pytest.approx(0.32)`, `model_probability == pytest.approx(0.33)`,
    `market_probability == pytest.approx(0.25)` y `failing == ()`.
  - `test_una_que_no_pasa_no_apostar_y_se_nombra`: la segunda con
    `decision=Decision.no_bet` da `decision is Decision.no_bet` y
    `failing == (1,)`. Las cifras de conjunto se calculan igual.
  - `test_sin_estimacion_no_hay_numeros_de_conjunto`: una con
    `missing=("historial",)`, `p=None` y `edge=None` deja las tres cifras en
    `None`, `no_bet` y ese índice en `failing`.
  - `test_menos_de_dos_o_mas_de_seis_es_error`: `combine` con 1 o con 7 lanza `ValueError`.
  - `test_liquidar_todas_ganadas`:
    `settle_parlay(Decimal("3.000"), [(Decimal("2"), won), (Decimal("1.5"), won)]) == ParlayOutcome(won, Decimal("3.000"))`.
  - `test_una_perdida_pierde_aunque_falten`: `[(2, lost), (1.5, None)]` da `ParlayOutcome(lost, Decimal("3.000"))`.
  - `test_pendiente_sin_perdidas_no_decide`: `[(2, won), (1.5, None)]` da `None`.
  - `test_devuelta_sale_y_se_recalcula`: total 3,000 con `[(2, void), (1.5, won)]` da `ParlayOutcome(won, Decimal("1.500"))`.
  - `test_todas_devueltas`: `[(2, void), (1.5, void)]` da `ParlayOutcome(void, Decimal("1.000"))`.
    Con la cuota vigente en 1, `profit_cents` da 0 aunque se llame con `won`.
  - `test_cuota_corregida_y_devuelta`: total corregido `Decimal("4.123")` con
    `[(Decimal("1.7"), void), (Decimal("2.5"), won)]` da `effective_odds == Decimal("2.425")`
    (4,123 / 1,7 = 2,42529…).
- [ ] **Paso 2: Correrlos y ver que fallan:**
  `pytest tests/engine/sports/test_parlay.py -q`. Debe fallar con
  `ModuleNotFoundError`.
- [ ] **Paso 3: Implementar `parlay.py`.**
  - La docstring del módulo explica las fórmulas del spec: el `edge` es exacto
    por independencia y con devolución por selección.
  - `combine`:
    - Lanza `ValueError` fuera de [2, 6].
    - `failing` = los índices con `decision is not Decision.recommend`.
    - Las cifras salen en `None` si alguna selección tiene `model_probability`
      o `edge` en `None`.
  - `settle_parlay`:
    - Si alguna perdió, la combinada pierde, con la cuota vigente.
    - Si queda alguna pendiente, devuelve `None`.
    - Si todas se devolvieron, `void`, con cuota vigente `Decimal("1.000")`.
    - Si no, `won`, con la cuota vigente.
- [ ] **Paso 4: `pytest tests/engine/sports/test_parlay.py -q`** en verde, y
  `mypy` limpio.
- [ ] **Paso 5: Commit:** "Deportes: el motor de la combinada".

### Task 2: Las tablas de la combinada

**Files:**
- Modify: `backend/app/models/sports.py`, `backend/app/models/__init__.py`
- Create: `backend/app/db/migrations/versions/<rev>_sports_parlays.py` (con `down_revision = "b9e3c5a7d410"`)
- Modify: `backend/app/core/sports_ingest.py` (`_has_dependents`)
- Test: `backend/tests/api/test_sports_parlays.py` (archivo nuevo) y `backend/tests/api/test_sports_ingest.py`

**Interfaces:**
- Produce estos modelos (nombres de columnas a la manera de `SportsBet`):
  - `SportsParlayAnalysis`, tabla `sports_parlay_analyses`: `id`, `user_id`
    (FK users CASCADE), `decision` (String 10), `total_odds` (Numeric(14,3)),
    `model_probability`, `market_probability` y `edge` (Float, nulos),
    `created_at`.
  - `SportsParlayAnalysisLeg`, tabla `sports_parlay_analysis_legs`: `id`,
    `analysis_id` (FK CASCADE), `position` (int), `recommendation_id` (FK
    `sports_recommendations` CASCADE). Únicos `(analysis_id, position)`.
  - `SportsParlay`, tabla `sports_parlays`: `id`, `user_id` (FK CASCADE),
    `analysis_id` (FK SET NULL, nulo), `total_odds` (Numeric(14,3), check > 1),
    `effective_odds` (Numeric(14,3), nulo hasta liquidar), `stake_cents` (check
    > 0), `currency`, `simulated`, `status` (`enum_col(*SETTLEMENTS)`, por
    defecto `pending`), `profit_cents`, `settled_at`, `corrected_at`,
    `correction_reason` y `created_at`. Lleva los checks de liquidada y de
    corrección de `sports_bets`.
  - `SportsParlayLeg`, tabla `sports_parlay_legs`: `id`, `parlay_id` (FK
    CASCADE), `position`, `event_id` (FK `sports_events`, sin cascada, como
    `sports_bets`), `recommendation_id` (FK SET NULL), y además `market_key`,
    `period`, `set_number`, `line`, `selection`, `player_id`, `odds` (`_ODDS`)
    y `status` (por defecto `pending`). Únicos `(parlay_id, position)` y
    `(parlay_id, event_id)`.
  - `SportsParlayCorrection`, tabla `sports_parlay_corrections`: la forma de
    `SportsBetCorrection`, con `parlay_id`.
- Produce `_has_dependents(db, event)` en `sports_ingest.py`, que también
  cuenta `SportsParlayLeg`.

- [ ] **Paso 1: Tests que fallan.**
  - `test_sports_parlays.py::test_una_seleccion_por_partido`: insertar una
    combinada con dos selecciones del mismo partido lanza `IntegrityError`.
  - `test_sports_ingest.py::test_renumerar_no_borra_un_partido_con_una_combinada`:
    el mismo caso del test de duplicado que ya existe ("la que no tiene
    apuestas se borra"), pero el duplicado tiene solo una `SportsParlayLeg`.
    Ninguno se borra. Antes de escribirlo, buscar con grep el test de
    duplicados de la rama `deportes-tenis-numero-alternativo` y copiar su
    preparación.
- [ ] **Paso 2: Correrlos y ver que fallan** (los modelos todavía no existen).
- [ ] **Paso 3: Modelos, migración y `_has_dependents`.**
  - La migración se genera con autogenerate y se revisa a mano. Es solo de
    DDL.
  - Se prueba en `sebasanalisis_migtest` (`upgrade head`, `alembic check`,
    `downgrade -1`, `upgrade head`).
- [ ] **Paso 4: Correr los tests** de `test_sports_parlays.py` y de
  `test_sports_ingest.py`: todos en verde.
- [ ] **Paso 5: Commit:** "Deportes: las tablas de las combinadas".

### Task 3: Analizar una combinada

**Files:**
- Modify: `backend/app/schemas/sports.py`, `backend/app/api/v1/sports.py`
- Modify: `frontend/lib/api/openapi.json`, `frontend/lib/api/schema.d.ts` (con `npm run gen:types`)
- Test: `backend/tests/api/test_sports_parlays.py`

**Interfaces:**
- Consume `combine`, `total_odds`, `MIN_LEGS` y `MAX_LEGS` (tarea 1), y
  `SportsParlayAnalysis` y `SportsParlayAnalysisLeg` (tarea 2).
- Produce `POST /sports/parlays/evaluate`:
  - Pide `SportsParlayEvaluateRequest { legs: list[SportsEvaluateRequest] }`,
    con `min_length=2` y `max_length=6`.
  - Responde `SportsParlayEvaluationResponse`, con estos campos:
    - `id`: el id del análisis.
    - `decision`, `total_odds` (float), `model_probability`,
      `market_probability` y `edge`.
    - `failing_legs: list[int]`.
    - `legs: list[SportsParlayLegEvaluation]`, cada uno con
      `recommendation_id`, `event: SportsEventItem` y
      `evaluation: SportsEvaluationItem`.

- [ ] **Paso 1: Tests que fallan.** Usan `Liga`, `_ahora` y `deportes_abierto`
  de `deportes_util`, con dos partidos de la misma liga (`"A","B"` y
  `"C","D"`).
  - `test_analizar_combinada_guarda_cada_seleccion`: con dos selecciones de
    córners a 2,00 y 1,80, la respuesta trae `total_odds == 3.6` y `len(legs) == 2`.
    Hay dos filas en `sports_recommendations` con `mode == "user_bet"` y una
    fila de análisis con dos `SportsParlayAnalysisLeg` en orden. Además,
    `decision == "RECOMMEND"` si y solo si las dos `legs[i].evaluation.decision`
    son `"RECOMMEND"`.
  - `test_una_cuota_sobre_la_maxima_no_apostar`: la segunda selección a 3,00
    da `decision == "NO_BET"`, `1 in failing_legs` y la
    `legs[1].evaluation.max_odds == 2.5`.
  - `test_partido_repetido_rechaza_todo`: dos selecciones del mismo partido dan
    422 con `detail.code == "same_event"` y `detail.leg == 1`, y no se guarda
    ninguna fila.
  - `test_partido_empezado_rechaza_todo`: la segunda selección de un partido
    que empezó hace una hora da 409 con `event_started` y `leg == 1`, y no se
    guarda nada.
  - `test_una_o_siete_selecciones_422`.
- [ ] **Paso 2: Correrlos y ver que fallan** (404 en la ruta).
- [ ] **Paso 3: Implementar.**
  - Por cada selección se usan los ayudantes de la sencilla (`_visible_event`,
    `_check_option`, `_check_player`, `_check_not_started` y
    `_user_evaluation`), sin copiarlos.
  - Un `HTTPException` de una selección se vuelve a lanzar con `"leg": i`
    agregado a su `detail`.
  - El partido repetido se revisa antes de evaluar.
  - Todo se guarda en una sola transacción y al final: las filas `user_bet`
    (con `_user_bet_row`), el análisis y sus selecciones.
  - Correr `npm run gen:types` en `frontend/`.
- [ ] **Paso 4: Correr `pytest tests/api/test_sports_parlays.py -q`**: en
  verde.
- [ ] **Paso 5: Commit**, con los tipos generados: "Deportes: analizar una
  combinada".

### Task 4: Registrar la combinada y contarla en el capital

**Files:**
- Modify: `backend/app/core/sports_bets.py`, `backend/app/api/v1/sports.py`, `backend/app/schemas/sports.py`
- Modify: los tipos generados
- Test: `backend/tests/api/test_sports_parlays.py`

**Interfaces:**
- Produce, en `core/sports_bets.py`:
  - `user_parlays(db, user_id, simulated) -> list[SportsParlay]`, por
    `created_at` y luego `id`.
  - `parlay_record(p: SportsParlay) -> BetRecord`: `sport=PARLAY`,
    `market_key=PARLAY`, y `odds = effective_odds or total_odds`.
  - `summary`, `account_state` y `balances_after` reciben un argumento nuevo,
    `parlays: Sequence[SportsParlay] = ()`, y lo suman a lo de las sencillas.
    `balances_after` devuelve también los ids de las combinadas.
  - Todos los llamadores de `api/v1/sports.py` pasan `user_parlays(...)`.
- Produce `POST /sports/parlays`:
  - Pide `SportsParlayCreate { analysis_id, stake_cents, simulated=False }`.
  - Responde 201 con `SportsParlayItem`, con estos campos: `id`,
    `total_odds`, `effective_odds`, `stake_cents`, `currency`, `simulated`,
    `status`, `profit_cents`, `balance_after_cents`, `created_at`,
    `settled_at`, `corrected_at`, `correction_reason`, `corrections` (la
    forma de la sencilla) y `legs`. Cada selección de `legs` lleva `event`,
    `market_key`, `period`, `set_number`, `line`, `selection`, `player_id`,
    `player_name`, `odds` y `status`.

- [ ] **Paso 1: Tests que fallan.**
  - `test_registrar_cuenta_una_vez_en_lo_que_esta_en_juego`: con el capital
    de `CAPITAL` y una combinada de 2.000, `GET /sports/bankroll` da
    `real.open_exposure_cents == 2000`.
  - `test_mismo_analisis_dos_veces`: se registra dos veces el mismo análisis.
    Salen dos combinadas, y lo que está en juego queda en 4.000.
  - `test_limite_de_perdida_cuenta_las_combinadas`: con un límite de 5.000 y
    dos combinadas perdidas de 2.000 (se escribe la fila, como `_liquidar`),
    una tercera de 2.000 da 409 `loss_limit`.
  - `test_analisis_de_otra_cuenta_404`.
  - `test_simulada_con_un_partido_empezado_409`: después de analizar, se
    adelanta la hora al inicio de un partido. La simulada da 409
    `event_started`; la real se registra (201).
  - `test_sin_capital_409_bankroll_not_configured`.
- [ ] **Paso 2: Correrlos y ver que fallan.**
- [ ] **Paso 3: Implementar.**
  - Usar el mismo candado del capital que la sencilla (`get_bankroll(..., lock=True)`)
    y los mismos códigos y mensajes de límite (`_STOP_MESSAGES`).
  - La moneda es la del capital.
  - Las selecciones se copian de las filas de recomendación del análisis.
  - Correr `npm run gen:types`.
- [ ] **Paso 4: Tests en verde**: `test_sports_parlays.py` y
  `test_sports_bets.py` completo (que nada de las sencillas cambió).
- [ ] **Paso 5: Commit:** "Deportes: registrar una combinada".

### Task 5: Liquidar las combinadas

**Files:**
- Modify: `backend/app/core/sports_settlement.py`
- Test: `backend/tests/api/test_sports_parlays_settlement.py`

**Interfaces:**
- Consume `settle_parlay` (tarea 1) y `SportsParlay` y `SportsParlayLeg`
  (tarea 2).
- Produce `settle_parlays(db: Session, now: datetime) -> int` en
  `sports_settlement.py`, que `settle_pending` llama al final y que suma a su
  conteo.
  - Liquida las selecciones pendientes con los mismos criterios de partido
    cerrado, de abierto a los 7 días y de jugador tarde que hoy usan las
    sencillas. Para eso, la selección de partidos de `settle_pending` incluye
    también los que tienen una `SportsParlayLeg` pendiente.
  - Después cierra las combinadas `pending` que `settle_parlay` ya puede
    decidir: `status`, `effective_odds`, `profit_cents` y `settled_at`.
  - Bloquea con `FOR UPDATE SKIP LOCKED`.

- [ ] **Paso 1: Tests que fallan.**
  - Cada test arma la combinada escribiendo las filas directamente, con
    mercado `football.goals`, línea 2.5 y `over`, y cierra el partido
    escribiendo `status="finished"` y el marcador. Luego llama a
    `settle_pending(db, ahora)`.
  - `test_ganada_con_todas_ganadas`: marcadores 2-1 y 3-0, cuotas 2,00 y
    1,50, monto 1.000. Resultado: `won`, `effective_odds == Decimal("3.000")`
    y `profit_cents == 2000`.
  - `test_perdida_apenas_pierde_una`: el primer partido termina 0-0 y el
    segundo sigue programado. La combinada queda `lost` con `-1000`, y la
    segunda selección sigue `pending`.
  - `test_aplazado_sale_y_se_recalcula`: el primero `postponed` y el segundo
    2-1. Resultado: `won`, `effective_odds == Decimal("1.500")` y `profit_cents == 500`.
  - `test_cuota_corregida_y_devuelta`: `total_odds` corregido a `4.123` en la
    fila y la primera selección a 1,70 aplazada. Resultado:
    `effective_odds == Decimal("2.425")`.
  - `test_corregida_a_mano_no_se_toca`: una combinada ya `won` por
    corrección, con selecciones pendientes que luego se pierden, sigue `won`.
- [ ] **Paso 2: Correrlos y ver que fallan.**
- [ ] **Paso 3: Implementar `settle_parlays`**, reutilizando `_settle_row` para
  cada selección.
- [ ] **Paso 4: Tests en verde**: `test_sports_parlays_settlement.py` y
  `test_sports_ingest.py`, que también liquida.
- [ ] **Paso 5: Commit:** "Deportes: liquidar las combinadas".

### Task 6: Historial, estadísticas y corrección

**Files:**
- Modify: `backend/app/api/v1/sports.py`, `backend/app/schemas/sports.py`, `backend/app/models/sports.py` (si hace falta), los tipos generados
- Test: `backend/tests/api/test_sports_parlays.py`, `backend/tests/api/test_seguridad.py`

**Interfaces:**
- Produce:
  - `SportsBetListResponse.parlays: list[SportsParlayItem]`, de la más
    reciente a la más vieja.
  - `SportsMarketTotals.sport: SportName | Literal["parlay"]`.
  - `PATCH /sports/parlays/{parlay_id}` con `SportsBetCorrection`. Es la misma
    forma de la sencilla y la misma bitácora, pero en
    `sports_parlay_corrections`.
- La cuota corregida reemplaza `total_odds`. Si ya estaba liquidada, la
  ganancia se recalcula con la cuota vigente, que es la nueva total dividida
  entre las cuotas de las selecciones devueltas.

- [ ] **Paso 1: Tests que fallan.**
  - `test_historial_trae_las_combinadas_con_sus_selecciones`.
  - `test_estadisticas_fila_parlay`: una combinada ganada da una fila
    `by_market` con `sport == "parlay"` y `market_key == "parlay"`,
    `won == 1` y `won_expected_by_odds == pytest.approx(1/3)` para una cuota de
    3,000. `evolution` incluye su punto.
  - `test_corregir_resultado_y_cuota`: corregir el resultado a `won` con la
    cuota total en 3,0, y después la cuota a 4,0, da `profit_cents == 3000`
    para 1.000. Quedan dos filas de corrección.
  - `test_correccion_pide_motivo`.
  - En `test_seguridad.py`, `test_combinada_de_otra_cuenta_da_404`: toda ruta
    de `/sports` con `{parlay_id}` responde 404 a otra cuenta, y la combinada
    queda igual. Sigue el patrón de `test_apuesta_de_otra_cuenta_da_404`.
- [ ] **Paso 2: Correrlos y ver que fallan.**
- [ ] **Paso 3: Implementar** y correr `npm run gen:types`.
- [ ] **Paso 4: Tests en verde**, y además la suite completa del backend:
  `pytest -q`, `ruff check .` y `mypy`.
- [ ] **Paso 5: Commit:** "Deportes: historial, estadísticas y corrección de
  las combinadas".

### Task 7: La pantalla de la combinada

**Files:**
- Modify: `frontend/lib/api-client.ts` (`sportsApi.evaluateParlay`, `registerParlay`, `correctParlay`), `frontend/lib/types/sports.ts` (reexportar los tipos nuevos)
- Create: `frontend/components/deportes/LegFields.tsx` (los campos de una selección, sacados de `mi-apuesta/page.tsx` sin cambiar su comportamiento)
- Create: `frontend/components/deportes/ParlayBuilder.tsx`, `frontend/components/deportes/ParlayCard.tsx`
- Modify: `frontend/app/deportes/mi-apuesta/page.tsx`
- Modify: `frontend/e2e/helpers.ts`, `frontend/e2e/deportes.spec.ts`

**Interfaces:**
- Consume los endpoints de las tareas 3 y 4.
- Produce:
  - `LegFields`, un componente controlado de una selección. La forma
    sencilla y cada selección de la combinada lo usan.
  - `ParlayCard({ result, bankroll, onRegistered })`, con
    `data-testid="tarjeta-combinada"`.

- [ ] **Paso 1: Tests que fallan** en `deportes.spec.ts`. Usan dos partidos
  sembrados con `sportsFixture("favorable")` (cada uno de su propia liga).
  - `test("analizar y registrar una combinada simulada")`:
    1. En `/deportes/mi-apuesta`, el botón "Combinada" muestra dos selecciones.
    2. Se llenan las dos: más de 9,5 córners a 2,40 y 2,30.
    3. Con "Analizar la combinada", la `tarjeta-combinada` muestra la "Cuota
       total 5,52" y la línea "Una combinada multiplica también el margen de
       la casa".
    4. Luego "Registrar combinada", con la casilla de simulada.
    5. En `/deportes/estadisticas`, pestaña "Simuladas", el historial muestra
       "Combinada" con las dos selecciones al desplegarla.
  - `test("una combinada con una selección sobre la cuota máxima dice No apostar y cuál")`:
    la segunda a 3,00 da "No apostar" en la tarjeta, y la selección 2 marcada
    con el motivo de la cuota máxima.
  - `test("el mismo partido dos veces lo rechaza y marca la selección")`.
  - Se agrega `sportsParlay(request, headers, partidos, opts)` en `helpers.ts`
    para la tarea 8 (analiza y registra por la API).
- [ ] **Paso 2: Correrlos y ver que fallan.**
- [ ] **Paso 3: Implementar.**
  - Un `SportTabs` arriba, con la etiqueta "Tipo de apuesta" y las opciones
    "Sencilla" y "Combinada". "Sencilla" queda como hoy.
  - `ParlayBuilder` arranca con 2 selecciones. "Agregar selección" llega hasta
    6 y "Quitar" no baja de 2. Un error de la API con `detail.leg` se pinta en
    esa selección.
  - `ParlayCard` muestra:
    - el veredicto;
    - la cuota total, la estimación junto a la probabilidad de la cuota (la
      pareja), y lo que paga de más;
    - la línea fija de la combinada y la de deportes;
    - una fila por selección con su veredicto y su motivo, reutilizando los
      textos de `AnalysisCard` para el motivo;
    - al pie, el registro: monto por defecto `bankroll.real.next_stake_cents`,
      la casilla de simulada y el estado de parar como en `BetForm`.
  - Revisar el copy con la skill `terminologia-no-predictiva`.
- [ ] **Paso 4: Playwright en verde**:
  `npx playwright test e2e/deportes.spec.ts --project=chromium -g "combinada"`.
  También lint y typecheck.
- [ ] **Paso 5: Commit:** "Deportes: la pantalla de la combinada".

### Task 8: Las combinadas en el historial, las estadísticas, el menú y el inicio

**Files:**
- Modify: `frontend/app/deportes/estadisticas/page.tsx`, `frontend/lib/sports.ts` (`sportLabel` y `marketLabel` de `"parlay"`, y `recentProfitCents` y `latestBetAt`, que aceptan también combinadas), `frontend/app/deportes/page.tsx`, `frontend/components/deportes/SportsSummary.tsx`, `frontend/app/dashboard/page.tsx`
- Test: `frontend/e2e/deportes.spec.ts`

- [ ] **Paso 1: Tests que fallan.**
  - Con una combinada real pendiente (registrada por `sportsParlay`) y sin
    sencillas, el menú dice "1 apuesta pendiente" y el inicio muestra
    `resumen-deportes` con "1 pendiente".
  - En estadísticas, "Por deporte y mercado" tiene una fila "Combinadas".
  - El filtro "Pendientes" del historial muestra la combinada.
- [ ] **Paso 2: Correrlos y ver que fallan.**
- [ ] **Paso 3: Implementar.**
  - El historial junta las sencillas y las combinadas, de la más reciente a la
    más vieja.
  - La fila de la combinada lleva "Combinada · N selecciones", la cuota total
    (y la vigente si cambió), el monto, el estado, la ganancia y el saldo.
    Debajo, un `<details>` con las selecciones y su resultado, y "Corregir"
    con `correctParlay`.
  - En el menú y el inicio, las pendientes y los últimos 7 días cuentan las
    combinadas.
- [ ] **Paso 4: La suite completa de Playwright en verde**, más lint y
  typecheck.
- [ ] **Paso 5: Commit:** "Deportes: las combinadas en el historial, las
  estadísticas y el inicio".

### Task 9: Cierre

- [ ] **Paso 1:** las suites completas: `pytest -q`, `ruff check .` y `mypy`
  en `backend/`, y `npx playwright test` en `frontend/`. Si algo falla, se
  copia la salida tal cual.
- [ ] **Paso 2:** la migración otra vez en `sebasanalisis_migtest`, desde
  cero (`upgrade head`, `check`, `downgrade -1`, `upgrade head`).
- [ ] **Paso 3:** documentos.
  - `docs/HOJA_DE_RUTA.md`: un párrafo en la Fase 6 con las reglas de las
    combinadas.
  - `docs/ARQUITECTURA_Y_ESTADISTICA.md` §0: "Combinada" y "selección" como
    términos permitidos, y "parley" como no permitido, junto a "combinada
    segura".
  - `CLAUDE.md`: una viñeta en la Fase 6 con la regla del veredicto (opción
    A) y la de liquidación.
- [ ] **Paso 4:** push por HTTPS de `deportes-combinadas`. El PR lo abre el
  usuario.
