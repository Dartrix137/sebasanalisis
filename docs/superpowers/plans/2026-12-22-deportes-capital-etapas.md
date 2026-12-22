# Capital de deportes, movimientos y etapas: plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Objetivo:** que el usuario retire, recargue y empiece etapas nuevas de su capital de deportes, sin borrar ni alterar su historial.

**Arquitectura:** cada cuenta (real y simulada) tiene etapas numeradas, con una sola abierta. Apuestas y combinadas apuntan a su etapa con `stage_id`. El saldo se deriva siempre en el motor puro, y la pérdida del límite sale del resultado de la etapa, nunca de los movimientos.

**Stack:** FastAPI, SQLAlchemy, Alembic, PostgreSQL, pytest; Next.js, TypeScript, Playwright.

**Spec:** `docs/superpowers/specs/2026-12-22-deportes-capital-etapas-design.md`

## Restricciones globales

- Montos en centavos enteros, máximo `10**13` por campo. Reales y simuladas nunca se mezclan.
- Una etapa nueva se abre de inmediato, también con el límite de pérdida alcanzado.
- Los movimientos no cambian la pérdida, el rendimiento ni el margen del límite.
- `engine/` puro, con `mypy` estricto. Los schemas heredan de `ApiModel`.
- `npm run gen:types` en el mismo commit que cualquier cambio de schema, endpoint o docstring de endpoint.
- Las migraciones se prueban en una base desechable, nunca con `downgrade` sobre la de desarrollo.
- Textos según la skill `terminologia-no-predictiva`; nunca "recuperar" como promesa.
- Rama `deportes-capital-etapas`. No se mezcla a `main`: al mezclar se despliega, y eso lo hace el usuario.

## Lo que más puede fallar

Cada línea tiene su prueba en la tarea indicada.

- Doble clic en "Empezar una etapa nueva": no abre dos etapas (tarea 3).
- Corregir a perdida una apuesta después de retirar: el saldo disponible puede quedar negativo; se muestra capital agotado, sin error (tarea 3).
- Una combinada pendiente pasa a la etapa nueva igual que una sencilla (tarea 3).
- Apuesta proporcional después de un retiro: el monto sugerido baja con el saldo (tarea 1).
- Anular dos veces el mismo movimiento, o uno de una etapa cerrada: 409 y nada cambia (tarea 3).

## Archivos

| Archivo | Responsabilidad |
|---|---|
| `backend/app/engine/sports/bankroll.py` | Saldo, límites y evolución de una etapa |
| `backend/app/models/sports.py` | `SportsBankrollStage`, `SportsBankrollMovement`, `stage_id` |
| `backend/app/core/sports_bets.py` | Lectura de etapas y estado de la cuenta |
| `backend/app/core/sports_stages.py` (nuevo) | Abrir etapa, anotar y anular movimientos |
| `backend/app/api/v1/sports.py`, `schemas/sports.py` | Rutas y contratos |
| `frontend/components/deportes/BankrollAccount.tsx` (nuevo) | Bloque de una cuenta: saldo, acciones, movimientos, etapas |
| `frontend/app/deportes/capital/page.tsx` | Configuración y los dos bloques |
| `frontend/app/deportes/estadisticas/page.tsx`, `BalanceChart.tsx` | Selector de etapa y movimientos en la gráfica |

---

### Tarea 1: motor puro

**Archivos:** modificar `backend/app/engine/sports/bankroll.py`; probar en `backend/tests/engine/sports/test_sports_bankroll.py`.

**Interfaces que produce:**

```python
class MovementKind(str, Enum):  # deposit, withdrawal

@dataclass(frozen=True)
class Movement:
    kind: MovementKind
    amount_cents: int
    at: datetime

# `profit_cents` es el resultado de la etapa; reemplaza a `initial_cents`.
max_stake_cents(balance_cents, profit_cents, loss_limit_cents, open_exposure_cents, max_exposure_cents) -> int
stop_reason(balance_cents, profit_cents, loss_limit_cents, open_exposure_cents, max_exposure_cents, next_stake_cents) -> StopReason | None
near_loss_limit(profit_cents, loss_limit_cents) -> bool

summarize(bets, *, initial_cents: int, movements: Sequence[Movement] = ()) -> Summary
# Summary suma `movements_cents: int` (recargas menos retiros)
# BalancePoint suma `kind: Literal["bet", "deposit", "withdrawal"]`
```

