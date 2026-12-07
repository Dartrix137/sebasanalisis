# Mesas de los jugadores en el admin — Plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Que el administrador vea, desde el detalle de una cuenta en `/admin/usuarios`, las mesas de ese usuario: cuántos números tiene cada una, cuántas veces el motor recomendó o dijo "No apostar", y, al abrir una mesa, cada número con la respuesta que dio el motor después de él.

**Architecture:** Dos endpoints de solo lectura en un router nuevo, `app/api/v1/admin_sessions.py`, montado en `main.py` junto a `admin_users`. Los conteos salen de una sola consulta agregada sobre `spins` y `statistical_suggestions` (sin N+1). En el frontend, un componente `components/admin/UserSessions.tsx` reemplaza el dato suelto "Mesas" del detalle de la cuenta. No escribe nada, así que no deja fila en la bitácora.

**Tech Stack:** FastAPI, SQLAlchemy 2, Pydantic v2 (`ApiModel`), pytest; Next.js + Tailwind; tipos generados con `npm run gen:types`; Playwright.

**Spec:** este plan y la conversación del 2026-12-07 (caso de los dos usuarios que veían siempre "No apostar"). Sin documento previo.

## Global Constraints

- Todo schema hereda de `ApiModel` (`backend/app/schemas/base.py`), nunca de `BaseModel`.
- `frontend/lib/api/openapi.json` y `frontend/lib/api/schema.d.ts` se regeneran con `npm run gen:types` y van **en el mismo commit** que el cambio del backend (skill `api-schema-sync`). `frontend/lib/types/admin.ts` solo reexporta.
- Las rutas son del admin (`AdminUser`): `tests/api/test_seguridad.py` ya comprueba que una cuenta normal recibe 403 en todo `/admin`. No se agrega nada a `PUBLICAS`.
- Lenguaje: el admin es la única excepción; "acierto" y "fallo" se permiten aquí. Nada de esto llega al cliente.
- Frontend tipado, sin `any`.
- Rama nueva desde `main`; push por HTTPS (`git push https://github.com/Dartrix137/sebasanalisis.git <rama>`); el PR lo abre y lo mezcla el usuario.

## Review Focus

1. **Mesa sin ningún número** (las 127 de producción): la lista la muestra con 0 números, sin recomendaciones, sin score y sin `last_spin_at`; el detalle devuelve `spins: []`. Test en la tarea 1 y la 2.
2. **Mesa con la misma carga inicial que otra mesa del mismo usuario**: la lista la marca (`repeated_initial_batch: true`). Es lo que delató el caso del 2026-12-07. Test en la tarea 1.
3. **Giro deshecho**: deshacer borra el giro y su recomendación (la de ese giro se borra; la que resolvió vuelve a `PENDING`). El detalle no debe mostrar una recomendación colgada de un giro que ya no existe: con `spin_id` null por `SET NULL`, esa fila no se pinta. Test en la tarea 2.
4. **Usuario con muchas mesas** (hay cuentas con decenas): la lista trae como máximo 50, la más nueva primero, y el total. Test en la tarea 1.
5. **Mesa de otro juego o variante borrada/inactiva**: la lista muestra el nombre de la variante aunque esté inactiva. Cubierto por la consulta con `join` a `game_variants` sin filtrar `active` (test en la tarea 1).

---

### Task 1: Lista de mesas de un usuario

**Files:**
- Create: `backend/app/api/v1/admin_sessions.py`
- Modify: `backend/app/main.py` (importar `admin_sessions` e `include_router` después de `admin_users.router`, línea ~103)
- Modify: `backend/app/schemas/admin.py` (schemas nuevos al final)
- Test: `backend/tests/api/test_admin_sessions.py`

**Interfaces:**
- Produces:
  - `GET /admin/users/{user_id}/sessions` → `AdminSessionListResponse`; 404 si la cuenta no existe.
  - `AdminSessionSummary(ApiModel)`: `id: UUID`, `name: str | None`, `status: str`, `variant_name: str`, `game_slug: str`, `started_at: datetime`, `closed_at: datetime | None`, `last_spin_at: datetime | None`, `spins_count: int`, `initial_batch_count: int`, `recommendations: int`, `no_bets: int`, `max_signal_score: float | None`, `repeated_initial_batch: bool`.
  - `AdminSessionListResponse(ApiModel)`: `items: list[AdminSessionSummary]`, `total: int`.
  - Constante `_SESSION_ROWS = 50` en `admin_sessions.py`.