- [ ] **Paso 1: adaptar las pruebas existentes** a las firmas nuevas (`profit = saldo − inicial`), sin cambiar ningún resultado esperado.
- [ ] **Paso 2: escribir las pruebas nuevas.**

```python
def test_los_movimientos_cambian_el_saldo_y_no_el_resultado():
    s = summarize(
        [_bet("lost", 2000, "2.000", -2000, horas=2)], initial_cents=10_000,
        movements=[Movement(MovementKind.withdrawal, 3000, T0 + timedelta(hours=1)),
                   Movement(MovementKind.deposit, 500, T0 + timedelta(hours=3))])
    assert (s.balance_cents, s.movements_cents, s.total.profit_cents, s.total.roi) == (5500, -2500, -2000, -1.0)
    assert [(p.kind, p.balance_cents) for p in s.evolution] == [
        ("withdrawal", 7000), ("bet", 5000), ("deposit", 5500)]

def test_un_retiro_no_gasta_el_limite_de_perdida():
    # Perdió 2.000 de 5.000: caben 3.000, con el saldo en 8.000 o, tras retirar, en 4.000.
    assert max_stake_cents(8000, -2000, 5000, 0, None) == 3000
    assert max_stake_cents(4000, -2000, 5000, 0, None) == 3000

def test_una_recarga_no_amplia_el_limite_de_perdida():
    assert stop_reason(50_000, -5000, 5000, 0, None, 1) is StopReason.loss_limit

def test_proporcional_baja_tras_un_retiro():
    assert (stake_cents("proportional", Decimal(5), 10_000), stake_cents("proportional", Decimal(5), 4000)) == (500, 200)
```

- [ ] **Paso 3:** `cd backend && pytest tests/engine/sports/test_sports_bankroll.py -v`. Fallan por las firmas.
- [ ] **Paso 4: implementar.** En la evolución, a igual hora va primero el movimiento. Actualizar el docstring del módulo.
- [ ] **Paso 5:** repetir la prueba y `mypy`: pasan. Los llamadores de `core/sports_bets.py` pasan `profit_cents` en este mismo commit, y `pytest tests/api/test_sports_bets.py` sigue verde.
- [ ] **Paso 6:** commit "Deportes: el límite de pérdida sale del resultado, no del saldo".

### Tarea 2: etapas en la base

**Archivos:** modificar `models/sports.py`, `models/__init__.py`, `core/sports_bets.py`, `api/v1/sports.py`, `schemas/sports.py`, y las pruebas que crean `SportsBet` o `SportsParlay` a mano (`test_sports_ingest.py`, `test_sports_parlays.py`, `test_sports_parlays_settlement.py`, `test_sports_players.py`); crear tres migraciones en `backend/app/db/migrations/versions/`.

**Interfaces que produce:**

- `SportsBankrollStage`: `id`, `user_id` (FK a `users`, CASCADE), `simulated`, `number`, `initial_cents` (> 0), `started_at`, `closed_at`. Único `(user_id, simulated, number)`; índice único parcial `(user_id, simulated) WHERE closed_at IS NULL`.
- `SportsBankrollMovement`: `id`, `stage_id` (FK, CASCADE), `kind`, `amount_cents` (> 0), `created_at`, `voided_at`.
- `SportsBet.stage_id` y `SportsParlay.stage_id`: obligatorios, con índice y FK con CASCADE.
- En `core/sports_bets.py`: `open_stage(db, user_id, simulated) -> SportsBankrollStage` y `stage_movements(db, stage_id) -> list[Movement]` (sin los anulados). `account_state` y `summary` reciben la etapa y solo sus apuestas y movimientos. `balances_after` devuelve el saldo tras cada apuesta dentro de su propia etapa.
- `SportsBankrollUpdate` (cuerpo del `PUT`): los campos de hoy, con `initial_cents: int | None = None`. `SportsBankrollSettings` (respuesta) pierde `initial_cents`.
- En `deportes_util.py`: `etapa(db, user_id, simulated=False) -> uuid.UUID`, que devuelve la etapa abierta o la crea.