- [ ] **Step 1: Escribir los tests que fallan**

En `test_admin_sessions.py`, con los fixtures de `tests/api/conftest.py` (`client`, `admin_token`, `test_database`) y un helper propio `_mesa(db_url, email, variant_id, numeros: list[str], source="initial_batch", decisiones: list[tuple[str, float]] = [])` que inserte la sesión, sus giros (`spin_index` 1..n) y una fila de `statistical_suggestions` por decisión colgada del último giro (copiar el patrón de `_insert_session` de `tests/api/test_sessions.py`; las columnas obligatorias de `statistical_suggestions` están en `app/models/suggestion.py`).

```python
def test_lista_las_mesas_con_sus_conteos(client, admin_token, test_database, owner, variant_id):
    a = _mesa(test_database, owner["email"], variant_id, ["1", "2", "1"],
              decisiones=[("RECOMMEND", 62.0), ("NO_BET", 20.0)])
    b = _mesa(test_database, owner["email"], variant_id, [])
    r = client.get(f"/admin/users/{owner['id']}/sessions", headers=auth(admin_token))
    assert r.status_code == 200
    body = r.json()
    assert body["total"] == 2
    assert [m["id"] for m in body["items"]] == [b, a]          # la más nueva primero
    ma = body["items"][1]
    assert (ma["spins_count"], ma["initial_batch_count"]) == (3, 3)
    assert (ma["recommendations"], ma["no_bets"], ma["max_signal_score"]) == (1, 1, 62.0)
    mb = body["items"][0]
    assert (mb["spins_count"], mb["last_spin_at"], mb["max_signal_score"]) == (0, None, None)

def test_marca_la_carga_inicial_repetida(client, admin_token, test_database, owner, variant_id):
    _mesa(test_database, owner["email"], variant_id, ["1", "2", "2"])
    _mesa(test_database, owner["email"], variant_id, ["1", "2", "2"])
    _mesa(test_database, owner["email"], variant_id, ["2", "2", "1"])
    items = client.get(f"/admin/users/{owner['id']}/sessions", headers=auth(admin_token)).json()["items"]
    assert sorted(m["repeated_initial_batch"] for m in items) == [False, True, True]

def test_trae_como_maximo_50_mesas_y_el_total(client, admin_token, test_database, owner, variant_id):
    for _ in range(52):
        _mesa(test_database, owner["email"], variant_id, ["1"])
    body = client.get(f"/admin/users/{owner['id']}/sessions", headers=auth(admin_token)).json()
    assert (len(body["items"]), body["total"]) == (50, 52)

def test_cuenta_inexistente_da_404(client, admin_token):
    assert client.get(f"/admin/users/{uuid.uuid4()}/sessions", headers=auth(admin_token)).status_code == 404
```

`owner` necesita el `id` de la cuenta: tomarlo de `GET /auth/me` con su token. `variant_id`: el fixture de `test_sessions.py` (moverlo a `conftest.py` si se usa en los dos archivos).

- [ ] **Step 2: Correr y ver que fallan**

Run: `cd backend && .venv/Scripts/python.exe -m pytest tests/api/test_admin_sessions.py -q`
Expected: FAIL con 404 en la ruta (no existe).

- [ ] **Step 3: Implementar `list_user_sessions(user_id: UUID, db: DbSession, admin: AdminUser) -> AdminSessionListResponse`**

Una sola consulta: `game_sessions` del usuario con `join` a `game_variants` y `games` (sin filtrar `active`), subconsultas agregadas por `session_id` sobre `spins` (`count(*)`, `count(*) FILTER (WHERE source = 'initial_batch')`, `max(created_at)`) y sobre `statistical_suggestions` (`count FILTER RECOMMEND`, `count FILTER NO_BET`, `max(signal_score)`), con `outerjoin` para que la mesa sin filas salga con ceros; `order_by(started_at.desc(), id)`, `limit(_SESSION_ROWS)`; el total con un `count` aparte. `repeated_initial_batch`: la carga inicial de cada mesa como texto (`string_agg(result_value, ' ' ORDER BY spin_index) FILTER (WHERE source = 'initial_batch')`) y marcar las que comparten ese texto no vacío con otra mesa del mismo usuario (conteo por texto en Python sobre las filas de **todas** las mesas del usuario, no solo las 50). 404 con el `_get_or_404` de `admin_users.py` (importarlo, no copiarlo).