- [ ] **Paso 1: pruebas en `test_sports_bets.py`.**

```python
def test_configurar_abre_la_etapa_1_de_las_dos_cuentas(...):
    # dos filas en sports_bankroll_stages: (False, 1, 10_000) y (True, 1, 10_000)
def test_sin_capital_inicial_la_primera_vez_422(...):    # code "initial_required"
def test_otro_capital_inicial_despues_409(...):          # code "initial_locked"; con el mismo valor o sin él, 200
```

- [ ] **Paso 2:** correrlas; fallan.
- [ ] **Paso 3: modelos y migraciones.** `down_revision` según `alembic heads`.
  1. Tablas nuevas y `stage_id` opcional.
  2. Backfill: por cada `sports_bankrolls`, etapa 1 real y simulada con su `initial_cents` y `started_at = created_at`; `stage_id` de cada apuesta y combinada según `simulated`. El downgrade pone `stage_id` en null y borra las etapas.
  3. `stage_id` obligatorio y retiro de `sports_bankrolls.initial_cents`. El downgrade recrea la columna con el valor de la etapa 1 real.
- [ ] **Paso 4: API.** El `PUT` crea las etapas la primera vez; registrar una apuesta o combinada guarda la etapa abierta de su cuenta. En `correct_bet` y `correct_parlay`, tomar el candado del capital **antes** que el de la apuesta; sin capital, 404.
- [ ] **Paso 5: probar las migraciones** con `DATABASE_URL` a una base desechable. Subir hasta antes de la primera; insertar por SQL una cuenta con capital de 10.000, una apuesta perdida de −2.000, una combinada ganada de +1.000 y una simulada pendiente; `upgrade head`. Se espera un saldo real de 9.000 y la simulada en su propia etapa. Bajar las tres: `initial_cents` vuelve a 10.000. Subir otra vez y borrar la base.
- [ ] **Paso 6:** `pytest`, `ruff check .` y `mypy` pasan; `npm run gen:types`. En el formulario, `capital/page.tsx` manda `initial_cents` solo la primera vez; `npx tsc --noEmit` pasa.
- [ ] **Paso 7:** commit "Deportes: el capital se organiza en etapas".

### Tarea 3: movimientos y etapa nueva en la API

**Archivos:** crear `backend/app/core/sports_stages.py`; modificar `api/v1/sports.py` y `schemas/sports.py`; probar en `backend/tests/api/test_sports_stages.py` (nuevo) y `test_seguridad.py`.

**Interfaces que produce** (las tres rutas responden `SportsBankrollResponse`):

| Ruta | Cuerpo | Errores 409 |
|---|---|---|
| `POST /sports/bankroll/movements` | `{simulated, kind, amount_cents}` | `bankroll_not_configured`, `exceeds_available` (con `available_cents`) |
| `POST /sports/bankroll/movements/{movement_id}/void` | — | `already_voided`, `stage_closed`, `exceeds_available` |
| `POST /sports/bankroll/stages` | `{simulated, initial_cents}` | `bankroll_not_configured`, `initial_below_exposure` (con `open_exposure_cents`) |

`SportsBankrollState` suma:

```python
stage_number: int
stage_started_at: datetime
initial_cents: int
profit_cents: int
movements_cents: int
stage_unused: bool              # sin apuestas ni movimientos, tampoco anulados
movements: list[SportsMovementItem]        # id, kind, amount_cents, created_at, voided_at; recientes primero
previous_stages: list[SportsStageItem]     # number, initial_cents, final_cents, profit_cents, movements_cents, started_at, closed_at; recientes primero
all_stages_profit_cents: int
```

- [ ] **Paso 1: pruebas.** Con `CAPITAL` (inicial 10.000, límite 5.000):

```python
def test_retirar_y_recargar_no_tocan_la_perdida(...):
    # pierde 2.000, retira 3.000 y recarga 1.000 -> saldo 6.000, profit -2.000, max_stake 3.000
def test_retiro_mayor_que_lo_disponible_409(...):
    # pendiente de 2.000: retirar 8.001 -> exceeds_available con 8.000; retirar 8.000 -> 201
def test_etapa_nueva_de_inmediato_con_el_limite_alcanzado(...):
    # pierde 5.000 (stop_reason loss_limit); etapa de 4.000 -> stop_reason None y registrar 2.000 da 201
    # previous_stages[0]: inicial 10.000, final 5.000, profit -5.000; all_stages_profit_cents -5.000
def test_las_pendientes_pasan_a_la_etapa_nueva(...):
    # una sencilla y una combinada pendientes de 1.000: open_exposure 2.000 en la etapa 2
    # al ganar la sencilla (+1.000), sube el saldo de la etapa 2 y la etapa 1 no cambia
def test_etapa_menor_que_lo_que_esta_en_juego_409(...):
def test_repetir_etapa_nueva_no_abre_dos(...):
    # dos POST iguales seguidos -> stage_number 2 y una sola etapa anterior
def test_etapa_sin_usar_cambia_su_monto(...):
    # recién configurado, POST 7.000 -> stage_number 1, initial 7.000
def test_corregir_una_apuesta_de_una_etapa_cerrada_no_mueve_el_saldo_actual(...):
def test_corregir_a_perdida_tras_retirar_deja_capital_agotado(...):
    # gana 2.000, retira 12.000, corrige a perdida -> saldo -4.000, stop_reason bankroll_exhausted, GET 200
def test_anular(...):
    # anular un retiro devuelve el saldo; repetirlo -> already_voided
    # recarga ya retirada -> exceeds_available; movimiento de etapa cerrada -> stage_closed
def test_la_simulada_no_toca_la_real(...):
def test_moneda_fija_con_movimientos(...):  # currency_locked
```

- [ ] **Paso 2:** en `test_seguridad.py`, `test_movimiento_de_otra_cuenta_da_404`, con el patrón de `test_apuesta_de_otra_cuenta_da_404` sobre toda ruta con `{movement_id}`.
- [ ] **Paso 3:** correrlas; fallan.
- [ ] **Paso 4: implementar `sports_stages.py`**, sin commit propio (lo hace la ruta):

```python
def add_movement(db, bankroll, simulated: bool, kind: MovementKind, amount_cents: int) -> SportsBankrollMovement
def void_movement(db, bankroll, movement_id: uuid.UUID, now: datetime) -> None
def start_stage(db, bankroll, simulated: bool, initial_cents: int, now: datetime) -> SportsBankrollStage
```

  Las tres con el capital ya bloqueado. `start_stage`: si la etapa está sin usar, cambia `initial_cents`; si no, la cierra, hace `flush` (índice parcial), abre la siguiente y mueve las pendientes con `UPDATE ... WHERE status = 'pending'`. Ese `UPDATE` espera a la liquidación programada y vuelve a mirar el estado. Los errores son excepciones propias que la ruta traduce.
- [ ] **Paso 5:** `pytest`, `ruff check .`, `mypy`, `npm run gen:types`: todo pasa.
- [ ] **Paso 6:** commit "Deportes: retiros, recargas y etapa nueva".

### Tarea 4: estadísticas e historial por etapa

**Archivos:** `api/v1/sports.py`, `schemas/sports.py`; pruebas en `test_sports_stages.py`, y las de estadísticas que ya existen.

**Interfaces que produce:** `GET /sports/stats` y `GET /sports/bets` con `stage: int | None` (≥ 1; una que no existe da 404). `SportsStatsResponse` suma `stage: int | None`, `stages: list[int]` y `movements_cents: int | None`; `SportsBalancePoint` suma `kind`; `SportsBetItem` y `SportsParlayItem` suman `stage_number: int`.

- [ ] **Paso 1: pruebas.**

```python
def test_estadisticas_de_una_etapa(...):   # solo sus apuestas; la evolución trae el retiro con kind "withdrawal"
def test_estadisticas_de_todas(...):       # totales de las dos; initial, balance y movements en None, evolution []
def test_historial_por_etapa(...):         # stage=1 filtra; sin stage, todas, cada una con el saldo de su etapa
def test_etapa_inexistente_404(...):
```

- [ ] **Paso 2:** correrlas; fallan. **Paso 3:** implementar. Las pruebas viejas que leen `initial_cents`, el saldo o la evolución piden `stage=1`.
- [ ] **Paso 4:** `pytest`, `ruff`, `mypy`, `gen:types`; commit "Deportes: estadísticas por etapa".