- [ ] **Step 4: Correr y ver que pasan**

Run: `cd backend && .venv/Scripts/python.exe -m pytest tests/api/test_admin_sessions.py tests/api/test_seguridad.py -q`
Expected: PASS.

- [ ] **Step 5: Regenerar tipos y commit**

Run: `cd frontend && npm run gen:types` (con el backend importable; ver skill `api-schema-sync`).

```bash
git add backend/app/api/v1/admin_sessions.py backend/app/main.py backend/app/schemas/admin.py backend/tests/api/test_admin_sessions.py frontend/lib/api/openapi.json frontend/lib/api/schema.d.ts
git commit -m "Admin: lista de las mesas de un usuario con sus conteos"
```

### Task 2: Detalle de una mesa, número por número

**Files:**
- Modify: `backend/app/api/v1/admin_sessions.py`
- Modify: `backend/app/schemas/admin.py`
- Test: `backend/tests/api/test_admin_sessions.py`

**Interfaces:**
- Consumes: `AdminSessionSummary` (tarea 1).
- Produces:
  - `GET /admin/sessions/{session_id}` → `AdminSessionDetailResponse`; 404 si no existe.
  - `AdminSpinRecommendation(ApiModel)`: `decision: str`, `category: str`, `option_label: str`, `signal_score: float`, `signal_band: str`, `outcome: str`.
  - `AdminSpinRow(ApiModel)`: `spin_index: int`, `result_value: str`, `source: str`, `created_at: datetime`, `recommendation: AdminSpinRecommendation | None`.
  - `AdminSessionDetailResponse(ApiModel)`: `session: AdminSessionSummary`, `user_email: str`, `recommendation_threshold: float`, `weak_threshold: float`, `spins: list[AdminSpinRow]`.

- [ ] **Step 1: Escribir los tests que fallan**

```python
def test_detalle_pone_cada_respuesta_bajo_su_numero(client, admin_token, test_database, owner, variant_id):
    sid = _mesa(test_database, owner["email"], variant_id, ["1", "2"], decisiones=[("NO_BET", 25.2)])
    d = client.get(f"/admin/sessions/{sid}", headers=auth(admin_token)).json()
    assert [s["result_value"] for s in d["spins"]] == ["1", "2"]
    assert d["spins"][0]["recommendation"] is None
    assert d["spins"][1]["recommendation"]["decision"] == "NO_BET"
    assert d["spins"][1]["recommendation"]["signal_score"] == 25.2
    assert d["user_email"] == owner["email"]
    assert d["weak_threshold"] <= d["recommendation_threshold"]

def test_mesa_sin_numeros_trae_lista_vacia(client, admin_token, test_database, owner, variant_id):
    sid = _mesa(test_database, owner["email"], variant_id, [])
    assert client.get(f"/admin/sessions/{sid}", headers=auth(admin_token)).json()["spins"] == []

def test_recomendacion_sin_giro_no_se_pinta(client, admin_token, test_database, owner, variant_id):
    # Una fila con spin_id null (su giro se borró, SET NULL) no aparece en ningún número.
    sid = _mesa(test_database, owner["email"], variant_id, ["1"], decisiones=[("RECOMMEND", 70.0)])
    _desligar_recomendaciones(test_database, sid)   # UPDATE statistical_suggestions SET spin_id = NULL
    d = client.get(f"/admin/sessions/{sid}", headers=auth(admin_token)).json()
    assert d["spins"][0]["recommendation"] is None

def test_mesa_inexistente_da_404(client, admin_token):
    assert client.get(f"/admin/sessions/{uuid.uuid4()}", headers=auth(admin_token)).status_code == 404
```

- [ ] **Step 2: Correr y ver que fallan**

Run: `cd backend && .venv/Scripts/python.exe -m pytest tests/api/test_admin_sessions.py -q -k detalle or sin_numeros or sin_giro or mesa_inexistente`
Expected: FAIL (404 de ruta).

- [ ] **Step 3: Implementar `get_session(session_id: UUID, db: DbSession, admin: AdminUser) -> AdminSessionDetailResponse`**

Reusar la consulta de la tarea 1 para el resumen (extraerla a `_summaries(db, where)` si hace falta, sin duplicarla). Giros por `spin_index` ascendente; recomendaciones de la mesa con `spin_id` no nulo, la más reciente por `spin_id` (`created_at` desc) en un dict. Umbrales con `GameConfig.from_dict(variant.categories_json)` y `weak_threshold_for(...)`, como en `admin.recommendation_backtest`.