### Tarea 5: pantalla de Gestión de capital

**Archivos:** crear `BankrollAccount.tsx`; modificar `capital/page.tsx`, `StakePanel.tsx`, `lib/api-client.ts`, `lib/types/sports.ts`; probar en `frontend/e2e/deportes.spec.ts`.

**Interfaces que produce:** `sportsApi.addMovement(token, body)`, `voidMovement(token, id)`, `startStage(token, body)`; `BankrollAccount({ state, settings, simulated, onChange })`, donde `onChange` recibe el `SportsBankrollResponse` nuevo.

- [ ] **Paso 1: pruebas de Playwright.**
  - Retirar 20.000 de 100.000: saldo 80.000, "Resultado de apuestas" en 0 y el retiro en la lista. Anularlo: saldo 100.000 y el movimiento tachado.
  - Con una apuesta perdida, etapa nueva de 50.000: pide confirmación, el saldo queda en 50.000 y la etapa 1 sale en "Etapas anteriores" con su pérdida.
  - Con la etapa sin usar, el botón dice "Cambiar el capital inicial".
- [ ] **Paso 2: implementar** el bloque de la spec. Las acciones abren un formulario en la misma tarjeta, nunca un `confirm()` del navegador, y el botón queda deshabilitado mientras responde. Textos fijos:
  - Movimientos: "Solo lo anotas aquí: Sebasanálisis no mueve dinero."
  - Etapa nueva: "La etapa actual se cierra y queda guardada con su resultado. Empezar otra no borra ni recupera lo perdido, y no se puede deshacer."
  - Con pendientes: "Tus apuestas pendientes pasan a la etapa nueva."
  - Resultado acumulado: "Resultado de todas tus etapas".
- [ ] **Paso 3:** en `StakePanel`, el aviso de parar cambia "Subir el límite o reponer el capital" por "Subir el límite, recargar o empezar otra etapa". No lleva botón ni enlace a la etapa nueva.
- [ ] **Paso 4:** Playwright de deportes, `npm run lint` y `npx tsc --noEmit` pasan. Mirar la pantalla en ancho de celular (375 px) y de escritorio. Commit "Deportes: pantalla de capital con etapas y movimientos".

### Tarea 6: pantalla de Mis estadísticas

**Archivos:** `estadisticas/page.tsx`, `BalanceChart.tsx`, `lib/api-client.ts`; probar en `deportes.spec.ts`.

- [ ] **Paso 1: pruebas de Playwright.** Con una etapa no hay selector. Con dos, abre en la actual; la etapa 1 muestra sus apuestas y "Todas" no muestra saldo ni gráfica. Un retiro sale en "Ver los datos" como "Retiro".
- [ ] **Paso 2: implementar.** La primera carga pide `stats` sin etapa, lee `stages` y pide la última; `bets` va con la misma etapa. Cambiar entre reales y simuladas vuelve a la etapa actual de esa cuenta. Una etapa sin apuestas pero con anteriores conserva el selector en vez de mostrar solo el aviso de vacío. La gráfica marca los movimientos con un punto hueco, y la tabla suma la columna "Qué fue" (Apuesta, Recarga, Retiro).
- [ ] **Paso 3:** Playwright, lint y tipos pasan; commit "Deportes: estadísticas por etapa en pantalla".

### Tarea 7: documentos y verificación final

- [ ] **Paso 1:** actualizar `CLAUDE.md` (Fase 6: etapas, movimientos, sin espera, `stage_id` explícito, orden de candados), §8.5 de `docs/PLATAFORMA_COMPLETA.md`, `docs/HOJA_DE_RUTA.md`, `docs/deportes/manual-de-deportes.md` y `docs/borradores/politica-de-datos-deportes.md` (etapas, recargas y retiros como datos guardados).
- [ ] **Paso 2:** suite completa: `pytest`, `ruff check .`, `mypy`, `npm run lint`, `npx tsc --noEmit`, `npm run build`, Playwright, y `gen:types` sin diferencias.
- [ ] **Paso 3:** commit "Deportes: documentos del capital por etapas". Avisar al usuario que, si ya publicó la política de datos de deportes, estos datos nuevos piden otra versión.