- [ ] **Step 4: Correr y ver que pasan**

Run: `cd backend && .venv/Scripts/python.exe -m pytest tests/api/test_admin_sessions.py tests/api/test_seguridad.py -q`
Expected: PASS.

- [ ] **Step 5: Regenerar tipos y commit**

```bash
cd frontend && npm run gen:types && cd ..
git add backend/app/api/v1/admin_sessions.py backend/app/schemas/admin.py backend/tests/api/test_admin_sessions.py frontend/lib/api/openapi.json frontend/lib/api/schema.d.ts
git commit -m "Admin: detalle de una mesa, numero por numero"
```

### Task 3: Las mesas en el detalle de la cuenta (frontend)

**Files:**
- Create: `frontend/components/admin/UserSessions.tsx`
- Modify: `frontend/app/admin/usuarios/page.tsx` (en `UserDetail`, quitar `<Data label="Mesas" …/>` y poner `<UserSessions userId={u.id} />` después de `<UserBilling …/>`)
- Modify: `frontend/lib/api-client.ts` (en `adminApi`)
- Modify: `frontend/lib/types/admin.ts` (reexportar `AdminSessionSummary`, `AdminSessionListResponse`, `AdminSessionDetailResponse`, `AdminSpinRow`)
- Test: `frontend/e2e/admin-panel.spec.ts`

**Interfaces:**
- Consumes: los dos endpoints y sus tipos (tareas 1 y 2).
- Produces: `adminApi.listUserSessions(token: string, userId: UUID): Promise<AdminSessionListResponse>` y `adminApi.getSession(token: string, sessionId: UUID): Promise<AdminSessionDetailResponse>`.

- [ ] **Step 1: Escribir el test de punta a punta que falla**

En `admin-panel.spec.ts`: `test("el detalle de una cuenta muestra sus mesas y, al abrir una, cada número con la respuesta del motor", …)`. Preparar por API una cuenta con acceso manual (patrón de los tests existentes del archivo), abrir una mesa y cargar 12 números con `POST /sessions/{id}/spins/bulk`; entrar como admin a `/admin/usuarios`, abrir la cuenta y comprobar:
- `getByRole("heading", { name: "Mesas" })` visible, y una fila con `12 números`.
- Al hacer clic en la fila, aparecen 12 elementos `getByTestId("numero-de-mesa")` y al menos uno con el texto `No apostar` o `Recomendó`.

- [ ] **Step 2: Correr y ver que falla**

Run: `cd frontend && npx playwright test e2e/admin-panel.spec.ts -g "muestra sus mesas"`
Expected: FAIL (no existe el encabezado "Mesas").

- [ ] **Step 3: Implementar `UserSessions({ userId }: { userId: string })`**

Sección con `<h3>Mesas</h3>` y una tabla: Inicio (`formatDateTime`), Variante, Estado, Números (con "(carga inicial: N)"), Recomendó, No apostar, Score máx. Si `repeated_initial_batch`, una etiqueta "Misma carga inicial que otra mesa". Clic en una fila → carga `getSession` y muestra debajo la lista de números en orden, cada uno con `data-testid="numero-de-mesa"`, su hora, y la respuesta: "Recomendó {option_label} · {signal_score} · {outcome}" o "No apostar · {signal_score}"; arriba, los umbrales ("Débil {weak_threshold} · Medio {recommendation_threshold}"). Si `total > items.length`, la línea "Se muestran las 50 más recientes de {total}". Estilos de `UserBilling.tsx`.

- [ ] **Step 4: Correr el test y el linter**

Run: `cd frontend && npx playwright test e2e/admin-panel.spec.ts && npm run lint && npx tsc --noEmit`
Expected: PASS, sin errores.

- [ ] **Step 5: Commit, push y PR**

```bash
git add frontend/components/admin/UserSessions.tsx frontend/app/admin/usuarios/page.tsx frontend/lib/api-client.ts frontend/lib/types/admin.ts frontend/e2e/admin-panel.spec.ts
git commit -m "Admin: las mesas de cada cuenta en su detalle"
git push https://github.com/Dartrix137/sebasanalisis.git <rama>
```

Antes de pedir el merge: suite completa del backend (`pytest -q`), `ruff check .` y `mypy`.
