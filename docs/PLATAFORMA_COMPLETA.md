# Sebasanálisis — Fase 4: de MVP a plataforma completa

> Especificación de la fase que convierte el MVP aprobado en una plataforma comercial: cobro por suscripción con Wompi, panel de administración completo, cuentas con verificación y recuperación, términos y políticas, y una base de juegos que no dependa de la ruleta.
>
> El avance paso a paso y el contexto de las etapas anteriores están en `docs/HOJA_DE_RUTA.md`; al cerrar un paso de §9 se marca allá.
>
> Complementa a `docs/ARQUITECTURA_Y_ESTADISTICA.md`, no lo reemplaza: el motor, sus fórmulas y la Fase 3 siguen definidos allá. Si este documento y aquel parecen contradecirse, gana el de arquitectura hasta que el usuario aclare.
>
> Redactado el 2026-10-02. Actualizado el 2026-10-05: se agrega la Fase 0 de preparación del stack (§13), el generador de tipos y dos ajustes al orden de construcción (§9).

---

## Índice

0. [Propósito y reglas que se heredan](#0-propósito-y-reglas-que-se-heredan)
1. [Estado de partida](#1-estado-de-partida)
2. [Modelo de acceso](#2-modelo-de-acceso)
3. [Pagos y suscripciones](#3-pagos-y-suscripciones) (la entrega 1 del paso 5 está en §3.12; la tokenización con un formulario propio, en §3.16; la facturación electrónica, con Siigo, en §3.17; el retiro de Wompi, en §3.18; Tipster Page, en §3.19)
4. [Admin dashboard](#4-admin-dashboard) (las tres entregas del paso 6 están en §4.8, §4.9 y §4.10)
5. [Mejoras de autenticación](#5-mejoras-de-autenticación)
6. [Términos, condiciones y políticas](#6-términos-condiciones-y-políticas)
7. [Plataforma multijuego](#7-plataforma-multijuego)
8. [Base para apuestas deportivas](#8-base-para-apuestas-deportivas) (lo decidido en el paso 8 está en §8.4)
9. [Orden de construcción](#9-orden-de-construcción)
10. [Decisiones pendientes](#10-decisiones-pendientes)
11. [Endpoints nuevos](#11-endpoints-nuevos)
12. [Variables de entorno nuevas](#12-variables-de-entorno-nuevas)
13. [Fase 0: preparación del stack](#13-fase-0-preparación-del-stack)

---

## 0. Propósito y reglas que se heredan

El núcleo (los ocho pasos del MVP más la Fase 3, motor de recomendación; ver `docs/HOJA_DE_RUTA.md` §3) está aprobado. La Fase 4 no toca el motor: construye todo lo que hace falta alrededor para venderlo.

### Decisiones cerradas (2026-10-02)

| Tema | Decisión |
|---|---|
| Modalidad de cobro | **Dos modos** (ampliado el 2026-10-08, ver §3.10): **renovación automática** con una fuente de pago tokenizada en Wompi, donde el backend cobra cada período sin intervención del usuario; y **pago manual mes a mes**, para quien no tiene o no quiere tokenizar un medio de pago. |
| Cuenta recién registrada | **Sin acceso hasta pagar.** La única otra vía es el acceso manual que otorga un administrador. Desaparece la prueba gratuita (`trial`). |
| Envío de correo | **SMTP genérico.** El código habla con una interfaz, no con un proveedor; el proveedor concreto es configuración. |
| Apuestas deportivas | **Solo se deja la base lista** y se documentan las preguntas abiertas. No se construye en esta fase. |
| Tipos del cliente API (2026-10-05) | **Se generan desde el OpenAPI de FastAPI** con `openapi-typescript`; deja de mantenerse a mano `frontend/lib/types/`. Detalle en §13.2. |
| Proveedor de correo (2026-10-05) | **Resend**, por su relay SMTP, sujeto a que confirme que su política de uso admite el producto. Detalle en §13.6. |
| Monitoreo de errores (2026-10-05) | **GlitchTip autohospedado** en el mismo VPS. Detalle en §13.6. |
| Tests de frontend (2026-10-05) | **Playwright**, sobre los flujos críticos. Detalle en §13.3. |

### Reglas que siguen vigentes

- **Lenguaje no predictivo** (§0 del doc de arquitectura y `CLAUDE.md`). Aplica también, y con más razón, a lo nuevo: página de planes, correos transaccionales, textos legales, nombres de planes y de cupones. Ningún plan "da ventaja", ningún correo promete resultados.
- **Montos en enteros (centavos)** con la moneda explícita en el campo. Nunca `float`, ni en la base, ni en los schemas, ni en el frontend.
- **El acceso se decide siempre en el servidor.** El cliente puede ocultar o mostrar botones, pero ninguna decisión de acceso depende de lo que mande.
- **Secretos solo por variable de entorno.** `.env.example` lista nombres, nunca valores.
- **Motor puro y genérico** (`backend/app/engine/`): nada de esta fase entra al motor. La lógica de cobros, precios y descuentos que sea cálculo puro (precio con cupón, fechas de período, calendario de reintentos) vive en su propio módulo puro, `backend/app/billing/`, con la misma disciplina: sin DB, sin red, testeable con pytest.
- **Migraciones**: una por cambio lógico, downgrade probado (`alembic upgrade head` sobre base limpia y `alembic downgrade -1`), backfills separados del DDL, nunca editar una migración ya aplicada.
- **Tipos regenerados en el mismo commit** que cualquier cambio de schema: `apiFetch` no valida en runtime y un tipo desincronizado se ve como `undefined` en producción. Desde la Fase 0 (§13.2) eso significa correr `npm run gen:types` y commitear el resultado; el CI falla si quedó desactualizado. Hasta que la Fase 0 esté hecha, sigue valiendo la sincronización manual con la skill `api-schema-sync`.

---

## 1. Estado de partida

Lo que el MVP ya tiene y lo que falta, revisado contra el código el 2026-10-02.

| Área | Estado actual | Consecuencia para la Fase 4 |
|---|---|---|
| **Control de acceso** | `users.access_type` (`trial \| invited \| full`) existe, pero **no se verifica en ningún endpoint**. `api/deps.py` solo tiene `get_current_user` y `require_admin`. Cualquier cuenta registrada usa la mesa. | Es el hueco más importante: hay que cerrarlo antes de cobrar, o el pago no compra nada. §2. |
| **Suscripciones y pagos** | Tablas `subscriptions` y `payment_events` creadas sin lógica (`models/user.py`). `subscriptions.plan_id` es un `String` suelto; `payment_events.subscription_id` es NOT NULL. | `plan_id` pasa a FK de `plans`. `subscription_id` debe ser nullable: un evento de una referencia desconocida tiene que poder quedar registrado para auditarlo. §3. |
| **Verificación de correo** | `users.email_verified` existe, siempre en `False`. No hay envío de correo. | Se implementa. §5. |
| **Recuperación de contraseña** | No existe. | Se implementa. §5. |
| **Revocación de sesiones** | JWT sin estado (`core/security.py`): un refresh token vale 30 días pase lo que pase. | Cambiar la contraseña tiene que cerrar las demás sesiones. §5. |
| **Rate limit** | Solo en login, en memoria y por proceso (`core/rate_limit.py`). | Se extiende a los endpoints nuevos sensibles. §5. |
| **Páginas legales** | No existe ninguna. Tampoco el onboarding scroll-to-accept ni la página de Juego Responsable que exige §0 del doc de arquitectura (esta última se descartó el 2026-10-08). | Se construyen con versionado y registro de aceptación. §6. |
| **Admin** | Una sola página (`frontend/app/admin/page.tsx`) con juegos, variantes, usuarios y backtest. `GET /admin/users` devuelve todos, sin paginar. | Se reorganiza en secciones. §4. |
| **Multijuego** | El motor y `categories_json` ya son genéricos. El acoplamiento a ruleta está en el **frontend y el seed**: ruta `/games/roulette/[sessionId]`, `components/roulette/*`, `dashboard/page.tsx` redirige a `/games/roulette/…`. `lib/outcomes.ts` ya cae en `neutral` si no hay categoría `color`. | El trabajo es de frontend y de metadatos del juego, no del motor. §7. |

---

## 2. Modelo de acceso

Es la base de todo lo demás y por eso va primero en el diseño (aunque en el orden de construcción va después de auth y legal, ver §9).

### 2.1 Una sola función decide

```python
# backend/app/core/access.py
def has_access(user: User, now: datetime, game: Game | None = None) -> AccessDecision: ...
```

- Es la **única** fuente de verdad. Ningún endpoint repite la lógica.
- Devuelve una decisión con motivo (`admin`, `full`, `invited`, `subscription`, o el motivo de rechazo: `no_access`, `expired`, `suspended`, `email_not_verified`, `game_not_in_plan`, `consent_required`), para que el frontend muestre la pantalla correcta sin adivinar.
- Se expone como dependencia FastAPI `RequireAccess` y se aplica a **todos** los routers de juego: `games`, `sessions`, `suggestions`, `recommendations`, `bankroll`, `bets`. Responde `403` con el motivo.
- `GET /auth/me` incluye la decisión (`access: {granted, reason, until}`) para que el cliente sepa si mostrar la mesa o la página de planes. Es informativo: el servidor vuelve a decidir en cada llamada.

### 2.2 Fuentes de acceso

En este orden:

1. `users.is_active = false` → **sin acceso**, sin importar lo demás (cuenta suspendida por un admin).
2. Consentimiento legal vigente no aceptado → **sin acceso** hasta aceptar (§6.3).
3. `role = 'admin'` → acceso.
4. `access_type = 'full'` → acceso sin vencimiento (cortesías permanentes, equipo interno).
5. `access_type = 'invited'` y (`access_expires_at` es null o `> now`) → acceso.
6. Una suscripción con `status ∈ {active, canceled}` y `current_period_end > now` → acceso. `canceled` cuenta porque la cancelación es al final del período (§3.6).
7. Si se pasa `game`, se exige además que el plan de esa suscripción incluya el juego (§7.4). Los accesos manuales (`full`, `invited`) incluyen todos los juegos.
8. Cualquier otro caso → **sin acceso**.

La verificación del correo no da ni quita acceso a la mesa por sí sola: es requisito para **pagar** (§5.2). Como sin pago no hay acceso, en la práctica una cuenta sin verificar no entra a la mesa salvo acceso manual.

### 2.3 Cambios de datos

- `users.access_type`: pasa de `trial | invited | full` a **`none | invited | full`**, con `none` por defecto. `trial` desaparece porque ya no hay prueba gratuita.
- `users.access_expires_at` (nullable): vencimiento del acceso `invited`.
- `users.is_active` (default `true`): permite suspender una cuenta sin borrarla.
- Migraciones: una para el DDL (agregar `none`, `access_expires_at`, `is_active`) y **una separada de backfill** que decide qué pasa con los usuarios `trial` existentes (decisión pendiente, §10), y otra que retira `trial` del enum una vez que ninguna fila lo use.

### 2.4 Tests de aceptación

- Cuenta nueva → `403` en `POST /sessions` con motivo `no_access`.
- `invited` con `access_expires_at` en el pasado → `403 expired`.
- Cuenta suspendida con suscripción activa → `403 suspended`.
- Suscripción `canceled` con `current_period_end` en el futuro → acceso; en el pasado → sin acceso.
- Admin siempre accede, aunque no tenga suscripción.
- Un test que recorre **todos** los routers de juego con una cuenta sin acceso y confirma `403` en cada uno: así un router nuevo que olvide `RequireAccess` rompe un test en vez de quedar abierto.

### 2.5 Cómo quedó construido (2026-10-08)

Decisiones de implementación que este documento no fijaba, confirmadas por el usuario el 2026-10-08.

- **`core/access.py` ya existía** desde el paso 2, con la regla de consentimiento. Este paso agregó las demás en el orden de §2.2. La firma era `has_access(db, user, now)`; `game` y la regla n.º 7 llegaron en el paso 7 (§7.7).
- **Motivos**: `admin`, `full`, `invited`, `subscription` cuando hay acceso; `suspended`, `consent_required`, `expired`, `no_access` cuando no. `expired` se usa cuando la cuenta tuvo un acceso `invited` o una suscripción y venció; `no_access`, cuando nunca tuvo. `email_not_verified` no es un motivo de acceso a la mesa (§2.2): es requisito para pagar y lo responde `POST /billing/subscriptions` en el paso 5.
- **`until`**: hasta cuándo vale el acceso si vence, o cuándo venció si el motivo es `expired`. Null en los accesos sin vencimiento.
- **La suscripción se lee con lo que hay hoy** en la tabla (`status` y `current_period_end`): da acceso con `status` `active` o `canceled` y el período en el futuro. No hay ninguna suscripción todavía; los tests insertan filas a mano. El paso 5 amplía la tabla sin cambiar esta regla.
- **Cuentas `trial`**: pasaron a `invited` sin vencimiento (decisión de §10 n.º 1). Tres migraciones, como pedía §2.3: DDL (`none`, `access_expires_at`, `is_active`), backfill, y retiro de `trial` del CHECK. El backfill no tiene vuelta: después de subir, una cuenta que venía de `trial` no se distingue de una invitada.
- **Despliegue sin esperar al pago** (decisión del usuario): desde que este paso sale, una cuenta nueva nace con `access_type = none` y no entra a la mesa hasta que un administrador le dé acceso. No hay interruptor para apagarlo.
- **`access` viaja en toda respuesta que trae la cuenta**, no solo en `GET /auth/me`: también en el login, el registro y el refresh, que es de donde el frontend toma la cuenta al entrar. Se arma en `api/presenters.user_response` con la decisión de `has_access`.
- **El `403` de un endpoint de juego** lleva `detail.code` con el motivo y un mensaje de respaldo.
- **Cuenta suspendida**: inicia sesión, entra a `/cuenta`, exporta y elimina sus datos; no usa la mesa. Un administrador suspendido deja de administrar (`require_admin` lo rechaza) hasta que otro lo reactive. Nadie se suspende a sí mismo (`409`).
- **Qué ve una cuenta sin acceso** (decisión del usuario): una pantalla que dice que no tiene acceso activo y que las suscripciones estarán disponibles pronto, **sin correo de contacto**. Si el acceso venció, dice cuándo. Si está suspendida, lo dice. Si le falta confirmar el correo, se lo recuerda. Era provisional: desde el paso 4 la cuenta sin acceso o con el acceso vencido va a `/planes` (§3.11); la suspendida conserva su aviso.
- **Compuerta del frontend**: `LegalGate` pasó a llamarse `AccessGate`. Antes de montar una pantalla de juego vuelve a pedir la cuenta al servidor, porque la decisión guardada en la sesión puede ser vieja, y muestra la mesa, la aceptación de documentos o el aviso según `access`. Sigue siendo presentación: decide el servidor.
- **El acceso manual no aplica a un administrador** (2026-10-08, lo señaló el usuario al probarlo): entra por su rol, así que guardar un cambio no tendría efecto y confunde. `PATCH /admin/users/:id/access` responde `409` sobre una cuenta de administrador y la pantalla muestra una nota en lugar del formulario.
- **Un cambio que no cambia nada se rechaza** (`409`), tanto de acceso como de estado, para no llenar la bitácora de filas que no dicen nada (2026-10-08).
- **La cuenta del administrador** (2026-10-08). `SEED_ADMIN_EMAIL` y `SEED_ADMIN_PASSWORD` solo sirven para crear el primer administrador; después es una cuenta más y puede cambiar su nombre, su correo y su contraseña (cambiar la del `.env` es lo recomendable). Tres ajustes de este paso: el seed **no crea un administrador si ya existe alguno**, tenga el correo que tenga (antes buscaba por el correo del `.env`, y bastaba cambiar el correo desde `/cuenta` para que volver a correrlo creara un segundo administrador con la clave del `.env`); el único administrador **activo** no puede eliminar su cuenta (uno suspendido no cuenta como relevo; la regla vive en `core/accounts.is_last_active_admin`); y la cuenta trae `can_delete_account`, con el que `/cuenta` explica el bloqueo en lugar de ofrecer el botón. **Otro administrador se nombra desde `/admin/usuarios`** (cambio de rol, adelantado del paso 6 por decisión del usuario el 2026-10-08): `PATCH /admin/users/:id/role` recibe `{role, reason}`, deja fila en la bitácora (`user.role.update`) y rechaza con `409` cambiarse el rol a uno mismo, un cambio que no cambia nada y nombrar a una cuenta suspendida. Como quien llama es un administrador activo y no puede cambiarse a sí mismo, siempre queda al menos uno. Al quitar el rol no se toca `access_type`: la cuenta vuelve a depender de su acceso manual, y la pantalla dice cuál es antes de confirmar.
- **No se envía correo** al otorgar, retirar o suspender.
- **`admin_audit_log`** (§4.6) se creó aquí. Además de lo previsto guarda `admin_email`, porque `admin_user_id` queda en null si ese administrador elimina su cuenta, y `target_id` es texto y no una llave foránea, para que la fila sobreviva al objeto. Lo escribe `core/audit.record`, que no hace commit: el cambio y su fila se confirman juntos. Acciones de hoy: `user.access.update`, `user.status.update` y `legal_document.publish`.
- **El motivo es obligatorio** (3 a 500 caracteres) en los cambios de acceso y de estado. Un cambio rechazado no deja fila.
- **`/admin/usuarios` se adelantó del paso 6** (decisión del usuario): `GET /admin/users` pagina (`limit` hasta 100, `offset`) y filtra en el servidor por texto (correo o nombre), acceso manual, rol, correo confirmado y estado; devuelve `{items, total, limit, offset}`. `GET /admin/users/:id` trae la cuenta, su decisión de acceso, los documentos aceptados, la cantidad de mesas y las últimas 20 acciones sobre ella. `PATCH /admin/users/:id/access` recibe `{access_type, access_expires_at?, reason}`; el vencimiento solo aplica a `invited` y debe ser futuro. `PATCH /admin/users/:id/status` recibe `{is_active, reason}`.
- **`/admin/auditoria`**: `GET /admin/audit-log` paginado, lo más reciente primero. No hay endpoint para editar ni borrar.
- **Queda para el paso 6**: `POST …/force-password-reset`, `POST …/resend-verification` y la navegación lateral (**hechos en la entrega 2 del paso 6**, §4.9). **Para el paso 5**: el filtro por estado de suscripción, y la suscripción y los pagos en el detalle de la cuenta (hechos el 2026-10-13, §3.13).
- **Tests**: el cliente de los tests de API deja cada cuenta que registra con acceso `invited`, porque casi ningún test trata del acceso; los que sí usan `register_raw`, que registra como un cliente real. En Playwright, `registerViaApi` le pide el acceso al administrador sembrado.

---

## 3. Pagos y suscripciones

> **Wompi salió del proyecto el 2026-10-22** (no admite el modelo de negocio; solo se usó con llaves de sandbox) **y su código se retiró el 2026-10-23**, en el paso 5.1 de la Fase 5 (§3.18). Lo que esta sección dice de Wompi es historia; lo genérico (modelo de datos, precios, cupones, renovaciones, admin) sigue vigente. Hasta que entre la pasarela nueva (Tipster Page, paso 5.3) no hay pasarela: el pago está apagado y el acceso es manual.

### 3.1 Reglas no negociables (de `CLAUDE.md`, "Pagos: reglas no negociables")

Se repiten aquí porque son las que distinguen un flujo que funciona en el caso feliz de uno que aguanta producción:

- **Firma**: la verificación de integridad de la transacción y de la firma del webhook se implementa leyendo la **documentación oficial vigente de la pasarela**, nunca de memoria. Un comentario en el código cita la URL y la fecha de consulta. Este documento a propósito **no** describe el algoritmo.
- **El webhook no es fuente de verdad por sí solo**: tras verificar la firma, el backend **vuelve a consultar la transacción** contra la API de la pasarela y solo con esa respuesta mueve `subscriptions.status` o el acceso.
- **Idempotencia** por `payment_events.provider_event_id` (único). Reprocesar el mismo evento no puede otorgar dos períodos.
- **Montos en centavos** con moneda explícita.
- **Acceso decidido en el servidor**, desde `has_access` (§2).
- **Copy sin promesas de resultados** en planes, checkout y correos de cobro.

### 3.2 Modelo de datos

```sql
plans (
  id, code UNIQUE,                    -- 'mensual', 'anual'… identificador estable
  name, description,
  price_cents, currency,              -- 'COP'
  interval,                           -- 'month' | 'year'
  interval_count,                     -- 1 = cada mes; 3 = trimestral
  active, sort_order,
  created_at, updated_at
)

plan_games (plan_id, game_id)          -- §7.4; sin filas = el plan incluye todos los juegos

coupons (
  id, code UNIQUE,                     -- se guarda en mayúsculas
  kind,                                -- 'percent' | 'fixed_cents'
  value,                               -- 1..100 si percent; centavos si fixed
  currency,                            -- obligatorio si fixed_cents
  duration,                            -- 'once' | 'repeating' | 'forever'
  duration_periods,                    -- solo con 'repeating'
  max_redemptions, redemptions_count,
  valid_from, valid_until,
  active, created_by, created_at
)
coupon_plans (coupon_id, plan_id)      -- sin filas = aplica a todos los planes
coupon_redemptions (id, coupon_id, user_id, subscription_id, created_at,
                    UNIQUE (coupon_id, user_id))

subscriptions (                         -- tabla existente, ampliada
  id, user_id,
  plan_id FK plans,                     -- antes String suelto
  provider,                             -- 'wompi'
  status,                               -- 'pending' | 'active' | 'past_due' | 'canceled' | 'expired'
  price_cents, currency,                -- CONGELADOS al suscribirse (§3.7)
  coupon_id, discount_periods_remaining,
  current_period_start, current_period_end,
  cancel_at_period_end,
  payment_source_id,                    -- reemplaza payment_token_ref; referencia de Wompi, nunca datos de tarjeta
  card_brand, card_last4,               -- solo para mostrar "Visa •••• 4242"
  next_charge_at, retry_count,
  created_at, updated_at, canceled_at
)

payments (
  id, subscription_id, user_id,
  reference UNIQUE,                     -- una por intento de cobro de un período
  kind,                                 -- 'initial' | 'renewal'
  period_start, period_end,             -- el período que este cobro paga
  amount_cents, currency,
  discount_cents,
  provider_transaction_id,
  status,                               -- 'pending' | 'approved' | 'declined' | 'voided' | 'error'
  failure_reason,
  created_at, resolved_at
)

payment_events (                        -- tabla existente
  id,
  subscription_id NULLABLE,             -- antes NOT NULL
  payment_id NULLABLE,
  provider_event_id UNIQUE,
  event_type, status,
  raw_payload, signature_verified,
  processed_at, created_at
)
```

Notas:

- **Nunca se guardan datos de tarjeta.** La tarjeta se tokeniza en el navegador, que la manda directo a Wompi (con el widget hasta el 2026-10-19; con un formulario propio desde entonces, §3.16); el backend solo recibe y guarda la referencia de la fuente de pago y, para mostrar, marca y últimos cuatro dígitos.
- `payment_events` guarda **todo** evento recibido, verificado o no (`signature_verified` lo distingue), para poder auditar intentos de falsificación. Solo los verificados y reconsultados mueven estado.
- `payments.reference` única por período es la segunda capa de idempotencia: dos corridas del job de renovación no pueden crear dos cobros para el mismo período (§3.5).

### 3.3 Cálculo de precio (módulo puro `backend/app/billing/pricing.py`)

- `quote(plan, coupon, now) -> Quote` con `subtotal_cents`, `discount_cents`, `total_cents`, `currency`, y el motivo si el cupón no aplica.
- El precio **siempre** lo calcula el servidor. El cliente manda `plan_id` y, opcional, `coupon_code`; nunca un monto.
- Redondeo de porcentajes: hacia abajo al centavo (a favor del cliente), documentado en el código.
- Un descuento nunca deja el total en negativo; si lo deja en cero, se resuelve en la decisión pendiente de §10 (Wompi no procesa cobros de cero).
- Validaciones del cupón: activo, dentro de vigencia, con cupos (`redemptions_count < max_redemptions`), aplicable al plan, misma moneda si es `fixed_cents`, no usado antes por ese usuario.

### 3.4 Flujo de alta

```
Usuario                 Frontend                     Backend                         Wompi
  │ elige plan (+cupón)    │                            │                               │
  │──────────────────────▶│ POST /billing/quote ──────▶│ pricing.quote()               │
  │                        │◀──── total en centavos ────│                               │
  │                        │ GET /billing/acceptance ──▶│ obtiene el acceptance token ─▶│
  │ acepta términos Wompi  │◀── token + enlace términos ─│◀──────────────────────────────│
  │ ingresa tarjeta        │ el navegador tokeniza (§3.16) ────────────────────────────▶│
  │                        │◀────────────────────────────────────── token de tarjeta ───│
  │                        │ POST /billing/subscriptions▶│ crea payment source ─────────▶│
  │                        │  {plan, cupón, token,       │ crea suscripción 'pending'     │
  │                        │   acceptance}               │ crea payment 'initial' ──────▶│ transacción
  │                        │◀──── 202 + payment_id ──────│                               │
  │                        │ consulta el estado ────────▶│                               │
  │                        │                            │◀──────── webhook ─────────────│
  │                        │                            │ verifica firma                 │
  │                        │                            │ reconsulta la transacción ────▶│
  │                        │                            │ APPROVED → suscripción 'active'│
  │                        │                            │ fija current_period_end        │
```

- Requisito previo: correo verificado y consentimientos legales vigentes aceptados (§5, §6).
- El frontend no da por activa la suscripción por lo que diga el widget: consulta `GET /billing/payments/:id` hasta que el backend la reporte resuelta.
- Si el webhook se demora, el backend también puede reconsultar la transacción al recibir esa consulta del frontend. Las dos vías pasan por la misma función idempotente, así que no hay doble período.
- Un usuario no puede tener dos suscripciones `pending | active | past_due` a la vez (restricción en la base, no solo en el código).

### 3.5 Renovación automática

- **Job**: `backend/scripts/run_renewals.py`, idempotente, programado como tarea cron en Dokploy (cada hora). No se agrega un worker ni una cola nuevos.
- **Calendario** (módulo puro `billing/schedule.py`): primer intento **48 h antes** de `current_period_end`; reintentos a **24 h** y a **0 h**. Así un fallo transitorio de la tarjeta no corta el acceso.
- **Si todos fallan**: el período vence y el acceso cae en `current_period_end`, sin período de gracia. Es la regla de `CLAUDE.md` ("suscripción vencida → acceso revocado"). La suscripción pasa a `expired` y el usuario la reactiva desde `/cuenta` con un pago nuevo.
- Mientras hay reintentos pendientes, `status = past_due`, se envía correo al usuario y la pantalla de cuenta le pide actualizar la tarjeta.
- **Idempotencia del job**: el cobro de cada período usa una `reference` derivada de (suscripción, período, número de intento). Dos ejecuciones simultáneas o repetidas chocan con la restricción única en vez de cobrar dos veces. El job toma un lock de Postgres (`pg_try_advisory_lock`) para no correr en paralelo consigo mismo.
- El cobro de renovación también se confirma con webhook + reconsulta. Al aprobarse, el período avanza desde el `current_period_end` anterior (no desde la fecha de cobro), para no regalar ni quitar días.
- El descuento de un cupón `repeating` descuenta `discount_periods_remaining` en cada renovación aprobada; en cero, se cobra el precio congelado completo.

### 3.6 Cancelación, cambio de tarjeta e historial

- **Cancelar** (`POST /billing/subscription/cancel`): `cancel_at_period_end = true`, `status = canceled`. Conserva el acceso hasta `current_period_end`; el job no vuelve a cobrar. **Reanudar** antes del vencimiento revierte la cancelación.
- **Cambiar tarjeta**: mismo flujo de tokenización; reemplaza `payment_source_id`. Si la suscripción está `past_due`, intenta el cobro pendiente de inmediato.
- **Historial**: `GET /billing/payments` lista los cobros del usuario (fecha, plan, monto, estado, últimos cuatro dígitos).
- **Cambio de plan** (mensual ↔ anual): no entra en esta fase. Para cambiar, se cancela y se suscribe al otro al vencer. Se anota como mejora posterior.

### 3.7 Precio congelado

`subscriptions.price_cents` guarda el precio al suscribirse. Un cambio de precio del plan en el admin aplica a **suscripciones nuevas**; las vigentes renuevan con su precio congelado. Si se decide trasladar el precio nuevo a las existentes, es una acción explícita del admin, auditada, con aviso por correo al usuario antes del cobro (decisión pendiente, §10). **Construido el 2026-10-14** (§4.10): una subida se cobra 30 días después del aviso a cada cliente y una bajada aplica ya.

### 3.8 Correos transaccionales de cobro

Bienvenida al activar, recibo de cada cobro aprobado, cobro fallido con enlace para cambiar la tarjeta, aviso de vencimiento cuando se agotan los reintentos, confirmación de cancelación. Todos pasan el filtro de terminología: describen el servicio, nunca resultados.

**Aviso antes de cada cobro automático** (decidido el 2026-10-09, se construye en el paso 5). Con anticipación suficiente, el usuario recibe un correo que dice que se le va a cobrar: qué plan, cuánto, en qué moneda y qué día. El correo le indica que, si tiene dudas o quiere gestionar su suscripción (cancelarla, cambiar el medio de pago), vaya al apartado de suscripción de su perfil (`/cuenta`), con el enlace. Pesa más en el plan de dos meses, donde pasan dos meses entre un cobro y el siguiente. Reglas:

- Se envía **antes del primer intento de cobro** de §3.5, no después.
- Uno por período: el job de renovaciones lo marca como enviado para no repetirlo en cada corrida.
- No se envía a una suscripción cancelada, porque ya no se le va a cobrar.
- En el pago manual mes a mes el aviso es el de §3.10: que el período está por vencer y cómo pagar el siguiente.
- **Desde el 2026-12-24, dos días antes del primer intento de cobro** (decidido el 2026-12-23; antes, 7 días, definido el 2026-10-13). El aviso de vencimiento del pago manual sigue 7 días antes: ahí el cliente tiene que pagar él mismo.

### 3.9 Tests de aceptación

Los cuatro obligatorios de `CLAUDE.md`, más los que cubren lo nuevo de esta fase:

| Caso | Resultado esperado |
|---|---|
| Firma inválida | Se rechaza, queda registrado con `signature_verified = false`, el acceso no cambia. |
| Evento duplicado (mismo `provider_event_id`) | Se otorga un solo período. |
| Transacción declinada | No se concede acceso. |
| Suscripción vencida (`current_period_end` en el pasado) | Acceso revocado. |
| Webhook con firma válida pero la reconsulta dice `DECLINED` | No se concede acceso (gana la reconsulta). |
| Dos corridas del job de renovación sobre el mismo período | Un solo cobro. |
| Monto o descuento enviado por el cliente | Se ignora; el total sale de `pricing.quote`. |
| Cupón vencido, agotado, de otro plan, o ya usado por el usuario | Rechazado con motivo. |
| Cancelación | Acceso hasta `current_period_end`, sin cobros después. |
| Cambio de precio del plan | Las suscripciones vigentes renuevan con su precio congelado. |
| Los tres intentos de renovación fallan | Acceso cae exactamente en `current_period_end`; estado `expired`. |
| Evento de una referencia desconocida | Se guarda en `payment_events` sin suscripción y no mueve nada. |

Los tests de API usan un doble de la pasarela inyectado como dependencia; ningún test llama a la red. Desde el retiro de Wompi (§3.18) es `tests/api/pasarela_double.py`, en memoria y con eventos firmados con HMAC, transitorio hasta la pasarela nueva. Las pruebas contra el sandbox real de la pasarela se hacen a mano antes de salir a producción y quedan anotadas en `docs/DESPLIEGUE.md`.

### 3.10 Monetización: decisiones del 2026-10-08

Tomadas por el usuario antes de empezar el paso 4. Ajustan lo que dicen §3.2 a §3.6 donde se contradigan; lo que no se menciona aquí sigue igual.

**Público y precio**

- El público es **internacional**, no solo Colombia.
- **En euros desde el 2026-11-03** (§3.19): Tipster Page cobra solo en euros, y los planes pasaron a **32 EUR el mensual y 46 EUR el de dos meses** (migración `22780db115af`). Se muestra y se cobra ese único precio; lo que el resto de esta sección dice en pesos es la historia. Los cupones de monto fijo en pesos dejaron de aplicar.
- **Dos planes** (2026-10-09; el 2026-10-08 se había decidido uno solo): **mensual, de 100.000 COP**, y **de dos meses, de 150.000 COP** (en euros desde el 2026-11-03, arriba). El de dos meses es un plan aparte, no un cupón: un solo cobro cada dos meses (`interval = month`, `interval_count = 2`). No hay plan anual ni trimestral. El modelo de `plans` (§3.2) se conserva tal cual: cada plan es una fila, y nada impide crear otro después.
- **No hay precio de referencia en dólares** (decidido el 2026-10-09, al construir el paso 4). El 2026-10-08 se había decidido mostrar además un precio fijo de 30 USD, solo visual; se descartó: 30 USD no es el equivalente de 100.000 COP, y mostrar una cifra que no se cobra presta a confusión. **Se muestra y se cobra un solo precio: 100.000 COP.** El plan no tiene campos de presentación.
- A quien pague con una tarjeta de otro país su banco le convertirá los 100.000 COP a su tasa. La pantalla de planes lo dice, y la de pago deberá decirlo también (§3.11).
- **Los cupones se mantienen** (§3.3, §4.5).

**Dos modos de pago**

- **Automático**: lo que ya describían §3.4 y §3.5. Fuente de pago tokenizada, cobro en cada período, reintentos.
- **Manual mes a mes**: el usuario paga un período cada vez, sin tokenizar nada. El pago aprobado fija o extiende `current_period_end`; no hay cobro automático ni reintentos. Antes del vencimiento se le avisa por correo para que pague el siguiente; si no paga, el acceso cae en `current_period_end`, igual que una suscripción vencida.
- **Con Tipster Page solo hay pago manual** (2026-11-03, §3.19): no tiene cobros recurrentes ("en desarrollo"). La renovación automática no se ofrece; su código se conserva apagado y probado sobre la pasarela simulada, para cuando una pasarela la tenga.
- El control de acceso no cambia: `has_access` ya decide por `status` y `current_period_end` (§2.2 n.º 6), sin importar cómo se pagó el período.
- Las reglas no negociables de §3.1 aplican igual a los dos modos: firma verificada, reconsulta de la transacción, idempotencia, montos en centavos y acceso decidido en el servidor.
- **Definido el 2026-10-13 (§3.12)**: el modo es `subscriptions.renewal_mode`, un pago hecho antes del vencimiento extiende desde `current_period_end`, y se pasa de un modo al otro sobre la misma suscripción (entrega 3). Lo que este punto dejaba abierto: cómo se representa el modo en `subscriptions` (por ejemplo un campo `renewal_mode`), si un pago manual hecho antes del vencimiento extiende desde `current_period_end` o desde la fecha de pago, y cómo se pasa de un modo al otro.

**Pasarela**

- **Desde el 2026-10-22 la pasarela es Tipster Page** (§3.18 y §3.19). Lo que sigue sobre Wompi y Premium Pay es la decisión del 2026-10-08, que quedó como historia; Premium Pay se volvió a evaluar el 2026-11-03 como posible segunda pasarela y tampoco sirve por ahora (`HOJA_DE_RUTA.md` §5, "Evaluación de PremiumPay").
- **Wompi era la pasarela principal.** Consultado en su documentación oficial el 2026-10-08: opera en COP; ofrece tarjetas, PSE, Nequi, Daviplata, Botón Bancolombia, corresponsales en efectivo y cuotas; y se pueden tokenizar para cobro automático las tarjetas y las cuentas Nequi, Daviplata y Bancolombia. Estos datos se vuelven a leer de la documentación vigente al construir el paso 5 (§3.1).
- **Por confirmar con Wompi, por escrito, antes del paso 5**: que acepta esta categoría de negocio (análisis estadístico por suscripción, adyacente a juegos de azar, que no recibe apuestas) y que acepta tarjetas internacionales. Un directorio de terceros dice que sí acepta Visa y MasterCard internacionales; no se vio en la documentación oficial.
- **El paso 5 se construye detrás de una interfaz de proveedor**, como el correo (`EmailSender`), para que una segunda pasarela no obligue a reescribir. `subscriptions.provider` ya existe.
- **Hueco conocido**: un cliente de fuera de Colombia sin tarjeta no puede pagar con Wompi.
- **Premium Pay** (`premiumpay.pro`, operada por BETANDEAL USA, CORP., Florida) se evaluó el 2026-10-08 para cubrir ese hueco. **No sirve como base del cobro**: no es una pasarela sino una plataforma de venta para creadores con página de pago propia; no se le vio API ni webhooks, así que la aplicación no puede activar el acceso sola; cobra entre 7 % y 11 %; su aviso legal le permite retener saldos hasta 180 días por "riesgo regulatorio"; y no actúa como comerciante de registro. Acepta transferencia, criptomonedas y Skrill. **Uso posible**: canal manual para pocos clientes internacionales sin tarjeta, en el que el cliente paga por su enlace y el administrador le da acceso `invited` con vencimiento desde `/admin/usuarios`. No requiere código. Antes de usarla: pedirle los términos para vendedores y preguntar si tiene API o webhooks firmados.
- Si el volumen internacional sin tarjeta crece, la opción a evaluar es una pasarela de criptomonedas con API, que sí se puede automatizar con las reglas de §3.1.

### 3.11 Planes y cupones: cómo quedó construido (2026-10-09)

Paso 4 del orden de §9. Decisiones de implementación que este documento no fijaba, confirmadas por el usuario el 2026-10-09. Aquí no se cobra ni se redime nada: eso es del paso 5.

**Decisiones del usuario**

- **Un solo precio en pantalla**: `100.000 COP / mes`, el que se cobra. La primera versión de este paso mostraba debajo `Precio de referencia: 30 USD`; el usuario lo descartó el mismo 2026-10-09, antes de mezclar la rama, y los campos `display_price_cents` y `display_currency` se quitaron de la tabla, de la API y del admin. Queda una nota corta bajo el precio: "Cobro en pesos colombianos (COP). Con tarjeta de otro país, tu banco aplica su tasa de cambio y puede cobrar comisiones." (el usuario pidió acortarla el 2026-10-09).
- **Para el abogado** (bloquea el lanzamiento, no este paso): si el precio debe decir que incluye impuestos y si aplica IVA (va con §10 n.º 4); qué ley de consumo aplica a un cliente de fuera de Colombia; y si la nota sobre la conversión del banco debe repetirse en la pantalla de pago, en el recibo y en los términos.
- **Los planes los siembran migraciones de datos**, separadas del DDL: `mensual` (**Acceso Mensual**, 100.000 COP al mes) y `bimestral` (**Acceso Bimestral**, 150.000 COP cada dos meses). Después se editan desde `/admin/planes`. Esas filas iniciales no dejan entrada en la bitácora.
- **Cupón del 100 %: no existe** (§10 n.º 6). El porcentaje va de 1 a 99 (lo exigen el endpoint y un `CHECK` de la tabla), y un cupón de monto fijo que cubra todo el precio no aplica a ese plan (`covers_total`). Una cortesía total se da como acceso `invited` desde `/admin/usuarios`.
- **`/planes` sin pago**: el plan con su precio y el botón "Suscribirme" deshabilitado, con la nota "El pago estará disponible pronto". Sin correo de contacto y sin campo de cupón hasta el paso 5.

**Datos**

- Tablas `plans`, `coupons`, `coupon_plans` y `coupon_redemptions` como en §3.2, sin campos de más: el plan guarda un solo precio (`price_cents`, `currency`), que es el que se cobra y el que se muestra.
- **Solo se cobra en COP**: los schemas del admin rechazan otra moneda de cobro, en planes y en cupones de monto fijo. Es validación, no estructura: la columna `currency` sigue ahí para el día que haya otra pasarela.
- `coupon_redemptions.user_id` es `ON DELETE CASCADE`, como el resto de lo que hoy cuelga de la cuenta: eliminar la cuenta borra también el rastro de que usó el cupón. **El paso 5 lo revisa** junto con el `ON DELETE` de `subscriptions` (§5.7.1). **Revisado en la entrega 3 del paso 5: pasó a `SET NULL`** (§3.15).
- `subscriptions.plan_id` sigue siendo texto suelto; pasa a llave foránea en el paso 5. Por eso `/admin/planes` todavía no muestra cuántas suscripciones vigentes conservan su precio (§4.4): el formulario dice la regla, sin el número.
- `plan_games` no se creó: es del paso 7.

**Cálculo (`backend/app/billing/`, puro, con `mypy` estricto)**

- `pricing.quote(plan, coupon, now)` devuelve subtotal, descuento, total y moneda, y el motivo si el cupón no aplica. Un cupón que no aplica **no es un error**: la cotización sale por el precio completo.
- Motivos, en el orden en que se revisan: `inactive`, `not_started`, `expired`, `exhausted`, `other_plan`, `currency_mismatch`, `already_used`, `covers_total`. `not_found` lo pone el endpoint cuando el código no existe. `valid_until` es exclusivo.
- El porcentaje se calcula con división entera (`monto * porcentaje // 100`): redondea el descuento hacia abajo al centavo, sin pasar por `float`.
- La cotización calcula **el primer cobro**. `duration` y `duration_periods` se guardan, pero quienes los aplican son las renovaciones del paso 5.
- `coupon_codes.py`: un código se guarda en mayúsculas, lleva de 3 a 40 caracteres (letras sin tilde, números, guion y guion bajo) y no puede contener una lista corta de fragmentos (`GANA`, `SEGUR`, `GARANT`, `INFALIB`, `PREDIC`, `VENTAJA`, `ACIERT`, `WIN`, `SUERTE`, `PREMIO`…). La lista es tosca a propósito: prefiere rechazar un código inocente a dejar pasar uno que suene a promesa.

**API**

- `GET /plans`: pública, solo los planes activos.
- `POST /billing/quote {plan_id, coupon_code?}`: **exige sesión** (hace falta saber quién cotiza para "ya usado por el usuario") pero no acceso a la mesa. No reserva ni redime nada. Cualquier otro campo del cuerpo, un monto incluido, se ignora. Un plan desactivado responde `404`.
- **Límite de intentos** (pendiente de §5.7.1): solo cuentan las cotizaciones que traen código, 10 cada 15 minutos por cuenta y 30 por hora por IP; al pasarse, `429`. Sin código no hay límite. En memoria, como los demás, y lo apaga `RATE_LIMIT_ENABLED`.
- Admin: `GET|POST /admin/plans`, `PATCH /admin/plans/:id`, `GET|POST /admin/coupons`, `PATCH /admin/coupons/:id`, `GET /admin/coupons/:id/redemptions`. Las listas paginan con `limit` y `offset`. **No hay `DELETE`**: activar y desactivar es el campo `active` del `PATCH`.
- **Motivo obligatorio** (3 a 500 caracteres) en toda creación y todo cambio; cada uno deja su fila en `admin_audit_log` (`plan.create`, `plan.update`, `coupon.create`, `coupon.update`) con el antes y el después. Un cambio que no cambia nada responde `409` y no deja fila.
- **Lo que no se edita**: el código de un plan, su moneda de cobro y el código de un cupón. **Con redenciones**, tampoco el descuento del cupón (`kind`, `value`, `currency`, `duration`, `duration_periods`): se desactiva y se crea otro. El tope de usos no puede bajar de lo ya usado.

**Frontend**

- `/planes` es pública. `AccessGate` manda allí a la cuenta sin acceso o con el acceso vencido, en lugar del aviso provisional del paso 3. La cuenta suspendida sigue viendo su aviso: no se le ofrecen planes.
- `/admin/planes` y `/admin/descuentos`, enlazadas desde `/admin`. Los montos se escriben en pesos y viajan en centavos (`lib/money.ts` los convierte sin pasar por decimales de coma flotante).
- El nombre y la descripción de un plan son texto libre del administrador. El formulario recuerda la regla de lenguaje, pero **no hay filtro automático** sobre esos dos campos: la descripción aprobada usa "predicción" y "ventaja" en negativo, y un filtro por palabras la rechazaría.

**Tests**

- `tests/billing/`: 59 tests del módulo puro, sin base de datos (redondeo, cada motivo, el orden de los motivos, el total que nunca llega a cero, los códigos).
- `tests/api/test_billing.py` y `tests/api/test_admin_billing.py`: cada caso de cupón del "hecho cuando" de §9 por el endpoint (vencido, agotado, de otro plan, ya usado por el usuario, de otra moneda, inactivo), el monto enviado por el cliente que se ignora, el límite de intentos, y el admin con su bitácora.
- Playwright (`e2e/plans.spec.ts`): una cuenta sin acceso ve `/planes` con el precio; la página se ve sin sesión; el administrador crea, edita y desactiva un plan y un cupón, y los cambios aparecen en la bitácora.

### 3.12 Wompi, entrega 1: cómo quedó construido (2026-10-13)

> **Historia.** Wompi salió del proyecto el 2026-10-22 y su código se retiró el 2026-10-23 (§3.18). Esta sección describe lo que se construyó con él; lo genérico que sigue vigente está listado en §3.18.

Paso 5 del orden de §9, primera de tres entregas: alta con pago manual, webhook y reconsulta (rama `fase-4-paso-5a-alta-y-webhook`). La tokenización y la renovación automática son de la entrega 2; cancelar, `/cuenta`, el admin de pagos y la prueba en el sandbox, de la 3. **El paso 5 no está cerrado.**

**Probado en parte contra el sandbox de Wompi (2026-10-13).** Se construyó sin llaves, contra respuestas simuladas. El mismo día el usuario puso las llaves de sandbox y se hizo un pago real de prueba en local: el checkout aceptó la firma de integridad, la redirección volvió con `?id=`, y la reconsulta activó la suscripción y envió los correos. Ese mismo día, ya desplegado en el VPS con llaves de sandbox, **el webhook recibió dos eventos reales y los aceptó** (`200`). El detalle y lo que falta (un pago rechazado y un medio que no responde de inmediato) están en `DESPLIEGUE.md`, "Pagos con Wompi", y al final de esta sección. El usuario confirmó también el 2026-10-13 que Wompi respondió que acepta esta categoría de negocio y tarjetas internacionales (§3.10).

**Decisiones del usuario (2026-10-13)**

- **El pago manual usa el Web Checkout de Wompi**: el cliente paga en la página de Wompi con cualquier medio que el comercio tenga habilitado en su panel (cierra §10 n.º 3). Qué medios se ofrecen se enciende o se apaga en Wompi, no en el código, y por la aplicación no pasa ningún dato de tarjeta ni de cuenta.
- **Un pago hecho antes del vencimiento extiende desde `current_period_end`**; uno hecho después, o el primero, cuenta desde el momento del pago.
- **`subscriptions.renewal_mode`** (`manual` | `automatic`) representa el modo. En esta entrega toda suscripción nace `manual`. Pasar de un modo al otro será cambiar ese campo sobre la misma suscripción, sin perder el período (entrega 3).
- **Los dos planes se ofrecen en los dos modos.** El pago manual del bimestral compra dos meses.
- **Aviso antes del cobro automático: 7 días** (entrega 2). Dos días desde el 2026-12-24.
- **La nota de la tasa de cambio se repite** en la pantalla de pago y en el recibo, mientras el abogado decide.
- **Al eliminar una cuenta se conservan los pagos anonimizados**: las filas de `payments` y `payment_events` quedan sin usuario; la suscripción se borra. Las llaves foráneas ya quedaron así; el flujo completo (cancelar la renovación antes de borrar) es de la entrega 3.
- **`/planes` con sesión**: un administrador o una cuenta con acceso manual (`full`, `invited`) ve los planes sin botón de pago; un suscriptor ve su plan marcado "Tu plan actual", con la fecha hasta la que tiene acceso y el botón de pagar el período siguiente solo en ese plan.
- De §10 no cambia nada más: no hay facturación electrónica (n.º 4; resuelta el 2026-10-20: consumidor final, con Siigo; Dataico entre el 2026-10-23 y el 2026-11-05), el precio no se traslada a las suscripciones vigentes (n.º 5) y los reembolsos son manuales en el panel de Wompi (n.º 7).

**Proveedor de pagos (`backend/app/payments/`)**

- `PaymentProvider` (`base.py`) es la interfaz, como `EmailSender`: `checkout_url`, `parse_event`, `fetch_transaction` y `describe`. La aplicación no menciona a Wompi fuera de `payments/wompi.py`, salvo en la ruta del webhook.
- `WompiProvider` (`wompi.py`) lleva en su encabezado las URL de la documentación oficial y la fecha de consulta (2026-10-13). Siguiendo §3.1, este documento no describe los algoritmos de firma: están en el código, con su fuente, y los fijan los tests de `tests/payments/`.
- `UnconfiguredPaymentProvider`: `PAYMENT_PROVIDER=wompi` sin llaves. El pago queda apagado y `/planes` se ve como antes de este paso.
- `FakePaymentProvider` (`fake.py`): pasarela simulada para desarrollo y para Playwright. El botón de pagar lleva a una página de la propia API (`/dev/fake-checkout`, fuera del OpenAPI y `404` con cualquier otro proveedor) con "aprobar" y "rechazar". No se usa con llaves de producción: la API no arranca.
- **Las llaves se validan al arrancar**: las cuatro presentes, todas del mismo ambiente (por su prefijo) y `WOMPI_API_BASE_URL`, si se pone, la de ese ambiente. Si no, la API no arranca y el error dice qué variable, nunca su valor. El log de arranque dice el ambiente (§12).
- `httpx` pasó de dependencia de desarrollo a dependencia de la API: es con lo que se reconsulta a Wompi.

**Datos**

- Tres migraciones, como en el paso 3: DDL que no depende de los datos, la de datos, y el DDL que cierra (`NOT NULL`, `CHECK`, índice único parcial, retiro de `plan_code_legacy` y `payment_token_ref`). La de datos se detiene, sin inventar nada, si encuentra una suscripción con un plan que no existe, con un estado que el modelo no admite, o dos suscripciones vivas de una misma cuenta.
- `subscriptions` queda como en §3.2, más `renewal_mode`. **Índice único parcial `uq_subscriptions_one_live_per_user`**: una cuenta no tiene dos suscripciones `pending`, `active` o `past_due` a la vez.
- `payments` lleva, además de lo previsto en §3.2, **`plan_id`, `coupon_id` y `provider`**: una cuenta puede abrir el pago de un plan, devolverse y abrir el de otro, y lo que se compró lo dice el pago que se aprueba, no la suscripción pendiente. `period_start` y `period_end` son nulos hasta que el pago se aprueba, porque en el pago manual el período depende de cuándo se paga.
- `payment_events`: `subscription_id` nullable, `payment_id`, `event_type`, `processed_at` y `created_at`. Las llaves a la suscripción y al pago son `SET NULL`.
- `coupon_redemptions.user_id` seguía en `CASCADE`. **Desde la entrega 3 es `SET NULL`** (§3.15).

**Alta (`POST /billing/subscriptions`)**

- Recibe `{plan_id, coupon_code?}` y responde `202` con `payment_id`, `checkout_url` y el desglose. No recibe `card_token` ni `acceptance_token` (§11 los listaba): eso es de la entrega 2. Cualquier otro campo, un monto incluido, se ignora.
- Requisitos, con el motivo en `detail.code`: cuenta activa (`403 suspended`), correo confirmado (`403 email_not_verified`), documentos aceptados (`403 consent_required`), y que la cuenta no tenga ya acceso por ser administrador o por acceso manual (`409 already_has_access`). Sin pasarela, `503 payments_unavailable`.
- **Un cupón que no aplica rechaza el pago** (`400 coupon_rejected`, con `reason` y mensaje), a diferencia de la cotización, donde no es un error: cobrar el precio completo a quien escribió un código sería una sorpresa.
- Con una suscripción pagada y vigente, el pago es del período siguiente: mismo plan (`409 other_plan` si no), **precio congelado** de la suscripción y sin cupón (`400 coupon_only_on_first_payment`). Con el período ya vencido es un alta nueva: cualquier plan, al precio de hoy.
- Cada intento crea un `payment` con una referencia nueva (`SA-…`): Wompi rechaza una referencia repetida. Una suscripción que nunca se pagó se reutiliza; no se acumulan filas `pending`.
- Límite: 10 intentos cada 15 minutos por cuenta, más el de códigos de cupón de la cotización.
- `GET /billing/availability` (pública) dice si hay pasarela; `GET /billing/subscription` devuelve la suscripción de la cuenta con `in_force` (si el período pagado sigue vigente, según el reloj del servidor) o `null`.

**Confirmación del pago**

- **Una sola función mueve un pago y su suscripción**: `core/subscriptions.apply_transaction`, y solo con una transacción que salió de reconsultar a Wompi. La usan el webhook y `GET /billing/payments/:id`.
- `POST /webhooks/wompi`: (1) guarda todo evento, con firma válida o no; (2) sin firma válida responde `401` y no reconsulta nada; (3) con firma válida reconsulta la transacción por su id y aplica **esa** respuesta, no el cuerpo del evento. La referencia con la que se busca el pago es la de la respuesta de Wompi, no la del evento.
- **Idempotencia en dos capas.** `payment_events.provider_event_id`: Wompi no manda un id de evento, así que se usa el checksum verificado, que es el mismo en cada reintento. Un evento sin firma válida recibe un id de otro espacio de nombres (`wompi:invalid:…`), para que uno falsificado no pueda ocupar el id de uno auténtico. Y el pago mismo: se resuelve una sola vez, con la fila bloqueada, llegue lo que llegue después.
- Si Wompi no responde a la reconsulta, el webhook contesta `502`, el evento queda sin procesar y el reintento de Wompi lo retoma.
- Una transacción aprobada por un monto o una moneda distintos a los del pago no concede nada: el pago queda en `error`.
- `GET /billing/payments/:id` acepta `?transaction_id=`, que es el `id` que Wompi agrega a la URL de regreso. Viene del navegador: solo sirve para saber qué reconsultar, y la respuesta se aplica solo si su referencia es la de ese pago.
- El pago aprobado activa la suscripción, fija el período, registra la redención del cupón (una por cuenta) y sube `redemptions_count` en SQL. `discount_periods_remaining` queda listo para las renovaciones: 0 con `once`, `duration_periods − 1` con `repeating`, nulo con `forever`.
- **Pagos abiertos con cupón** (auditoría de seguridad del 2026-11-12; decidido por el usuario ese día). El cupón se redime al aprobar, así que entre abrir y aprobar el pago nada lo apartaba: una cuenta podía abrir varios pagos con el mismo cupón y recibir el descuento en cada uno, y varias cuentas podían pasar el tope. Ahora un pago abierto con cupón **reserva un cupo del tope** para su cuenta mientras está pendiente y dentro de `PENDING_PAYMENT_WINDOW` (`coupon_terms`; el cupón se bloquea al abrir el pago). La misma cuenta puede reintentar con el cupón: el pago nuevo reemplaza al abandonado. Si aun así se aprueban dos pagos con cupón de la misma cuenta, o un cupón pasa su tope, o una renovación con descuento llega con los periodos de descuento agotados, el período se concede (el dinero salió) y queda un error en el log, que llega a GlitchTip, para que el admin revise si corresponde reembolsar la diferencia.
- **`users.access_type` no se toca**: el acceso sale de la suscripción, por `has_access`, que no cambió.
- Correos: bienvenida al activar y recibo de cada cobro aprobado, solo en la llamada que resolvió el pago. El recibo dice que es una constancia de pago, no una factura.

**Frontend**

- `/planes`: el botón depende de la cuenta (ver "Decisiones"). Una cuenta con documentos por aceptar tampoco ve el botón: no podría pagar, y el aviso de la página la lleva a aceptarlos.
- `/planes/pagar?plan=…`: resumen, campo de cupón, total del servidor, la nota de la tasa de cambio y el botón que lleva a Wompi. Sin correo confirmado el botón está apagado.
- `/pago/:id`: a donde vuelve el cliente. Consulta el pago cada 3 segundos, unos dos minutos, y muestra lo que responda el servidor; si sigue pendiente, lo dice y deja de consultar sola.

**Tests**

- `tests/payments/test_wompi.py` y `tests/billing/test_periods.py`: firmas, lectura de eventos, reconsulta, validación de llaves y cálculo de períodos, sin base ni red.
- `tests/api/test_subscriptions.py`: usa el `WompiProvider` de verdad con un transporte HTTP que responde desde un diccionario, así que pasa por la verificación de firma real sin salir a la red. De §3.9, en verde los que tocan esta entrega: firma inválida, evento duplicado, transacción declinada, suscripción vencida, reconsulta que contradice al evento, referencia desconocida, monto enviado por el cliente y cupón rechazado con motivo. Además: cuenta sin correo confirmado (§5.8) y una sola redención por pago aprobado.
- Playwright (`e2e/subscribe.spec.ts`): una cuenta sin acceso se suscribe con cupón en la pasarela simulada y entra a la mesa; pago rechazado; sin correo confirmado; el administrador no ve la opción de suscribirse.

**Lo que queda sin probar o sin hacer**

- Contra el sandbox se probó el 2026-10-13 el pago aprobado con tarjeta: firma de integridad, regreso con `?id=`, reconsulta y, en el VPS, el webhook con eventos reales. **Faltan un pago rechazado y un medio que no responde de inmediato** (PSE o Nequi), que es el caso en que el webhook resuelve el pago sin ayuda de la pantalla. Queda anotado en `DESPLIEGUE.md`.
- El VPS corre con llaves de sandbox: hasta pasar a las de producción, cualquier cuenta obtiene acceso pagando con la tarjeta de prueba.
- Wompi rechaza una dirección de regreso con `localhost` o `127.0.0.1` (`403` en el checkout). No afecta a producción; para probar en local se usa `localtest.me` (`DESPLIEGUE.md`).
- La documentación de Wompi no describe una consulta por referencia. Si el cliente no vuelve del checkout y el webhook no llega, el pago queda `pending` hasta que llegue un evento.
- **Un pago aprobado que después se anula o se reembolsa no quita el acceso**: el pago ya está resuelto y el evento posterior no lo mueve. Hoy se corrige a mano; el admin de pagos es de la entrega 3 y del paso 6. **Desde el paso 6 (§4.8) la anulación sí retira el período**; el reembolso se registra a mano.
- Una renovación manual no aplicaba el descuento de un cupón `repeating` o `forever`. **Corregido en la entrega 2** (§3.14).
- No se usa `expiration-time` en el checkout: un pago abierto se puede completar más tarde, al precio con que se abrió.
- `past_due` no daba acceso en `has_access`. **Desde la entrega 2 sí**, mientras el período pagado esté vigente (§3.14).
- La exportación de datos de la cuenta (`GET /auth/me/export`) devolvía `payments` vacío. **Desde la entrega 3 trae la suscripción y los pagos** (§3.15).

### 3.13 Wompi, entrega corta: la suscripción en `/cuenta` y en el admin (2026-10-13)

> **Historia.** Wompi salió del proyecto el 2026-10-22 y su código se retiró el 2026-10-23 (§3.18). Esta sección describe lo que se construyó con él; lo genérico que sigue vigente está listado en §3.18.

Adelantada de la entrega 3 por decisión del usuario, antes de la entrega 2 (rama `fase-4-paso-5a2-suscripcion-en-cuenta-y-admin`). Con la entrega 1 ya desplegada, el administrador veía cuentas con acceso por "Suscripción" sin poder saber qué habían pagado, y el suscriptor no encontraba su suscripción en ninguna parte. **Todo es de solo lectura**: cancelar, reanudar, cambiar el medio de pago y las acciones del admin sobre una suscripción o un pago siguen en la entrega 3.

**Decisión del usuario: el acceso manual sobre un suscriptor queda como está, y se explica.** `has_access` evalúa el acceso manual antes que la suscripción (§2.2), así que:

- Darle **Invitado** o **Completo** a un suscriptor sí tiene efecto: entra por ese acceso, y mientras lo tenga no se le ofrece pagar (`409 already_has_access`). Su período pagado sigue corriendo debajo.
- Dejarlo en **Sin acceso manual** no le quita la mesa: sigue entrando por su suscripción. Para sacarlo, se suspende la cuenta.
- El formulario de acceso manual de `/admin/usuarios` lo dice cuando la cuenta tiene una suscripción vigente. La alternativa (que el servidor rechace el acceso manual a quien paga) se descartó.

**API**

- `GET /billing/payments`: el historial de la cuenta, paginado (`limit`, `offset`), lo más reciente primero. **No trae los pagos `pending`**: casi todos son intentos que no se completaron. Al cliente no le llegan la referencia ni lo que dijo el proveedor.
- `GET /admin/users/:id` suma `subscription` (la que tiene un período pagado, con `in_force`) y `payments`: los últimos 20 intentos, incluidos los que no se completaron, con su referencia, el id de la transacción en Wompi y el motivo del rechazo.
- `GET /admin/users?subscription=`: `in_force` (período pagado vigente), `lapsed` (pagó y venció), `pending` (abrió un pago y no lo completó) o `none` (nunca abrió uno). **No es `subscriptions.status` tal cual**, como proponía §4.3: hoy nadie pone el estado `expired`, así que una suscripción vencida sigue en `active`, y filtrar por la columna habría mostrado como activas cuentas sin acceso. Es un filtro de lista; la decisión de acceso de cada fila sigue siendo la de `has_access`. Cuando la entrega 2 introduzca `past_due` y `expired` se revisa si hace falta además el estado crudo.
- `api/presenters.py` arma la suscripción y el pago (`subscription_response`, `payment_response`, `admin_payment_response`) para el usuario y para el admin.

**Frontend**

- `/cuenta`: tarjeta **Suscripción** (plan, vigente o vencida, hasta cuándo, precio congelado, que no se renueva sola y el enlace para pagar el período siguiente) y tarjeta **Historial de pagos**.
- `/admin/usuarios`: filtro "Suscripción", y en el detalle de la cuenta el bloque de suscripción y pagos y la nota del acceso manual.
- `/planes` ya no ofrece un pago que el servidor rechazaría: una cuenta con acceso manual, suspendida o con documentos por aceptar no ve el botón aunque tenga una suscripción vigente. Era una inconsistencia de la entrega 1.
- La lista de `/admin/usuarios` descarta la respuesta de una búsqueda anterior que llegue tarde: la lista completa del primer render podía pisar el resultado de una búsqueda ya hecha.

**Tests**

- Los tests de API ya no dependen de las llaves de `backend/.env`: el cliente de tests arranca siempre sin pasarela, y el test que necesita una la pone encima. Con las llaves de sandbox en el `.env` local, un test habría construido el proveedor real.
- `tests/api/test_subscriptions.py`: historial de la cuenta, detalle del admin y los cuatro valores del filtro. Playwright: `/cuenta` después de pagar, el admin que encuentra la cuenta por su suscripción, el suscriptor con acceso manual, y la cuenta que nunca ha pagado.

**Lo que seguía pendiente** y dónde quedó: cancelar y reanudar (§3.14); cambiar el medio de pago y el modo, la sección de pagos de la exportación de datos y el borrado de la cuenta con pagos (§3.15). Las acciones del admin (extender, cancelar, reconsultar) y los reembolsos en el admin son del paso 6.

### 3.14 Wompi, entrega 2: tokenización y renovación automática (2026-10-13)

> **Historia.** Wompi salió del proyecto el 2026-10-22 y su código se retiró el 2026-10-23 (§3.18). Esta sección describe lo que se construyó con él; lo genérico que sigue vigente está listado en §3.18.

Segunda de las tres entregas del paso 5 (rama `fase-4-paso-5b-renovacion`). **El paso 5 no está cerrado**: falta la entrega 3.

**Probado contra el sandbox de Wompi el 2026-10-13, en local, con tarjeta.** El usuario escribió la tarjeta de prueba en el widget: guardó el medio, el primer cobro quedó aprobado y la cuenta entró. Después se adelantó el vencimiento de esa suscripción en la base de la prueba y se corrió el job tres veces: avisó, cobró a la fuente guardada y, con el cobro aprobado, extendió el período. También se probó la tarjeta que Wompi rechaza: el pago queda `declined` y no hay acceso. **Nequi y las tarjetas con 3D Secure siguen sin probar**; la lista está al final.

**Decisiones del usuario (2026-10-13)**

- **Se pueden guardar tarjetas y Nequi.** Daviplata y Bancolombia quedan fuera; quien quiera pagar con otro medio tiene el pago manual.
- **La tarjeta se escribe en el widget de Wompi**, en modo tokenización. A nuestra página solo vuelve un token y su tipo. **Reemplazada el 2026-10-19** por un formulario propio que tokeniza contra la API de Wompi (§3.16).
- **Cancelar y reanudar la renovación entran en esta entrega** (estaban en la 3): no se enciende un cobro automático que el cliente no pueda detener. Cambiar el medio de pago y pasar de un modo al otro siguen en la entrega 3.
- **Ningún modo entra marcado** en la pantalla de pago: el cliente elige entre pago manual y renovación automática, y el botón no se enciende antes.
- El aviso va 7 días antes del primer intento de cobro (decidido en la entrega 1; dos días desde el 2026-12-24); en el pago manual, 7 días antes del vencimiento.

**Proveedor**

- `PaymentProvider` suma `tokenizer`, `acceptance`, `create_payment_source` y `charge`. Las URL de la documentación y la fecha de consulta están en el encabezado de `payments/wompi.py`.
- El widget en modo tokenización está mencionado en la documentación ("Fuentes de pago") sin detallar qué devuelve. Se leyó del propio `widget.js` el 2026-10-13: se abre con la llave pública y `widgetOperation: "tokenize"`, y al terminar llama al callback con `{ payment_source: { token, type } }`. Queda anotado en `frontend/lib/tokenize.ts`. Si Wompi cambia el widget, es lo primero que hay que volver a mirar.
- El cobro a un medio guardado lleva la misma firma de integridad del checkout, `recurrent: true` y, solo si es tarjeta, `installments: 1`.
- La pasarela simulada tiene "medios" de prueba (cobros aprobados, cobros rechazados, medio que no se puede guardar) para Playwright y desarrollo.

**Datos**

- Una migración, solo DDL: `subscriptions.payment_source_type` (`CARD` | `NEQUI`) y `subscriptions.notice_sent_for`, el `current_period_end` del período cuyo aviso ya se envió. Es lo que hace que el aviso salga una vez por período aunque el job corra cada hora.
- **Nunca se guardan datos de tarjeta ni el token**: solo `payment_source_id` (la referencia de Wompi), `card_brand` y `card_last4`. Un test vuelca las filas y lo comprueba.

**Alta con medio de pago guardado**

- `GET /billing/acceptance` (con sesión) trae los dos contratos de Wompi y sus tokens, pedidos al momento. `GET /billing/availability` dice además cómo se tokeniza (`tokenizer`) y la llave **pública**.
- `POST /billing/subscriptions` acepta `renewal_mode: "automatic"` con `payment_source_token`, `payment_source_type`, `acceptance_token` y `personal_data_token`. Guarda el medio en Wompi **antes** de escribir nada: si Wompi no lo acepta (`400 payment_source_rejected`), no queda ni suscripción ni pago. Después crea el pago y le cobra. Responde `202` sin `checkout_url`; la pantalla de resultado espera igual que en el pago manual.
- Si Wompi no contesta al cobrar, el pago queda en `error` sin transacción y la respuesta es `502`. **Ese pago todavía se puede resolver**: si el cobro sí llegó a Wompi, su evento lo activa después.
- Con una suscripción vigente: la que se renueva sola no admite un pago manual (`409 renews_automatically`), y la de pago manual no puede pasar a automática todavía (`409 mode_change_not_available`).

**Job de renovaciones**

- `backend/scripts/run_renewals.py`, cada hora. La lógica está en `core/renewals.py` y el calendario en `billing/schedule.py` (puro, con `mypy` estricto).
- **Calendario**: intentos a 48 h, 24 h y 0 h antes de `current_period_end`. Si el job estuvo caído, los atrasados se hacen de a uno por corrida, en orden.
- **Aviso antes del cobro**: dos días antes del primer intento (`RENEWAL_NOTICE_DAYS`; 7 hasta el 2026-12-24), una vez por período. Si a la hora de cobrar el aviso todavía no ha salido, esa corrida avisa y **no cobra**; el cobro queda para la siguiente. No se le escribe a una suscripción cancelada. **Desde el 2026-10-21 el aviso se envía en la corrida misma y `notice_sent_for` se anota solo si el envío salió**: antes se anotaba antes de enviar, y un SMTP caído dejaba el aviso por enviado y el cobro salía sin él. Si el envío falla, la corrida no cobra y la siguiente vuelve a avisar; lo mismo con el aviso de vencimiento del pago manual. La corrida con un aviso que no salió termina con código 1. **Si el período ya terminó y el aviso sigue sin salir, la suscripción vence** en esa corrida, sin cobrar (decidido por el usuario el 2026-10-21), con el correo de vencimiento que dice que no se le cobró porque el aviso no salió. Un aviso que sí sale después del vencimiento (el job estuvo caído, o la suscripción pasó a automática a última hora) sigue cobrando en la corrida siguiente.
- **Idempotencia en dos capas**: el job toma un candado de Postgres (`pg_try_advisory_lock`) y, si otra corrida lo tiene, sale sin hacer nada; y cada intento lleva la referencia `SA-R-<suscripción>-<vencimiento>-<intento>`, que choca con la restricción única de `payments.reference` si ya existe. El pago se confirma en la base antes de cobrar.
- Al aprobarse, el período avanza desde el `current_period_end` anterior, no desde el día del cobro. El precio es el congelado de la suscripción, con el descuento que todavía lleve.
- **Cobro rechazado**: `past_due`, correo de cobro fallido, y el acceso sigue hasta `current_period_end`. Si Wompi no contesta, cuenta como intento hecho pero no se le escribe al cliente: no fue su tarjeta.
- **Los tres fallan**: `expired` exactamente en `current_period_end`, sin gracia, con su correo. Un cobro todavía sin resolver impide vencer.
- **Pago manual**: aviso 7 días antes del vencimiento y, si no se pagó, `expired` con su correo. Una cancelada vence sin correo.
- Una suscripción con problemas no detiene a las demás: se registra y el script sale con código 1.

**Estados y acceso**

- `has_access` ahora da acceso también en `past_due` mientras el período pagado esté vigente, y reporta `expired` (y no `no_access`) para una suscripción que el job marcó como vencida. Son los dos únicos cambios en `core/access.py`.
- Al volver después de vencida se crea una suscripción nueva; la vencida queda como historia. `current_subscription` (lo que ven `/cuenta` y el admin) incluye las vencidas.

**Cupón `repeating`**

- `billing/pricing.renewal_quote` calcula cada renovación desde el precio congelado y `discount_periods_remaining`; cada renovación aprobada gasta uno. Con `forever` descuenta siempre. **El cupón no se vuelve a validar**: lo prometido al suscribirse se cumple aunque después se desactive o venza.
- Aplica igual al pago manual del período siguiente, que en la entrega 1 cobraba el precio completo.

**Cancelar y reanudar**

- `POST /billing/subscription/cancel`: solo para la renovación automática vigente. `status = canceled`, `cancel_at_period_end = true`, acceso hasta `current_period_end`, y correo de confirmación. El job no la cobra ni le avisa.
- Si había un cobro en curso al cancelar y se aprueba, ese período se le da pero la suscripción sigue cancelada.
- `POST /billing/subscription/resume`: antes del vencimiento, vuelve a `active` con su medio de pago. Si después de cancelar abrió otro pago sin completarlo, esa suscripción pendiente se descarta.

**Correos nuevos**: aviso del próximo cobro, período por vencer (pago manual), cobro fallido, suscripción vencida y renovación cancelada. La bienvenida dice si el plan se renueva solo. Los arma `core/billing_emails.py`.

**Frontend**

- `/planes/pagar`: selector de modo, los dos contratos de Wompi con sus casillas, y el botón que abre la ventana de Wompi.
- `/cuenta`: medio de pago guardado ("Visa •••• 4242"), próximo cobro, y cancelar o reanudar, con confirmación en la misma tarjeta.
- `/planes`: una suscripción que se renueva sola no lleva botón de pago.

**Tests**

- `tests/billing/test_schedule.py`: calendario, avisos, vencimiento y precio de la renovación, sin base ni red.
- `tests/api/test_renewals.py`: el job se llama directo con el `now` que cada caso necesita. De §3.9 quedan en verde los cuatro que faltaban: dos corridas sobre el mismo período → un solo cobro; cancelación → acceso hasta el fin del período y sin cobros; cambio de precio → renovación con el precio congelado; tres intentos fallidos → `expired` en `current_period_end`. **Con esto están los doce.**
- Playwright: renovación automática de punta a punta (elegir el modo, aceptar los contratos, guardar el medio, entrar, cancelar y reanudar) y primer cobro rechazado.
- Las migraciones se subieron, se bajaron y se volvieron a subir en una base desechable, y el script del job se corrió allí, también con el candado tomado.

**Lo que queda sin probar o sin hacer**

- **Lo que la prueba contra el sandbox corrigió o aclaró (2026-10-13)**: el widget entrega el token como se leyó en su código y ofrece tarjeta y Nequi. **La fuente de pago no trae la marca de la tarjeta** (su `public_data` solo tiene `bin`, `last_four`, `card_holder`, `validity_ends_at` y `type`); la marca viene en la transacción (`payment_method.extra.brand`), así que `apply_transaction` la anota con el primer cobro aprobado. **El widget solo tokeniza en un contexto seguro** (https o `localhost`): cifra la tarjeta en el navegador, y abierto desde `http://localtest.me` falla con "Tu tarjeta no pudo ser verificada (error desconocido)". En producción no afecta; para probar en local, `DESPLIEGUE.md`. En la ventana de Wompi los botones de tarjeta y Nequi se ven como deshabilitados (sin color, con el cursor de "no permitido") aunque funcionan.
- **Los botones que se ven deshabilitados en la ventana de Wompi son un defecto de Wompi, no nuestro** (investigado el 2026-10-19). La ventana es un iframe de `https://checkout.wompi.co/p/`, y el estilo de lo que hay dentro no se puede cambiar desde nuestra página. En modo tokenización, el `widget.js` vigente ese día (`configAsTokenize`) solo lee `publicKey` y `widgetOperation`, y nosotros ya mandamos las dos: no hay opción que corrija el aspecto. La documentación ("Fuentes de pago") solo muestra el modo tokenización como botón (`<script data-render="button" data-widget-operation="tokenize">` dentro de un `<form method="POST">`); nosotros lo abrimos por JavaScript (`new WidgetCheckout(...).open`). En el `widget.js` los dos caminos pasan por la misma configuración (`configAsTokenize`) y la misma ventana (`openModal`): el botón solo agrega el `<form>` al que se envía el token. Lo demás coincide con esa página: la fuente de pago se crea en el backend con la llave privada y los dos tokens de aceptación, y se usa solo si queda `AVAILABLE`; el cobro va con `payment_source_id`, la firma de integridad, `recurrent` y, si es tarjeta, `installments`. Se redactó un reporte para el soporte de Wompi. **El mismo día el usuario decidió reemplazar el widget por un formulario propio** (§3.16).
- **Nequi**: el token queda pendiente hasta que el cliente lo aprueba en su app. Se asumía que el widget espera esa aprobación antes de devolverlo. **Probado en la entrega 3** (§3.15): en el sandbox el widget entregó un token que Wompi aceptó como fuente de pago, y los cobros a esa fuente se aprobaron y se rechazaron según el número de prueba. No se escucha todavía el evento `nequi_token.updated`.
- **Tarjetas que exigen 3D Secure**: la documentación tiene una guía aparte (3RI) que no se implementó. Si el banco pide autenticación en un cobro sin el cliente presente, ese cobro se rechaza y sigue el camino de los reintentos.
- El cron no estaba programado al construir esta entrega. **El usuario lo programó en Dokploy el 2026-10-13**, al desplegarla (`DESPLIEGUE.md`). Sin él no hay cobros, ni avisos, ni vencimientos marcados (el acceso sí cae en su fecha, porque lo decide `has_access`).
- Cambiar el medio de pago, pasar de un modo al otro y el borrado de la cuenta con una renovación activa: **hechos en la entrega 3** (§3.15). Las acciones del admin sobre una suscripción son del paso 6.
- Una fuente de pago no se anula en Wompi al cancelar: la documentación solo describe anularla para Daviplata y Bancolombia.

### 3.15 Wompi, entrega 3: gestión de la suscripción y cierre de la cuenta (2026-10-13)

> **Historia.** Wompi salió del proyecto el 2026-10-22 y su código se retiró el 2026-10-23 (§3.18). Esta sección describe lo que se construyó con él; lo genérico que sigue vigente está listado en §3.18.

Tercera y última entrega del paso 5 (rama `fase-4-paso-5c-cuenta-y-cierre`). **Con ella el usuario dio el paso 5 por cerrado el 2026-10-13**, después de desplegarla y probarla en el VPS con llaves de sandbox. Cancelar y reanudar, el apartado de suscripción de `/cuenta`, el historial de pagos, la suscripción en el detalle del admin y su filtro ya habían entrado en las entregas anteriores (§3.13 y §3.14); aquí está lo que faltaba.

**Qué NO entra** (es del paso 6, como decía el encargo del paso 5): las acciones del admin sobre una suscripción o un pago (extender, cancelar, reconsultar) y `/admin/suscripciones` y `/admin/pagos`. Tampoco los reembolsos por API.

**Cambiar el medio de pago y pasar de un modo al otro**

Las dos cosas son sobre la misma suscripción, sin perder el período pagado, y ninguna cobra nada: el período vigente ya está pagado.

- `PUT /billing/payment-method {payment_source_token, payment_source_type, acceptance_token, personal_data_token}` guarda un medio de pago en la suscripción vigente, que queda renovándose sola con él. Un solo endpoint para tres casos: **cambiar la tarjeta o el Nequi** de una renovación automática, **pasar de pago manual a renovación automática**, y **reanudar una renovación cancelada con otro medio**. El medio se guarda en Wompi antes de escribir nada: si Wompi no lo acepta (`400 payment_source_rejected`), todo queda como estaba. Pide otra vez los dos contratos de Wompi, porque cada fuente de pago se crea con ellos.
- El primer cobro al medio nuevo es el de la renovación, con su aviso por correo antes. Al pasar de manual a automática se borra `notice_sent_for`: el aviso de vencimiento del pago manual no vale como aviso del cobro.
- **En mora (`past_due`)**: guardar un medio nuevo reintenta el cobro de inmediato (`core/renewals.retry_now`), sin esperar a la hora del siguiente intento. Es uno de los tres intentos del período y lleva la misma referencia que usaría el job, así que si el job llegara a hacerlo a la vez, uno de los dos choca con la referencia única. **Agotados los tres no se cobra más**: la suscripción vence en su fecha, y el cliente puede pasar a pago manual y pagar a mano antes.
- `DELETE /billing/payment-method` pasa a **pago manual**: se borra la referencia del medio de pago, la marca y los últimos cuatro, y no se cobra más. La diferencia con cancelar es lo que pasa después: a la de pago manual se le avisa del vencimiento y paga el período siguiente cuando quiera. Vale también desde una renovación cancelada o en mora.
- Abrir un pago con `renewal_mode: automatic` teniendo un período pagado sigue rechazado (`409 mode_change_in_account`): eso cobraría un período, y el cambio de modo no cobra.
- Correos: "Cambió el medio de pago" (dice si con eso se activó la renovación, que hoy no se cobró nada, y cuánto y cuándo es el próximo cobro) y "Tu suscripción pasó a pago manual". Los dos terminan con qué hacer si no fue el titular.
- La marca de una tarjeta recién guardada no se conoce hasta su primer cobro (§3.14): mientras tanto `/cuenta` muestra "Tarjeta •••• 4242". Ahora se anota con el primer cobro **resuelto**, aprobado o no, y solo si los últimos cuatro de la transacción son los de la tarjeta guardada (un cobro tardío a la tarjeta anterior no le pone su marca a la nueva).
- Un pago aprobado cuya suscripción pendiente se descartó (al reanudar o cambiar de modo con ese pago en curso) extiende la suscripción viva de la cuenta, en vez de quedar sin a quién darle el período.

**Eliminar la cuenta con pagos** (`DELETE /auth/me`; decidido el 2026-10-13: se conservan los pagos anonimizados y la suscripción se borra)

- La suscripción se borra en cascada, y con ella la referencia del medio de pago: eso es lo que cancela la renovación. Sin esa referencia no hay cómo volver a cobrar, y el job ya no encuentra la suscripción.
- `payments` queda sin cuenta (`user_id` null). La fila no tiene nada más que identifique a nadie.
- **`payment_events` se anonimiza** (`core/payment_privacy.py`): el evento de Wompi trae el correo del cliente y datos de su medio de pago, así que se reduce a qué transacción fue, su estado, su monto y su fecha. Un evento que llegue después de borrada la cuenta se guarda ya reducido.
- **`coupon_redemptions.user_id` pasa de `CASCADE` a `SET NULL`** (migración `c8e3a5d7f216`, solo DDL): el uso del cupón queda sin cuenta y `redemptions_count` sigue coincidiendo con las filas. En el admin aparece como "Cuenta eliminada". El downgrade borra los usos que ya quedaron sin cuenta.
- **Con un cobro en proceso no se elimina todavía** (`409`): un pago que Wompi ya recibió y no ha resuelto, si se aprobara después, quedaría cobrado sin cuenta. Un pago abierto que nunca llegó a Wompi no lo impide.
- El correo de despedida dice, si había suscripción, que se eliminó con la cuenta, que la renovación quedó cancelada y qué se conserva de los pagos. `/cuenta` lo avisa antes de confirmar: se pierde el acceso del período ya pagado.
- `user_consents` sigue borrándose en cascada (§6.7): no se tocó.

**Exportar los datos** (`GET /auth/me/export`): trae `subscription` y `payments` (todos, también los que no se completaron), como los ve su dueño: sin la referencia del pago ni la del medio de pago.

**Frontend**

- `components/billing/PaymentSourceForm.tsx`: los dos contratos de Wompi, la ventana de Wompi y el botón. Lo usan la pantalla de pago y `/cuenta`; no hay otro sitio donde se guarde un medio de pago.
- `/cuenta`, apartado de suscripción: "Cambiar el medio de pago", "Pasar a pago manual" y "Cancelar la renovación" en la automática; "Activar la renovación automática" en la de pago manual; "Reanudar" y "Reanudar con otro medio de pago" en la cancelada. Todo se confirma en la misma tarjeta.
- Una cuenta con acceso manual que además tiene una renovación automática ve las mismas acciones (antes solo veía la nota, sin forma de cancelar).
- `/planes/pagar`, al pagar a mano el período siguiente, enlaza a `/cuenta` para quien prefiera que se renueve sola.

**Tests**

- `tests/api/test_subscription_changes.py`: cambio de tarjeta sin cobro y renovación a la tarjeta nueva; medio rechazado; de manual a automática con su aviso antes del cobro; de automática a manual; reanudar con otro medio; en mora, reintento inmediato, tope de tres y cobro en curso; borrado con renovación activa (pagos, evento, cupón, job); cobro en proceso; evento tardío; exportación.
- Playwright (`e2e/subscription-manage.spec.ts`): de manual a automática, cambio de medio y vuelta a manual; reanudar con otro medio; eliminar la cuenta con renovación.
- La migración se subió, se bajó (con un uso de cupón sin cuenta, que el downgrade borra) y se volvió a subir en una base desechable.

**Prueba contra el sandbox (2026-10-13, en local)**

Con las tarjetas de prueba publicadas por Wompi, tokenizadas por su API (sin el widget), y nuestra API para todo lo demás:

- Alta automática aprobada; paso a pago manual; de vuelta a automática con un medio nuevo, sin ningún cobro.
- Cambio a la tarjeta que Wompi rechaza; con el vencimiento adelantado en la base de la prueba, el job avisó, cobró y el cobro quedó rechazado: `past_due`, con acceso, y la marca de esa tarjeta anotada.
- En mora, cambio a la tarjeta buena: el reintento salió de inmediato con la referencia del segundo intento y quedó aprobado; el período se extendió desde el vencimiento.
- Exportación con la suscripción y los tres pagos.
- Cuenta eliminada: sin usuario ni suscripción, los tres pagos sin cuenta, y el job sin nada que hacer.

Y el usuario, en `/cuenta`, con la ventana de Wompi de verdad (desde `http://localhost`): cambiar el medio de pago, pasar a pago manual, activar la renovación automática, cancelar y reanudar, con tarjeta y con Nequi.

- **Nequi, de punta a punta**: guardó el Nequi de prueba que rechaza los cobros (`3992222222`); con el vencimiento adelantado, el job avisó, cobró y el cobro quedó rechazado ("Pago automático DECLINADO en Sandbox"), con la suscripción en mora y el acceso intacto. Después guardó el Nequi que aprueba (`3991111111`): el reintento salió de inmediato, quedó aprobado y el período se extendió.
- **Los números de prueba "de rechazo" de Wompi rechazan el cobro, no el guardado**: una tarjeta o un Nequi de esos se guarda sin problema, y el rechazo aparece al cobrarle (en el alta o en la renovación). En `/cuenta` no se cobra nada, así que ahí siempre "pasa".

**Lo que queda sin probar o sin hacer**

- **Tarjetas con 3D Secure**: siguen como en §3.14. Nequi ya se probó (arriba); lo que no se escucha todavía es el evento `nequi_token.updated`, que en el sandbox no hizo falta.
- En el sandbox un cobro a una fuente de pago responde `PENDING` y se resuelve segundos después. Con el webhook (VPS) llega solo; en local lo resuelve la siguiente corrida del job. Por eso, tras cambiar la tarjeta en mora, `/cuenta` puede decir que el cobro "todavía no pasó" y el resultado llega por correo.
- **La fuente de pago no se anula en Wompi** al cambiarla, al pasar a manual ni al eliminar la cuenta: se borra nuestra referencia, que es lo único con lo que se le puede cobrar desde aquí. La documentación solo describe anularla para Daviplata y Bancolombia.
- Un cobro del job que coincida en el mismo instante con el borrado de la cuenta puede quedar aprobado sin cuenta. Queda en el log como error ("aprobado sin suscripción") y se devuelve a mano desde el panel de Wompi.
- Acciones del admin sobre suscripciones y pagos, y que un pago anulado o reembolsado quite el acceso: paso 6. **Hechas en la entrega 1 del paso 6** (§4.8).

### 3.16 Tokenización con un formulario propio (decidida y construida el 2026-10-19)

> **Historia.** Wompi salió del proyecto el 2026-10-22 y su código se retiró el 2026-10-23 (§3.18). Esta sección describe lo que se construyó con él; lo genérico que sigue vigente está listado en §3.18.

**Decisión del usuario (2026-10-19)**: el widget de Wompi en modo tokenización se reemplaza por un formulario nuestro que tokeniza contra la API de Wompi, como lo describe su documentación. Reemplaza la decisión del 2026-10-13 de escribir la tarjeta en el widget (§3.14). Motivos: en la ventana del widget los medios de pago se ven deshabilitados aunque funcionan, y eso no se puede corregir desde nuestra página; además, abrirlo en modo tokenización por JavaScript no está en la documentación, que solo lo muestra como botón dentro de un `<form>` (§3.14, "Lo que queda sin probar o sin hacer").

**Fuente de verdad**: "Fuentes de pago" (`https://docs.wompi.co/docs/colombia/fuentes-de-pago/`) y la sección "Tokeniza una tarjeta" de "Métodos de pago" (`https://docs.wompi.co/docs/colombia/metodos-de-pago/#tokeniza-una-tarjeta`), consultadas el 2026-10-19. Al construir se vuelven a leer: nada de memoria (§3.1).

**Lo que no cambia**

- La fuente de pago la crea el backend: `POST /v1/payment_sources` con la llave privada, `type`, `token`, `customer_email`, `acceptance_token` y `accept_personal_auth`, y solo sirve si queda `AVAILABLE` (`payments/wompi.create_payment_source`). El cobro, el job de renovaciones, las referencias y la idempotencia tampoco cambian.
- Los dos contratos de Wompi se aceptan en nuestra pantalla antes de tokenizar (`GET /billing/acceptance`).
- Solo tarjeta y Nequi. Daviplata y Bancolombia siguen fuera.
- Nunca se guarda el token ni un dato de tarjeta: solo la referencia de la fuente de pago, la marca y los últimos cuatro.
- `components/billing/PaymentSourceForm.tsx` sigue siendo el único lugar del frontend que guarda un medio de pago, en el alta (`/planes/pagar`) y en `/cuenta`. La pasarela simulada (`fake`) sigue para Playwright y desarrollo.
- El pago manual sigue con el Web Checkout de Wompi (§3.12).

**Lo que cambia**

- **Tarjeta**: el formulario pide número, CVC, mes y año de vencimiento (dos dígitos cada uno) y titular. Se tokeniza con el flujo cifrado, que es el que recomienda la documentación: `GET /v1/tokens/keys/tokenization` para la llave de cifrado y `POST /v1/tokens/cards` con un JWE (RSA-OAEP-256, A256GCM) en el campo `payload`, con la llave **pública** del comercio como Bearer. Wompi responde el token en `data.id`. El flujo simple, sin cifrar, solo con decisión del usuario.
- **Los datos de la tarjeta van del navegador directo a Wompi y nunca pasan por nuestro backend**: ni en una petición, ni en un log, ni en GlitchTip, ni en `localStorage`. Se borran del estado del formulario al terminar, salga bien o mal. Si la API de tokens no admite llamadas desde el navegador (CORS), no se resuelve pasándola por nuestro servidor: eso amplía lo que el comercio tiene que cumplir y es otra decisión del usuario. (Al construir, solo el endpoint de la llave de cifrado no las admitía; el usuario decidió que esa llave, que no es un dato de tarjeta, la pida el backend. Ver "Cómo quedó construido".)
- **Nequi**: el cliente escribe su celular; `POST /v1/tokens/nequi` con la llave pública devuelve un token `PENDING`; el cliente acepta la suscripción en su app; se consulta `GET /v1/tokens/nequi/{id}` hasta que quede `APPROVED`, con un tiempo límite y la opción de volver a intentar. Solo entonces el token va a nuestro backend, como hoy.
- Un token de tarjeta no se usa más de dos veces (lo dice la documentación): cada intento de guardar pide uno nuevo.
- `TokenizerInfo.kind` deja de ser `wompi_widget`, y `frontend/lib/tokenize.ts` se reescribe sin `widget.js`.

**Por confirmar antes del lanzamiento** (§10 n.º 15): con el widget la tarjeta se escribía en una ventana de Wompi; con el formulario se escribe en nuestra página. En general eso amplía lo que exige PCI DSS (de SAQ A a SAQ A-EP), así que hay que preguntarle a Wompi qué pide. Las cabeceras CSP de §13.4 pasan a convenir.

**Cómo se da por bueno**: los tests de backend y de Playwright en verde, y una prueba a mano contra el sandbox, en `/planes/pagar` y en `/cuenta`, con una tarjeta que aprueba, una que rechaza el cobro, y los Nequi de prueba `3991111111` (aprueba) y `3992222222` (rechaza).

#### Cómo quedó construido (2026-10-19)

Rama `fase-4-tokenizacion-formulario-propio`. No toca el pago manual, el cobro ni el job de renovaciones.

**Lo que se leyó de la documentación (2026-10-19)**, citado en `frontend/lib/tokenize.ts` y en `backend/app/payments/wompi.py`:

- "Tokeniza una tarjeta" recomienda el flujo cifrado: `GET /v1/tokens/keys/tokenization` devuelve la llave RSA en `data.publicKey`; el JWE (RSA-OAEP-256, A256GCM) lleva `number`, `cvc`, `exp_month` y `exp_year` (dos dígitos cada uno) y `card_holder`, y va en `payload` a `POST /v1/tokens/cards`, con la llave pública del comercio como Bearer. El token viene en `data.id`. "No uses un token más de dos veces."
- "Fuentes de pago", Nequi: `POST /v1/tokens/nequi {phone_number}` con la llave pública devuelve `PENDING`; `GET /v1/tokens/nequi/{id}` pasa a `APPROVED` cuando el cliente acepta en su app.
- Datos de prueba: tarjeta `4242 4242 4242 4242` (aprobada) y `4111 1111 1111 1111` (declinada), con cualquier vencimiento futuro y CVC de 3 dígitos; cualquier otra termina en `ERROR`. Nequi `3991111111` (aprobada) y `3992222222` (declinada). Como ya se vio en §3.15, el rechazo aparece al cobrar, no al guardar.
- La página usa `https://api.wompi.co/v1` como URL base de sus ejemplos. Aquí se sigue usando la de cada ambiente (`sandbox.wompi.co` / `production.wompi.co`, de "Ambientes y llaves"), que respondió bien en la prueba.

**CORS, comprobado con la llave de sandbox el 2026-10-19** (origen `http://localhost:3000`): `POST /v1/tokens/cards`, `POST /v1/tokens/nequi` y `GET /v1/tokens/nequi/{id}` responden con `Access-Control-Allow-Origin: *`. **`GET /v1/tokens/keys/tokenization` no**: su preflight lo trae, pero la respuesta real no, en sandbox y en producción, así que el navegador no puede leerla. **Decisión del usuario (2026-10-19): la llave la pide el backend** y la entrega en `GET /billing/card-encryption-key` (con sesión). La llave no es un secreto y por ahí no pasa ningún dato de tarjeta: la tarjeta cifrada sigue yendo del navegador directo a Wompi. El sandbox la manda en una sola línea, con espacios donde van los saltos; el backend la rehace como PEM (`normalize_public_key_pem`) y rechaza lo que no lo sea.

**Librería del JWE: `jose` 6.2.12** (decisión del usuario, 2026-10-19), la misma del ejemplo de la documentación (`importSPKI` + `EncryptJWT`). Cifra con WebCrypto, que solo existe en un contexto seguro (https o `localhost`), igual que el widget (`DESPLIEGUE.md`).

**Backend**

- `TokenizerInfo.kind` pasa de `wompi_widget` a `wompi_api`, y suma `api_base_url`, la API de Wompi del ambiente de las llaves, que `GET /billing/availability` le pasa al navegador.
- `PaymentProvider.card_encryption_key()`: la de Wompi pide la llave con la pública como Bearer; la pasarela simulada y la "sin configurar" no la tienen (`503`). Wompi caído o una respuesta que no es una llave: `502 provider_unavailable`.
- La fuente de pago, el cobro y lo que se guarda no cambian.

**Frontend**

- `lib/card-input.ts` (puro): formato mientras se escribe y validación. El número admite solo dígitos y se agrupa como en la tarjeta (4-4-4-4, o 4-6-5 en American Express), con la marca detectada debajo y el largo de su marca; Luhn. El vencimiento es un solo campo MM/AA (`cc-exp`): solo dígitos, sin mes 00 ni mayor que 12 (un 4 se vuelve 04), acepta lo que llena el autocompletado (08/2030) y no deja pasar una tarjeta vencida. CVC de 3 dígitos, o 4 en American Express. Titular con letras, espacios, apóstrofos, puntos y guiones. Celular de Nequi de diez dígitos que empieza por 3, agrupado 3-3-4. Cada campo dice qué corregir al salir de él (ajuste pedido por el usuario el 2026-10-19, al ver el formulario: dejaba escribir letras, símbolos y el mes 99).
- `lib/tokenize.ts`, sin `widget.js`: `tokenizeCard`, `startNequi` y `nequiStatus`. Un error de Wompi se convierte en un mensaje simple (`TokenizeError`): nunca lleva el cuerpo de la respuesta, que trae el titular y los primeros dígitos. Las llamadas a Wompi van sin cookies ni página de origen.
- `PaymentSourceForm`: los dos contratos de Wompi, y "Tarjeta de crédito o débito" o "Nequi". La tarjeta con sus `autocomplete` `cc-*`. Lo que la validación rechaza no sale del navegador y se deja corregir; **una vez enviada a Wompi, la tarjeta se borra del formulario, salga bien o mal**, así que tras un rechazo se vuelve a escribir. Nequi: mensaje para aceptar en la app, consulta cada 3 segundos hasta `APPROVED` con **un tiempo límite de 3 minutos** (elegido al construir: la documentación no da uno), estado de rechazo y "Volver a intentar". Un error de red durante la espera no la corta.
- La pasarela simulada sigue con su selector, igual que antes.
- **Monitoreo**: los datos de la tarjeta no llegan a GlitchTip. Ninguna miga guarda cuerpos de `fetch` ni valores de los campos (las de `ui.input` solo nombran el elemento), y ningún error que lancemos lleva datos de la tarjeta. Además `scrubEvent` quita las migas de las llamadas a `/v1/tokens/`: la consulta de Nequi lleva el token en la ruta. Nada se escribe en `localStorage` ni en la consola.

**Tests**

- Backend: `GET /billing/availability` con `wompi_api` y la URL; la llave de cifrado con sesión, normalizada, `502` con Wompi caído o con una respuesta que no es llave, `503` sin pasarela o con la simulada; la normalización del PEM y que la llave se pide con la pública, nunca con la privada.
- Playwright (`e2e/payment-source-form.spec.ts`): con la API en la pasarela simulada, el test hace pasar la página por Wompi (intercepta `availability`, la llave y la API de Wompi) y descifra el JWE con su llave privada. Comprueba: que los campos no admiten letras ni símbolos y se formatean (número en grupos, MM/AA sin mes 99); Luhn y vencimiento no salen del navegador; un rechazo de Wompi muestra un mensaje simple, sin su respuesta, y deja el formulario vacío; lo que llega a Wompi son los campos y formatos de la documentación; **ningún cuerpo enviado a nuestra API lleva el número, el CVC ni el titular**; el alta termina con el pago aprobado. Nequi: rechazo en la app, "Volver a intentar" y aprobación; y el tiempo límite, con el reloj simulado. `e2e/card-input.spec.ts` prueba el formato y la validación sin navegador. `e2e/monitoring.spec.ts` suma el filtro de las migas de la API de tokens.
- Contra el sandbox, por script (2026-10-19): un JWE de la tarjeta `4242` armado con WebCrypto obtuvo `201 CREATED` con `brand: VISA`, y el Nequi `3991111111` pasó de `PENDING` a `APPROVED`.

**Ajustes pedidos por el usuario al verlo (2026-10-19)**: el formulario de tarjeta formatea y valida mientras se escribe (`lib/card-input.ts`, arriba), y en `/cuenta` guardar un medio de pago se confirma con una caja verde que dice qué medio quedó (`SuccessBox`), la vista se lleva hasta ella y la fila del medio de pago lleva la etiqueta "Actualizado".

**Prueba a mano contra el sandbox (2026-10-19, en local, desde `http://localhost:3000`)**, el usuario en el navegador y el job de renovaciones corrido a mano:

- **Alta en `/planes/pagar`** con renovación automática y la tarjeta `4242` escrita en el formulario: el primer cobro quedó aprobado (Wompi lo reporta `CARD`, `VISA`, `4242`, con la fuente de pago creada desde el token del formulario). Con eso quedó comprobado también el CORS desde un navegador.
- **En `/cuenta`**, cambio a la tarjeta `4111`: se guardó sin cobrar. Con el vencimiento adelantado en la base local, el job avisó, cobró y el cobro quedó rechazado ("La transacción fue rechazada (Sandbox)"): `past_due`, con acceso, y la marca `VISA` anotada.
- En mora, cambio al Nequi `3992222222` desde el formulario (solicitud, aprobación en el sandbox y token): el reintento salió de inmediato como segundo intento y Wompi lo rechazó ("Pago automático DECLINADO en Sandbox").
- Cambio al Nequi `3991111111`: el tercer intento salió de inmediato y quedó aprobado; la suscripción volvió a `active` y el período se extendió desde el vencimiento anterior. El usuario lo dio por bueno.

**Lo que queda sin probar o sin hacer**

- **En el VPS (2026-10-19, llaves de sandbox)**, el usuario probó el alta con la tarjeta `4242` (aprobada) y el cambio a Nequi `3991111111` en `/cuenta`.
- En `/planes/pagar` no se probaron a mano el alta con la tarjeta `4111` (primer cobro rechazado) ni el alta con Nequi: los cubre Playwright con la pasarela simulada, y los mismos medios ya se probaron contra el sandbox en `/cuenta`.
- PCI DSS con el formulario en nuestra página: sigue en §10 n.º 15. Las cabeceras CSP de §13.4 no se agregaron.
- Tarjetas con 3D Secure y el evento `nequi_token.updated`: como en §3.15.

### 3.17 Facturación electrónica (decidida el 2026-10-20, con Siigo; base construida el 2026-10-23, sin emisión)

Cierra §10 n.º 4. La base (paso 5.2) está construida: ver "Paso 5.2: cómo quedó construido" al final de esta sección. La emisión no: lo demás es lo decidido y la propuesta de diseño, para retomarla cuando estén resueltos los pendientes del final. Se construye en la Fase 5: la base sin proveedor en el paso 5.2 y la emisión con Siigo en el 5.4 (`HOJA_DE_RUTA.md` §5).

**El proveedor (2026-11-05).** La factura se emite con **Siigo** (Siigo Nube), por su API. El 2026-10-23 Siigo se había cambiado por Dataico; el 2026-11-05 el usuario descartó Dataico por completo y volvió a Siigo. De Dataico no queda nada que retomar: no se le escribió código. Ya hay cuenta de Siigo, y las credenciales de la API se crean en Siigo Nube como una aplicación de tipo **Desarrollo propio**, subcategoría **Facturación de ventas** (elegido el 2026-11-05).

**Cambios del 2026-10-23.** Donde el texto de abajo dice Wompi, se lee la pasarela.

- **Tipster Page reemplaza a Wompi y cobra en euros.** Cómo recibe Siigo una factura de una venta en euros (en pesos, o en euros con la tasa y su fecha) se lee de su documentación oficial al construir el 5.4, y se cruza con lo que diga el contador.
  - La factura se expresa en la moneda funcional, el peso. Puede mostrar además el valor en euros (Res. DIAN 42 de 2020, art. 73, y Oficio DIAN 903436 de 2020; que siga vigente lo confirma el contador).
  - La conversión sigue el Decreto 1625 de 2016, art. 1.1.3 par. 1: de euros a dólares con la tasa del día de la operación, y de dólares a pesos con la TRM de esa fecha.
  - El día de la operación es el día en que se aprobó el pago, **en hora de Colombia**.
  - La TRM se busca por su vigencia, porque un sábado, un domingo o un festivo usa la del día hábil anterior.
  - La tasa y su fecha se guardan en la factura antes del primer envío, y los reintentos mandan las mismas.
  - Lo que Tipster Page liquida a la empresa (menos su comisión, con su propia tasa) no cambia la factura: la diferencia es contable. Lo confirma el contador.
- **No se vende hasta integrar Tipster Page y Siigo** (2026-10-23; el proveedor de la factura era Dataico hasta el 2026-11-05), así que no hay ventas por fuera de la aplicación que facturar a mano.

**Lo decidido por el usuario**

- **Hay obligación de facturar.** Cada pago aprobado lleva una factura electrónica ante la DIAN.
- ~~**A consumidor final**, sin el nombre ni la cédula del comprador: el registro no los pide y no se agregan.~~ ~~**Por definir (corrección del usuario, 2026-10-23)**~~ **A cada comprador, con su nombre, su documento y todos los datos que pida Siigo (decidido por el usuario el 2026-11-06).** Ver "Pendiente antes de construir", n.º 5.
- **Proveedor: Siigo**, por su API. Siigo valida la factura con la DIAN.
- **El recibo por correo no cambia**: sigue siendo una constancia de pago y lo dice ("no una factura"). Un correo propio no puede ser factura electrónica: la factura es un XML UBL 2.1 firmado, con numeración autorizada por la DIAN, CUFE, código QR y validación previa de la DIAN antes de entregarse.

**Diseño propuesto** (a confirmar al construir)

- Cuando `core/subscriptions.apply_transaction` aprueba un pago, en la misma transacción se crea una fila en una tabla `invoices`, en estado pendiente y **única por pago**. Así un webhook repetido no genera dos facturas.
- La llamada a Siigo **no va dentro del pago**: si Siigo está caído, el cobro no puede fallar. Las facturas pendientes las emite el job que ya corre cada hora (`scripts/run_renewals.py`), con reintentos y sin cola (§13.5).
- Siigo queda detrás de una interfaz, como `PaymentProvider` y `EmailSender`; los tests de API usan el proveedor real con un transporte HTTP simulado.
- Las facturas no se borran al eliminar una cuenta: son documentos tributarios. Hoy no guardan datos del comprador; si se decide pedir nombre e identificación, hay que decidir también qué pasa con ellos al eliminar la cuenta (`core/payment_privacy.py`).
- Una anulación de Wompi, o un reembolso, probablemente pida una nota crédito en Siigo. Por confirmar con el contador. (Respondido el 2026-11-11: ver "Respuestas de la contadora sobre la nota crédito" en el diseño del 5.4.)
- Credenciales de Siigo solo por variable de entorno, como las de Wompi.

**Pendiente antes de construir**

0. **Contador (2026-10-23)** (respondido en parte: ver "Decisiones y respuestas de la contadora" en el diseño del 5.4): si la factura va en euros con la tasa o directamente en pesos; de dónde sale la tasa de euros a dólares y cómo se redondea; si la comisión de Tipster Page cambia la base de la factura; si una anulación o un reembolso piden nota crédito en Siigo.
1. ~~**IVA**~~ (**resuelto por la contadora: excluida de IVA**, art. 476 num. 21 del Estatuto Tributario; ver el diseño del 5.4): si la suscripción lleva IVA del 19 % y si los 32 y 46 EUR ya lo incluyen (va con el precio en pantalla de §3.11; los precios en euros son del 2026-11-03). Lo responde el contador. Una vía en estudio es la exclusión de IVA de los servicios de computación en la nube; ver abajo.
2. ~~**Cómo le llega la factura al cliente**~~ (resuelto con la documentación, 2026-11-06): la factura va a cada comprador, así que su tercero en Siigo lleva el correo de la cuenta y Siigo se la envía (`mail.send`). Ver el punto 9 del diseño del 5.4.
3. ~~**La documentación oficial vigente de la API de Siigo**~~ (leída el 2026-11-06: ver "Paso 5.4: diseño sobre la documentación de Siigo", al final de esta sección; se vuelve a leer al construir). Leída al construir y citada en un comentario, igual que la de la pasarela: nunca de memoria ni de código de terceros. El 2026-10-20 no se pudo leer la oficial (la página de Apiary no cargó); solo apareció código de terceros que usa `POST /v1/invoices`, que no sirve como base. Al construir hay que leer, entre otras cosas: la autenticación y la vigencia del token, el cuerpo de la factura (cliente, producto, impuestos, forma de pago, moneda y tasa), la respuesta con el estado ante la DIAN y el CUFE, la nota crédito, los límites de uso y si hay un ambiente de pruebas.
4. **Operativo (usuario)**: la cuenta de Siigo ya existe (2026-11-05). Falta confirmar que su plan de Siigo Nube incluye la API, crear las credenciales (aplicación de Desarrollo propio, Facturación de ventas), configurar en Siigo la resolución de facturación de la DIAN y crear allá el producto o servicio "suscripción". Las credenciales van solo en el `.env` local y en Dokploy, nunca en un commit ni en un log.
5. ~~**A quién va la factura (2026-10-23)**~~ **Decidido por el usuario el 2026-11-06: a cada comprador, con su nombre, su documento y todos los datos que pida Siigo; nunca a consumidor final.** Falta definir, con la documentación de Siigo y el contador: el formulario para pedirlos (¿al registrarse, al pagar?), las columnas nuevas, qué documento lleva un cliente de fuera de Colombia, la versión 2 de la política de datos (5.5, con el abogado) y qué se conserva al eliminar la cuenta. Ver el punto 8 del diseño del 5.4. §10 n.º 17.

**Computación en la nube y la exclusión de IVA (consulta del 2026-10-20)**

El usuario preguntó si el servicio cumple los requisitos de la DIAN y el MinTIC para computación en la nube: las cinco características esenciales y un modelo de servicio reconocido. El modelo es **SaaS**. La evaluación técnica:

| Característica | ¿La cumple? | Evidencia |
|---|---|---|
| Autoservicio bajo demanda | Sí | Registro, verificación del correo, pago y acceso sin intervención humana (`apply_transaction`); sin tope de mesas por cuenta. Con llaves de sandbox el acceso real lo da el admin a mano. |
| Amplio acceso a la red | Sí | Aplicación web por HTTPS, desde cualquier navegador. |
| Agrupación de recursos (multi-inquilino) | Sí | Una API y una base para todos los clientes; el aislamiento por cuenta lo hace el código. |
| Elasticidad rápida | Parcial | Un solo VPS y un solo proceso de la API. Crecer en vertical es subir el plan del VPS. Para varias réplicas, el limitador de intentos tiene que salir de la memoria del proceso a Postgres (`core/rate_limit.py` lo advierte); el job ya aguanta réplicas por el candado de Postgres. |
| Servicio medido | Parcial | Se mide el uso por cuenta y las suscripciones activas, pero el cobro es una tarifa fija, no por consumo. |

Si el servicio cuenta como computación en la nube es una calificación tributaria, no técnica: la decide el contador. Para él se redactó una descripción técnica del servicio, un documento de Claude Docs, privado, en la cuenta del usuario ("Descripción técnica del servicio Sebasanálisis"). Si hace falta reforzar la elasticidad, el cambio concreto es mover el limitador a Postgres; no se hace sin que el usuario lo pida.

**Paso 5.2: cómo quedó construido (2026-10-23)**

Rama `fase-5-facturacion-base`. La base de la facturación, sin proveedor: **la emisión queda apagada** y nada sale de la aplicación.

- **`backend/app/billing/fx.py`** (puro, con mypy estricto y `tests/billing/test_fx.py`):
  - `operation_date(approved_at)`: el día de la aprobación en hora de Colombia (desfase fijo de -5 h; Colombia no tiene horario de verano). Rechaza una hora sin zona.
  - `Rates(eur_usd, usd_cop)`: tasas solo en `Decimal`, finitas y mayores que cero; un `float` o un `int` se rechazan.
  - `to_cop_cents(amount_cents, currency, rates)`: `COP` tal cual; `USD` × TRM; `EUR` × (EUR→USD) × TRM. Otra moneda, o falta la tasa: error.
  - **Confirmado por la contadora (2026-11-11)**: se redondea una sola vez, al final y al centavo, con `ROUND_HALF_UP` (constante `ROUNDING`). No hay redondeo intermedio en dólares.
  - No entra todavía (5.4): buscar la TRM por su vigencia, el formato de fecha que pida Siigo y guardar las tasas con su fuente.
- **Tabla `invoices`** (migración `5dc9670480c1`, solo DDL): `id`, `payment_id` (único, llave a `payments` con `RESTRICT`), `status` (hoy solo `pending`), `operation_date` y `created_at`. Sin datos del comprador (a quién va la factura está por definir, pendiente n.º 5 de arriba) y sin tasas ni monto en pesos: entran en el 5.4 con su propia migración. **Sin backfill**: los pagos aprobados que había eran del sandbox de Wompi y no se facturan.
- **Dónde nace**: `core/invoices.create_pending(db, payment)`, que no hace commit, se llama solo desde la rama de aprobación de `core/subscriptions.apply_transaction`. Cubre todos los caminos que aprueban: webhook, `GET /billing/payments/:id`, cobro de la renovación automática y "Reconsultar" en el admin. Idempotencia: `apply_transaction` aprueba un pago una vez, la fila del pago está bloqueada mientras se aplica, y la base no admite dos facturas por pago.
- Un pago declinado, en error o pendiente no deja factura. **Un pago anulado después de aprobado conserva su factura pendiente**: si se emite con nota crédito o no se emite lo decide el contador (5.4). (Desde el 2026-11-11 queda `cancelled` y no se emite: entrega 5 del 5.4.)
- La factura sobrevive a la eliminación de la cuenta: el pago queda sin cuenta y la factura sigue.
- **Admin**: el detalle de un pago trae `invoice` (`status`, `operation_date`, `created_at`; null si no hay) y lo muestra como "Factura electrónica: Pendiente de emitir: la emisión todavía no está encendida" y "Día de la operación". La fecha se formatea en UTC (`formatCalendarDate`, `frontend/lib/admin.ts`) para que no se corra un día. El cliente no ve nada nuevo: el recibo sigue diciendo que no es una factura.
- **Tests**: `tests/api/test_invoices.py` (15 casos: aprobado, día en hora de Colombia, webhook repetido, webhook más consulta, pasarela simulada, declinado, error y pendiente, monto distinto, renovación, anulación, cuenta eliminada, unicidad en la base, llave al pago, detalle del admin), y en Playwright, `e2e/admin-billing.spec.ts` ve "Pendiente de emitir". Los fixtures que vacían `payments` entre tests vacían antes `invoices`.

**Paso 5.4: diseño sobre la documentación de Siigo (2026-11-06; sin construir)**

Escrito sobre la documentación oficial leída el 2026-11-06. **No se construye la emisión hasta tener las respuestas del contador** (pendientes n.º 0, 1 y 5 de arriba) y las credenciales de la API. Lo que depende de esas respuestas va marcado "(contador)".

*Decisiones y respuestas de la contadora.* Llegaron desde otro equipo y quedaron en la rama `fase-5-siigo-diseno`, que no se mezcló; se consolidaron aquí el 2026-11-09. Cambian los puntos 6, 7, 8, 10 y 12 de abajo, que ya las reflejan.

- **La factura va en pesos colombianos** (el usuario). El monto en euros se convierte con la TRM vigente el día del pago, contado en hora de Colombia, pasando antes de euros a dólares como pide el Decreto 1625 (art. 1.1.3 par. 1). Es la forma A del punto 6.
- **Excluida de IVA**, no exenta, conforme al **artículo 476, numeral 21, del Estatuto Tributario** (la contadora). La factura lleva al pie el párrafo "IVA: Operación excluida del IVA, conforme al artículo 476, numeral 21, del Estatuto Tributario.", y en el cuadro de totales el IVA va en 0 % ("IVA excluido (0 %)"). El modelo que revisó es `docs/reference/factura.jpeg`. Los 32 y 46 EUR son el total: el precio en pantalla no cambia.
- **La fecha**: está bien que la factura lleve la fecha de su emisión y la TRM del día del pago, cuando no son el mismo día (la contadora).
- **La dirección y la ciudad se le preguntan al cliente** (la contadora).
- **Nota crédito cuando se reembolsa una suscripción** (la contadora).
- **La factura muestra también el valor en euros** (la contadora): en `observations`, con las dos tasas y sus fuentes.
- **El tipo de documento** (aprobado por el usuario): ver el punto 8.
- **Las credenciales de la empresa de pruebas de Siigo llegaron el 2026-11-09** (el usuario). Van solo en `backend/.env`.
- **La tasa de euros a dólares es la del Banco Central Europeo** (decidido por el usuario el 2026-11-09; punto 5).
- ~~**Queda para la contadora**: el motivo de la nota crédito y lo que pasa con su valor en pesos (punto 12).~~ Respondido el 2026-11-11 (abajo).

*Respuestas de la contadora sobre la nota crédito (2026-11-11), con lo que decidió el usuario:*

| Caso | Respuesta | Cómo quedó (`core/credit_notes.py`) |
|---|---|---|
| Reembolso de todo el valor | Motivo **2**, "Anulación de factura electrónica" | Nota crédito con motivo 2 |
| Reembolso de una parte (los días que no usó) | Motivo **1**, "Devolución parcial… no aceptación parcial del servicio" | Nota crédito con motivo 1 |
| La pasarela anula un pago aprobado | "Solo si la factura quedó aceptada por la DIAN, porque si no se anula contará como ingreso, aunque no esté el dinero en el banco" | Con la factura aceptada, nota crédito por lo que falte devolver (motivo 2 si es todo). Si no se emitió, la factura se cancela. Si está en Siigo sin aceptar, se anula en Siigo Nube y el admin la marca |
| Reembolso o anulación antes de emitir | "Lo mejor sería no emitir la factura", y que pueda quedar un parámetro para no facturar la venta hasta que el pago esté aceptado | Con todo devuelto, la factura queda `cancelled` y no se emite. El parámetro es `INVOICE_HOLD_HOURS` (por defecto 0): la factura espera ese tiempo después de aprobado el pago |
| Reembolso **parcial** antes de emitir | (No se le preguntó.) Decidido por el usuario: la factura por el total y después la nota con motivo 1 | Sin factura, la parte no devuelta quedaría sin facturar |
| Valor y fecha de la nota | "El valor en la nota crédito debe ser la misma que en la factura y el mismo en la transferencia, sin importar el cambio". La fecha es la del día en que se genera | Las tasas congeladas de la factura, nunca las del día del reembolso. La fecha es la del envío |
| La factura en camino (`sending`, `issued`) | — | La nota espera a la DIAN. Si la acepta, sale |

*Forma de pago (2026-11-11, el usuario)*: en la cuenta de la empresa hay una forma de pago "Pagos en línea", con el código 5 en Siigo Nube, que sirve para `SIIGO_PAYMENT_TYPE_ID`. El código de Siigo Nube no es necesariamente el `id` de la API, como pasó con el IVA: se busca con `python scripts/siigo_catalogs.py pagos pagos_nc`, en solo lectura, con las credenciales de la empresa confirmadas con el usuario. No estaba entre las siete activas sin vencimiento del 2026-11-10: está inactiva, tiene vencimiento o se creó después. Tiene que estar activa y sin vencimiento para facturas y para notas crédito.

*Consulta en la cuenta de la empresa (2026-11-11, solo lectura, con las credenciales confirmadas por el usuario)*: `python scripts/siigo_catalogs.py pagos pagos_nc notas`.
- **"Pagos en línea" no aparece por la API**, ni con `document_type=FV` ni con `NC`. Las dos consultas devuelven las mismas 10 formas de pago, todas activas:
  - con vencimiento (no sirven): `10228` Clientes Extranjero, `10227` Clientes Nacionales y `2720` Crédito;
  - sin vencimiento: `2722` Tarjeta Crédito, `2721` Tarjeta Débito, `2719` Efectivo, `8369` Bancolombia, `8370` DaviPlata, `8371` Nequi y `8372` Paypal.
- Lo probable es que "Pagos en línea" no esté habilitada para el comprobante de factura de venta. Se revisa en Siigo Nube y se vuelve a correr el script. `SIIGO_PAYMENT_TYPE_ID` sigue sin valor: no se elige otra en silencio.
- El usuario creó en Siigo Nube una forma de pago nueva, "sebasanalisis" (código 10), que la API devuelve con el `id` `21632`, activa y sin vencimiento. **No es la que se usa.**
- **La forma de pago es Bancolombia, `8369`** (corrección del usuario, 2026-11-11: "la forma de pago va a ser la del código 6 bancolombia"). La API no muestra el código de Siigo Nube, pero es la única forma llamada "Bancolombia": tipo `CarteraProveedor`, activa y sin vencimiento, igual para facturas (`FV`) y para notas crédito (`NC`). En producción, `SIIGO_PAYMENT_TYPE_ID=8369`.
- **Tipo de nota crédito: `11817`** ("Nota Crédito", código 1): activo, sin centro de costo y con numeración automática. `DocumentTypeNC` no dice si es electrónico: se confirma en Siigo Nube antes de poner `SIIGO_CREDIT_NOTE_DOCUMENT_TYPE_ID=11817`. **Confirmado el 2026-11-11**: el usuario marcó "Usar como documento electrónico" en ese comprobante (Configuración → Ventas → Documentos → Notas crédito), y es el que se usa. En producción, `SIIGO_CREDIT_NOTE_DOCUMENT_TYPE_ID=11817`.


*Fuentes.* Se citan en el módulo al construir, y se vuelven a leer entonces:
- Portal oficial, `developers.siigo.com/docs/siigoapi/`: Introducción, Partner Id, Idempotencia, Bloqueo de usuarios, Manejo de errores, Facturación electrónica, Crear factura (`invoice/1-create-invoice/`) y Crear nota crédito (`credit-note/1-create-credit-note/`).
- Referencia de Apiary de Siigo (`siigoapi.docs.apiary.io`, leída en su blueprint `jsapi.apiary.io/apis/siigoapi.apib`). Trae lo que el portal no publica como página: el token, la consulta de la factura, los errores de la DIAN, el PDF, el envío por correo, los catálogos y la anulación.
- El portal y Apiary se contradicen en detalles, y el portal se contradice consigo mismo (abajo, "Contradicciones de la documentación"). Ante la duda, se prueba en la empresa de pruebas.

*Lo que dice la API (lo que importa para el diseño):*

| Tema | Lo documentado |
|---|---|
| Servidor | `https://api.siigo.com`, rutas `/v1/...` |
| Token | `POST /auth` con `{username, access_key}` y la cabecera `Partner-Id`. Devuelve `access_token` (tipo `Bearer`), "válido por 24 horas". Va en `Authorization` en todas las peticiones |
| `Partner-Id` | **Obligatorio en todas las peticiones**: el nombre de la aplicación, de 3 a 100 caracteres alfanuméricos, sin espacios ni caracteres especiales (es el que se registró en Siigo al crear la aplicación: `sebasanalisisp`, en `SIIGO_PARTNER_ID`; el mismo en producción). Un valor falso bloquea al usuario |
| Idempotencia | Cabecera `Idempotency-Key` en `POST /v1/invoices` y `POST /v1/credit-notes`: alfanumérica, sin caracteres especiales, de **hasta 30 caracteres**. Con la misma llave, si el documento ya existe, devuelve el que se creó. No se manda en GET, PUT ni DELETE. No dice por cuánto tiempo guarda la llave |
| Límites | 100 peticiones por minuto por empresa (10 en la empresa de pruebas). Ante `requests_limit`, reintentos con espera exponencial. Timeout recomendado: **120 s o más** al crear una factura o una nota crédito |
| Bloqueo | **Si más del 80 % de las peticiones de 7 días dan error, Siigo bloquea al usuario de la API** hasta que se corrija. Un reintento ciego de algo que falla por configuración nos puede bloquear |
| Errores | `{Status, Errors: [{Code, Message, Params, Detail}]}`. Pasajeros: `requests_limit`, `request_timeout`, `service_unavailable`, `documents_service`, `payment_types_service`, `general_service`. De configuración: `company_settings`, `document_settings`, `invalid_reference`, `parameter_inactive`, `invalid_dian_resolution` y los de validación. `duplicated_document` pide usar `Idempotency-Key` |
| Factura | `POST /v1/invoices`. Obligatorios: `document.id` (tipo de comprobante, de `GET /v1/document-types?type=FV`, que dice si es `electronic_type`), `date` (`yyyy-MM-dd`), `customer.identification` (el tercero tiene que existir y estar activo, o crearse en el mismo cuerpo), `seller` (de `GET /v1/users`), `items[]` (`code` de un producto que exista, `quantity`, `price` con hasta 6 decimales, `taxes[].id` de `GET /v1/taxes`; `taxed_price` es el precio con IVA incluido) y `payments[]` (`id` de `GET /v1/payment-types?document_type=FV`, `value` con hasta 2 decimales). **La suma de los pagos tiene que ser igual al total de la factura** (`invalid_total_payments`). `stamp.send: true` la envía a la DIAN; `mail.send: true` la envía por correo al cliente. `observations`, hasta 4000 caracteres |
| **Fecha** | **"Para facturas electrónicas no puede ser anterior a la fecha actual."** Lo mismo para la nota crédito |
| Moneda | `currency.code` y `currency.exchange_rate`, opcionales: piden la moneda extranjera configurada en Siigo Nube y en el tipo de comprobante. El EUR está entre las monedas aceptadas. **Hay una sola tasa, de la moneda a pesos.** Sin `currency`, la factura va en moneda local, y para la moneda local no se manda (`invalid_currency`). No se cambia al editar |
| Respuesta | `id` (UUID de Siigo), `name` (`FV-2-22`), `number`, `total`, `stamp: {status, cufe, cude, observations, errors}`, `mail: {status, observations}` |
| Estado ante la DIAN | `GET /v1/invoices/{id}`. Estados documentados: `Draft` (guardada, sin enviar, sin CUFE), `Accepted` (aceptada por la DIAN), `Rejected` (rechazada: se corrige y se reenvía desde Siigo Nube). Los errores de una rechazada: `GET /v1/invoices/{id}/stamp/errors` |
| Avisos de Siigo | **No hay aviso de facturas**: los webhooks de Siigo son solo de productos. El estado ante la DIAN se reconsulta |
| PDF y correo | `GET /v1/invoices/{id}/pdf`. `POST /v1/invoices/{id}/mail` envía la factura a **hasta 5 direcciones** (el cuerpo se lee al construir) |
| Anular | `POST /v1/invoices/{id}/annul`, **solo para una factura sin CUFE** (no enviada ni aceptada). Una aceptada se corrige con nota crédito |
| Nota crédito | `POST /v1/credit-notes` con `invoice` (el UUID de la factura en Siigo), `reason` (`1` devolución parcial, `2` anulación de la factura electrónica, `3` descuento; la lista completa al construir), `items`, `payments` y `stamp`. Total o parcial. Fecha no anterior a hoy |
| Ambiente de pruebas | No hay un sandbox público: **Siigo da una empresa de pruebas si se le pide a soporte con el NIT** registrado, y manda los datos por correo |

*Primera prueba en la empresa de pruebas (2026-11-09, solo lectura, sin crear nada):*

- **Token**: `POST /auth` responde 200 con `token_type: Bearer`, `expires_in: 86400` (son segundos: 24 horas) y `scope: SiigoAPI`. **El encabezado es `Authorization: Bearer <token>`**: con el prefijo, las consultas responden 200.
- **El límite real es más estricto que "10 por minuto"**: no admite ráfagas. Tres consultas seguidas ya dan `429 requests_limit`, con el tiempo de espera en el mensaje ("Try again in 16 seconds"). Con unos 8 segundos entre peticiones y un reintento después de esa espera, pasaron casi todas. El emisor tiene que esperar entre peticiones y respetar ese tiempo, no reintentar enseguida. Cada `429` cuenta para el bloqueo por el 80 % de errores.
- **La empresa de pruebas es compartida.** Tiene catálogos de muchos desarrolladores: 278 tipos de comprobante de factura, 226 formas de pago, 115 impuestos, 419 grupos de inventario y 25 usuarios con nombres de otras personas. **Lo que se cree ahí lo ven otros**: en las pruebas se usan solo datos de clientes inventados, nunca los de un cliente real.
- **Catálogos para la configuración**: hay varios tipos de comprobante con `electronic_type: ElectronicInvoice` ("Factura electrónica de venta"), uno de exportación (`ExportInvoice`) y otros no electrónicos. Qué tipo, vendedor, forma de pago y grupo de inventario usar en la empresa de pruebas se elige al construir, con `scripts/siigo_catalogs.py`. En producción salen de la cuenta de la empresa, no de estos.
- `GET /v1/products` respondió `429` incluso después de esperar: queda para la próxima prueba.

*Contradicciones de la documentación (se resuelven probando):* ~~el largo máximo de la `Idempotency-Key`~~ (30, lo confirmó soporte el 2026-11-09; usamos 25); ~~el `expires_in` del token~~ (son segundos: 24 horas, probado el 2026-11-09); ~~los motivos de la nota crédito (1 a 5 contra 1 a 6)~~ (la tabla trae 1, 2, 3, 4, 6 y 7; usamos el 1 y el 2, leído el 2026-11-11); y si `stamp` y `mail` son objetos o booleanos (el esquema de Apiary los da como objetos `{send}`, y así van).

*El diseño:*

1. **Una interfaz, `InvoiceIssuer`** (`backend/app/invoicing/`, como `payments/`), con tres implementaciones elegidas por `INVOICE_ISSUER`: `none` (por defecto: emisión apagada, como hoy), `fake` (solo desarrollo y Playwright) y `siigo`. Operaciones: `issue`, `fetch` (estado ante la DIAN), `stamp_errors`, `send_mail` y `credit_note`. La aplicación nunca habla con Siigo directamente.
2. **La emisión nunca va dentro del pago.** `apply_transaction` sigue creando solo la fila `pending`, como en el 5.2. La emiten dos caminos, con la misma función (`core/invoices.issue_pending`):
   - **Enseguida**, como tarea de fondo después del commit del pago, igual que los correos (`BackgroundTasks`). Hace falta por la regla de la fecha: si la emisión pasa a otro día, Siigo no acepta la fecha de la operación.
   - **El job de cada hora** (`scripts/run_renewals.py`), como respaldo de lo que no salió: Siigo caído, la API reiniciada o un error pasajero. Corre con el candado de Postgres que ya tiene.
3. **Estados de la factura**:
   - `pending`: sin enviar.
   - `sending`: la petición salió y no se sabe el resultado (timeout). El reintento manda la misma `Idempotency-Key`, y Siigo devuelve la factura si ya la había creado.
   - `issued`: creada en Siigo, con su `id` y su `name`, esperando a la DIAN.
   - `accepted`: con CUFE. Es el único estado final bueno.
   - `rejected`: la DIAN la rechazó. Se guardan sus errores, se avisa a GlitchTip y se corrige a mano en Siigo Nube. Después, "Reconsultar" en el admin.
   - `failed`: Siigo rechazó la petición por configuración o validación. **No se reintenta sola**: lo hace el admin con "Reintentar emisión", con motivo y fila en la bitácora. Así un error de configuración no lleva al bloqueo por el 80 % de errores.
   - **Freno**: un error de configuración (`company_settings`, `document_settings`, `invalid_reference`, `parameter_inactive`, `invalid_dian_resolution`, 401) detiene la corrida entera, no solo esa factura. Los errores pasajeros esperan a la corrida siguiente, con un tope de intentos.
4. **`Idempotency-Key` = el id de la factura en base 36** (25 caracteres alfanuméricos; el UUID en hexadecimal tiene 32 y no cabe en 30). Va igual en todos los reintentos de esa factura. Como Siigo no dice por cuánto tiempo guarda la llave, una factura en `sending` se reconsulta antes de volver a crearla, cuando se pueda (buscando por la llave o por la observación con la referencia del pago; se ve al construir).
5. **Las tasas se congelan antes del primer envío** (§3.17, "Cambios del 2026-10-23"):
   - Tabla nueva `exchange_rates`: fecha de vigencia, par, tasa en `Decimal`, fuente y hora de la consulta. Una tasa usada no se edita.
   - **TRM**: el conjunto de datos abierto de la TRM histórica en datos.gov.co (`32sa-8pi3`, campos `valor`, `vigenciadesde` y `vigenciahasta`). La consulta pública no pide llave. El usuario creó una cuenta en datos.gov.co (2026-11-09), y su token va en `DATOS_GOV_APP_TOKEN`, opcional, para que la consulta no dependa del límite de las anónimas: cómo se manda (cabecera `X-App-Token` en la plataforma Socrata) se lee de su documentación al construir. Se busca por su vigencia: el sábado, el domingo y los festivos caen dentro de la vigencia de la TRM anterior. Que sea la fuente que acepta el contador, lo dice él.
   - La Superfinanciera enlaza el histórico abierto como `mcec-87by` (`https://www.superfinanciera.gov.co/publicacion/60819`), que devuelve las mismas filas que `32sa-8pi3`. La Superfinanciera también publica un servicio web propio de la TRM, con un manual en PDF que no se pudo leer.
   - **De euros a dólares** (contador): se consulta un servicio. El Decreto 1625 remite a la tasa "publicada por el Banco de la República o por la fuente oficial que determine la DIAN". Lo que se encontró el 2026-11-05:
     - El Banco de la República tiene las series diarias "Euro - USD/EUR" y "Euro - COP/EUR - Tasa media" en su catálogo (`https://totoro.banrep.gov.co/estadisticas-economicas/`). Sus páginas de datos piden una verificación contra bots y no se encontró una API ni un CSV.
     - El Banco Central Europeo publica la tasa de referencia diaria en XML libre (`https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml`; histórico en `eurofxref-hist.xml`), en dólares por euro. Sale hacia las 16:00 de Fráncfort (10:00 en Colombia) cada día hábil, y no los días de cierre de TARGET. El 2026-11-05 fue 1,1224. El BCE dice que la publica "for information purposes only" y desaconseja usarla en transacciones.
     - El 2026-11-09 se volvió a buscar: el sitio de estadísticas del Banco de la República (SUAMECA) exige iniciar sesión, y datos.gov.co no tiene ningún conjunto de datos del euro.
     - **Decidido por el usuario (2026-11-09): la tasa de referencia del BCE** (`eurofxref-daily.xml`, con `eurofxref-hist-90d.xml` para buscar un día anterior). La contadora sabe que es el BCE, por si la DIAN pide otra fuente. Un día sin tasa usa la del último día publicado antes del pago (Decreto 1625 par. 2). 
   - La factura guarda las dos tasas, su fuente, el monto en centavos de peso (`billing/fx.to_cop_cents`) y la fecha de la operación. Los reintentos mandan los mismos valores.
6. **Moneda de la factura: en pesos, la forma A** (decidido por el usuario). La forma B queda descrita como historia, y no se construye:
   - **A, en pesos** (la propuesta, por §3.17): sin el campo `currency`, con el precio en pesos. El valor en euros y las dos tasas van en `observations` (Res. DIAN 42 de 2020, art. 73).
   - **B, en euros**: `currency: {code: "EUR", exchange_rate}`, con la tasa de euros a pesos como producto de las dos (Siigo recibe una sola tasa). Pide habilitar la moneda extranjera en Siigo Nube.
7. **El monto exacto.** Como los pagos tienen que sumar el total de la factura al centavo, el precio y el IVA se calculan en `billing/` (puro, con tests) y se comparan con el `total` que devuelve Siigo. Si no coinciden, la factura queda en `failed` y no se reintenta. La suscripción va **excluida de IVA**: el producto se crea en Siigo como servicio con `tax_classification: Excluded`, el ítem va sin `taxes` y con `price` igual al total, y no hace falta `taxed_price`. Esto se prueba primero en la empresa de pruebas.
   - El párrafo de la exclusión, el valor en euros y las dos tasas van en `observations` (hasta 4.000 caracteres). Por ejemplo: "IVA: Operación excluida del IVA, conforme al artículo 476, numeral 21, del Estatuto Tributario. Valor pagado: 32,00 EUR. Tasa EUR/USD del 05/11/2026: 1,1224 (fuente). TRM del 05/11/2026: 3.221,19 COP/USD (Superintendencia Financiera)."
   - Siigo imprime el PDF con su propia plantilla. Que `observations` salga al pie y que el cuadro de totales diga "IVA excluido (0 %)" se comprueba en la empresa de pruebas. Si la API no alcanza, se configura en Siigo Nube: el pie de página del tipo de comprobante y cómo muestra un producto excluido.
   - La actividad económica (CIIU 6311 en el modelo) y los datos del emisor son de la configuración de la empresa en Siigo, no del código.
8. **A quién va: a cada comprador, nunca a consumidor final** (decidido por el usuario el 2026-11-06; pendiente n.º 5).
   - El tercero se crea en Siigo, desde la factura o con `POST /v1/customers`, y se reutiliza en las facturas siguientes del mismo cliente.
   - **Que sea el mismo cliente** (auditoría de seguridad del 2026-11-12, decidido por el usuario ese día): Siigo busca el tercero solo por el número de documento, y ese número lo escribe cada cuenta sin que nada lo ate a ella. Antes de emitir se compara el tercero que ya existe con el comprador congelado en la factura: el tipo de documento, el nombre (sin tildes ni mayúsculas) y que el correo de la cuenta esté entre sus contactos, que es a donde Siigo manda la factura. Si no coinciden, la factura no se emite: queda `failed` con el código `customer_mismatch` y un mensaje sin el documento. El admin revisa el tercero en Siigo Nube, lo corrige si es la misma persona (por ejemplo, cambió su correo) y pulsa "Reintentar". No se actualiza el tercero desde la API: su `PUT` reemplaza el registro entero. **Probado en la empresa de pruebas el 2026-11-13** con un tercero inventado creado por la API: `GET /v1/customers?identification=` devuelve `id_type` como objeto `{code, name}`, `name` como lista de dos textos y `contacts` con `email`, como dice la referencia; la comparación acepta al mismo comprador (también en mayúsculas y sin tildes) y rechaza otro nombre, otro correo y otro tipo de documento.
   - Lo que pide Siigo para crear un tercero (referencia de Apiary, `POST /v1/customers`):
     - `person_type`: `Person` o `Company`.
     - `id_type` y `identification`.
     - `name`.
     - `address` con `country_code`, `state_code` y `city_code`, que se consultan en Siigo Nube; el único ejemplo de fuera de Colombia es Nueva York: `US`, `01`, `0101`.
     - `fiscal_responsibilities`: "en su mayoría" `R-99-PN`, "No aplica - Otros".
     - Opcionales: `check_digit` (para un NIT), `vat_responsible`, teléfonos y `contacts` con el correo.
   - **Tipos de documento que acepta Siigo**: los de Colombia, como `13` cédula, `31` NIT, `22` cédula de extranjería, `11` registro civil y `48` PPT. Para el exterior: `41` pasaporte, `42` documento de identificación extranjero, `50` NIT de otro país y `43` "sin identificación del exterior o para uso definido por la DIAN". Los de Colombia son numéricos, de 3 a 13 dígitos; los del exterior, alfanuméricos de 1 a 20 caracteres.
   - **Un extranjero no necesita un NIT.** `50` es para una empresa de fuera con su número tributario; una persona usa `41` o `42`. Cuál corresponde a cada caso, y si sirve `43`, lo confirman el contador y soporte de Siigo.
   - **Lo aprobado por el usuario** (2026-11-05): por defecto, cédula de ciudadanía (`13`) en Colombia y NIT de otro país (`50`) fuera. El cliente lo puede cambiar por otro tipo válido en su país: cédula de extranjería (`22`) en Colombia; pasaporte (`41`) o documento de identificación extranjero (`42`) fuera. Si la contadora o soporte prefieren otra lista, se cambia.
   - **Cambió el 2026-12-18** (requerimientos del cliente, punto 1): los nombres, el documento y el país se piden al registrarse, obligatorios, y a las cuentas anteriores antes de entrar a un juego; la dirección y la ciudad siguen pidiéndose al pagar. La fila de `billing_profiles` nace con el registro y solo sirve para facturar cuando está completa. Lo que sigue es la regla anterior.
   - **Cambió el 2026-12-30** (decidido por el usuario; el cliente pidió quitar la dirección del pago): con la emisión apagada (`INVOICE_ISSUER=none`) no se piden dirección, departamento ni ciudad. La factura nace con la primera ciudad de la lista del país, en el orden del formulario (en Colombia, El Encanto, Amazonas), y con la dirección "Dirección no suministrada". Las genéricas van solo en la factura. Quien ya dio su dirección conserva la suya, y el administrador ve cuáles son genéricas. Con la emisión encendida se vuelven a pedir en el pago siguiente. **Una renovación automática no pasa por el pago**: si la cuenta nunca dio su dirección, la factura de esa renovación espera con `billing_profile_missing` hasta que la complete en "Mi cuenta". Antes de encender la emisión hay que decidir qué hacer con esas cuentas.
   - **Se piden al pagar, no al registrarse**: así solo los da quien compra, el registro no gana pasos y se guardan menos datos personales. Es el primer bloque de `/planes/pagar` la primera vez; quedan guardados en una tabla `billing_profiles` (una fila por cuenta) y se cambian en "Mi cuenta". Campos: nombres, apellidos, país, tipo y número de documento, dirección y ciudad; el correo es el de la cuenta. Al emitir, la factura guarda una copia de esos datos, para que un cambio posterior no altere una factura emitida.
   - **Validación en el servidor**, con las reglas de Siigo: la cédula, numérica de 3 a 13 dígitos; los documentos de fuera, alfanuméricos de 1 a 20; cada nombre, hasta 100 caracteres; la dirección, hasta 256. Siigo dice que el nombre "no permite caracteres especiales": que acepte tildes y la ñ se comprueba en la empresa de pruebas.
   - **La lista de ciudades de Siigo** (`Lista-de-ciudades.xlsx`, enlazada en su documentación de clientes, revisada el 2026-11-05):
     - 4.605 ciudades de 220 países, con `CityCode`, `CityName`, `StateCode`, `StateName`, `CountryCode` y `CountryName`.
     - El código de ciudad no es único (`0101` es Madrid en España y Lisboa en Portugal). Lo que identifica una ciudad es el trío (país, estado, ciudad), que no se repite.
     - **Colombia está completa**: 1.123 municipios, con su código DANE.
     - **Fuera hay pocas ciudades por país**, casi siempre capitales y algunas grandes: España 63, Estados Unidos 61, México 32, Argentina 21, Chile 15. 42 países tienen de una a tres.
     - **Faltan ciudades grandes**: Nueva York (justo el ejemplo de la documentación), Los Ángeles, Houston, Buenos Aires (Argentina), Santiago de Chile y Ciudad de Panamá. Hay errores: Quito aparece en Pastaza, y algunas filas son estados ("California", "Cataluña").
   - **Formulario propuesto**: en Colombia, departamento y municipio de la lista; fuera, país y ciudad de la lista, y si la ciudad no está, el cliente escribe la real en la dirección. Qué ciudad se le manda a Siigo en ese caso lo dice soporte. La lista va en el código como datos (Siigo no tiene un endpoint de ciudades), sacada del reporte de la empresa en Siigo Nube ("Reportes > Carteras/Proveedores > Reportes de sistema > Países-Departamentos-Ciudades") si trae más que el archivo público.
   - **Privacidad**: el documento no va en un log, ni en GlitchTip, ni en una URL (el monitoreo ya descarta los cuerpos de `/billing`). La exportación de la cuenta incluye los datos de facturación.
   - Para clientes de fuera, el formulario pide además el país, el departamento o estado y la ciudad, con los códigos de Siigo. Cómo se consiguen esos códigos para cualquier país se le pregunta a soporte.
   - Son datos personales nuevos: van en la política de datos v2 (5.5, con el abogado). Al eliminar la cuenta, la factura y su tercero en Siigo se conservan, porque son documentos tributarios; la copia en nuestra base se reduce a lo que exija la ley (`core/payment_privacy.py`, con el abogado).
   - **El comprador se copia a la factura al aprobar el pago** (auditoría de seguridad del 2026-11-12; decidido por el usuario el 2026-11-13). Antes se copiaba al prepararla, y si la cuenta se eliminaba en ese intervalo (la espera de `INVOICE_HOLD_HOURS`, las tasas del día o Siigo caído) sus datos de facturación se borraban en cascada y el pago se quedaba sin factura. Ahora `create_pending` copia nombre, documento, correo y dirección en la misma transacción que aprueba el pago; `prepare` los vuelve a copiar de los datos vigentes si la cuenta sigue (un reintento del admin toma lo que el cliente corrigió) y, si no, emite con la copia. La factura conserva lo mismo que ya conservaba una factura preparada: no se guarda ningún dato nuevo. Una factura anterior a este cambio, sin la copia y sin la cuenta, queda `pending` con `billing_profile_missing` para el admin.
9. **Cómo le llega al cliente.** Como cada factura va a su comprador, el correo de la cuenta va en el contacto del tercero (`contacts[].email`), y `mail.send: true` se la envía. `POST /v1/invoices/{id}/mail` (hasta 5 direcciones) sirve para reenviarla. El correo de la cuenta pasa a Siigo, y eso va en la política de datos v2 (5.5). Qué manda Siigo en ese correo (PDF, XML) se ve en la empresa de pruebas.
10. **Configuración en variables de entorno.** Secretos: `SIIGO_USERNAME` y `SIIGO_ACCESS_KEY`. No secretos: `SIIGO_API_BASE_URL` y `SIIGO_PARTNER_ID`. Ids de Siigo Nube: `SIIGO_DOCUMENT_TYPE_ID`, `SIIGO_SELLER_ID`, `SIIGO_PAYMENT_TYPE_ID`, `SIIGO_PRODUCT_CODE`. ~~No hay `SIIGO_TAX_ID`: la suscripción va excluida de IVA.~~ Desde el 2026-11-09 hay `SIIGO_TAX_ID`, opcional, para el IVA del 0 % (respuesta 2 de soporte, abajo). Un script (`scripts/siigo_catalogs.py`) lista los catálogos de la cuenta para elegir los ids. Al arrancar con `INVOICE_ISSUER=siigo`, la API verifica que el tipo de comprobante sea electrónico y que existan los demás; si no, no arranca, como con las llaves de Tipster Page.
11. **El token** se pide al empezar y se guarda en memoria, con su vencimiento. Se renueva antes de vencer, o una sola vez ante un 401. Nunca va a un log ni a GlitchTip.
12. **Nota crédito: cuando se reembolsa una suscripción** (la contadora). **Construido el 2026-11-11** con sus respuestas: ver "Respuestas de la contadora sobre la nota crédito" y la entrega 5. Lo que sigue es el diseño anterior. Al registrar el reembolso en el admin (`payment_refunds`, §4.8; las devoluciones de Tipster Page se anotan a mano desde el 2026-11-06) se emite la nota crédito de la factura de ese pago, con su propia `Idempotency-Key`. Motivo (`reason`, contador): se propone `2` ("Anulación de factura electrónica") si se reembolsa el total y `1` ("Devolución parcial… no aceptación parcial del servicio") si es una parte; y tratar como reembolso total un pago que la pasarela anula después de aprobado. Lo que sigue era la propuesta anterior: una acción del admin, "Emitir nota crédito", con motivo y bitácora, total o parcial, sobre una factura `accepted`; no automática. Las devoluciones de Tipster Page ya son manuales, y una anulación es rara. Una factura que no salió de `pending` cuando su pago se anula no se emite (contador). Tabla nueva `credit_notes`, con la misma idempotencia.
13. **Admin.** En el detalle del pago: estado, número (`FV-…`), CUFE, estado ante la DIAN, errores, tasas y monto en pesos, más "Reintentar emisión" y "Reconsultar". El recibo del cliente sigue diciendo que no es una factura, y puede avisar que la factura llega aparte.
14. **Tests.** `SiigoIssuer` sobre un transporte HTTP simulado (`tests/api/siigo_sandbox.py`, como el de Tipster Page): token, `Partner-Id`, `Idempotency-Key` en el reintento, timeout, errores pasajeros contra errores de configuración, freno, `Rejected`, total que no cuadra y fecha. `fake` en Playwright. Puro: el cálculo del precio con IVA y la búsqueda de la TRM por vigencia.
15. **Prueba real.** En la empresa de pruebas que da soporte de Siigo: una factura de un pago en euros, aceptada, vista en Siigo Nube y en el admin; una rechazada a propósito; una nota crédito. Después, la prueba en producción del 5.6.

*Cómo va la construcción (rama `fase-5-siigo-emision`):*

- **Entrega 1, tasas de cambio (2026-11-09).**
  - `billing/exchange_rates.py` (puro) lee la TRM de datos.gov.co y el XML del BCE, y elige la tasa del día del pago.
    - **TRM**: la fila cuya vigencia cubre el día.
    - **BCE**: la del día. Un sábado o domingo usa la del último día hábil. Un día hábil sin tasa espera, salvo que ya haya salido un día posterior (día de cierre).
    - Una tasa anterior de más de 7 días es un error de la fuente.
  - Tabla `exchange_rates` (migración `c4faf46696b1`): par, vigencia, tasa en `Numeric`, fuente y hora de la consulta. Una tasa guardada no se reemplaza.
  - `core/exchange_rates.py` usa lo guardado y consulta solo lo que falta. Un sábado no se fía de lo guardado si falta el viernes.
  - `DATOS_GOV_APP_TOKEN` (opcional) va solo en la cabecera `X-App-Token` de las peticiones a datos.gov.co, nunca al BCE. Si datos.gov.co lo rechaza, la TRM se consulta sin token y queda un aviso en el log. El valor que puso el usuario el 2026-11-09 era una API key (identificador y secreto, para autenticación Basic) y no un token de aplicación: datos.gov.co lo rechaza como token.
  - Consulta real del 2026-11-09: 32 EUR pagados el viernes 6 de noviembre son 115.339,27 COP (TRM 3.228,26; EUR/USD 1,1165).
- **Entrega 2, datos de facturación del comprador (2026-11-09).**
  - `billing/places.py` (puro): la lista de ciudades de Siigo en `billing/data/siigo_cities.json`, generada con `scripts/siigo_cities_from_xlsx.py` desde el archivo público (decidido por el usuario el 2026-11-09). Colombia primero, y la ciudad se busca por el trío (país, departamento, ciudad).
  - `billing/billing_profile.py` (puro): tipos de documento por país, normalización y validación con las reglas de Siigo. Los nombres van hasta 50 caracteres, el límite del contacto en Siigo.
  - Tabla `billing_profiles` (migración `750301b44179`): una fila por cuenta, que se borra con ella.
  - API:
    - `GET` y `PUT /billing/profile`. Un dato inválido responde 422 con `detail.code = invalid_billing_profile` y un error por campo.
    - `GET /billing/places/countries`: los países, con sus tipos de documento.
    - `GET /billing/places/cities?country=`: las ciudades de un país.
  - **`POST /billing/subscriptions` no abre un pago sin datos de facturación** (409 `billing_profile_required`).
  - La exportación de la cuenta (`GET /auth/me/export`) los incluye.
  - Frontend:
    - `components/billing/BillingProfileForm.tsx`, en `/planes/pagar` (bloque "Datos de tu factura", antes del medio de pago) y en "Mi cuenta" ("Datos de facturación").
    - Fuera de Colombia, el formulario dice que, si la ciudad no está en la lista, se elija la más cercana y se escriba la real en la dirección. Es provisional hasta que responda soporte de Siigo.
  - Tests: los de la parte pura, `tests/api/test_billing_profile.py` y `e2e/billing-profile.spec.ts`. Los tests que pagan crean los datos de facturación por defecto (`_cuenta` en la API y `registerViaApi` en Playwright).
- **Entrega 3, el emisor de Siigo (2026-11-09).**
  - `invoicing/`: la interfaz `InvoiceIssuer` (`base.py`), el emisor de Siigo (`siigo.py`) y uno simulado (`fake.py`), elegidos por `INVOICE_ISSUER` (`none` por defecto).
  - `siigo.py`:
    - El token va en memoria y se renueva antes de vencer o una vez ante un 401.
    - Entre peticiones espera `SIIGO_MIN_INTERVAL_SECONDS`.
    - Ante un 429 con una espera de hasta 30 s, espera y reintenta una vez. Con una espera más larga, queda para otra corrida.
    - El tercero se busca por su documento y, si no está, se crea. La factura sale con `Idempotency-Key`, `stamp` y `mail` en `true`, sin `currency` ni impuestos.
    - Al log van solo los códigos de error de Siigo, nunca sus mensajes: pueden nombrar el documento del comprador.
  - `billing/invoice_document.py` (puro): la llave de idempotencia (el id en base 36, 25 caracteres), el monto en pesos, el texto de `observations` y la clasificación de los errores (pasajero, de configuración o de datos).
  - Migración `a9ce7406f0b4`: lo congelado (llave, monto en pesos, tasas con su día y su fuente, textos, copia del comprador) y la emisión (estado ante la DIAN, CUFE, intentos, último error, errores de la DIAN). `status` queda con su CHECK de seis estados.
  - `core/invoices.py`:
    - `prepare` congela; si falta algo, deja el motivo (`billing_profile_missing`, `rates_pending`, `rates_unavailable` o `payment_not_approved`).
    - `run_emission` emite y reconsulta, con el freno ante un error de configuración. Toma cada factura con `SELECT ... FOR UPDATE SKIP LOCKED` y la deja en `sending` durante 10 minutos, para que dos corridas no la manden a la vez.
    - Hasta 8 intentos pasajeros, con espera creciente.
    - Si el total de Siigo no cuadra, la factura queda `failed`.
  - **Dónde corre**:
    - Como tarea de fondo después de cada pago aprobado (`queue_payment_emails`, en los cuatro caminos que aprueban).
    - En el job de cada hora: `scripts/run_renewals.py` sale con 1 si la emisión se frenó por configuración.
  - **Cambio sobre el punto 10**: la API no comprueba la configuración contra Siigo al arrancar, porque si Siigo está caído la API tiene que arrancar igual. Al arrancar solo exige las variables. Contra Siigo comprueba antes de emitir (`check_ready`, cada 6 horas): que el tipo de comprobante sea de factura electrónica y esté activo, y que existan la forma de pago y el vendedor.
  - `scripts/siigo_catalogs.py`: lista los catálogos de la cuenta para elegir los ids. Solo lee.
  - Tests:
    - `tests/api/siigo_sandbox.py`: el emisor de verdad sobre un Siigo simulado.
    - `tests/api/test_invoice_emission.py`, 18 casos: el caso feliz con el cuerpo exacto, el tercero reutilizado, la espera por tasas y por datos, el tiempo agotado con la misma llave, el 429 corto y el largo, el error de datos, el freno, el tipo de comprobante no electrónico, el total que no cuadra, el tope de intentos, el token renovado, el borrador confirmado, la rechazada por la DIAN, el documento fuera del log y la fecha de envío con la TRM del pago.
    - Los tests fijan `INVOICE_ISSUER=none`, aunque el `.env` local tenga las credenciales.
- **Prueba real en la empresa de pruebas (2026-11-09, autorizada por el usuario).**
  - Se creó el producto `SEBASSUSC` ("Suscripción Sebasanálisis": servicio, excluido de IVA, grupo de inventario 1501 "Servicios"). Se emitió una factura de 32 EUR a un cliente inventado, con las tasas reales del día (TRM 3.237,83 del 7 de noviembre y EUR/USD 1,1193 del 9): 115.971,30 COP.
  - **Lo que funcionó:**
    - Siigo creó el tercero **sin teléfono** (le puso uno en ceros) y con tildes y la ñ en el nombre ("Prueba Ñandú Gómez Peña").
    - Lo guardó como cédula de ciudadanía (`13`), persona natural y `R-99-PN`.
    - El total de Siigo cuadró al centavo con el nuestro.
    - La misma `Idempotency-Key` devolvió la misma factura, sin duplicarla.
    - El PDF (`GET /v1/invoices/{id}/pdf`) trae las observaciones completas al pie: la exclusión del IVA, el valor en euros, las dos tasas con su fecha y su fuente, y la referencia del pago.
  - **Lo que hay que resolver:**
    - **El PDF rotula el documento del cliente como "NIT 9.992.429.418-5"**, con un dígito de verificación que Siigo calcula solo (`check_digit` "5"), aunque el tercero quedó como cédula. Puede ser solo la plantilla del PDF. Se le pregunta a soporte de Siigo y a la contadora.
    - **El cuadro de totales no trae la línea "IVA (0 %)"** que pidió la contadora: solo "Total Bruto" y "Total a Pagar". Se configura en la plantilla de Siigo Nube, o se pregunta a soporte.
    - **La DIAN de la empresa de pruebas la rechazó** (`stamp.status` "Rejected") sin motivos en `stamp/errors`: "Check the invoice errors and send it again from Siigo Nube". La empresa de pruebas es compartida, y su resolución de facturación no es la nuestra. Por eso Siigo no mandó el correo (`mail.status` "not_sent"). La aceptación se prueba con la cuenta de la empresa.
    - **Estados intermedios no documentados:** al crearla, `stamp.status` fue "Sending" y `mail.status` "process_of_sending". El emisor trata cualquier estado distinto de "Accepted" o "Rejected" como emitida que espera a la DIAN, y la vuelve a consultar.
  - **Tipos de comprobante:**
    - El 28006 ("Factura de Venta", electrónica, sin centro de costo) funcionó.
    - El 27860 ("Factura electrónica de venta", con centro de costo) respondió `documents_service`, "Your request could not be completed with the data you submitted", con y sin el centro de costo 1028. No se insistió, para no sumar errores al bloqueo del 80 %. La causa queda para soporte de Siigo.
  - **Cambios por la prueba:**
    - `documents_service` deja de tratarse como pasajero: llegó por un dato, no por una caída, así que la factura queda `failed` y no se reintenta sola.
    - Se agregó `SIIGO_COST_CENTER_ID` (opcional), que va en la factura si está puesto. `check_ready` lo exige si el tipo de comprobante maneja centro de costo, como dice la documentación ("obligatorio según la configuración del comprobante"); la prueba no lo confirmó.
- **Entrega 4, el admin (2026-11-09).**
  - **El detalle de un pago** (`/admin/pagos`, sección "Factura electrónica") muestra:
    - el estado, el número de Siigo, la fecha de emisión y el CUFE;
    - el valor en pesos, la TRM y la tasa EUR/USD con su día;
    - a nombre de quién va (la copia congelada);
    - el estado y el correo según Siigo, los intentos y el próximo intento;
    - el motivo de espera, el último error con sus códigos y los motivos de la DIAN.

    Si la emisión está apagada, lo dice ("Emisión apagada") y no ofrece acciones.
  - **Dos acciones con motivo y fila en la bitácora:**
    - **"Reintentar la emisión"** (`POST /admin/payments/:id/invoice/retry`), sobre una factura pendiente, en envío o fallida. Una fallida que nunca llegó a Siigo se vuelve a preparar, con los datos de facturación actuales de la cuenta. Una en `sending` conserva lo congelado, porque la llave devuelve la que Siigo ya creó. La bitácora se escribe en la misma transacción que la deja lista; el intento va enseguida y su resultado se ve en el detalle.
    - **"Reconsultar en Siigo"** (`POST /admin/payments/:id/invoice/refresh`), sobre una emitida o rechazada: por ejemplo, después de corregirla y reenviarla desde Siigo Nube. El cambio y su fila de bitácora van en la misma transacción.
  - **La lista de pagos** trae `invoice_status`, y marca las facturas fallidas o rechazadas.
  - Tests: cinco casos de admin en `tests/api/test_invoice_emission.py` (lo que muestra, reintentar con los datos corregidos, lo que no se reintenta ni se reconsulta, la rechazada corregida en Siigo Nube, la emisión apagada), y las dos rutas nuevas en la prueba de permisos del admin.
  - Playwright corre con `INVOICE_ISSUER=none` (`e2e/start-api.mjs`): emitir pediría las tasas reales a datos.gov.co y al BCE. `e2e/admin-billing.spec.ts` ve la factura pendiente, con la emisión apagada y sin acciones.
- **Entrega 5, la nota crédito (2026-11-11; rama `fase-5-siigo-nota-credito`).** Sobre las respuestas de la contadora del 2026-11-11 (arriba, "Respuestas de la contadora sobre la nota crédito") y la documentación oficial, leída ese día: "Crear nota crédito" del portal y, en Apiary, `CreditNoteIn`, `CreditNoteOut`, `StampOutDianNC`, `DocumentNC`, consulta por id y anulación de factura.
  - **Lo que dice la API de la nota crédito**:
    - `POST /v1/credit-notes`, con `Idempotency-Key` como la factura.
    - Lleva `document.id`, que es un tipo de comprobante de `GET /v1/document-types?type=NC`.
    - Lleva `date`, que no puede ser anterior a hoy.
    - Lleva `invoice`, el UUID de la factura en Siigo, obligatorio en una nota electrónica.
    - Lleva `reason`, obligatorio en un documento electrónico.
    - Lleva `items` y `payments` (forma de pago de `GET /v1/payment-types?document_type=NC`), y `stamp` y `mail` como objetos `{send}`.
    - Responde con `id`, `name` ("NC-…"), `total` y `stamp` con `status` y `cude`.
    - Se consulta con `GET /v1/credit-notes/{id}`.
    - No tiene endpoint de errores de la DIAN ni de reenvío por correo.
    - La factura tiene que estar "enviada" a la DIAN (`invalid_document`).
    - Los motivos de la tabla son 1, 2, 3, 4, 6 y 7. El texto del campo dice "del 1 al 5" y el OpenAPI "1 a 6": usamos solo el 1 y el 2.
  - **`billing/credit_note.py`** (puro):
    - `reason_for`: 2 si la nota devuelve todo lo pagado, 1 si es una parte. Varias parciales que terminan sumando el total van todas con el 1.
    - `cop_cents_for`: el valor en pesos con las tasas congeladas de la factura, calculado sobre lo acumulado (`pesos(antes + esta) − pesos(antes)`). Así la suma de las notas nunca pasa de la factura y la iguala al centavo cuando se devolvió todo.
    - `observations`: a qué factura corrige y por qué, lo devuelto en euros, las tasas de la factura y la referencia del pago.
  - **Tabla `credit_notes`** (migración `b5e2d8c41f07`, solo DDL):
    - Una fila por reembolso (`refund_id`, único) o por anulación (`refund_id` null).
    - Guarda el motivo, el monto en la moneda del pago, y lo congelado y la emisión como la factura, con el CUDE.
    - La misma migración agrega a `invoices` el estado **`cancelled`**, con `cancelled_at` y `cancel_reason` (`refunded`, `voided`, `annulled_in_siigo`).
  - **`core/credit_notes.on_reversal`** es lo único que crea notas crédito. Va en la misma transacción que `POST /admin/payments/:id/refunds` y que la rama de `apply_transaction` que anula un pago aprobado. La tabla de arriba es lo que hace en cada caso.
  - **La emisión de la nota** va en la misma corrida que la de las facturas (`run_emission`), después de ellas: una factura que acaba de quedar aceptada deja salir su nota en esa corrida.
    - Comparte el envío con la factura (`invoices.attempt`): reintentos con espera, freno por configuración y tope de intentos.
    - Un reembolso registrado la intenta enseguida. La de una anulación la toma el job de cada hora.
    - La fecha es la del día del envío.
  - **`SIIGO_CREDIT_NOTE_DOCUMENT_TYPE_ID`** (opcional). Sin él, las notas quedan pendientes (`credit_note_type_missing`) y las facturas salen igual. Con él, `check_ready` exige que el tipo de nota exista y esté activo, que tenga centro de costo si lo pide, y que la forma de pago esté activa para notas crédito.
  - **`INVOICE_HOLD_HOURS`** (por defecto 0): las horas que espera la factura después de aprobado el pago antes de emitirse (`payment_hold`). Es el "parámetro" que propuso la contadora. Un reembolso total o una anulación en ese plazo la cancela sin nota crédito.
    - **Queda en 0** (2026-11-11: el usuario lo dejó a recomendación de Claude). La factura nace solo cuando la reconsulta a Tipster Page confirma el pago aprobado, que es la aceptación del pago que pedía la contadora. Un reembolso en Tipster Page se hace a mano y casi nunca en las primeras horas, así que una espera ahorraría pocas notas crédito. En cambio, una espera que pase la medianoche deja la factura con la fecha del día siguiente, y la factura electrónica se expide con la operación. Se puede cambiar en cualquier momento, sin código.
  - **Admin**: el detalle del pago trae `credit_notes`, cada una con su estado, motivo, valor, número, CUDE y último error. Tres acciones nuevas, con motivo y bitácora:
    - "Reintentar" una nota (`POST /admin/payments/:id/credit-notes/:id/retry`).
    - "Reconsultar" una nota (`.../refresh`).
    - "Marcar anulada en Siigo Nube" una factura (`POST /admin/payments/:id/invoice/cancel`): solo una rechazada o fallida que llegó a Siigo, de un pago anulado o reembolsado entero. Sus notas pendientes se cancelan con ella.
  - `scripts/siigo_catalogs.py` lista además los tipos de nota crédito (`notas`) y las formas de pago para notas crédito (`pagos_nc`). El listado `pagos` ahora muestra también las formas de pago inactivas o con vencimiento.
  - **Tests**:
    - `tests/billing/test_credit_note.py`: 10 casos puros.
    - `tests/api/test_credit_notes.py`: 18 casos, con el emisor de verdad sobre el Siigo simulado. Cubren cada fila de la tabla, la espera de la contadora, el tipo de nota sin configurar, el tiempo agotado con la misma llave, el error de datos con su reintento, la nota rechazada que se reconsulta, el aviso de anulación repetido que no deja dos notas y la nota de otro pago.
    - `test_invoices.py`: un pago anulado antes de emitir ahora cancela la factura.
  - **Sin probar en Siigo**:
    - La empresa de pruebas no envía a la DIAN, y toda factura termina `Rejected` (respuesta 8 de soporte). Es probable que Siigo no acepte allí una nota sobre una factura rechazada (`invalid_document`).
    - Que `reason` vaya como número y no como texto se ve en la primera nota real.
    - La prueba real es el reembolso del pago real del lanzamiento (5.6).
- **Faltan**: ~~la nota crédito (punto 12)~~ (entrega 5) y la prueba con la cuenta de la empresa en Siigo (punto 15).

*Respuestas de soporte de Siigo (2026-11-09; rama `fase-5-siigo-respuestas-soporte`):*

Se citan en los módulos que tocan (`invoicing/siigo.py`, `billing/invoice_document.py`). La documentación oficial se volvió a leer ese día para las respuestas 2, 4 y 5: la página de crear factura y la de crear cliente del portal, la referencia de Apiary y la página de Siigo Nube para crear ciudades.

1. **La cédula que el PDF rotula como NIT.** Soporte: "Es solo visual en el PDF, en el XML sí se refleja con el código 13", y no se puede hacer que el PDF diga CC. **No cambia nada**: el documento tributario es el XML, y ahí va bien. El dígito de verificación lo calcula Siigo solo (la página de clientes: "this digit will be calculated automatically"); no lo mandamos.
2. **La línea "IVA excluido (0 %)".** Soporte: "Para que se refleje el IVA del 0% deben informar el campo taxes con el ID del impuesto". **Cambian el código y la configuración** (código construido el 2026-11-09; falta probarlo en la empresa de pruebas):
   - En la documentación, `items[].taxes[].id` es opcional y sale de `GET /v1/taxes`; cada impuesto trae `id`, `name`, `type` (`IVA`, `Retefuente`, …), `percentage` y `active`. Ni el catálogo ni la factura mencionan "excluido" o "0 %": eso existe solo como clasificación del producto (`TaxClassification`: `Taxed`, `Exempt`, `Excluded`).
   - Configuración: la cuenta de la empresa ya tiene un impuesto "IVA 0%" (código 22 en Siigo Nube, tipo IVA, tarifa 0), y el usuario creó allá el producto de servicio con el impuesto en "No aplica" (2026-11-09). El código de Siigo Nube no es necesariamente el `id` de la API: el `id` sale de `python scripts/siigo_catalogs.py impuestos`, que ahora lista los impuestos de IVA.
   - **Construido**: `SIIGO_TAX_ID`, opcional (deja de valer "no hay `SIIGO_TAX_ID`" del punto 10). Con él, el ítem va con `taxes: [{id}]`, y `check_ready` exige que el impuesto exista, esté activo, sea de tipo IVA y del 0 %; si no, frena la emisión. Sin él, el ítem va sin impuestos, como antes. El total no cambia: sigue igual al precio y se compara con el de Siigo. Tests en `test_invoice_emission.py`.
   - **Probado en la empresa de pruebas (2026-11-10, autorizado por el usuario)**: una factura, la FV-247-1366, con el emisor de verdad y fuera de la base. Fue a un cliente inventado de Bogotá por 115.971,30 COP (32 EUR, con las tasas de la prueba del 9), con el comprobante 28006, el producto `SEBASSUSC` (excluido) y `SIIGO_TAX_ID=19226` ("IVA 0%").
     - `check_ready` aceptó el impuesto.
     - **Siigo aceptó el IVA del 0 % sobre el producto excluido**: el ítem volvió con `taxes: [{id: 19226, name: "IVA 0%", percentage: 0, value: 0}]`.
     - El total cuadró al centavo.
     - **El PDF muestra la línea "IVA 0% 0.00"** entre "Total Bruto" y "Total a Pagar", con las observaciones completas al pie.
     - La DIAN la rechazó (`Rejected`, sin motivos en `stamp/errors`, `mail` `not_sent`), como se esperaba en ese ambiente (respuesta 8). Por eso el PDF lleva la leyenda de borrador.
     - El tercero quedó con `country_code` `Co`, el código de dos letras que se mandó. Eso decide el código de país de la lista de ciudades (respuesta 4).
     - La empresa de pruebas es compartida y respondió 429 (`requests_limit`) a dos lecturas seguidas, aun con 15 s entre peticiones. El PDF salió en el intento siguiente, 30 s después.
     - Lo que la API acepte no resuelve si el XML puede llevar el IVA del 0 % en un servicio excluido: eso sigue siendo de la contadora (abajo).
   - **Para la contadora**: el impuesto "IVA 0%" de la empresa usa las mismas cuentas contables que el IVA 19 % (24080601 y las demás). Y en la factura electrónica, una operación excluida y una con tarifa 0 % (exenta) no son lo mismo: que el XML lleve el IVA al 0 % en un servicio excluido lo confirma ella antes de emitir en producción con `SIIGO_TAX_ID`.
   - **Respondido (2026-11-10, el usuario con la contadora)**: el IVA puede ir al 0 %. Lo de las cuentas contables del "IVA 0%" no se trató en esa respuesta.
   - **Respondido (2026-11-11)**: el "IVA 0%" usa las mismas cuentas contables que el IVA del 19 %.
   - **El impuesto de la empresa (2026-11-10)**: con las credenciales de la empresa en `backend/.env` (confirmadas con el usuario), `python scripts/siigo_catalogs.py impuestos`, en solo lectura, listó tres impuestos de IVA activos: `6352` "IVA 19%", `6353` "IVA 5%" y **`13963` "IVA 0%" (tipo IVA, 0 %)**. Es el único de IVA al 0 %, así que corresponde al de código 22 en Siigo Nube (la API no devuelve ese código). **En producción, `SIIGO_TAX_ID=13963`**, en Dokploy al lanzar (5.6). Cumple lo que exige `check_ready`: de IVA, activo y del 0 %.
   - **Revisión en solo lectura del resto de la cuenta de la empresa (2026-11-10)**, con `scripts/siigo_catalogs.py` y la consulta del producto:
     - **Comprobante `38043`** ("Factura electrónica de venta", código 2): activo, `ElectronicInvoice`, **sin centro de costo** y con numeración automática. Es el único electrónico (el otro, el `11810`, no es electrónico). `SIIGO_DOCUMENT_TYPE_ID=38043`, y en producción no va `SIIGO_COST_CENTER_ID`. Sus cuentas contables no se ven por la API: se revisan en Siigo Nube. **Revisadas con la contadora el 2026-11-11: son las correctas.** Su resolución de la DIAN, la `18764080803559` (FV 128-500), venció el 1 oct 2026, con el consecutivo en 425: con ella Siigo no emite. La empresa tiene dos vigentes, la `18764084810641` (FV 501-1000, hasta el 4 dic 2026) y la `18764107841164` (FV 1001-1600, hasta el 29 mar 2028). La contadora la renueva (2026-11-11), asociándola al mismo comprobante, para que su `id` siga siendo `38043`. **El 2026-11-12 asoció la `18764084810641`, vigente hasta el 5 dic 2026** (la fecha que dio ella; el 2026-11-11 se había anotado el 4). Es la de vigencia corta: antes del 5 dic 2026, o al llegar al FV 1000, hay que asociar la `18764107841164`. Que Siigo emite con ella se comprueba con el pago real del 5.6. La API no muestra las resoluciones, así que la aplicación no avisa cuando se acerca el fin del rango o de la vigencia: es una tarea de calendario.
     - **Vendedor `305`**, el único usuario activo. `SIIGO_SELLER_ID=305`.
     - **Producto `suscripcionsebasanalisis`** ("suscripción sebasanalisis"), creado por el usuario: servicio, activo, `Excluded`, **sin impuestos asignados** ("No aplica" en Siigo Nube) y grupo de inventario `606` "Servicios". `SIIGO_PRODUCT_CODE=suscripcionsebasanalisis`. **No se le asigna el IVA del 0 %** (decidido el 2026-11-10): va en cada ítem con `SIIGO_TAX_ID`, como en la prueba, y asignárselo al producto podría cambiarle la clasificación de excluido a gravado.
     - **Formas de pago**: siete activas sin vencimiento (`2722` Tarjeta Crédito, `2721` Tarjeta Débito, `2719` Efectivo, `8369` Bancolombia, `8370` DaviPlata, `8371` Nequi, `8372` Paypal). Ninguna es de Tipster Page. Cuál va en `SIIGO_PAYMENT_TYPE_ID`, o si se crea una, sigue esperando a la contadora.
3. **`documents_service` con el comprobante 27860.** Soporte: "se devuelve cuando se trata de hacer un proceso que no está parametrizado en la configuración del documento, como centros de costos inactivos o cuentas contables". **Cambió el código** (construido): `documents_service` pasa a los errores de configuración, que frenan la corrida y devuelven la factura a `pending` sin gastar el intento. Antes dejaba la factura `failed`, y con un comprobante mal configurado habría pasado lo mismo con cada factura, sumando errores para el bloqueo del 80 %. Además, un código de configuración gana ahora sobre un 5xx o un código pasajero que llegue con él (el 429 sigue siendo pasajero). La empresa tiene un solo comprobante, el 38043, sin centro de costo: **en producción no va `SIIGO_COST_CENTER_ID`**. Lo que `check_ready` no puede ver por la API (cuentas contables del comprobante) lo ataja el freno en la primera factura; el 38043 se revisa en Siigo Nube antes de la prueba real.
4. **Las ciudades de fuera que no están en la lista.** Soporte: se consultan en Siigo Nube y, si no existen, se crean (`siigonube.portaldeclientes.siigo.com/crear-ciudades/`). La página: "Configuración – General – Regional – Ciudades"; se escribe el nombre, **un código de ciudad que asigna la empresa** ("asigna un código único") y el código del departamento o estado; después "estará disponible para su uso en los distintos módulos". No dice que la API la acepte en `POST /v1/customers`, aunque es lo esperable. **Decidido por el usuario (2026-11-09), la opción (b) de abajo: cambian los datos y el procedimiento, no el formulario.** La lista sale del reporte de la empresa desde el 2026-11-10 (abajo).
5. **El `id_type` de una persona de fuera.** Soporte: "El ID se informa dependiendo del documento que tenga el tercero, si tiene pasaporte usar el Id relacionado y así", y para el tercero extranjero se piden los mismos campos obligatorios que para el nacional. **La DIAN no pide nada más.** **Cambió el tipo por defecto fuera de Colombia** (decidido por el usuario y construido el 2026-11-09). Pasa de `50`, NIT de otro país, que es de una empresa (y el tercero se crea siempre como persona, `person_type: Person`), a `42`, documento de identificación extranjero. La lista queda `42`, `41` (pasaporte) y `50`, que sigue al final: quitarlo invalidaría los datos de facturación ya guardados con él y pediría una migración del CHECK. Corrige el punto 8 de arriba ("Lo aprobado por el usuario").
6. **El teléfono.** Soporte y el portal: es opcional ("Numérico, sin espacios ni caracteres especiales, máx 10 caracteres"). **No cambia nada: no se pide teléfono.** Siigo le pone uno en ceros, como en la prueba.
7. **Los estados.** Soporte: ante la DIAN, `Draft`, `Sending`, `Rejected` y `Accepted`; del correo, "Proccess of Sending, Send, Not Send, y Read" (la API los devolvió como `process_of_sending` y `not_sent`). **No cambia la lógica**: solo `Accepted` y `Rejected` son finales, y cualquier otro deja la factura `issued` y se vuelve a consultar, como ya hacía. Se agregó el test de una factura que nace en `Sending`. **Sin responder**: si el correo sale solo cuando la DIAN acepta. La prueba lo sugiere (rechazada, `not_sent`), y se confirma en la prueba real.
8. **El rechazo en la empresa de pruebas.** Soporte: "El ambiente de pruebas no tiene habilitación para envío de información a la DIAN". Ahí toda factura termina `Rejected`: **la aceptación, el CUFE y el correo al cliente solo se prueban con la cuenta de la empresa** (punto 15). **Decidido por el usuario (2026-11-09)**: la prueba con la cuenta de la empresa es el pago real del lanzamiento (abajo).
9. **La `Idempotency-Key`.** Soporte: hasta 30 caracteres; con una llave usada, Siigo devuelve el documento creado; "No existe tiempo límite de guardado, al ser usado, aunque se borre el documento permanecerá usado el idempotencia". **No cambia lo construido**: la llave de 25 caracteres cabe, y el reintento de una factura en `sending` puede mandar siempre la misma llave sin reconsultar antes (se cae la duda del punto 4). Una consecuencia sí cambió el código (decidido por el usuario y construido el 2026-11-09): una factura que ya existe en Siigo y se borra o se anula allá no se puede volver a crear con su llave.
   - "Reintentar la emisión" sobre una `failed` la vuelve a preparar con una llave nueva (un UUID nuevo en base 36). La llave anterior y la nueva quedan en la fila de la bitácora.
   - Una `sending` conserva la suya.
   - Una `failed` porque el total no cuadró, que sí llegó a Siigo: sin CUFE, el reintento suelta la de Siigo (su número queda en la bitácora), y el admin avisa que antes hay que anularla en Siigo Nube. Con CUFE responde 409: la DIAN ya la aceptó y se corrige con nota crédito.
   - La llave de la primera emisión sigue siendo el id de la factura.

*Lo decidido por el usuario sobre estas respuestas (2026-11-09):*

- **Ciudades (respuesta 4): la opción (b).**
  - Las opciones eran: (a) dejar el formulario como está ("elige la más cercana y escribe la real en la dirección") y sacar la lista del reporte de la empresa en Siigo Nube, no del archivo público; (b) lo de (a) y, cuando un cliente necesite una ciudad que falta, crearla en Siigo Nube con un código propio y sumarla a la lista; (c) dejar que el cliente escriba su ciudad y que la factura espere a que el admin la cree, que cambiaba el formulario.
  - Con (b) el formulario no cambia. La lista sale del reporte "Países-Departamentos-Ciudades" de la empresa ("Reportes > Carteras/Proveedores > Reportes de sistema"), que trae también las ciudades creadas allá. Para sumar una: se crea en Siigo Nube, se vuelve a sacar el reporte y se regenera `siigo_cities.json`.
  - **El reporte, comparado con la lista pública (2026-11-10).** El usuario lo sacó el 2026-11-09. Trae 4.684 ciudades de 222 países, frente a 4.605 de 220.
    - **Colombia es idéntica** (1.123).
    - **Trae 91 más**: 77 de Puerto Rico (la pública solo tenía San Juan), 9 de Estados Unidos (Tucson, Memphis, Miami Beach…), 2 del Reino Unido, Auckland, Andorra y "MARSHALL, ISLAS".
    - **Le faltan 12 de la pública**, casi todas con un código postal como código de ciudad (Brooklyn `11226`, Boston `02119`, Orlando `32801`) o sin sentido ("GIRARDOT" en Crimea): parecen creadas por otras empresas.
    - **El formato cambia**: seis filas de título con el nombre y el documento del titular de la cuenta, columnas en español, celdas sin referencia y una fila final "Procesado en: …".
    - **Trae errores**:
      - El código de país va en tres letras (`COL`, `ESP`), y la API guarda el de la pública (`Co`, probado el 2026-11-10).
      - A El Salvador le pone el `VCT` de San Vicente y las Granadinas, y 7 de sus ciudades chocan con las de ese país.
      - Unos 20 nombres salen dañados: cambia "ao" por una vocal con tilde ("São Luís" sale "Sú Luís", "Laon" sale "Lún").
      - Pierde el espacio duro entre palabras ("SultanatodeJohor").
  - **Construido (aprobado por el usuario el 2026-11-10)**: `scripts/siigo_cities_from_xlsx.py` lee los dos formatos.
    - Del reporte toma qué ciudades existen y sus códigos de departamento y ciudad.
    - Del JSON anterior toma el código de país, buscado por el nombre del país, y el nombre de las ciudades que ya estaban. Una ciudad nueva lleva el nombre del reporte.
    - Un país sin código confirmado se deja por fuera y se avisa (`EXTRA_COUNTRY_CODES`, vacío): hoy, Andorra y las Islas Marshall.
    - El espacio duro pasa a espacio normal.
    - Una ciudad repetida frena el script.
    - Resultado: 4.682 ciudades de 220 países (89 nuevas, 12 fuera). Unos datos de facturación ya guardados con una ciudad que salió se siguen mostrando con su código, y la factura usa los códigos guardados.
  - **El Excel del reporte no se commitea** (decidido por el usuario el 2026-11-10): sus filas de título traen el nombre y el documento del titular. El JSON dice de dónde salió y la fecha.
  - **`POST /v1/customers` acepta una ciudad creada en Siigo Nube** (probado en la empresa de pruebas el 2026-11-10, con clientes inventados).
    - El usuario creó allá "Prueba Sebas Ciudad" en Estados Unidos, estado `32` (Nueva York), con el código `3299`.
    - **Control**: un cliente con la ciudad `Us`/`32`/`3298`, que no existe, se rechazó con 400 `invalid_reference`. Siigo sí valida la ciudad.
    - **El cliente con la ciudad `3299` se creó**, con el tipo de documento `42`. Siigo lo guardó con `country_code` `Us`, el estado y la ciudad tal cual, y el nombre "Prueba Sebas Ciudad".
    - Para que el formulario la ofrezca, falta volver a sacar el reporte y regenerar la lista. No se hizo con esta ciudad, porque es de la empresa de pruebas, no de la tuya.
    - **Hallazgo**: `invalid_reference` está en `CONFIG_CODES`. Una ciudad que Siigo no reconoce, en los datos de un solo comprador, frenaba la emisión de todas las facturas, no solo la de él.
    - **Cambio (decidido por el usuario y construido el 2026-11-10)**: al crear el tercero (`_create_customer`), un `invalid_reference` sin otro código de configuración es un error de datos de esa factura (`IssuerRejected`). La factura queda `failed`, con el código en el admin, y las demás siguen saliendo. En `POST /v1/invoices`, `invalid_reference` sigue frenando la corrida: ahí viene de la cuenta (comprobante, forma de pago, vendedor, impuesto). Lo demás del tercero es fijo (`Person`, `R-99-PN`) y ya funcionó. Tests: `tests/payments/test_siigo_customer_errors.py` (sin base) y dos casos en `test_invoice_emission.py`.
    - **Cómo puede pasar.** El formulario solo deja elegir una ciudad de la lista, y el servidor la vuelve a comprobar al guardar. El error sale solo si nuestra lista y la de Siigo dejan de coincidir:
      - unos datos guardados antes de regenerar la lista (una de las 12 que salieron);
      - una ciudad que Siigo quita o cambia después sin que se regenere el JSON;
      - un código de país que Siigo no reconozca (abajo, la prueba por país).
    - **Prueba por país (2026-11-10, en la empresa de pruebas, pedida por el usuario: los países hispanohablantes).** Para cada uno de los 20 se creó un cliente inventado con documento `42` y una ciudad de la lista, y se leyó de vuelta: Argentina, Bolivia, Chile, Costa Rica, Cuba, Ecuador, El Salvador, España, Guatemala, Guinea Ecuatorial, Honduras, México, Nicaragua, Panamá, Paraguay, Perú, Puerto Rico, República Dominicana, Uruguay y Venezuela.
      - **Siigo aceptó los 20** y guardó el país, el estado y la ciudad tal como se mandaron.
      - En El Salvador, el código `Sv`, que el reporte traía mal (`VCT`), funcionó.
      - En Puerto Rico, Ponce, una ciudad que solo traía el reporte, también.
      - Con Colombia (`Co`) y Estados Unidos (`Us`), ya probados, son 22 países. Los demás de la lista no se han probado.
      - La empresa de pruebas respondió 429 cuatro veces; pasó con 30 s de espera.
    - **Quién lo corrige**: solo el comprador edita sus datos de facturación ("Mi cuenta" o al pagar); el admin no tiene cómo y nadie le avisa al comprador. Hay dos caminos con lo construido:
      - el admin le escribe al comprador, este elige una ciudad de la lista y el admin usa "Reintentar la emisión";
      - el admin crea el tercero en Siigo Nube con su documento y una ciudad válida (creándola si hace falta) y usa "Reintentar la emisión": el emisor encuentra el tercero por el documento y no lo vuelve a crear. Esto no se ha probado en Siigo.
- **Tipo de documento fuera de Colombia (respuesta 5): `42` por defecto**, con `41` y `50` en la lista. Construido.
- **IVA del 0 % (respuesta 2): `SIIGO_TAX_ID`.** Construido y probado en la empresa de pruebas el 2026-11-10 (arriba). Falta la confirmación de la contadora.
- **La prueba real con la cuenta de la empresa (respuesta 8) es el pago real del lanzamiento (5.6).**
  - Una factura enviada desde la cuenta de la empresa es un documento ante la DIAN, con un comprador real: no se puede hacer con un cliente inventado. Va a nombre de quien haga el primer pago real de Tipster Page en producción.
  - Antes, una revisión en solo lectura con `scripts/siigo_catalogs.py` (el comprobante 38043, la forma de pago, el vendedor, el producto y el impuesto del 0 %) y, en Siigo Nube, las cuentas contables del 38043.
  - Si ese pago se reembolsa, pide la nota crédito, que espera a la contadora.
  - Está en la lista del lanzamiento (`HOJA_DE_RUTA.md` §5).
- **Llave nueva al reintentar una fallida (respuesta 9).** Construido (arriba).

*El documento del comprador en el log y en GlitchTip (hallado y arreglado el 2026-11-10):*

- Buscar el tercero es `GET /v1/customers?identification=<documento>`, con el documento en la query.
- **En el log**: httpx escribe en INFO cada petición con la URL completa, y `scripts/run_renewals.py` configura el log en INFO. El documento salía en el log del job de cada hora. Ahora el job llama a `core/monitoring.quiet_http_client_logs`, que deja a httpx en WARNING.
- **En GlitchTip**: con el monitoreo activo, el SDK deja un breadcrumb por cada petición de httpx, con su `http.query`, y otro por cada línea de log. Los breadcrumbs viajan con el siguiente error reportado, y `scrub_event` no los miraba. Ahora `before_breadcrumb` (`scrub_breadcrumb`) cambia la query por `[filtrado]` en `http.query`, en la `url` y en las URL de un mensaje. Vale para todas las peticiones salientes, también las de Tipster Page.
- Tests en `tests/core/test_monitoring.py`. Uno usa el SDK de verdad, con una petición de httpx a la URL de Siigo y un error reportado, y comprueba que el documento no está en lo que saldría. Sin el filtro, falla.

*Lo que hay que pedir o decidir para construirlo:*

| Quién | Qué |
|---|---|
| Contador | ~~Moneda~~ (pesos), ~~IVA~~ (excluido), ~~la fecha~~ (la de emisión, con la TRM del día del pago), ~~nota crédito por reembolso~~ (sí) y ~~el valor en euros~~ (va en la factura): respondidos. ~~La fuente de la tasa de euros a dólares~~ (el BCE, decidido por el usuario). ~~El motivo de la nota crédito, total y parcial; si una anulación de la pasarela cuenta como reembolso; qué pasa si se reembolsa antes de emitir la factura; y el valor en pesos de la nota~~ (respondidos el 2026-11-11). ~~El redondeo~~ (una vez, al final y al centavo, con la mitad hacia arriba), ~~las cuentas del "IVA 0%"~~ (las mismas del IVA del 19 %), ~~las cuentas del comprobante 38043~~ (son las correctas) y ~~la espera antes de facturar~~ (0 horas): respondidos el 2026-11-11. ~~Asociar al 38043 una resolución de la DIAN vigente~~ (la `18764084810641`, el 2026-11-12, hasta el 5 dic 2026). **Queda**: asociar la `18764107841164` antes del 5 dic 2026. Lo que sigue es la lista original: Moneda de la factura (A o B); fuente de la tasa de euros a dólares; IVA y si los precios lo incluyen; qué tipo de documento y qué responsabilidad fiscal lleva cada comprador, sobre todo uno de fuera de Colombia (pasaporte, documento extranjero, NIT de otro país); **la fecha de la factura cuando se emite otro día que el pago**: Siigo no deja una fecha anterior a hoy, y un pago aprobado a las 23:50 puede facturarse al día siguiente (¿fecha de emisión con la tasa del día del pago?); nota crédito por anulación y por reembolso; qué pasa con un pago anulado antes de emitir su factura; la TRM de datos.gov.co como fuente |
| Usuario con Siigo | Confirmar que el plan incluye la API; crear la aplicación (Desarrollo propio, Facturación de ventas) y pasar `username` y `access_key`; configurar la resolución de la DIAN y un tipo de comprobante electrónico; crear el producto "suscripción" y el impuesto si aplica; habilitar la moneda extranjera si se elige B; ~~**pedir a soporte la empresa de pruebas**~~ (las credenciales llegaron el 2026-11-09) |
| Soporte de Siigo | ~~La empresa de pruebas~~ (2026-11-09). ~~El tipo de documento de un cliente de fuera, la ciudad que falta en la lista, cuánto tiempo guarda la `Idempotency-Key`, los estados intermedios~~ (respondidos el 2026-11-09: ver "Respuestas de soporte de Siigo"). ~~Si el reporte de la empresa trae más ciudades que el archivo público~~ (sí: comparado el 2026-11-10). ~~Si el IVA del 0 % choca con un producto excluido~~ (la API lo acepta: probado el 2026-11-10; lo fiscal es de la contadora). **Queda**: si el correo al cliente sale solo cuando la DIAN acepta; ~~si `POST /v1/customers` acepta una ciudad creada en Siigo Nube~~ (sí: probado el 2026-11-10); el cuerpo de `POST /v1/invoices/{id}/mail` |

### 3.18 Retiro de Wompi (Fase 5, paso 5.1; construido y desplegado el 2026-10-23)

**Por qué.** Wompi no admite el modelo de negocio (2026-10-22). Nunca se cobró dinero real: en el VPS solo hubo llaves de sandbox, así que no hay clientes que migrar. Lo reemplaza Tipster Page (paso 5.3), que todavía no ha mandado su documentación: por eso aquí no se diseña nada de la pasarela nueva, ni se rediseña la interfaz de proveedor. El plan salió del documento "Cambio de pasarela: de Wompi a Tipster Page" (Claude Docs, 2026-10-22). Rama `fase-5-retiro-wompi`.

**Qué se borró** (solo existía por Wompi):

| Parte | Qué |
|---|---|
| Proveedor | `backend/app/payments/wompi.py`: firma de integridad, checksum de eventos, prefijos y ambientes de las llaves, llave de cifrado |
| Configuración | `WOMPI_PUBLIC_KEY`, `WOMPI_PRIVATE_KEY`, `WOMPI_EVENTS_SECRET`, `WOMPI_INTEGRITY_SECRET`, `WOMPI_API_BASE_URL` |
| API | `GET /billing/card-encryption-key` y `CardEncryptionKeyResponse`; `card_encryption_key()` de `PaymentProvider`; `tokenizer: "wompi_api"`, `public_key` y `api_base_url` de `GET /billing/availability` |
| Arranque | Las dos protecciones de `app/main.py` que dependían de detectar llaves de producción de Wompi: la pasarela simulada y `EMAIL_BACKEND=file` en producción. **Se reponen con la pasarela nueva (5.3)**. Mientras tanto, `PAYMENT_PROVIDER=fake` en producción daría acceso sin cobrar: no se pone |
| Frontend | El formulario de tarjeta y Nequi (`lib/tokenize.ts`, `lib/card-input.ts`), la librería `jose`, los orígenes de Wompi en la CSP (`lib/csp.ts`), el filtro de migas de su API de tokens (`lib/monitoring.ts`) y `allowedDevOrigins: ["localtest.me"]` de `next.config.ts` |
| Tests | `tests/payments/test_wompi.py`, `tests/api/wompi_double.py`, `e2e/payment-source-form.spec.ts`, `e2e/card-input.spec.ts`, y los casos de la llave de cifrado y de la forma del Web Checkout |

**Qué se generalizó:**

- `PAYMENT_PROVIDER` acepta `none` (por defecto) o `fake`. Con `none`, `UnconfiguredPaymentProvider` (`name = "none"`) apaga el pago: `/billing/availability` responde `{enabled: false, tokenizer: null}`, `/planes` muestra "Suscribirme" deshabilitado, abrir un pago responde 503 y el acceso se da a mano desde `/admin/usuarios`. Un `PAYMENT_PROVIDER=wompi` que haya quedado en el entorno hace que la API no arranque.
- El webhook pasa de `POST /webhooks/wompi` a **`POST /webhooks/payments`**, con la misma lógica: guarda todo evento, rechaza sin firma válida (401), detecta el duplicado, reconsulta y aplica con `apply_transaction`. Sin pasarela, ningún evento tiene firma válida: se guarda y no mueve nada.
- `PaymentSourceForm` queda con los dos contratos de la pasarela y el selector de la pasarela simulada; sin pasarela no se muestra.
- Los textos visibles y los comentarios dicen "la pasarela". En el admin, el detalle de un pago y el de una suscripción muestran su pasarela (`provider`, campo nuevo de `AdminPaymentResponse` y `AdminSubscriptionResponse`), y las filas viejas se leen "Wompi (sandbox)" (`providerLabel`, `frontend/lib/admin.ts`).

**Qué se conservó intacto:** `PaymentProvider` (salvo `card_encryption_key`), `apply_transaction` como único camino que mueve pagos y suscripciones, `core/renewals.py` con su candado, `billing/` (precios, cupones, calendario, traslado de precios), el admin de pagos y suscripciones, `core/payment_privacy.py` y la pasarela simulada. También quedan sin tocar, porque tienen forma de Wompi pero se deciden con la documentación de Tipster Page en el 5.3 (§10 n.º 16): `PaymentSourceType` (`CARD`/`NEQUI`), `acceptance()` con sus dos contratos, `ChargeCurrency = "COP"` y la lista de campos que `payment_privacy` conserva de un evento.

**Tests.** `tests/api/pasarela_double.py` es una pasarela en memoria que cumple `PaymentProvider`: eventos firmados con HMAC-SHA256 sobre su contenido, un id de evento estable entre reintentos, reconsulta contada y una caída simulable. Ofrece los mismos ayudantes que el doble de Wompi, así que los tests cambiaron de forma mecánica. Los doce casos de §3.9 y los cuatro obligatorios de `CLAUDE.md` siguen en verde sobre él. **Es transitorio**: con la pasarela nueva vuelve la regla de usar su proveedor real con un transporte HTTP simulado, y el doble se borra.

**Base de datos.** No hizo falta migración: `subscriptions.provider` y `payments.provider` son texto libre, sin `CHECK`. Las filas del sandbox (`provider = 'wompi'`) quedan como historia. Antes de desplegar se cancelan a mano, desde `/admin/suscripciones`, las suscripciones de sandbox vigentes: sin pasarela, el job las procesaría como pago manual y les mandaría "tu período está por vencer" sin forma de pagar. Los pagos pendientes del sandbox se quedan `pending`; las referencias de fuentes de pago guardadas no tienen datos de tarjeta y no se usan.

**Textos legales.** La versión 1 nombra a Wompi y no se edita (una versión publicada no se edita). La versión 2 (paso 5.5) nombra a la pasarela nueva; mientras tanto el pago está apagado.

**Orden de despliegue:**

1. En Dokploy, con el código viejo corriendo: borrar las cuatro `WOMPI_*` que había (la pública, la privada, la de eventos y la de integridad; `WOMPI_API_BASE_URL` era opcional y no se puso) y reiniciar. El código viejo sin llaves apaga el pago. `PAYMENT_PROVIDER` no estaba puesta, así que el código nuevo arranca con `none`; si apareciera con `wompi` o vacía, no arrancaría.
2. En `/admin/suscripciones`: cancelar las suscripciones de sandbox, con motivo.
3. Desplegar backend y frontend desde el mismo commit.
4. En el panel de Wompi: desactivar la URL de eventos y, si se quiere, cerrar la cuenta.

Hecho por el usuario el 2026-10-23, con el PR #41 mezclado y desplegado.

### 3.19 Tipster Page (Fase 5, paso 5.3; construido el 2026-11-04, probado en su sandbox el 2026-11-05)

**Fuente.** Todo sale de la documentación oficial de Tipster Page, nunca de memoria:
- el manual "tsPay v2", v2.0 del 2026-10-29 (`MANUAL_INTEGRACION_API_PAGOS_TSPAY_V2_NO_LANDING.pdf`), citado en el código como "manual §N";
- su OpenAPI (`apiekans.tipster.page/tspayv2/docs`, con usuario y contraseña);
- su respuesta al anexo de preguntas (2026-11-03);
- su script de referencia de la firma, `sign-tspay-order.js`, con la orden de ejemplo `orderexample.json` (2026-11-05).

Todo está en `docs/docs tipsterpage/`, fuera del repositorio. Lo que respondieron y lo decidido con el usuario está en `HOJA_DE_RUTA.md` §5, "Paso 5.3". Rama `fase-5-tipster-page`.

**Forma de la integración.** V2, sin su landing: la de landing no tiene cómo consultar una orden, y sin reconsulta no se concede acceso (§3.1). **Solo pago manual por período**: Tipster Page no tiene cobros recurrentes, así que `tokenizer()` es `None` y la renovación automática no se ofrece (§3.10). Cobra **siempre en euros**: con Redsys (tarjeta, Bizum) en euros, y con EBANX (medios locales) en la moneda del país, convertida por la plataforma.

**El proveedor (`backend/app/payments/tipsterpage.py`):**

| Parte | Cómo |
|---|---|
| Ambientes | Solo las dos URL base del manual §3 (sandbox `sandboxv2.ttpgpay.com/tspayv2`, producción `paymentsv2.ttpgpay.com/tspayv2`). Otra no arranca |
| Cabeceras | `X-TSPAY-USER` (el comercio) y `Authorization: Bearer` en todas las llamadas (§4) |
| Catálogo | `GET /payment-methods?country-code=` (§5), cinco minutos en memoria. Un medio que pide un dato que no sabemos pedir no se ofrece |
| Orden | `POST /create-order-tspay` (§7). `order_id` = `payments.reference`; `product_id` = `plans.code`; `product_name` y `product_description` en ASCII (`billing/checkout_text.py`); `amount` en euros con dos decimales; los datos del comprador como campos sueltos, fuera de la firma. `country` va siempre, en ISO de dos letras y en mayúsculas: Tipster Page lo exige en todo pago único desde el 2026-12-31, también con tarjeta, Apple Pay y Google Pay (su aviso del 2026-12-21; antes, solo con EBANX). Es el país que el cliente eligió en la pantalla de pago y, con "Otro país", el de sus datos de facturación (`core/subscriptions.checkout_country`) |
| Firma de la orden | `HMAC-SHA256(SECRET_KEY, S)` en hexadecimal (§7.1), con `S` la concatenación sin separador de `order_id, product_id, product_name, product_description, amount, payment_method, url_ok, url_ko, notification_url, country`, en ese orden; un campo ausente aporta `""`. Coincide con su script de referencia sobre su ejemplo (`tests/payments/test_tipsterpage.py`) |
| Respuesta de la orden | HTML (201) que lleva al navegador al procesador. Un 400 es un rechazo; 401, 500 y 502 son errores de la pasarela |
| Aviso | `{paid_status, order_id, amount, nt_signature}` (§9), con `nt_signature = HMAC-SHA256(SECRET_KEY, paid_status + order_id + amount)` sobre el `amount` **tal como llegó en el JSON** (`32`, no `32.00`). Sin id de evento propio: el id es `tipsterpage:<orden>:<resultado>`. Un `paid_status` distinto de `ok`/`ko` (la devolución, `refund`) se acepta con 200 sin mover nada (ver "Devoluciones", abajo) |
| Reconsulta | `GET /order-status/{orderId}` (§10), con el monto en euros leído como `Decimal`. `paid` → aprobado; `error`, `expired` y `error_and_refund_payment` → rechazado; `fraud` → error para revisión; un estado desconocido no mueve nada |

**Lo que cambió alrededor:**
- **`apply_transaction` compara también el plan**: si la reconsulta trae otro `product_id`, el pago queda en `error` y no concede nada, igual que con un monto distinto.
- **Un rechazo puede pasar a aprobado** si la reconsulta lo dice: en Tipster Page un `error` pasa a `paid` cuando el comprador reintenta la misma operación (`_resolvable`).
- **El job reconsulta los pagos manuales pendientes**: un aviso perdido no deja a nadie pagado y sin acceso. Una orden abierta cuenta como cobro en proceso solo siete días (`billing/schedule.PENDING_PAYMENT_WINDOW`); después se da por abandonada.
- **La página de pago de un solo uso** (`core/checkout_pages.py`):
  - la API guarda en memoria el HTML de la orden por diez minutos;
  - le da al navegador `GET /billing/checkout/{token}`, que lo entrega una sola vez (una recarga responde 410), con su propia CSP;
  - la CSP deja correr solo los scripts y manejadores de esa página (por su huella sha256; los manejadores con `'unsafe-hashes'`) y enviar formularios solo a los orígenes de sus formularios y al frontend.
- **`payment_events` guarda su pasarela**, con la idempotencia por (pasarela, id de evento): tres migraciones, `8281a0c1bd4a` (DDL), `8bb49e212973` (datos) y `1016ad86ae61` (DDL).
- **Precios en euros** con la migración de datos `22780db115af` (§3.10). `ChargeCurrency` es `EUR`.
- **El frontend**: `/planes/pagar` pide el país, el medio y los datos que pida el medio (`CheckoutMethodPicker`). Los logos vienen del CDN de Tipster Page, en `img-src` de `lib/csp.ts`. Los datos del comprador viajan a la pasarela y no se guardan en la base, ni en los registros, ni en el monitoreo.
- **Protecciones de arranque**: con llaves de producción de Tipster Page no arrancan `PAYMENT_PROVIDER=fake`, `EMAIL_BACKEND=file` ni `API_PUBLIC_URL` o `FRONTEND_BASE_URL` sin HTTPS (las que salieron con Wompi en §3.18).

**Tests.**
- El proveedor real corre sobre un transporte HTTP simulado, `tests/api/tipster_sandbox.py`, que verifica la firma con su propio cálculo y imita lo visto en el sandbox: la página de pago con `onload`, y el `order_id` repetido que se acepta.
- Lo que Tipster Page no tiene (renovación automática, cambio de medio, anulación) corre sobre la pasarela simulada, `tests/api/pasarela_simulada.py`.
- `pasarela_double.py` se borró. Backend con 1397 tests en verde (2026-11-05) y Playwright con 68 (2026-11-04), más el del regreso de Redsys (2026-11-05, corrido con `subscribe.spec.ts`, sus 10 en verde).

**Sandbox (2026-11-05).** La firma de la orden fallaba por la llave, no por el algoritmo: Tipster Page cambió el `SECRET_KEY` del sandbox. Con la llave nueva se probó en local, en Chrome, el flujo completo con las tarjetas de Redsys:
- aprobado, con y sin el desafío 3DS;
- denegado, autenticación fallida y cancelado;
- la recarga del enlace y el `order_id` repetido;
- el pago resuelto por el job sin volver de Redsys;
- el webhook con avisos firmados como los del manual.

Resultados, uno por uno, en `DESPLIEGUE.md`, "Pruebas en el sandbox de Tipster Page". El aviso real de Tipster Page se probó en el VPS el 2026-11-05: llegó, se verificó su firma y resolvió el pago antes de que volviera el navegador. **Falta**: `error_and_refund_payment`, que no se pudo provocar; el aviso de una devolución; Bizum y los medios de EBANX.

**Manual v2.2 y claves nuevas del sandbox (2026-11-13).** Tipster Page mandó la v2.2 del manual (2026-11-10) y cambió las tres claves del sandbox (`TSPAY-CLIENT-009`). Comparada con la v2.0, y con su OpenAPI: **la firma de la orden, el aviso firmado, la reconsulta y las URL base no cambian** (la reconsulta sigue devolviendo el importe de la orden en EUR). Lo nuevo: `GET /health`, público, para saber si la pasarela opera (no se usa todavía); el dato `email` del comprador, que solo pide `vpay` (QR de Bolivia y Paraguay), así que `vpay` no se ofrece, como todo medio que pide un dato que no sabemos pedir; y medios nuevos que el catálogo trae solos: Stripe (tarjeta, Apple Pay, Google Pay, Klarna, Revolut; fuera de la zona euro cobra en USD), Pago Móvil Venezuela (en bolívares) y dos de cripto.
- **Los medios de cripto no se ofrecen** (decidido por el usuario el 2026-11-13: "todo menos cripto"): `payid19` y `binancepay` salen del catálogo (`tipsterpage.EXCLUDED_METHODS`), así que tampoco pasan la validación de una orden. Un medio de cripto nuevo hay que sumarlo a esa lista; el resto de los medios nuevos se ofrece sin más.
- **Probado en local el 2026-11-13** con las claves nuevas: una orden firmada aceptada y reconsultada (`pending`, EUR), y un pago de 32 EUR con `cardtpv` y la tarjeta sin desafío del manual v2.2: pago `approved`, suscripción `active` por un mes, factura `pending` con el comprador ya copiado y los dos correos. En Colombia se ofrecen 11 medios; Klarna sale deshabilitada (desde 400 EUR). El mismo día, ya desplegado, el usuario probó en el VPS un pago con las claves nuevas: aprobado, y el aviso real de Tipster Page llegó.
- **Las dos tarjetas y el cobro en USD de Stripe** (decidido por el usuario el 2026-11-13: renombrar). El catálogo trae dos medios con el mismo nombre, "Tarjeta de crédito/débito": `cardtpv` (Redsys) sigue así y `stripe` se muestra como "Tarjeta de crédito/débito (Stripe)" (`tipsterpage.DISPLAY_NAMES`). Lo mismo con los dos "Google Pay" de producción (decidido por el usuario el 2026-11-19): `google-apple-pay` (Redsys) sigue así y `google-pay` se muestra como "Google Pay (Stripe)". Los siete medios de Stripe (`tipsterpage.STRIPE_METHODS`, de la lista del OpenAPI) cobran en EUR en la zona euro y en USD fuera de ella: llevan `usd_outside_eurozone` en `GET /billing/payment-methods`, la pantalla de pago lo avisa al elegir uno, y la nota de moneda (`lib/money.CURRENCY_NOTE` y las plantillas de los correos de cobro) suma una frase sobre ellos. No es un precio de referencia en dólares: ningún monto se muestra en USD.

**Devoluciones** (respuesta de Tipster Page y decisión del usuario, 2026-11-06):
- Se piden a Tipster Page por correo y las hacen a mano. Con una devolución, un `paid` pasa a `refund` y llega un aviso a la `notification_url` de la orden.
- `refund` no está en el manual V2, y no se esperó a saber su formato exacto (decisión del usuario).
- **Un `refund` solo se registra**: no anula el pago ni quita el acceso, que sigue hasta el fin del período o hasta que el admin cancele la suscripción (§4.8). El reembolso se anota a mano en el admin.
- **Cómo se recibe**: un aviso con un `paid_status` distinto de `ok`/`ko` es un aviso sin efecto (`ProviderEvent.notice_only`). El webhook lo guarda en `payment_events` (`event_type` `order.notice`, `status` el `paid_status`), lo da por procesado y responde 200 `acknowledged`, sin reconsultar, para que Tipster Page no lo reintente. Vale con firma válida o sin ella, porque no mueve nada; sin firma válida lleva el id de los no verificados (`tipsterpage:invalid:<hash>`), y con ella `tipsterpage:<orden>:<paid_status>`. Deja un aviso en el log para registrar la devolución. Si la devolución llegara como `ko`, la reconsulta ve un estado desconocido, y un pago aprobado solo cambia si la pasarela lo reporta anulado: tampoco mueve nada. Los tests están en `tests/api/test_tipster_page.py` ("Devoluciones") y `tests/payments/test_tipsterpage.py`.

**Lo que se vio y queda por decidir:**
- **El comercio que ve el cliente**: en producción las pantallas de Redsys se personalizan y no muestran tipsterpage.com ni "GGBAMARKETING SOLUTIONS S.L. (SPAIN)", pero en el extracto y los justificantes del banco sale "GGBAMARKETING SOLUTIONS S.L." y no se puede cambiar (Tipster Page, 2026-11-06). Va en la pantalla de pago, el recibo y los textos legales v2 (5.5).
- **El regreso de Redsys** a `/pago/:id` trae en la URL sus parámetros `Ds_*`: la marca, el país y el tipo de tarjeta, y el código de autorización, sin el número ni el titular. No se usan, y desde el 2026-11-05 la página los quita de la barra de direcciones al cargar (`history.replaceState`; solo se queda el `?id=` de la pasarela simulada), para que no queden en el historial del navegador ni en una URL copiada. GlitchTip ya los quitaba por su lado (`lib/monitoring.ts` borra los parámetros de toda URL). Lo prueba `e2e/subscribe.spec.ts`.
- **Un `order_id` repetido reemplaza la orden**, con el monto nuevo. No nos afecta, porque la referencia es una por pago; no se debe reusar una referencia.

### 3.20 Renovación automática con las suscripciones de Tipster Page (Fase 5, paso 5.3b; construida, desplegada y probada en producción el 2026-11-17)

**Decidido por el usuario el 2026-11-17**: vuelve la renovación automática, ahora con las suscripciones de Tipster Page. Se construye ya y no frena el lanzamiento, porque su producción tampoco está activa. El pago manual con todos los medios sigue, y **el cliente elige** el modo en `/planes/pagar`. Si el banco pide 3DS en una renovación, al cliente se le manda un correo con el enlace; si no se autentica antes del vencimiento, cuenta como intento fallido. Un rechazo sin reintento (`retry_allowed: false`, por ejemplo una tarjeta bloqueada) no se vuelve a intentar con esa tarjeta: se le pide al cliente que la cambie, y si no la cambia, la suscripción vence en su fecha, sin gracia.

**Fuente**, nunca de memoria: las 14 rutas `/tspayv2/subscriptions…` de su OpenAPI y `tspay-subscriptions.md`, que Tipster Page mandó el 2026-11-17 (firma canónica, avisos, tarjetas de prueba de Solidgate). Los dos están en `docs/docs tipsterpage/`, fuera del repositorio.

**Cómo es la pasarela:**
- Un solo medio, **Solidgate**, solo con tarjeta y en euros. El comercio decide cuándo cobrar (`MERCHANT_MANAGED`): Tipster Page nunca cobra por su cuenta.
- **El alta** (`POST /subscriptions`, acción `CREATE`) devuelve una página de Solidgate (`checkout_url`). Ahí el cliente paga el primer período y la tarjeta queda guardada.
- **Cada renovación** es un `CHARGE` (`POST /subscriptions/{id}/payments`) con un `period_id` por período y una clave de idempotencia por intento. Admite hasta 6 intentos por período; nosotros hacemos 3.
- **La firma** es un HMAC-SHA256 sobre el JSON canónico de `{merchant, action, resource, parameters}`, con la misma clave secreta de las órdenes. Los avisos se firman igual sobre su cuerpo sin `nt_signature`. Traen un `event_id` estable y se reintentan hasta 5 veces en unos 6-7 minutos.
- La `notification_url`, `url_ok` y `url_ko` tienen que ir por **HTTPS**, y la `notification_url` no se puede cambiar después del alta. **En local no se prueba contra el sandbox** sin un túnel HTTPS: se prueba en el VPS.

**Entrega 1 (2026-11-17): la firma.** `backend/app/payments/tipsterpage_signing.py`, Python puro. Coincide con los dos ejemplos firmados del documento (`tests/payments/test_tipsterpage_signing.py`). Los montos van en su forma más corta (`32`, `9.9`), comprobado con todos los montos de 0,01 a 10.000 €. El 2026-11-17 el sandbox aceptó nuestra firma: una firma mala da `400 Invalid signature`. Pero respondió `503 "El almacenamiento de medios de pago no está configurado"`: falta que Tipster Page lo configure.

**Entrega 2 (2026-11-17): el proveedor, el alta, el webhook y la pasarela simulada.**

| Parte | Cómo |
|---|---|
| Interfaz (`payments/base.py`) | `recurring_method(country)` (el medio, si la pasarela lo ofrece en ese país) y `start_recurring(RecurringOrder) -> RecurringStart` (la página y el id para reconsultar). `charge` recibe el período (`ChargePeriod`: la clave y el fin, iguales en los tres intentos). Una transacción puede traer el medio que quedó guardado (`saved_source`), `retry_allowed` y `authentication_url` |
| Alta (`core/subscriptions.start_payment`) | Con `renewal_mode: automatic` se valida el medio y el monto antes de escribir nada, y se exige el país (`country_required`). El pago queda `pending` con el id de reconsulta y la respuesta trae la página de la pasarela en `checkout_url`. Si la pasarela no crea el alta, el pago queda en `error`, como con una orden |
| La tarjeta | Llega con el pago del alta aprobado (`_note_saved_source`, dentro de `apply_transaction`): `payment_source_id` es el medio de la pasarela y `provider_subscription_id` (columna nueva, migración `a5c81e3f9d27`, solo DDL) su suscripción. Se toma del pago aprobado, no de cuando se abrió la página |
| Reconsulta (`tipsterpage.fetch_transaction`) | Los pagos de una suscripción llevan un id que armamos nosotros: `sub:<suscripción>:<pago o initial>:<referencia>`. El del alta lee la suscripción (su `external_id` tiene que ser nuestra referencia) y su pago `initial`; sin ese pago, `EXPIRED` es un rechazo y lo demás sigue pendiente. Un cobro se lee en `GET …/payments/{paymentId}`. `REVIEW_REQUIRED` sigue pendiente |
| Webhook | Un aviso con `event_type` es de una suscripción. Si la firma es válida, se reconsultan los pagos pendientes de esa suscripción (`subscriptions.requery_agreement`, por el `external_id` y por `provider_subscription_id`). La idempotencia es `tipsterpage:sub:<event_id>`. La devolución (`subscription.payment_refunded`) se acepta sin mover nada, como la de una orden |
| Job de renovaciones | Cada cobro lleva `period_id = p<vencimiento>` y el fin del período siguiente, calculado desde el vencimiento y no desde la hora del intento. La clave de idempotencia sale de la referencia del intento. Un 400 o 409 del `CHARGE` cuenta como intento sin respuesta: la suscripción queda en mora |
| Pasarela simulada | `PAYMENT_PROVIDER=fake` tiene su página del alta (`/dev/fake-checkout/subscription/:token`), con tres botones: pagar, pagar con una tarjeta que rechaza las renovaciones, y rechazar |
| `GET /billing/availability` | Suma `automatic_renewal` |

**Tests:** `tests/api/test_tipster_suscripciones.py` corre el proveedor real sobre `tipster_sandbox.SuscripcionesSandbox`, que verifica la firma con su propio cálculo. Los tests de renovación (`test_renewals.py`) abren el alta en la página de la pasarela simulada.

**Entrega 3 (2026-11-17): 3DS, tarjeta sin reintento, cambio de tarjeta y modos.**

| Parte | Cómo |
|---|---|
| 3DS en una renovación | Si el `CHARGE` queda pendiente con `authentication_url`, el job le manda al cliente el correo `payment_authentication` con el enlace, una sola vez (al cobrar). El cobro sigue pendiente y se reconsulta cada hora. Si la pasarela lo rechaza porque nadie lo confirmó, cuenta como intento fallido. El acceso termina en `current_period_end`, como siempre |
| Rechazo sin reintento | Un cobro rechazado con `retry_allowed: false` marca `subscriptions.payment_source_blocked` (migración `b8d4f2a61c39`, solo DDL). El job no vuelve a intentar con esa tarjeta, y al terminar el período la suscripción vence. El correo de cobro fallido dice que se cambie la tarjeta en vez de "lo intentamos de nuevo", y la suscripción expone `card_update_required` |
| Cambio de tarjeta | `POST /billing/payment-method/checkout` devuelve la página de la pasarela: `payment-method` (acción `PAYMENT_METHOD`), o `payment-recovery` (`RECOVERY`) si hay un cobro rechazado en el período. Es un enlace de 48 h que verifica por 0 y no cobra nada. La clave de idempotencia sale de la suscripción, el tipo y el día: dos clics el mismo día dan el mismo enlace |
| La tarjeta nueva | La lee siempre `subscriptions.sync_saved_source`, desde `GET /subscriptions/{id}` en la pasarela. La piden tres caminos: `POST /billing/payment-method/sync` (la cuenta, al volver de la página), el aviso de la suscripción y el job, que la lee en cada corrida para las suscripciones en mora, con la tarjeta bloqueada o con una verificación abierta. Con una tarjeta nueva, la suscripción se desbloquea, y si está en mora el cobro del período se reintenta ya (`renewals.after_source_change`, que también manda el correo `payment_method_updated`) |
| De pago manual a automática | Sin tarjeta guardada, `checkout` crea un alta con `setup_only: true`: verifica la tarjeta por 0 y no cobra nada. El monto es el de la renovación, el país sale de los datos de facturación (`Co` → `CO`) y el `external_id` es `SA-S-…`. La suscripción sigue de pago manual hasta que la sincronización ve la tarjeta verificada |
| Pasar a pago manual, eliminar la cuenta | Después de borrar lo nuestro, se borra la tarjeta en la pasarela con `DELETE …/payment-method`, `scope: SUBSCRIPTION` (que además cancela su suscripción), en segundo plano. Si la pasarela no responde, queda en el log para borrarla a mano; nunca se le vuelve a cobrar |
| Pasarela simulada | Tiene su página de cambio de tarjeta (`/dev/fake-checkout/card/:token`), que guarda una Mastercard terminada en 5454 |

**Lo que no se hace, a propósito:** cancelar y reanudar no llaman a la pasarela. Con `MERCHANT_MANAGED`, la suscripción de la pasarela solo guarda la tarjeta: si no le pedimos cobros, no cobra. La tarjeta se borra al pasar a pago manual y al eliminar la cuenta. La conciliación con `GET …/events` tampoco se construyó: el job ya reconsulta cada hora los pagos pendientes y la tarjeta de las suscripciones que esperan una, que es lo que un aviso perdido dejaría sin aplicar.

**Entrega 4 (2026-11-17): el frontend, y fuera el token del navegador.**
- **`/planes/pagar`:** con `availability.automatic_renewal`, el cliente elige entre pago manual y renovación automática; ningún modo entra marcado. La automática no pide medio ni país: el país sale de los datos de facturación, y el botón "Ir a pagar … con tarjeta" lleva a la página del procesador, que vuelve a `/pago/:id`.
- **`/cuenta`:** "Cambiar la tarjeta", "Activar la renovación automática" y "Reanudar con otra tarjeta" abren la página del procesador (`startCardSetup`). Al volver (`/cuenta?tarjeta=guardada` o `=no-guardada`), la cuenta llama a `syncCardSetup` y dice qué pasó: tarjeta actualizada, renovación activada, cobro pendiente aprobado, o que no se guardó nada. Con `card_update_required`, el texto pide cambiar la tarjeta y ese botón pasa a ser el principal.
- **Se quitó el camino del token:**
  - en el backend: `tokenizer()`, `create_payment_source`, `TokenizerInfo`, `set_payment_source`, `PUT /billing/payment-method`, `PaymentMethodRequest` y los campos del token en `SubscribeRequest`;
  - en el frontend: `availability.tokenizer` y `components/billing/PaymentSourceForm.tsx`.

  Toda tarjeta se guarda en la página de la pasarela, también con la pasarela simulada.
- **Tests:** los de cambio de medio (`test_subscription_changes.py`) usan ahora el flujo de la página. Salieron los tres que solo existían por el token, y entró "un cambio que no se termina deja todo como estaba". Playwright (`subscribe.spec.ts`, `subscription-manage.spec.ts`, `plans.spec.ts`) recorre las páginas de la pasarela simulada; los 74 pasan.

**Lo que falta:**
- **Entrega 5, prueba real (2026-11-17):** con el PR #75 desplegado, `/billing/availability` respondió `automatic_renewal: true` en producción. El usuario hizo desde la aplicación el alta con renovación automática (pagada en la página de Solidgate y aprobada), el cambio de tarjeta y el paso a pago manual, y todo salió aprobado. La primera renovación real se cobra un mes después del alta: revisar ese día el log del job y el pago en el admin.
- **Política de datos v2:** hay que sumar a Solidgate como tercero y mencionar el correo que ahora se envía a Tipster Page. Los fragmentos se le entregaron al usuario el 2026-11-17. Falta saber dónde procesan Solidgate y Stripe; se le pregunta a Tipster Page.
- **El sandbox ya guarda tarjetas** (Tipster Page, 2026-11-18): el alta en el sandbox (`POST /tspayv2/subscriptions`) ya no responde 503 "El almacenamiento de medios de pago no está configurado". Sirve para probar lo que en producción no se puede provocar sin dinero real: una renovación rechazada (mora, los tres intentos y el vencimiento), un primer pago rechazado en la página de Solidgate y un cambio de tarjeta que falla o se abandona. Se prueba en local con las llaves del sandbox y un túnel HTTPS (los avisos solo van a HTTPS), no en el VPS, que tiene las de producción. Conviene hacerlo antes de la primera renovación real.
- **Comprobado en producción el 2026-11-17**, con una suscripción de prueba de 1 EUR y la tarjeta del usuario. El sandbox seguía entonces sin almacenamiento de medios (503). Fueron 2,50 EUR reales en cobros, más el alta:
  - **El alta:** la suscripción pasa de `PENDING_PAYMENT` a `ACTIVE`, con `payment_status` `PAID` y el `payment_method_id` guardado.
  - **El listado de cobros:** trae el estado **en minúsculas** (`paid`), sin `subscription_id`, con `order_id`, `cycle` y `occurred_at`. El código esperaba `PAID` y el alta se habría quedado pendiente; ya se corrigió.
  - **Un `CHARGE` responde `PENDING`** y a los pocos segundos queda `PAID`. **Acepta un monto distinto del de la suscripción**: de 1,50 EUR sobre una de 1 EUR, sin `PATCH`.
  - **Los avisos:** se generan `subscription.created` y `subscription.payment_succeeded` (`cycle` 1, `period_id` `initial`), y quedan `delivered: false` con una `notification_url` que no responde 2xx.
  - **La reconsulta** de `TipsterPageProvider` leyó bien el alta (aprobada, con la tarjeta guardada) y los dos cobros.
  - **`CANCEL` con `mode: NOW`** responde 201 con la suscripción `CANCELLED`, `auto_renew: false`, `cancel_effective_at` y `operation.status: CONFIRMED`. La tarjeta sigue guardada: borrarla es `DELETE …/payment-method`. La prueba no se canceló desde el código, sino con el comando que corrió el usuario.
- **Por preguntar a Tipster Page:** qué nombre de comercio ve el cliente con Solidgate.

---

## 4. Admin dashboard

### 4.1 Estructura

La página única actual se divide en secciones con navegación lateral (`frontend/app/admin/layout.tsx`):

| Ruta | Contenido |
|---|---|
| `/admin` (Resumen) | Indicadores del negocio (§4.7). |
| `/admin/usuarios` | Lista, búsqueda, detalle y acciones (§4.2). |
| `/admin/suscripciones` | Lista por estado y acciones (§4.3). |
| `/admin/pagos` | Cobros y eventos de Wompi (§4.3). |
| `/admin/planes` | CRUD de planes (§4.4). |
| `/admin/descuentos` | CRUD de cupones y su uso (§4.5). |
| `/admin/juegos` | El CRUD actual de juegos y variantes, más los campos nuevos de §7. |
| `/admin/legal` | Versiones de documentos legales (§6.2). |
| `/admin/motor` | El backtest actual (`BacktestPanel`). Sigue siendo la excepción de terminología: métricas internas que el cliente no ve. |
| `/admin/auditoria` | Bitácora de acciones de administradores (§4.6). |

Todas las listas del backend se paginan (`limit`, `cursor` u `offset`) y filtran en el servidor; ninguna devuelve la tabla completa.

### 4.2 Usuarios

- Búsqueda por correo o nombre; filtros por estado de acceso, rol, correo verificado, estado de suscripción.
- Detalle: datos de la cuenta, decisión de acceso actual (la misma de `has_access`), suscripción, historial de pagos, consentimientos aceptados, cantidad de mesas.
- Acciones: otorgar acceso `invited` con vencimiento o `full`; retirarlo; cambiar rol; suspender / reactivar (`is_active`); reenviar verificación; forzar restablecimiento de contraseña (invalida sus sesiones, §5.3).
- Un admin no puede quitarse a sí mismo el rol de admin ni suspenderse (evita quedar sin administradores).

### 4.3 Suscripciones y pagos

- Filtros por estado (`active`, `past_due`, `canceled`, `expired`) y por plan.
- Acciones sobre una suscripción: extender `current_period_end` manualmente (compensación por un problema del servicio), cancelar de inmediato o al final del período.
- Pagos: lista de cobros con su estado y la cadena de eventos de Wompi asociada (incluidos los rechazados por firma). Acción "reconsultar en Wompi", que pasa por la misma función idempotente del webhook.
- Los reembolsos se hacen desde el panel de Wompi; aquí solo se registran (decisión pendiente si se integran por API, §10).
- **Construido el 2026-10-14**: ver §4.8.

### 4.4 Planes

- Crear, editar, activar / desactivar, ordenar.
- Un plan con suscripciones (de cualquier estado) **no se borra**, se desactiva: deja de ofrecerse y las suscripciones existentes siguen renovando.
  - Con renovación automática, el job las sigue cobrando con su precio congelado.
  - Con pago manual, el período siguiente se sigue pagando (2026-11-27): `/planes` le muestra su plan a quien lo tiene vigente, sin destacarlo, y `/planes/pagar` lo toma de la suscripción en lugar de la lista de planes que se ofrecen. Antes la página decía "Ese plan no está disponible" y el acceso se vencía.
  - Con el período ya vencido, volver es un alta, y un plan desactivado no se puede tomar: se elige otro.
- Editar el precio muestra cuántas suscripciones vigentes **no** se ven afectadas (§3.7).
- Selección de juegos incluidos (`plan_games`, §7.4).

### 4.5 Descuentos

- Crear, editar, activar / desactivar cupones; ver redenciones (quién, cuándo, en qué suscripción).
- Un cupón con redenciones no se borra; se desactiva.
- Validación al guardar: `percent` entre 1 y 100; `fixed_cents` con moneda; `repeating` con `duration_periods`; `valid_until` posterior a `valid_from`.
- Los códigos pasan el filtro de terminología (nada tipo `GANASEGURO`).

### 4.6 Auditoría

```sql
admin_audit_log (
  id, admin_user_id,
  action,                 -- 'user.access.grant', 'subscription.extend', 'plan.update', ...
  target_type, target_id,
  before JSONB, after JSONB,
  reason,                 -- texto libre, obligatorio en acciones de dinero y acceso
  ip, created_at
)
```

Es **obligatorio** en toda acción que toque acceso, dinero, planes, cupones o documentos legales. Se escribe en la misma transacción que el cambio: si la auditoría falla, el cambio no ocurre. No tiene endpoint de borrado.

### 4.7 Resumen

Indicadores, todos calculados en el servidor y en centavos:

- Suscripciones por estado.
- Ingreso recurrente mensual normalizado (planes anuales divididos entre 12), por moneda.
- Altas y cancelaciones del período; tasa de cancelación.
- Cobros fallidos y suscripciones en `past_due`.
- Registros nuevos y cuántos verificaron el correo.

Sin gráficos elaborados en la primera versión: tarjetas con número y comparación contra el período anterior.

**Decidido el 2026-10-14** (construido en la entrega 2 del paso 6, §4.9): el período es el **mes calendario en hora de Bogotá** (America/Bogota, sin horario de verano), y se compara el mes en curso hasta hoy contra el mismo tramo del mes anterior (del día 1 al mismo día), con cortes a medianoche de Bogotá.

### 4.8 Suscripciones y pagos: cómo quedó construido (2026-10-14)

Paso 6, entrega 1 (rama `fase-4-paso-6a-suscripciones-y-pagos`). La entrega 2 (navegación lateral, `/admin/juegos`, `/admin/motor`, resumen, forzar el restablecimiento y reenviar la verificación) y la del traslado de precio (abajo) no están hechas. **El paso 6 no está cerrado.**

**Decisiones del usuario (2026-10-14)**

- **Anulaciones y reembolsos.** Una anulación la reporta Wompi como cambio de estado de la transacción (`VOIDED`, solo con tarjeta, llega como `transaction.updated`). Por eso **la anulación quita el acceso sola**: cuando la reconsulta (del webhook o de "reconsultar" en el admin) dice que un pago aprobado quedó anulado, `apply_transaction` lo pasa a `voided` y retira el período que había comprado. Un reembolso, en cambio, es un objeto aparte en Wompi y no se vio que cambie el estado de la transacción ni que mande un evento (documentación consultada el 2026-10-14). Por eso **el reembolso se hace en el panel de Wompi y el administrador lo registra a mano**, con monto y motivo. El registro no cambia el pago ni el acceso. Si además hay que quitar el acceso, se cancela la suscripción de inmediato. Cierra §10 n.º 7.
- **Cancelar de inmediato quita el acceso en el acto y no devuelve nada.** El período termina ahora, la suscripción queda `expired` y se borra la referencia del medio de pago. Si corresponde devolver, se hace en Wompi y se registra.
- **Extender una renovación automática corre todo**: el próximo cobro y su aviso se calculan sobre el vencimiento nuevo.
- **Al cliente se le avisa por correo** en las tres acciones (extender, cancelar al final del período, cancelar de inmediato). El motivo del administrador es interno y no va en el correo.
- **Trasladar un precio nuevo a las suscripciones vigentes (§10 n.º 5): se construye**, en una entrega propia después de esta. Lo decidido: aviso por correo **30 días** antes de cobrar el precio nuevo (plazo a confirmar con el abogado); aplica a **todas las suscripciones vigentes del plan**, en los dos modos, y no a las canceladas; y **un cupón que todavía descuenta sigue descontando sobre el precio nuevo** (el porcentaje sobre el precio nuevo, el monto fijo igual). No está construido.

**Anulación posterior a la aprobación (`core/subscriptions.apply_transaction`)**

- Es lo único que mueve un pago ya resuelto, y solo si la transacción anulada es la misma que lo aprobó. Una vez anulado ya no vuelve a cambiar, así que un evento repetido o una reconsulta más no hacen nada.
- Si el período que compró es el último de la suscripción, el vencimiento vuelve a donde estaba antes del pago. Si con eso ya pasó, la suscripción vence y el acceso cae en el acto. Si el período anterior todavía corre (un cobro de renovación anticipado, 48 h antes, que se anuló antes de empezar), ese período se respeta y **la renovación automática se cancela**: volver a cobrarle a quien le anularon un cobro lo decide una persona, no el job. Una renovación anulada devuelve el período con descuento que había gastado.
- Si después ya se pagó otro período, **no se retira nada**: queda la nota "revisarlo a mano" en el pago.
- `payments.reversed_at` y `payments.reversal_note` guardan cuándo se supo y qué se hizo. No sale correo al cliente: la anulación la hizo el comercio en el panel de Wompi.
- `apply_transaction` recibe un `before_commit` opcional: el admin lo usa para que la fila de bitácora de "reconsultar" se confirme en la misma transacción que el cambio, también cuando no cambió nada.

**Acciones sobre una suscripción (`core/subscription_admin.py`)**

- `PATCH /admin/subscriptions/:id {action, days?, reason}`, con `action` `extend` (con `days`, de 1 a 90), `cancel_at_period_end` o `cancel_now`. Cada una deja su fila (`subscription.extend`, `subscription.cancel_at_period_end`, `subscription.cancel_now`) con el antes y el después, en la misma transacción. Ninguna toca un pago.
- Las tres exigen un **período vigente** (`409 not_in_force`): a una cuenta vencida se le da acceso manual. Y ninguna se hace con un **cobro en proceso** (`409 charge_in_progress`), porque si se aprobara después daría un período que el administrador no vio.
- **Extender** corre `current_period_end`. En mora, la suscripción vuelve a `active` con los intentos en cero: los fallidos eran del cobro del vencimiento anterior. `notice_sent_for` se queda apuntando al vencimiento viejo, así que el aviso vuelve a salir para la fecha nueva.
- **Cancelar al final del período** es lo mismo que cancela el cliente (`stop_renewal`). Solo aplica a la renovación automática (`409 not_automatic`, porque la de pago manual no se cobra sola) y no dos veces (`409 already_canceled`). El cliente puede reanudarla desde `/cuenta`.
- **Cancelar de inmediato**: `current_period_end` = ahora, `expired`, sin medio de pago, en modo manual. `has_access` responde `expired` con esa fecha. La cuenta puede volver a suscribirse: es un alta nueva.
- **Un administrador no se deja sin acceso**: entra por su rol, así que cancelar su propia suscripción no le quita la mesa ni el admin (test).
- Correos nuevos: "Extendimos tu suscripción", "Cancelamos la renovación de tu suscripción" y "Tu suscripción terminó" (`core/billing_emails.admin_change`).

**Listas, detalle y reembolsos (`api/v1/admin_payments.py`)**

- `GET /admin/subscriptions`: paginada (`limit` hasta 100, `offset`), con filtros en el servidor por `status`, `plan_id`, `renewal_mode` y correo. **Sin filtro de estado no trae las `pending`** (son pagos abiertos y no completados, que se ven en Pagos); con `status=pending` sí. El estado es la columna tal cual, que el job pone cada hora. `in_force` de cada fila dice si el período sigue vigente según el reloj del servidor.
- `GET /admin/subscriptions/:id`: la suscripción, sus últimos 50 pagos y su bitácora.
- `GET /admin/payments`: paginada, con filtros por `status`, `kind`, `reversed`, `refunded`, `subscription_id` y `user_id`, y búsqueda por correo, referencia o id de la transacción.
- `GET /admin/payments/:id`: el pago, sus eventos de Wompi, sus reembolsos y su bitácora. **Los eventos con la firma inválida nunca se asocian al pago** (no se reconsultan), así que el detalle muestra además los eventos sin pago cuyo cuerpo nombra la transacción o la referencia, marcados "no asociado al pago". Ese cuerpo no es confiable: solo se muestra.
- `POST /admin/payments/:id/requery {reason}`: reconsulta en Wompi y aplica con `apply_transaction`, la misma función del webhook. Un pago resuelto no se vuelve a resolver, así que reconsultarlo no da otro período (test). Sin transacción en Wompi responde `409`: la documentación no describe una consulta por referencia. Sin pasarela, `503`. Si Wompi no responde, `502`.
- `POST /admin/payments/:id/refunds {amount_cents, refunded_at, provider_refund_id?, reason}`: solo para un pago aprobado. La moneda es la del pago y la fecha no puede ser futura. Lo reembolsado no pasa de lo cobrado. Deja la fila `payment.refund.record`. Tabla nueva `payment_refunds` (migración `d9a4c2e7b815`, solo DDL, junto con las dos columnas de `payments`).
- `AdminPaymentResponse` suma la cuenta (`user_id`, `user_email`), `subscription_id`, la anulación y `refunded_cents`. El detalle de la cuenta (`GET /admin/users/:id`) muestra también la bitácora de su suscripción y de sus pagos.
- Todos responden `403` a una cuenta que no es administradora, y a un administrador suspendido.

**Frontend**

- `/admin/suscripciones`: filtros, lista y detalle con las tres acciones (`components/admin/SubscriptionActions.tsx`), sus pagos y su bitácora. "Cancelar de inmediato" pide marcar una casilla además del motivo.
- `/admin/pagos`: filtros, lista y detalle (`components/admin/PaymentDetail.tsx`) con los eventos (y su cuerpo, desplegable), los reembolsos, "Reconsultar en Wompi" y "Registrar un reembolso". Acepta `?query=`.
- `/admin/usuarios`: el detalle de la cuenta lleva las mismas acciones sobre su suscripción, y cada referencia de pago enlaza a `/admin/pagos`. `/admin` enlaza a las dos páginas nuevas; la navegación lateral es de la entrega 2.
- **Cambio del 2026-10-15:** el detalle de la cuenta ya no repite las acciones. Resume la suscripción, lista sus pagos y enlaza a `/admin/suscripciones?query=<correo>`, que abre con el detalle desplegado cuando hay una sola coincidencia. Ahí también cada referencia de pago enlaza a `/admin/pagos`. Las dos secciones se quedan: Usuarios responde quién es la persona; Suscripciones filtra por estado, plan y modo.

**Tests**

- `tests/api/test_admin_payments.py` (54): `403` en los siete endpoints para una cuenta que no es administradora; cada acción con su fila y su motivo, y rechazada sin motivo y sin fila; el efecto de extender, cancelar al final y cancelar de inmediato sobre `has_access` y sobre el job de renovaciones (lo que se canceló no se vuelve a cobrar; lo que se extendió se cobra en la fecha nueva, con su aviso); reconsultar un pago ya resuelto no da otro período; las anulaciones (por evento y por reconsulta, con período posterior, de una renovación anticipada, de otra transacción); los reembolsos; y el administrador que cancela su propia suscripción.
- Playwright (`e2e/admin-billing.spec.ts`): el administrador encuentra una suscripción, la extiende con motivo y lo ve en la bitácora; y desde el detalle de la cuenta la cancela de inmediato (la cuenta pierde la mesa) y registra un reembolso en Pagos. Desde el 2026-10-15 la cancela siguiendo el enlace de la ficha a Suscripciones.
- La migración se subió, se bajó con un pago anulado y un reembolso puestos, y se volvió a subir en una base desechable; `alembic check` sin diferencias.

**Lo que queda sin probar o sin hacer**

- **Una anulación real en el sandbox de Wompi**: el camino se probó con el doble de Wompi, no con una transacción anulada de verdad. Falta anular un pago con tarjeta desde el panel de Wompi y ver llegar el evento.
- **Qué hace Wompi con un reembolso**: si cambia el estado de la transacción o manda un evento. Si lo hiciera, hoy no se interpreta y queda solo el registro manual.
- Un pago manual abierto antes de una cancelación inmediata, que el cliente complete después en Wompi, le da un período nuevo: pagó por él.
- El cliente no ve los reembolsos registrados ni en `/cuenta` ni en la exportación de sus datos.
- `/admin` (el CRUD de juegos) sigue detrás de `AccessGate`; la entrega 2 lo mueve a `/admin/juegos`. **Hecho** (§4.9).

### 4.9 Navegación, resumen y acciones sobre la cuenta: cómo quedó construido (2026-10-14)

Paso 6, entrega 2 (rama `fase-4-paso-6b-navegacion-y-resumen`). **El paso 6 no está cerrado**: falta la entrega del traslado de un precio nuevo a las suscripciones vigentes (§4.8, §10 n.º 5).

**Decisiones del usuario (2026-10-14)**

- **Forzar el restablecimiento deja sin efecto la contraseña actual**, además de cerrar las sesiones. La cuenta solo vuelve a entrar con una contraseña nueva, elegida con el enlace del correo. Si el enlace vence (1 h), pide otro desde "Olvidé mi contraseña". Motivo obligatorio.
- **Reenviar la verificación deja fila en la bitácora, sin motivo**: no toca acceso ni dinero.
- **El ingreso recurrente mensual** cuenta las suscripciones vigentes que siguen (activas y en mora, de los dos modos, sin las canceladas). Cada una suma lo que costará su próximo período, con el descuento que todavía lleve, llevado a un mes. Se muestra el total y su reparto entre renovación automática y pago manual.
- **Se agrega "Cobrado, neto de reembolsos"**, que §4.7 no pedía: pagos aprobados en el mes menos los reembolsos registrados en el mes.
- Del resumen se había decidido antes el período: mes calendario en hora de Bogotá, hasta ahora, contra el mismo tramo del mes anterior (§4.7).

**Navegación (`frontend/app/admin/layout.tsx`)**

- Las secciones de §4.1 en una columna lateral (una fila que se desplaza en el celular), con el encabezado de la aplicación arriba y la sección actual marcada (`aria-current`). Solo se dibuja para un administrador; cada página sigue redirigiendo a quien no lo es y el servidor responde `403`.
- `/admin` es el **Resumen**. El CRUD de juegos pasó a **`/admin/juegos`** y el backtest a **`/admin/motor`**. Los dos siguen detrás de `AccessGate`, porque listan juegos con un endpoint de juego: un administrador también acepta los documentos vigentes. El resumen y las demás secciones no lo exigen.
- Las páginas perdieron su botón "Volver al panel": la navegación lo reemplaza.

**Resumen (`GET /admin/overview`, `core/overview.py`)**

- Todo se calcula en el servidor, en centavos y con la moneda. `core/overview.periods` arma las dos ventanas `[inicio, fin)` en hora de Bogotá y se prueba sin base. Un mes anterior más corto (31 de marzo frente a febrero) termina al final de ese mes; enero se compara con diciembre.
- **Fotos del momento, sin comparación** (la base no guarda cómo estaban en una fecha pasada): suscripciones por estado (la columna tal cual), cuántas tienen el período vigente, e ingreso recurrente mensual por moneda.
- **Flujos, con comparación**:
  - **altas**: suscripciones cuyo primer pago se aprobó en el período; volver después de vencida también es un alta, y un pago anulado no cuenta;
  - **cancelaciones**: `canceled_at` en el período, sea del cliente o del administrador; una suscripción reanudada deja de contar;
  - **tasa de cancelación**: cancelaciones sobre las suscripciones con un período pagado al empezar el mes, según sus pagos aprobados, en puntos básicos; es aproximada, porque una extensión hecha a mano no tiene pago que la respalde;
  - **cobros fallidos**: rechazados o con error resueltos en el período;
  - **registros nuevos** y cuántos de ellos ya confirmaron el correo; una cuenta eliminada deja de contar;
  - **cobrado**: neto de reembolsos.
- La pantalla muestra tarjetas sin gráficos, con la variación con signo y flecha (no solo color) frente al mes anterior. El ingreso recurrente es el número grande.

**Acciones sobre la cuenta (`api/v1/admin_users.py`)**

- `POST /admin/users/:id/force-password-reset {reason}`:
  - sube `token_version`, lo que cierra todas las sesiones y anula los refresh tokens;
  - reemplaza el hash de la contraseña por el de un secreto aleatorio que nadie conoce;
  - emite un token `reset_password` y envía el correo "Elige una contraseña nueva" (sin el motivo);
  - deja la fila `user.password.force_reset` con la versión antes y después, sin nada de la contraseña;
  - no aplica sobre uno mismo (`409`): la propia contraseña se cambia desde `/cuenta`.
- `POST /admin/users/:id/resend-verification`: el mismo correo y el mismo enlace que pide la cuenta desde `/cuenta`. Con el correo ya confirmado responde `409`. Un segundo envío dentro del minuto responde `429`; ese límite va aparte de los cupos de la propia cuenta, para no gastárselos. Deja la fila `user.verification.resend`.
- En `/admin/usuarios`, el detalle de la cuenta muestra "Reenviar el correo de confirmación" si no lo ha confirmado, y "Forzar el restablecimiento de la contraseña", que pide el motivo y marcar una casilla.


**Mesas de la cuenta (`api/v1/admin_sessions.py`, 2026-12-07)**

Nació de un caso de soporte: dos usuarios veían siempre "No apostar" y, para saber por qué, hubo que consultar la base a mano (abrían mesas nuevas solo con la carga inicial de 11 o 12 números y repetían la misma lista). Las dos rutas son de solo lectura y no dejan fila en la bitácora.

- `GET /admin/users/:id/sessions`: las 50 mesas más nuevas de la cuenta y el `total`. Cada una con su variante (aunque esté inactiva), estado, inicio, cierre, último número, cuántos números tiene y cuántos vinieron de la carga inicial, cuántas veces el motor recomendó y cuántas dijo "No apostar", el score máximo, y `repeated_initial_batch` si su carga inicial es la misma, número por número, que la de otra mesa de la cuenta (contado sobre todas sus mesas, no solo las 50). Los conteos salen de una sola consulta, con las subconsultas acotadas a las mesas de la cuenta.
- `GET /admin/sessions/:id`: el mismo resumen, el correo de la cuenta, los umbrales de la variante y cada número en orden con lo que respondió el motor después de él (decisión, mercado, score, banda y cómo cerró). Una recomendación cuyo giro ya no existe (`spin_id` null) no se pinta.
- En `/admin/usuarios`, la sección "Mesas" del detalle de la cuenta reemplaza el dato suelto con la cantidad de mesas; al tocar una se abre su lista de números. Es del admin: ahí "acierto" y "fallo" van tal cual.

**Tests**

- `tests/core/test_overview_periods.py` (10, sin base): ventanas, fronteras de Bogotá, meses cortos y bisiesto, enero, el primer instante del mes, y las cuentas de mes y de tasa.
- `tests/api/test_admin_overview.py` (12): el resumen solo para administradores; suscripciones por estado, recurrente (el bimestral cuenta la mitad), altas, cobros fallidos y cobrado, antes y después de un reembolso y de una cancelación; la comparación con el tramo anterior y la tasa; registros. Forzar el restablecimiento: sesiones y refresh cerrados, la contraseña anterior ya no entra, fila con motivo y sin él se rechaza, no sobre uno mismo, `403` y `404`; con el enlace se elige otra y se entra. Reenviar: correo, fila sin motivo, `429` al repetir, `409` con el correo confirmado y `403`.
- Playwright (`e2e/admin-panel.spec.ts`): el resumen y la navegación por las secciones; una cuenta que no es administradora no ve el admin; forzar el restablecimiento (la sesión se cierra, la contraseña anterior no entra y la nueva sí); reenviar el correo de confirmación.

**Lo que queda**

- El traslado de un precio nuevo a las suscripciones vigentes (§10 n.º 5), en su propia entrega. Con ella se cierra el paso 6. **Hecho** (§4.10).

### 4.10 Traslado de un precio nuevo a las suscripciones vigentes: cómo quedó construido (2026-10-14)

Paso 6, entrega 3 (rama `fase-4-paso-6c-traslado-de-precio`). Con ella está construido todo el paso 6. Cierra §10 n.º 5: hasta aquí el precio de una suscripción quedaba congelado para siempre (§3.7).

**Decisiones del usuario (2026-10-14)**

- **Alcance**: todas las suscripciones vigentes del plan (activas y en mora), en los dos modos de pago, cuyo precio congelado sea distinto del actual del plan. No a las canceladas.
- **Subida**: se cobra desde **30 días después de que a cada cliente le llegó su aviso**, no desde que se registró el traslado. Los avisos los envía el job por lotes, y la fecha se anota solo si el envío salió bien: un cliente al que no le llegó el correo sigue pagando el precio viejo. El plazo lo debe confirmar el abogado.
- **Bajada**: aplica al registrar el traslado, desde el próximo cobro o pago. El aviso es informativo.
- **Cupones**: uno que todavía descuenta sigue descontando, sobre el precio nuevo. Un porcentaje se calcula sobre el nuevo; un monto fijo queda igual.
- **Cancelar**: se puede mientras no se haya aplicado. Las suscripciones que faltaban conservan su precio, y quien ya había recibido el aviso recibe otro que dice que el precio no cambia. Mientras un plan tenga un traslado en curso, no se registra otro.

**Datos** (migración `e3b7d1f9a462`, solo DDL)

- `price_changes`: el traslado, con el plan, el precio nuevo, la moneda, el motivo, quién lo registró y, si se canceló, cuándo y por qué.
- `subscription_price_changes`: una fila por suscripción alcanzada, con el precio viejo y el nuevo, cuándo salió su aviso (`notice_sent_at`), desde cuándo corre (`effective_at`), cuándo se aplicó (`applied_at`), si se canceló (`canceled_at`) y cuándo salió el aviso de la cancelación. Un índice único parcial impide dos traslados abiertos en una misma suscripción. Se borra en cascada con la suscripción, es decir, con la cuenta.
- El precio que se cobra sigue siendo `subscriptions.price_cents`. Un traslado lo cambia cuando llega su fecha (`applied_at`).

**Cálculo** (`billing/price_change.py`, puro, `mypy` estricto): la dirección del cambio, la fecha desde la que corre (`effective_at`) y el precio que corre en un momento dado (`price_at`).

**Lógica** (`core/price_changes.py`)

- `create` y `cancel`: las acciones del admin, cada una con su fila en la bitácora (`plan.price.transfer` y `plan.price.transfer.cancel`) en la misma transacción.
- `apply_due` pone el precio nuevo en `subscriptions.price_cents` cuando llega su fecha. Lo llaman:
  - el job, al empezar cada corrida y antes de cobrar;
  - el pago manual del período siguiente (`start_payment`);
  - el reintento inmediato de un cobro en mora (`retry_now`).

  Así ningún cobro sale con un precio que ya no corre. No toca ningún pago.
- `send_notices`: lo corre `scripts/run_renewals.py` después de las renovaciones. Envía hasta 40 avisos por corrida, para no gastar el tope diario de correos (`EMAIL_DAILY_LIMIT`), uno por uno y anotando cada uno solo si el envío no falló.
  - Una subida de una suscripción cancelada espera: si la reanuda, se le avisa.
  - Una subida de una suscripción que ya no tiene período vigente sale del traslado sin correo.
- **Los avisos previos al cobro muestran el precio que correrá ese día**: el de 7 días antes del cobro automático y el de vencimiento del pago manual. El cobro mismo usa `price_cents`, ya al día.

**API**

- `GET /admin/plans/:id/price-transfer`: cuántas vigentes subirían y cuántas bajarían, y el traslado en curso con su avance (avisadas, esperando su aviso, aplicadas, canceladas).
- `POST /admin/plans/:id/price-transfer {reason}`: traslada el precio actual del plan. Responde `409` si no hay suscripciones con otro precio o si ya hay un traslado en curso.
- `GET /admin/price-changes` (paginado, filtro por plan) y `POST /admin/price-changes/:id/cancel {reason}`.
- `SubscriptionResponse.price_change`: el precio nuevo ya avisado y desde cuándo corre. `next_charge_cents` se calcula con el precio que correrá en la fecha del próximo cobro.

**Correos**: aviso de subida (de cuánto a cuánto, desde qué fecha, que el descuento sigue, y cómo cancelar la renovación o pasar a pago manual antes de esa fecha), aviso de bajada, y "el precio no cambia" al cancelar.

**Frontend**

- `/admin/planes`, debajo del formulario de cada plan: cuántas vigentes suben o bajan y qué pasa en cada caso, el botón para trasladar (con motivo y casilla de confirmación), y el traslado en curso con su avance y el botón para cancelarlo.
- `/cuenta` y el detalle de la suscripción en el admin muestran el precio nuevo ya avisado y desde cuándo corre.

**Tests**

- `tests/billing/test_price_change.py` (5, sin base).
- `tests/api/test_price_transfer.py` (20):
  - solo administradores;
  - alcance (las canceladas y las vencidas no entran), fila con motivo, y sin motivo se rechaza;
  - el aviso fija la fecha 30 días después;
  - un aviso que no sale no hace correr el plazo, ni con el tiempo;
  - el cobro antes de la fecha va con el precio viejo y el siguiente con el nuevo, con el cupón del 20 % descontando del nuevo; el aviso de 7 días ya muestra el monto nuevo;
  - el pago manual del período siguiente, antes y después de la fecha;
  - la cancelada que espera y recibe el aviso al reanudar, y la que vence y sale del traslado;
  - los lotes; la bajada que aplica ya y se cobra;
  - cancelar, antes y después del aviso; el historial; y que no se mueve ningún pago.
- Playwright (`e2e/price-transfer.spec.ts`): el administrador sube el precio de un plan, traslada el precio a la suscripción de una cuenta, el cliente sigue viendo su precio mientras no sale el aviso, cancela el traslado y lo ve en la bitácora.
- La migración se subió, se bajó con filas puestas y se volvió a subir en una base desechable; `alembic check` sin diferencias, y el índice parcial rechaza un segundo traslado abierto. El script del job se corrió en otra base desechable.

**Ajuste del 2026-10-15: un período, un precio**

Salió de un caso real en el VPS: una bajada a 99.000 y la vuelta a 100.000. La subida corría desde el 13 de noviembre, el período vencía el 14 y su primer intento de cobro era el 12. `/cuenta` decía "Precio nuevo 100.000, desde el 13 de noviembre" junto a "Próximo cobro 99.000, a partir del 12 de noviembre", y parecía un error. Además, cada intento tomaba el precio de su hora: si el del 12 fallaba, el reintento del 13 salía por 100.000, distinto de lo que había dicho el aviso de 7 días. Decidido por el usuario:

- **Los tres intentos del cobro automático de un período van con el precio que corre en el primero** (`schedule.first_charge_at`), el mismo que dice el aviso de 7 días. Una subida que empieza a correr entre un intento y otro no cambia el monto de los reintentos; una bajada sí los alcanza, porque solo favorece al cliente. Lo calcula `billing/price_change.charge_price` (puro); lo usan `core/renewals` en el aviso y en cada intento, y el presentador para "Próximo cobro".
- **La pantalla y el correo de una subida dicen desde qué cobro se paga el precio nuevo** en la renovación automática (`UpcomingPriceChange.first_charge_at`, de `billing/price_change.first_charge_with_new_price`): "desde el cobro del 12 de diciembre de 2026". En el pago manual sigue la fecha desde la que corre, que aplica a los pagos hechos desde entonces.
- Tests: `tests/billing/test_price_change.py` (el caso, la subida que corre antes del primer intento, la bajada entre intentos, el primer cobro con el precio nuevo) y, en `tests/api/test_price_transfer.py`, el período con el primer intento rechazado y los reintentos después de la fecha, y la bajada entre dos intentos.

**Lo que queda sin probar o sin hacer**

- El plazo de 30 días y el texto de los avisos los revisa el abogado (§3.11, "Para el abogado").
- El aviso de un traslado y el aviso de 7 días antes del cobro pueden llegar el mismo día si el traslado se registra a menos de una semana de un cobro. No es un problema de fechas (el precio nuevo no corre hasta 30 días después), pero el cliente recibe dos correos seguidos.
- El job programado en el VPS y el correo real: **probados el 2026-10-14** por el usuario, con un plan de prueba (una subida con su aviso, la cancelación del traslado y una bajada, con los avisos enviados por el job y correo real). Con esto el paso 6 quedó cerrado.
- El resumen no guarda historia: las fotos del momento no tienen contra qué compararse. Si hace falta, sería una tabla de cortes diarios escrita por un job, y eso no está decidido.

---

## 5. Mejoras de autenticación

### 5.1 Tokens de un solo uso

```sql
user_tokens (
  id, user_id,
  purpose,          -- 'verify_email' | 'reset_password' | 'change_email'
  token_hash,       -- SHA-256 del token; el token en claro solo viaja en el correo
  new_email,        -- solo con change_email
  expires_at, used_at, created_at
)
```

- El token es aleatorio (`secrets.token_urlsafe(32)`), se guarda **solo su hash** y se marca `used_at` al consumirse.
- Vigencia: verificación 48 h, restablecimiento 1 h, cambio de correo 24 h.
- Emitir un token nuevo de un propósito invalida los anteriores sin usar del mismo propósito y usuario.

### 5.2 Verificación de correo

- Al registrarse se envía el correo con el enlace `FRONTEND_BASE_URL/verificar-correo?token=…`.
- `POST /auth/verify-email {token}` → `email_verified = true` y `email_verified_at`.
- `POST /auth/resend-verification` con rate limit.
- **Requisito para pagar**: `POST /billing/subscriptions` rechaza con `403 email_not_verified`. El usuario puede iniciar sesión sin verificar (para ver planes, su cuenta y reenviar el correo).

### 5.3 Contraseña

- `POST /auth/forgot-password {email}` responde **siempre** igual (`202` con mensaje genérico), exista o no el correo, y tarda lo mismo: no revela qué correos están registrados (§3.6 del doc de arquitectura).
- `POST /auth/reset-password {token, new_password}`.
- `POST /auth/change-password {current_password, new_password}` con la sesión iniciada.
- **Revocación de sesiones**: `users.token_version` (entero) viaja en el JWT. Restablecer o cambiar la contraseña, o que un admin fuerce el restablecimiento, la incrementa; `get_current_user` y `/auth/refresh` rechazan tokens con versión vieja. Cierra todas las demás sesiones sin necesitar una tabla de refresh tokens.
- **Enlaces pendientes al cambiar la contraseña** (auditoría de seguridad del 2026-11-12): los tres caminos anulan el cambio de correo pendiente (`core/user_tokens.revoke_pending`), y cambiar la contraseña anula además el enlace de restablecimiento pendiente. Sin esto, quien conocía la contraseña podía pedir el cambio de correo a su dirección, guardar el enlace y confirmarlo después de que la víctima recuperara la cuenta, que es justo lo que le pide hacer el aviso del cambio.
- Política mínima de contraseña: 10 caracteres; se rechazan las contraseñas más comunes con una lista local (sin llamadas a servicios externos).
- Correo de aviso "tu contraseña cambió" tras cada cambio.

### 5.4 Cuenta

- `PATCH /auth/me` para el nombre visible.
- `POST /auth/change-email {new_email, password}` → correo de confirmación al correo nuevo; el cambio se aplica al confirmar. Aviso al correo anterior.
- `DELETE /auth/me {password}` → elimina la cuenta (derecho de supresión, §6.4). Si tiene suscripción activa, primero se cancela la renovación. Los registros de pagos se conservan anonimizados por obligación contable.
- Página `/cuenta`: perfil, seguridad, suscripción, método de pago, historial de pagos, documentos aceptados, eliminar cuenta.

### 5.5 Envío de correo

- `backend/app/core/email.py`: interfaz `EmailSender` con `send(to, subject, html, text)`.
  - `SmtpEmailSender` (producción), configurado con `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`, `SMTP_USE_TLS`.
  - `ConsoleEmailSender` (desarrollo): imprime el correo en el log.
  - `FakeEmailSender` (tests): guarda los correos en una lista para que el test lea el enlace.
  - `FileEmailSender` (tests de punta a punta, §13.3): escribe cada correo como un archivo JSON en `EMAIL_FILE_DIR`, de donde Playwright lee el enlace. El arranque de la API lo rechaza si hay llaves de producción de Wompi configuradas.
- Plantillas en `backend/app/emails/` (HTML + texto plano), en español, con el pie legal.
- El envío va en `BackgroundTasks`: un SMTP lento no demora la respuesta. Un fallo de envío se registra y no rompe el registro; el usuario puede reenviar.
- **Reintento ante fallos pasajeros** (2026-10-21, tras un timeout de Resend del 2026-10-19 reportado en GlitchTip): `SmtpEmailSender` reintenta dos veces, a los 2 y a los 5 segundos, si el servidor se desconecta, no contesta a tiempo o responde un 4xx. Un 5xx (credenciales, destinatario rechazado) no se reintenta. Un timeout esperando la respuesta al final del envío no dice si el servidor se quedó con el correo, así que el reintento puede hacer que llegue dos veces: se prefirió eso a que no llegue. Agotados los reintentos, el correo se pierde, salvo los que el job vuelve a intentar en la corrida siguiente: el aviso antes del cobro, el de vencimiento, el de un traslado de precio y el aviso legal. Los demás (recibos, bienvenida, cancelación) no se reenvían; la verificación y el restablecimiento los puede volver a pedir el usuario.
- El dominio remitente necesita SPF, DKIM y DMARC configurados, o los correos terminan en spam. Se documenta en `docs/DESPLIEGUE.md` cuando se elija el proveedor.

### 5.6 Rate limit

Se extiende a `register`, `forgot-password`, `resend-verification`, `reset-password` y `change-email`. El limitador actual es en memoria por proceso: sirve mientras la API corra con un solo worker. Si se pasa a varios workers o réplicas, se mueve a una tabla de Postgres (no se agrega Redis solo para esto). Queda anotado en el código.

### 5.7 Páginas nuevas del frontend

`/verificar-correo`, `/olvide-contrasena`, `/restablecer-contrasena`, `/cuenta`. El registro suma los consentimientos de §6.3.

### 5.7.1 Cómo quedó construido (2026-10-06)

Decisiones de implementación que este documento no fijaba, confirmadas por el usuario el 2026-10-06.

- **Confirmar un cambio de correo usa el mismo endpoint y la misma página** que verificar la cuenta: `POST /auth/verify-email` acepta tokens `verify_email` y `change_email`, y el enlace apunta a `/verificar-correo` en los dos casos. No hay un endpoint aparte.
- **Sin dominio, el correo no se envía**: `EMAIL_BACKEND` vale `console` por defecto y la API imprime el correo en su log. Las cuentas entran sin confirmar; el aviso "Confirma tu correo" no bloquea nada.
- **Política de contraseñas**: 10 caracteres mínimo, máximo 200, se rechazan las de una lista local (`backend/app/core/common_passwords.txt`), las de un solo carácter repetido, las escaleras (`abcdefghij`) y la que es igual al correo. Aplica a contraseñas nuevas; el login no la revisa, para no dejar fuera a las cuentas anteriores. La lista tiene unas 9.170 entradas: las de 10 caracteres o más de la lista pública de las 100.000 contraseñas más usadas (SecLists, licencia MIT; la fuente y la fecha están en el encabezado del archivo) más una lista propia en español. Se actualiza reemplazando el archivo, sin tocar código.
- **`forgot-password` responde igual y con el mismo código**, exista o no el correo, y el envío va en segundo plano. Queda una diferencia de tiempo de una escritura en la base (emitir el token) entre los dos casos y **se decidió no igualarla**: el registro ya revela si un correo tiene cuenta ("Ya existe una cuenta con ese correo"), así que igualar el tiempo aquí no protegería nada. Ocultar de verdad quién tiene cuenta pediría cambiar el registro, y eso es una decisión de producto que no se ha tomado.
- **Eliminar la cuenta** (`DELETE /auth/me {password}`, adelantado del paso 5 por decisión del usuario: la política de datos promete la supresión). Borra el usuario y, por `ON DELETE CASCADE`, sus mesas, números, apuestas, recomendaciones y tokens; envía un correo de aviso. El único administrador no puede eliminarse (`409`). **Falta para el paso 5**: cancelar la renovación antes de borrar y conservar los pagos anonimizados. `payment_events` y `subscriptions` hoy se borran en cascada con el usuario; ese `ON DELETE` hay que cambiarlo cuando esas tablas tengan datos.
- **Sesiones al desplegar**: un JWT sin el claim `ver` se lee como versión 0, que es con la que arrancan todas las cuentas. Desplegar el paso 1 no cierra la sesión de nadie.
- **`change-password` devuelve tokens nuevos** para que la sesión que hizo el cambio siga abierta; todas las demás se cierran. Una contraseña actual incorrecta responde `400`, no `401`: el cliente trata un `401` como sesión vencida.
- **Límites** (por ventana, en memoria): `register` 10 por hora y 20 por día por IP; `verify-email` 20 cada 15 min por IP; `resend-verification` 1 por minuto, 3 cada 15 min y 10 por día por usuario (el minuto de espera y el tope diario se agregaron el 2026-10-07: 3 cada 15 min eran 288 correos al día desde una sola cuenta, más que la cuota diaria del proveedor; el botón muestra la espera); `forgot-password` 10 cada 15 min por IP, y 3 cada 15 min y 10 por día por correo; `reset-password` 10 cada 15 min por IP; `change-password` 10 cada 15 min por usuario; `change-email` 5 por hora y 10 por día por usuario (los topes diarios de `forgot-password` y `change-email` son del 2026-10-07, por la misma razón que el del reenvío); `DELETE /auth/me` 10 cada 15 min por usuario.
- **Login**: además del límite por IP y correo (5 fallos en 5 min), 30 fallos en 15 min por IP sin importar el correo. El primero no frenaba probar pocas contraseñas contra muchos correos. Un login correcto no borra la cuenta de fallos de la IP.
- **Tope diario de correos** (`EMAIL_DAILY_LIMIT`, 300 por defecto, no estaba en §12): al llegar, la API deja de enviar hasta el día siguiente (UTC) y lo registra como error, que llega al monitoreo. Existe porque el registro envía un correo a cualquier dirección que se escriba: sin tope, la plataforma serviría para mandar correo a terceros y gastar la cuota del proveedor. Debe quedar por debajo del límite diario del plan de Resend. En memoria: un reinicio lo pone en cero.
- **Límite de intentos en la cotización con cupón**, para que no se puedan adivinar códigos: hecho en el paso 4 (§3.11).
- **Variable `RATE_LIMIT_ENABLED`** (no estaba en §12): apaga los límites por endpoint. Existe solo para los tests de punta a punta, donde todas las peticiones salen de la misma IP. Los límites de login no la miran.
- **De §5.4 queda para después**: `GET /auth/me/export` (paso 2, con el resto de derechos del titular de §6.4) y las secciones de `/cuenta` de suscripción, método de pago, historial de pagos y documentos aceptados. `/cuenta` trae hoy perfil, correo, contraseña y eliminar cuenta.
- **De §5.8 queda para el paso 5**: "cuenta sin verificar → no puede crear suscripción", porque `POST /billing/subscriptions` todavía no existe.
- **`FileEmailSender`** no rechaza todavía el arranque con llaves de producción de Wompi: esas variables llegan en el paso 5. Queda anotado en `core/email.py`.

### 5.8 Tests de aceptación

- Token de verificación usado dos veces → el segundo uso se rechaza.
- Token vencido → rechazado.
- `forgot-password` con correo inexistente → misma respuesta que con uno existente, y ningún correo enviado.
- Tras restablecer la contraseña, el refresh token anterior → `401`.
- En la base nunca aparece un token en claro.
- Cuenta sin verificar → no puede crear suscripción.

---

## 6. Términos, condiciones y políticas

### 6.1 Documentos

| Documento | Ruta pública | Notas |
|---|---|---|
| Términos y Condiciones | `/legal/terminos` | Contrato de uso y de suscripción. |
| Política de Tratamiento de Datos Personales | `/legal/privacidad` | Ley 1581 de 2012 y Decreto 1377 de 2013 (Colombia): finalidades, derechos del titular, canal de consultas y reclamos, responsable del tratamiento. |
| ~~Juego Responsable~~ | ~~`/legal/juego-responsable`~~ | **Descartado por el usuario el 2026-10-08**: no se construye. |
| ~~Cancelación y Reembolsos~~ | ~~`/legal/reembolsos`~~ | **Retirada el 2026-11-09 (paso 5.5 de la Fase 5)**: la cancelación, el retracto y la reversión de pagos están en los Términos y Condiciones del abogado. La dirección lleva a `/legal/terminos`. Ver §6.8. |
| Cookies y almacenamiento local | `/legal/cookies` | Hoy la sesión vive en `localStorage` y no hay analítica de terceros; el documento lo dice así. Si se agrega analítica, se actualiza. |
| Aviso sobre la naturaleza del servicio | dentro de T&C | Ver §6.5. |

### 6.2 Versionado

```sql
legal_documents (
  id, kind,                -- 'terms' | 'privacy' | 'refunds' | 'cookies'
  version,                 -- entero creciente por kind
  title, content_md,
  requires_acceptance,     -- terms y privacy: true
  published_at,            -- null = borrador
  created_by, created_at,
  UNIQUE (kind, version)
)

user_consents (
  id, user_id, legal_document_id,
  accepted_at, ip, user_agent
)
```

- El texto se edita desde `/admin/legal` como Markdown. Una versión publicada **no se edita**: se publica una nueva. Así cada aceptación apunta al texto exacto que el usuario vio.
- Las páginas públicas muestran la última versión publicada, con su fecha y versión.
- El Markdown se renderiza en el frontend sin permitir HTML crudo.

### 6.3 Aceptación

- **Registro**: casillas obligatorias para T&C y Tratamiento de Datos (con enlace a cada uno), declaración de **mayoría de edad (18+)** y, desde el paso 5.5, declaración de que **las apuestas implican riesgo de pérdida de dinero**. El backend rechaza el registro si faltan; guarda un `user_consent` por documento, `users.adult_confirmed_at` y `users.loss_risk_acknowledged_at`.
- **Onboarding scroll-to-accept** (§0 del doc de arquitectura): la primera vez que el usuario entra a la mesa, una pantalla explica qué hace y qué no hace la plataforma, y el botón de continuar se habilita al llegar al final.
- **Versión nueva** de un documento con `requires_acceptance`: el siguiente acceso a la mesa devuelve `403 consent_required` (§2.2) y el frontend muestra el documento para aceptarlo. No se bloquea el acceso a `/cuenta` ni a cancelar la suscripción.
- **Checkout**: además se muestran los términos de Wompi con su acceptance token (§3.4); esa aceptación la registra Wompi, no reemplaza la nuestra.

### 6.4 Derechos del titular de datos

- Consultar sus datos: la página `/cuenta` y un `GET /auth/me/export` que devuelve un JSON con su cuenta, mesas, giros, apuestas, consentimientos y pagos.
- Rectificar: edición de nombre y correo (§5.4).
- Suprimir: `DELETE /auth/me` (§5.4).
- Canal de reclamos: correo de contacto publicado en la política.

### 6.5 Contenido mínimo que deben cubrir los textos

El texto final lo redacta o revisa un abogado. Lo que el producto necesita que digan, en línea con la regla no predictiva:

- La plataforma ofrece **análisis estadístico y recomendaciones generadas por reglas** sobre resultados que el usuario registra. **No es una predicción** y no garantiza ningún resultado.
- El Signal Score es la fuerza del criterio interno, **no la probabilidad de acertar**.
- Cada giro es independiente; ninguna gestión de banca (plana, martingala, dos sectores) cambia la ventaja de la casa.
- Sebasanálisis **no es un operador de juegos de suerte y azar**: no recibe apuestas ni paga premios. El usuario juega por su cuenta en operadores autorizados.
- Servicio solo para mayores de edad.
- El usuario es responsable de los números que ingresa.
- Condiciones de la suscripción: renovación automática, cómo cancelarla, qué pasa con el período en curso.

### 6.6 Presencia en la interfaz

- Pie de página con enlaces a todos los documentos en **todas** las pantallas, incluidas login y registro.
- La línea fija de la tarjeta de recomendación (§2.10 del doc de arquitectura) se mantiene tal cual.

### 6.7 Cómo quedó construido (2026-10-08)

Decisiones de implementación que este documento no fijaba, confirmadas por el usuario el 2026-10-08.

- **No hay página de Juego Responsable.** El usuario la descartó: los documentos son cuatro (`terms`, `privacy`, `refunds`, `cookies`). El documento de arquitectura la exigía en §0 y quedó anotado allá.
- **Los textos publicados son borradores.** La versión 1 de los cuatro la inserta una migración de datos, ya publicada, porque el registro exige aceptar los términos y la política de datos: sin una versión publicada nadie podría crear una cuenta tras desplegar. Cada uno abre con un aviso de que es un borrador pendiente de abogado, y marca con `[PENDIENTE]` o `[PENDIENTE DE ABOGADO]` lo que falta: los datos del responsable y prestador (nombre, identificación, domicilio), el derecho de retracto y la política de reembolsos (Ley 1480), la transferencia internacional de datos, los plazos de conservación y el procedimiento de reclamos (Ley 1581), la limitación de responsabilidad y la jurisdicción. El texto del abogado se publica desde `/admin/legal` como versión 2 con "exigir aceptación", y eso se lo pide a todas las cuentas.
- **El texto de la versión 1 vive con la migración** (`backend/app/db/migrations/data/legal_v1/*.md`) y no se edita: un cambio de texto es una versión nueva.
- **Cuentas anteriores a este paso**: no se les crean consentimientos por migración, porque sería registrar una aceptación que no ocurrió. `adult_confirmed_at` queda en null y no tienen filas en `user_consents`; la próxima vez que entran a la mesa ven la pantalla de aceptación con los dos documentos y la casilla de mayoría de edad. Mientras tanto conservan el login, `/cuenta`, la exportación y eliminar la cuenta. Aplica también a los administradores, incluido el que crea el seed.
- **`core/access.py` nace aquí, con una sola regla.** §6.3 pide que una versión nueva responda `403 consent_required` "desde el control de acceso de §2.2", que es del paso 3. Para no escribir esa regla fuera de `core/access.py`, `has_access` y la dependencia `RequireAccess` se crearon en este paso con la regla n.º 2 de §2.2 y nada más: una cuenta al día con sus consentimientos usa la mesa como antes (motivo `open`). `RequireAccess` ya está en los seis routers de juego y el test que recorre todas las rutas de juego (§2.4) ya existe. **El paso 3 agrega las demás reglas dentro de `has_access`**, en el orden de §2.2, y reemplaza `open`. La firma es `has_access(db, user, now)`: recibe la sesión de base porque los consentimientos se consultan; `game` se suma en el paso 7.
- **El `403` lleva el motivo en `detail.code`** (`{"code": "consent_required", "message": …}`); `ApiError.code` lo expone en el frontend.
- **Qué significa "al día"**: una cuenta está al día con un documento si aceptó una versión igual o posterior a la última publicada con `requires_acceptance`. Por eso `requires_acceptance` se decide por versión: una versión nueva que no la exige (corregir una errata) no le pide nada a nadie. El registro pide la versión vigente de cada documento que alguna vez la exigió (hoy, términos y datos).
- **La aceptación apunta al texto que se vio.** El registro y `POST /legal/accept` reciben los ids de las versiones que la pantalla mostró. Si entre mostrar y aceptar se publicó otra versión, `POST /legal/accept` responde `409` y la pantalla trae la nueva. Un mismo documento no se acepta dos veces (restricción única por usuario y documento).
- **Registro**: `accepted_document_ids` y `adult_confirmed` en `POST /auth/register`. Si falta la mayoría de edad o alguno de los documentos exigidos, responde `422` con un mensaje propio, antes de mirar si el correo ya existe. Solo se guardan consentimientos de los documentos exigidos: un id de más en la petición se ignora.
- **IP y navegador**: la IP es la del cliente tras el proxy (§13.1); el user agent se recorta a 400 caracteres.
- **Un solo borrador por documento** en `/admin/legal`: con dos, el número de versión dependería de cuál se publique primero. No hay endpoint para borrar un borrador; se edita.
- **Auditoría**: al cerrar este paso, publicar un documento legal no escribía en `admin_audit_log` (§4.6) porque la tabla no existía. **Hecho en el paso 3** (2026-10-08): `POST /admin/legal-documents/:id/publish` deja su fila.
- **Onboarding**: `users.onboarding_completed_at` y `POST /auth/me/onboarding` (no estaban en §11). Es una pantalla informativa, no un consentimiento legal: se guarda en el servidor para que no reaparezca en cada dispositivo, la exige el frontend al entrar a la mesa y no participa en `has_access`. Su texto es fijo en el frontend (`components/AccessGate.tsx` desde el paso 3), no un documento versionado.
- **Compuerta del frontend** (`LegalGate`; `AccessGate` desde el paso 3): envuelve el menú principal, la mesa y el panel de admin (que lista juegos). Pregunta `GET /legal/pending` antes de montar la pantalla. Es presentación: quien decide es el servidor.
- **Markdown**: `react-markdown` 10.1.0, sin `rehype-raw` (y con `remark-gfm` desde el paso 5.5, §6.8). Las imágenes se descartan. `npm audit --omit=dev` quedó sin vulnerabilidades tras instalarla.
- **Rutas públicas en español, `kind` en inglés**: `/legal/terminos`, `/legal/privacidad`, `/legal/reembolsos`, `/legal/cookies` (`frontend/lib/legal.ts`). Las páginas se renderizan en el navegador, pidiendo `GET /legal/:kind`.
- **Endpoints que no estaban en §11**: `GET /legal/required` (público: lo que el registro pide aceptar), `GET /legal/consents` (lo que la cuenta aceptó, para `/cuenta`) y `POST /auth/me/onboarding`.
- **`GET /auth/me/export`**: cuenta, mesas con sus giros y apuestas, y consentimientos. `payments` va vacío hasta el paso 5. Límite: 10 cada 15 min por usuario. No exige `RequireAccess`.
- **Eliminar la cuenta** borra en cascada sus `user_consents`. Si el abogado pide conservar la constancia de la autorización después de la supresión, hay que cambiar ese `ON DELETE`.
- **Pie de página**: en el layout raíz, así que aparece en todas las pantallas. Las pantallas dejaron de ocupar el alto completo por su cuenta (`min-h-screen`) para que el pie quede a la vista en login y registro.
- **Aviso por correo de una versión nueva: construido en el paso 9 (2026-10-19)**, rama `fase-4-paso-9-lanzamiento`. Antes, publicar una versión que exige aceptación no enviaba correo: cada cuenta veía la pantalla de aceptación al volver a entrar, y una cuenta con renovación automática podía seguir pagando bajo términos que no había visto. Decidido por el usuario el 2026-10-19:
  - **A quién**: a las cuentas con un período pagado vigente (suscripción activa, en mora o cancelada con acceso), activas y con el correo confirmado. No a las de acceso manual sin suscripción ni a correos sin confirmar.
  - **Cuándo**: al publicar. La versión rige desde que se publica, como antes, y el correo sale en las corridas siguientes del job de renovaciones. Si el abogado pide antelación, se agrega aparte (una fecha de entrada en vigor por versión, con su migración y su regla en `has_access`).
  - **De qué**: de la última versión de cada documento que exige aceptación, si reemplaza a una versión anterior publicada (la versión 1 que sembró la migración no avisa). No se le escribe a quien ya la aceptó. Dos versiones publicadas antes del aviso dan un solo correo, de la última. Un solo correo por cuenta aunque cambien términos y datos a la vez.
  - **El correo** (`legal_update`) dice qué documento cambió, su versión y su fecha, enlaza a su página pública, explica que sin aceptarla no se puede usar la mesa y que `/cuenta` sigue disponible para ver o cancelar la suscripción; a quien se le renueva sola le dice que puede cancelar la renovación. No dice que el texto esté revisado por un abogado.
  - **Por tandas**, en `scripts/run_renewals.py`, dentro del mismo candado de Postgres: hasta 40 por corrida y, por día UTC, la mitad de `EMAIL_DAILY_LIMIT`, contada en la base (el contador de `CappedEmailSender` vive en memoria y no se comparte entre la API y el job).
  - **Idempotencia**: tabla `legal_notices` (migración `7d82b3f54867`, solo DDL), una fila por (cuenta, versión) con restricción única, escrita solo si el correo salió. Si el correo falla, se reintenta en la corrida siguiente. Queda la misma ventana que en los avisos de precio: si el proceso muere entre enviar y anotar, esa cuenta recibe el aviso otra vez.
  - La pantalla de aceptación no cambió: es la que deja la constancia. `/admin/legal` avisa al confirmar la publicación que saldrá el correo.
  - Código en `backend/app/core/legal_notices.py`; tests en `tests/api/test_legal_notices.py`.

### 6.8 Paso 5.5: textos legales, versión 2 (2026-11-09)

Decidido por el usuario el 2026-11-09, rama `fase-5-textos-legales`.

- **Tres documentos**: Términos y Condiciones, Política de Tratamiento de Datos Personales y Política de Cookies.
  - **Términos**: el texto del abogado, transcrito tal cual del PDF (`docs/reference/terminos-y-condiciones-abogado-v01.pdf`), incluidas sus erratas. Incluyen la cancelación, el retracto, la reversión de pagos y el juego responsable.
  - **Datos y cookies**: escritas a partir de lo que la plataforma guarda y usa hoy. Las dos tienen tablas.
  - **Política de reembolsos, retirada.** Lo que dice el abogado sobre la cancelación y los reembolsos está en los términos.
  - Ninguno de los tres documentos lo presenta la plataforma como revisado por un abogado: eso lo dice el usuario, no el código.
- **Un tipo retirado** (`RETIRED_LEGAL_KINDS` en `models/legal.py`, hoy solo `refunds`):
  - no tiene versión vigente: `GET /legal/refunds` responde 404, y no cuenta para el registro, la re-aceptación ni el aviso por correo;
  - el admin no crea ni publica versiones suyas (409);
  - su versión 1 se conserva, porque hay aceptaciones que apuntan a ella, y en `/cuenta` sale como versión anterior;
  - `/legal/reembolsos` lleva a `/legal/terminos` con una redirección permanente (`app/legal/[slug]/page.tsx`).

  `ACTIVE_LEGAL_KINDS` es la lista de los vigentes.
- **La versión 2 entra como borrador** (migración de datos `7b636895d186`; los textos, congelados en `migrations/data/legal_v2/`). El usuario la publica desde `/admin/legal` el día en que entra en vigencia: términos y datos con "exigir aceptación", y cookies sin ella. Publicarla le pide a todas las cuentas aceptarla otra vez y dispara el aviso por correo (§6.7). Si un administrador ya tenía un borrador de ese tipo, la migración no inserta el suyo. El downgrade borra solo sus propios borradores sin publicar.
- **La declaración del riesgo de pérdida** (`users.loss_risk_acknowledged_at`, migración `fbce7237bed1`, solo DDL). El texto de la casilla es la frase de la cláusula 84 de los términos: "Entiendo que las apuestas implican riesgo de pérdida de dinero." (`LOSS_RISK_TEXT`, `frontend/lib/legal.ts`).
  - El usuario decidió que, de las casillas de la cláusula 84, solo dos son obligatorias: la mayoría de edad y el riesgo de pérdida. Las demás quedan cubiertas por la aceptación de los términos.
  - Van al registrarse, no antes de cada compra: la compra exige una cuenta, y la cuenta ya las tiene.
  - Funciona como la mayoría de edad: obligatoria en `POST /auth/register` (`loss_risk_acknowledged`, 422 sin ella), pendiente en `GET /legal/pending` (`loss_risk_acknowledgment_required`) y aceptable en `POST /legal/accept`. Una cuenta anterior la tiene en null: no se le inventa, se le pide antes de usar la mesa (`consent_required`).
- **Pie de página**: un enlace a la Superintendencia de Industria y Comercio (`https://www.sic.gov.co`), que la Ley 1480 exige en el comercio electrónico (cláusula 75 de los términos).
- **Markdown**: se agrega `remark-gfm` 4.0.1, para las tablas de las políticas. Una tabla ancha se desplaza dentro de su caja, no la página.
- **La pantalla de pago** enlaza solo a los términos, "que incluyen la cancelación y los reembolsos".
- **Tests**:
  - La fixture de la sesión anota los borradores que dejó la migración y los quita, porque los tests publican sus propias versiones; `test_legal.py` comprueba lo que anotó y el contenido de los tres archivos.
  - Casos nuevos: el documento retirado, el registro sin la declaración, la cuenta anterior que la declara, y el admin que no publica un tipo retirado.
  - En Playwright: el pie sin reembolsos y con la SIC, la redirección, la casilla nueva del registro, y la versión nueva de los términos, publicada desde el borrador de la migración.
  - A confirmar con el abogado: si el aviso es obligatorio y si debe salir con antelación.
- **Tests de punta a punta**: el de re-aceptación corre en un proyecto aparte de Playwright (`*.serial.spec.ts`), al final: publicar una versión le pide re-aceptar a todas las cuentas de la base y en paralelo le cortaría la mesa a los demás tests. `start-api.mjs` fija las credenciales del administrador sembrado para esa base desechable.

---

## 7. Plataforma multijuego

### 7.1 Diagnóstico

El motor (`engine/`) y la configuración (`categories_json`) ya son genéricos: cualquier juego de resultados discretos con probabilidad fija se describe con `possible_outcomes` + `categories`. Lo que ata la plataforma a la ruleta está fuera del motor:

- La ruta del frontend (`/games/roulette/[sessionId]`) y la redirección en `dashboard/page.tsx`.
- Los componentes en `components/roulette/`.
- El seed, que solo conoce ruleta.
- El menú de juegos, que no tiene descripción, imagen ni orden.

### 7.2 Metadatos del juego

`games` suma:

| Campo | Uso |
|---|---|
| `slug` (único) | URL: `/juegos/ruleta`. |
| `module` | Familia de juego, que decide qué pantalla y qué motor se usan: `discrete_outcome` (ruleta, dados, y todo lo que se describa con `categories_json`) y `sports` (reservado, §8). |
| `description` | Texto del menú de juegos. |
| `icon` | Identificador del ícono o ruta de imagen. |
| `sort_order` | Orden en el menú. |
| `status` | `active` \| `hidden` \| `coming_soon` (se ve en el menú, no se puede abrir). |

`game_variants` suma `description` y `sort_order`.

### 7.3 Registro de módulos

- **Backend**: un registro `module → (router, validador de configuración)`. Hoy solo existe `discrete_outcome`, que agrupa los routers actuales. Crear un juego con un `module` sin registrar se rechaza en el admin.
- **Frontend**: un registro `module → componente de sesión`. La ruta pasa a `/juegos/[slug]/mesa/[sessionId]`; la página lee el `module` del juego y monta el componente que le corresponde. La ruta vieja `/games/roulette/[sessionId]` redirige a la nueva para no romper enlaces guardados.
- `components/roulette/*` pasa a `components/mesa/*` y deja de suponer ruleta. El teclado de resultados se arma desde `possible_outcomes`, con una pista opcional de presentación en `categories_json`:

```json
"display": {
  "outcome_tone_category": "color",
  "layout": "grid",
  "columns": 3
}
```

La pista es solo de presentación: el motor la ignora y el validador de configuración (`core/game_config_validation.py`, skill `categories-json-validator`) la acepta como opcional.

Resultado esperado: **un juego `discrete_outcome` nuevo se crea completo desde el admin, sin escribir código.**

> **Cambió el 2026-10-14 (decisión del usuario)**: el producto sale solo con la ruleta, y cada juego futuro tendrá su propio motor, escrito en código, como un módulo nuevo. El alta de juegos y de variantes del admin queda oculta, no borrada. El detalle está en §7.9.

### 7.4 Acceso por juego

- `plan_games` (§3.2) lista los juegos incluidos en un plan; sin filas, el plan incluye todos.
- `has_access(user, now, game)` lo verifica (§2.2).
- El menú de juegos muestra los no incluidos como "disponible en otro plan", con enlace a `/planes`.
- Esto es lo que permite vender, más adelante, un plan solo de apuestas deportivas o uno que lo combine con ruleta.

### 7.5 Prueba de genericidad

Una configuración de **dados** como fixture de test (no se publica ni se agrega al seed, porque el juego de dados sigue fuera de alcance): se crea por la API de admin, se abre una sesión, se cargan giros y se pide la recomendación. El test pasa sin tocar `engine/`. Si algún día falla, es que se coló lógica de ruleta fuera de los datos.

### 7.6 Tests de aceptación

- Juego creado desde el admin con un `module` registrado → aparece en el menú y se puede jugar.
- Juego con `module` no registrado → rechazado al crearlo.
- Juego no incluido en el plan del usuario → `403 game_not_in_plan`.
- `/games/roulette/:id` redirige a la ruta nueva.
- Fixture de dados de punta a punta (§7.5).

### 7.7 Entrega 1, backend y admin: cómo quedó construido (2026-10-14)

Paso 7, entrega 1 (rama `fase-4-paso-7a-multijuego-backend`). La entrega 2 (la mesa en `/juegos/[slug]/mesa/[sessionId]`, `components/mesa/*`, el menú de juegos, la redirección de la ruta vieja y el fixture de dados en Playwright) sigue pendiente.

**Decisiones del usuario (2026-10-14)**

- **Estado**: `games.active = true` pasa a `status = 'active'` y `false` a `'hidden'`.
- **Slug de la ruleta**: `ruleta`, con la URL en español (`/juegos/ruleta`). El slug no se edita después de creado, igual que el código de un plan.
- **`coming_soon`**: el cliente lo ve en el menú, pero no puede abrir mesa (`409`).
- **`hidden`**: no existe para el cliente (`404`). Un administrador lo ve y abre mesas para probarlo.
- **Mesas ya abiertas**: siguen funcionando aunque su juego pase a oculto o a "próximamente", igual que con una variante desactivada.
- **Bitácora del estado**: cambiar el estado de un juego pide motivo y deja fila (`game.status.update`). Crear un juego también la deja (`game.create`). Editar el nombre, la descripción, el ícono o el orden no la deja.
- **Ícono**: un identificador de un set fijo (`ruleta`, `dados`, `cartas`, `deportes`, `generico`) que dibuja el frontend. No hay subida de archivos.
- **Sesiones abiertas**: no se tocan. Una sesión llega a su juego por la variante, así que las de hoy ya son de ruleta.
- **`plan_games`**:
  - Un plan sin filas incluye todos los juegos, también los que se creen después.
  - El acceso manual (`full`, `invited`) y el administrador incluyen todos.
  - Agregar un juego a un plan siempre se puede.
  - **Quitar un juego a un plan con suscripciones vigentes se rechaza (`409`)**, por el mismo principio del precio congelado (§3.7). La salida es crear un plan nuevo y desactivar el viejo.
  - Pasar de "todos" a una lista que deje fuera un juego existente cuenta como quitarlo.
- **`/planes` dice qué juegos incluye un plan solo cuando el plan tiene una lista.** La respuesta pública ya lo trae; la pantalla es de la entrega 2.
- **Ninguna decisión de §10 ni de §8.3 toca este paso.** `sports` queda reservado: está en el enum y en el registro, sin implementación, y el admin rechaza crear un juego con él.

**Datos**: cinco migraciones, una por cambio lógico.

| Migración | Tipo | Qué hace |
|---|---|---|
| `a3c1e5f7b902` | DDL | Columnas nuevas de `games` y `game_variants`. Las que dependen de cada juego entran nullables. |
| `b6d2f4a8c013` | Backfill | `slug`, `module`, `icon` y `status` de cada juego. La ruleta reserva `ruleta`; los demás toman el slug de su `type`, con sufijo si chocan. |
| `c8e4a6b0d125` | DDL | Columnas obligatorias, slug único con CHECK de formato, CHECK de los enums. Retira `games.active`; el downgrade la recrea desde `status`. |
| `d0f6b8c2e237` | DDL | `plan_games`. No hay backfill: los dos planes de hoy quedan sin filas e incluyen todo. |
| `e2a8c0d4f349` | Backfill | Agrega `display` al `categories_json` de las variantes de ruleta. |

**Registro de módulos** (`backend/app/api/game_modules.py`)

- `module → (routers, validador de configuración)`. `discrete_outcome` agrupa los cinco routers de la mesa y usa `validate_game_config`; `sports` figura sin implementación.
- `main.py` monta los routers desde el registro.
- Un `assert` exige que el registro y el enum de `games.module` coincidan.
- Crear un juego con un módulo reservado o desconocido responde `422`.

**Acceso por juego (regla n.º 7 de §2.2)**

- `has_access(db, user, now, game=None)`: con un juego y una suscripción vigente, exige que el plan lo incluya; si no, `game_not_in_plan`. Los demás orígenes de acceso no miran el juego.
- `RequireAccess` sigue en los routers sin el juego. A su lado, **`RequireGameAccess`**, también a nivel de router en los cinco routers de la mesa, lee el `{session_id}` de la URL y vuelve a preguntar a `has_access` con el juego de esa mesa.
  - Va como dependencia y no dentro del endpoint porque así corre antes de validar el cuerpo: una mesa de un juego fuera del plan responde `403 game_not_in_plan` en todas sus rutas, también en los `POST`.
  - Un endpoint nuevo sobre una mesa no puede olvidarlo.
- Abrir una mesa (`POST /sessions`) pasa por la misma pregunta, después de mirar el estado del juego.
- `GET /auth/me` sigue decidiendo sin juego: una cuenta con suscripción tiene acceso aunque su plan no incluya todos los juegos.
- `core/access.current_subscriptions_of_plan` cuenta las suscripciones que dan acceso hoy con los mismos estados de la regla n.º 6. La usa el admin para el `409` de quitar un juego.

**Pista de presentación `display`** (`OutcomeDisplay` en `schemas/games.py`)

- `outcome_tone_category`: la categoría cuyos grupos dan el tono a cada resultado.
- `tones`: grupo → `red | black | green | neutral`.
- `layout`: `grid`.
- `columns`: opcional, de 1 a 12.

El motor la ignora. El validador rechaza una categoría o un grupo que no existe, y tonos sin categoría. Antes de este paso Pydantic descartaba en silencio una clave `display`; ahora se guarda. Las configuraciones de ruleta de `seed_data/` la traen.

**API**

| Endpoint | Qué cambia |
|---|---|
| `GET /games` | Es el menú de juegos: paginado, en el orden del menú, con las variantes activas y `access: {granted, reason}` por juego. El cliente ve `active` y `coming_soon`; el administrador ve también `hidden`. Desaparece `include_inactive`. |
| `GET /admin/games` | Nuevo. Paginado y con filtros por estado, módulo y texto (nombre o slug). Trae todas las variantes. |
| `POST /admin/games` | Pide `slug`, `module` y `reason`. Acepta `description`, `icon`, `sort_order` y `status` (por defecto `hidden`). |
| `PATCH /admin/games/:id` | Cambia nombre, descripción, ícono, orden y estado. El estado pide motivo. Un cambio que no cambia nada da `409`. |
| Variantes | Suman `description` y `sort_order`. La configuración se valida con el validador del módulo del juego. |
| `PUT /admin/plans/:id/games` | Nuevo: `{game_ids, reason}`. Una lista vacía significa todos los juegos. Deja fila `plan.games.update`. |
| `PlanResponse` | Suma `all_games` y `games` (sin los ocultos). |
| `AdminPlanResponse` | Suma `game_ids` (todos, también los ocultos). |

**Frontend del admin**

- `/admin/juegos`:
  - Lista paginada con filtro por estado y búsqueda.
  - Alta con nombre, tipo, slug, módulo, ícono, orden, descripción y motivo; el juego nace oculto.
  - Edición del juego, con el motivo cuando cambia el estado.
  - `VariantForm` suma descripción, orden y la pista del teclado.
  - `/admin/juegos` y `/admin/motor` ya no pasan por `AccessGate`: leen `/admin/games`, que no es un endpoint de juego.
- `/admin/planes`: debajo de cada plan, "Juegos incluidos" (todos, o una lista con motivo), y en la fila "todos los juegos" o cuántos.
- El dashboard lee el menú nuevo y, hasta la entrega 2, solo ofrece abrir mesa en los juegos activos que la cuenta puede jugar.

**Tests**

- `tests/api/test_multijuego.py`, 28 tests:
  - El fixture de dados (`tests/fixtures/dados_d6.json`) pasa el validador sin errores ni avisos, y funciona de punta a punta por la API sin tocar `engine/`. Es un dado de seis caras: el motor supone resultados equiprobables y las sumas de dos dados no lo son.
  - Módulo reservado o desconocido → `422`.
  - Slug inválido → `422`; slug repetido → `409`; el slug no se edita.
  - Juego nuevo oculto, con su fila en la bitácora.
  - El estado pide motivo y deja fila.
  - Menú y apertura de mesa según el estado, para cliente y administrador.
  - Mesa abierta de un juego que se oculta.
  - Paginación y filtros de `/admin/games`.
  - Cinco pistas mal formadas rechazadas; la pista es opcional; la ruleta sembrada la trae.
  - Plan sin juegos = todos, también los nuevos.
  - `403 game_not_in_plan` al abrir mesa, y el menú lo marca.
  - El acceso manual y el administrador incluyen todo.
  - **Recorrido de todas las rutas con `{session_id}`** con una mesa de un juego fuera del plan: `403 game_not_in_plan` en cada una (20 operaciones).
  - Juegos por plan: motivo, `409` al quitar con vigentes, de "todos" a lista; solo administradores; los planes públicos no nombran los juegos ocultos.
- Los tests que creaban juegos con `{name, type, active}` usan el helper `game_body` de `tests/api/conftest.py`.
- Playwright:
  - `e2e/admin-games.spec.ts`: crear un juego oculto y pasarlo a "próximamente" con motivo; elegir los juegos de un plan y verlo en la bitácora.
  - `admin-panel.spec.ts` ahora recorre también Juegos y Motor.
- Migraciones probadas en una base desechable:
  - Con tres juegos, uno de ellos con `type = 'ruleta'` para forzar el choque de slug.
  - Subida, CHECK del slug, bajada de las cinco con una fila en `plan_games` y `active` restaurado, vuelta a subir y `alembic check` sin diferencias.

**Lo que quedó para la entrega 2** (construida, §7.8): la ruta `/juegos/[slug]/mesa/[sessionId]` y la redirección de `/games/roulette/:id`, `components/mesa/*`, el teclado armado desde `possible_outcomes` con la pista `display` (hoy `lib/outcomes.ts` todavía busca la categoría `color`), el menú con "Próximamente" y "Disponible en otro plan", la pantalla de `game_not_in_plan`, los juegos incluidos en `/planes` y el fixture de dados en Playwright.

### 7.8 Entrega 2, la mesa y el menú: cómo quedó construido (2026-10-14)

Paso 7, entrega 2 (rama `fase-4-paso-7b-mesa-y-menu`). Con ella está construido todo el paso 7. Las decisiones son las de §7.7, que el usuario confirmó el 2026-10-14.

**Rutas**

| Ruta | Qué hace |
|---|---|
| `/juegos/[slug]/mesa/[sessionId]` | La mesa. `MesaScreen` pide la sesión, monta la pantalla del módulo de su juego y, si el slug de la URL no es el de su juego, lleva al correcto. Si el servidor responde `403 game_not_in_plan`, dice que el juego no está incluido en el plan, con "Ver planes". |
| `/juegos/[slug]` | La página del juego (`GamePage`): sus variantes y el formulario de mesa nueva, que antes estaban en el dashboard. Juego oculto o inexistente: "Este juego no está disponible". "Próximamente" (para un cliente): lo dice, sin mesa. Fuera del plan: "Este juego no está incluido en tu plan" con "Ver planes". |
| `/juegos` | "Mis herramientas" desde el 2026-12-26 (antes llevaba al inicio): los bots de la cuenta. |
| `/games/roulette/:id` | Redirección permanente (308) a `/juegos/ruleta/mesa/:id`, en `next.config.ts`. Todos los enlaces viejos son de ruleta, así que no consulta nada. |

**Registro de módulos del frontend** (`lib/game-modules.ts`): `module → pantalla de la mesa`. `discrete_outcome` la juega `components/mesa/DiscreteOutcomeSession.tsx` (la vista que antes era `RouletteSession`); `sports` no tiene pantalla.

**`components/roulette/*` pasó a `components/mesa/*`** y dejó de suponer ruleta:

- El teclado se arma desde `possible_outcomes`. El tono de cada resultado sale de la pista `display` (`lib/outcomes.toneOf`) y las columnas de `display.columns`; sin pista, todo va en neutro y la grilla se ajusta al ancho. Ya no se busca la categoría `color`.
- La tarjeta de una variante muestra su descripción (o "N resultados posibles") y, como fichas, los resultados que la pista pinta de verde: los ceros de la ruleta.
- El ejemplo de la carga inicial sale de los resultados de la variante, y el campo tiene su nombre accesible (la etiqueta también envuelve el botón de ayuda y lo perdía).
- La tarjeta de recomendación conserva sus dos líneas obligatorias en la ruta nueva; lo comprueban los Playwright de la ruleta y del dado.

**El inicio** (`/dashboard`; **cambió el 2026-12-24**, §8.5, "Correcciones del cliente": las mesas pasaron a `/juegos/<slug>`): las mesas abiertas y cerradas enlazan a `/juegos/<slug>/mesa/<id>`. La sección de mesa nueva pasó a ser **"Elige un juego"** (`components/GameMenu.tsx`), una tarjeta por juego con su ícono y su descripción:

- con acceso, "Jugar <juego>" lleva a su página;
- "Próximamente" se ve sin enlace (un administrador sí entra, para probarlo);
- fuera del plan: "Disponible en otro plan." con "Ver planes";
- oculto: solo le llega a un administrador, marcado "Oculto".

**Íconos** (`components/GameIcon.tsx`): SVG del set fijo (ruleta, dados, cartas, deportes, genérico).

**`/planes`**: un plan con lista de juegos dice "Incluye: …". Un plan que incluye todos no dice nada.

**Backend**

- `SessionResponse` suma `game_slug` y `game_module`, para armar la URL de cada mesa y elegir su pantalla.
- Los tres `Literal` del juego pasaron a `schemas/game_types.py`, para que la sesión los use sin una importación circular.
- Migración de datos `f4b0d2e6a571`: la descripción de la ruleta y de sus dos variantes, y el orden de las variantes (europea primero), donde estaban vacíos. El seed las pone al crear la ruleta, pero en el VPS la ruleta ya existía y el seed no corre al desplegar: sin esto, su tarjeta saldría sin descripción. No pisa lo que haya escrito un administrador.

**Tests**

- Backend: `test_multijuego.py` suma el de `game_slug` y `game_module` en la sesión y en la lista.
- Playwright, `e2e/multijuego.spec.ts`:
  - la ruta vieja redirige a la nueva, y un slug equivocado lleva al correcto;
  - un juego de dados creado por la API de admin con el fixture `dados_d6.json` aparece en el menú, abre mesa con carga inicial, el teclado tiene seis botones en seis columnas, se registra un giro, y la tarjeta muestra la recomendación con su línea fija;
  - un juego "próximamente" se ve sin enlace y su página no abre mesa;
  - una cuenta suscrita a un plan que solo incluye el dado: `/planes` dice qué incluye, en el menú la ruleta sale "Disponible en otro plan" y su página no ofrece mesa.
- Los Playwright de la mesa (`smoke.spec.ts` y el onboarding de `legal.spec.ts`) entran por el menú y esperan la ruta nueva.
- La migración se subió, se bajó y se volvió a subir en una base desechable, con un texto de administrador que no se pisa; `alembic check` sin diferencias.
- Se revisaron capturas del menú, la página del juego y la mesa del dado en escritorio y a 390 px, sin desplazamiento horizontal.

**Lo que queda señalado**

- El aviso fijo "La ruleta no tiene memoria…" (`components/Disclaimer.tsx`) seguía en el dashboard, aunque `CLAUDE.md` lo da por retirado de todas las pantallas. Se quitó en esta entrega (decisión del usuario del 2026-10-14) y el componente se borró. La misma frase también se quitó del pie del login y del registro (`AuthForm.tsx`) y de la descripción de la página (`app/layout.tsx`). Quedan las explicaciones de contexto que no son el aviso: la nota bajo las mesas cerradas, el onboarding y el resumen de una sesión cerrada.
- La skill `categories-json-validator` ponía de ejemplo de juego nuevo la suma de dos dados (2-12), que no son resultados equiprobables. Se corrigió: ahora exige resultados equiprobables y explica cómo describir dos dados (36 pares ordenados).
- Los textos de ayuda de la gestión de banca siguen dando ejemplos de ruleta ("dos docenas o dos columnas"), ahora marcados como tales.

### 7.9 Solo la ruleta por ahora; los juegos futuros, en código (2026-10-14)

**Decisión del usuario.** El producto sale solo con la ruleta. Cada juego que venga después tendrá su propio motor, escrito en código como el de la ruleta. Reemplaza el "resultado esperado" de §7.3: un juego nuevo ya no se crea desde el admin.

**Por qué.** Al revisar si el formulario de variantes servía para otros juegos salieron tres límites que la configuración sola no resuelve bien:

- **Resultados equiprobables.** El motor calcula la probabilidad de un grupo como resultados del grupo ÷ resultados posibles, así que cada resultado tiene que valer lo mismo y cada ronda ser independiente. Ningún validador lo puede comprobar.
  - Un dado de seis caras cabe. Dos dados caben solo como 36 pares, no como sumas 2-12.
  - Una carta de una baraja completa y rebarajada cabe. Baccarat y Dragon Tiger no: sus resultados no valen lo mismo, y haría falta un peso por resultado en el motor. Una baraja que se gasta sin rebarajar tampoco cabe.
- **Las progresiones están pensadas para los pagos de la ruleta.** La martingala recupera la serie con pago 1:1, y la de dos sectores con dos zonas que pagan 2:1. Con otros pagos la mesa muestra montos honestos (calcula con el pago real), pero la serie puede cerrar en pérdida aunque se acierte. Con un pago de 0,9:1, la martingala queda en −600 si se acierta en el escalón 4. Con dos zonas a 1,85:1, la de dos sectores queda en −300 si se acierta en el escalón 1.
- **El formulario no estaba listo para otro juego.**
  - El pago solo aceptaba múltiplos de 0,5.
  - Las combinaciones (dos docenas) no se podían crear.
  - Los ejemplos eran de ruleta.

**Qué se hizo** (rama `fase-4-solo-ruleta`):

- En `/admin/juegos` se ocultan "Nuevo juego" y "+ Variante", con el interruptor `ALTA_DE_JUEGOS` de `app/admin/juegos/page.tsx`. No se borran: una versión futura puede volver a encenderlo.
- **Eliminar un juego de prueba** (pedido del usuario, 2026-12-28): `DELETE /admin/games/{id}`, con motivo y fila en la bitácora (`game.delete`). Solo un juego oculto, que no sea del producto (la ruleta y deportes), que ningún plan incluya y sin mesas de clientes; las mesas que abrieron administradores se borran con él. En `/admin/juegos`, "Eliminar juego" sale solo en los ocultos.
- Siguen a la vista la edición de las variantes de la ruleta (umbrales de señal) y el estado, el orden, el ícono y la descripción del juego.
- La API de alta (`POST /admin/games` y `POST /admin/games/:id/variants`) se conserva. La usan los tests y el fixture de dados de Playwright.
- No se tocó nada más. La infraestructura del paso 7 es la base para un juego escrito en código: el menú, los slugs, `plan_games`, el acceso por juego y los registros de módulos del backend y del frontend. Se agrega como un módulo nuevo, con sus rutas, su motor y su pantalla, igual que está previsto para deportes (§8).
- El fixture de dados se queda como test: vigila que el motor de la ruleta siga sin lógica de ruleta fuera de los datos.
- **La martingala se deja como está** (decisión del usuario). Se sigue ofreciendo también cuando la recomendación es una sola docena o columna (2:1), con el monto calculado con el pago real, aunque el documento verificado dice que la martingala clásica aplica tal cual solo a pagos 1:1.

**Tests**: el Playwright del admin comprueba que "Crear juego" y "+ Variante" no aparecen, y que las variantes de la ruleta se siguen editando. El juego de prueba del test de estado se crea por la API.

**Paso 7 cerrado el 2026-10-14**: el usuario lo desplegó y lo probó en el VPS con la ruleta (menú, mesa en la ruta nueva, redirección de la ruta vieja, mesas ya abiertas, `/admin/juegos` y los juegos incluidos de los planes).

### 7.10 Guías de uso de un juego (2026-11-12)

Decidido por el usuario: dos videos de unos 18 minutos (el segundo continúa el primero) y un PDF que enseñan a usar la ruleta.

- **Dónde están**: los videos en YouTube, como *no listados*, incrustados desde `www.youtube-nocookie.com` (modo de privacidad mejorada); el PDF en Cloudinary. Los dos son terceros: van en las políticas de cookies y de datos, y cambiar de proveedor pide una versión nueva de las dos.
- **Catálogo**: en código, en `core/guides.py`, por el `type` del juego (no por `module`, que la ruleta comparte con los juegos discretos futuros). Solo viajan por `GET /games/{slug}/guides`, que pide acceso al juego, igual que abrir una mesa (fuera del plan, `403 game_not_in_plan`): los ids no quedan en el bundle público. `validate` revisa que cada id de YouTube y la URL de cada PDF (`https://res.cloudinary.com/`, o una ruta propia `/guias/….pdf`) tengan la forma esperada, y un test la corre sobre todo el catálogo.
- **Los PDF de deportes** (2026-12-31, decidido por el usuario): el manual y la guía rápida los sirve nuestro frontend, desde `frontend/public/guias`, sin un tercero. `node scripts/guide-pdf.mjs` los escribe ahí a partir de `docs/deportes/*.md`, y otro test comprueba que los archivos del catálogo existan. Salen en la ayuda de Deportes y en "Manuales", en "Ayuda y tutoriales", con las mismas condiciones de los videos: acceso al juego, y el juego abierto (el administrador los ve antes). El enlace directo al archivo no pide sesión: no hay nada privado en él, y `robots.txt` lo excluye. `GameGuidesResponse.pdfs` es una lista.
- **La ventana del inicio**: sale una sola vez, a la cuenta con acceso, con las guías del primer juego activo que puede jugar. Al cerrarla, con la X, con Esc, con "Ver después" o con el enlace a Guías, se anota `users.guides_seen_at` (`POST /auth/me/guides-seen`, idempotente). Queda en el servidor, así que no vuelve a salir en otro dispositivo, y la ven una vez también las cuentas que ya existían. Es un `<dialog>` nativo con `showModal()`.
- **El apartado "Guías"**: un botón pequeño, "Guías de uso", junto al título de la página del juego (`/juegos/<slug>`; debajo, si no cabe), que solo sale si el juego tiene guías, y la página `/juegos/<slug>/guias`, con los videos en orden y el PDF.
- **CSP**: `frame-src` suma `https://www.youtube-nocookie.com` (`lib/csp.ts`). El PDF es un enlace, una navegación, y no pide directiva.
- **Videotutoriales** (requerimientos del cliente, 16; 2026-12-26): en el inicio, debajo de los bots, una tarjeta por juego con videos, con cuántos son y su duración real (`GuideVideo.seconds`, la que dice YouTube); la misma sección va en "Ayuda y tutoriales". En `/deportes`, "Ayuda" lleva al video de cada función y al manual en PDF, que puede publicarse antes que los videos (2026-12-28). **Mientras un juego no tenga videos en el catálogo no sale nada suyo**: los de deportes los graba el cliente. Esas tarjetas no cargan YouTube; el reproductor, con la miniatura del video, está en la página de las guías, no empieza solo y lleva siempre "¿No carga? Reintentar" y "Pedir ayuda", porque el navegador no avisa si un marco de otro sitio falló. Un juego "próximamente" responde 404 a un cliente.
- **Tests**: `tests/api/test_guides.py` cubre el acceso, el 404 de un juego oculto, la lista vacía y la anotación única. Playwright corre con `GUIDES_ENABLED=false`, porque la ventana taparía el inicio de cada cuenta registrada por la interfaz; `e2e/guias.spec.ts` simula la respuesta de las guías y responde el marco de YouTube con una página vacía.

---

## 8. Base para apuestas deportivas

**No se construye en esta fase.** Esta sección deja claro por qué necesita su propio módulo, qué queda preparado y qué hay que decidir antes de diseñarlo.

### 8.1 Por qué no cabe en `discrete_outcome`

| Ruleta / dados | Apuestas deportivas |
|---|---|
| Probabilidades fijas y conocidas (salen de `categories_json`). | No hay probabilidad teórica: hay **cuotas** de las casas, que cambian en el tiempo e incluyen el margen del operador. |
| Eventos idénticos e independientes. | Cada partido es distinto; el contexto (equipos, lesiones, localía) importa. |
| El usuario registra el resultado de la mesa. | Calendario de eventos, mercados y resultados vienen de una **fuente de datos externa**. |
| Un giro se resuelve en segundos. | Un evento se resuelve horas o días después; puede suspenderse o anularse. |
| El motor compara frecuencia observada con probabilidad teórica. | El análisis tendría que comparar la probabilidad implícita en las cuotas (sin margen) con alguna estimación propia. Es otro motor, con otros supuestos. |

Forzarlo dentro de `categories_json` rompería la regla de que el motor es genérico sobre resultados discretos con probabilidad fija.

### 8.2 Qué queda preparado en esta fase

- `games.module = 'sports'` reservado en el enum y en los registros de módulos (§7.3), sin implementación.
- Espacios de nombres reservados: `/deportes` en el frontend, `/sports` en la API, `backend/app/engine/sports/` para su motor (también puro y testeable). **Reservados solo en este documento** (decidido el 2026-10-15, §8.4): no se crean carpetas ni rutas vacías. El módulo ya está reservado donde hace efecto: el enum de `games.module`, los registros `api/game_modules.py` y `lib/game-modules.ts`, y el admin, que rechaza crear un juego con él.
- Acceso por juego y por plan (§7.4), para venderlo como plan aparte o combinado.
- Las tablas de suscripción, planes y cupones no dependen del tipo de juego.

### 8.3 Preguntas abiertas antes de diseñarlo

1. **Fuente de datos**: qué proveedor de calendario, cuotas y resultados se usa, su costo mensual, sus límites de uso y sus condiciones de licencia (¿permite mostrar sus cuotas a clientes de pago?).
2. **Alcance inicial**: qué deportes, ligas y mercados (resultado final, más/menos goles, ambos marcan, hándicap…).
3. **Ingreso**: ¿todo automático desde el proveedor, o el usuario registra cuotas como hoy registra giros? La regla de "sin IA" se mantiene en cualquier caso.
4. **Qué significa una recomendación** en deportes y cómo se mide: el backtest de §2.10 tendría su equivalente con resultados históricos que el motor no haya visto.
5. **Lenguaje**: la regla no predictiva aplica igual. Hace falta extender la tabla de terminología de §0 con los términos propios de deportes antes de escribir copy.
6. **Marco regulatorio**: confirmar con abogado que ofrecer análisis deportivo por suscripción no requiere autorización de Coljuegos, y qué avisos exige.
7. **Gestión de banca**: si las progresiones actuales aplican, o se necesita otra (por ejemplo, stake fijo o proporcional), y con qué advertencias.

### 8.4 Cómo quedó decidido (2026-10-15)

Respuestas del usuario a §8.3, en el paso 8. **Deportes no se construye en esta fase.** Lo que sigue es lo que hay que respetar el día que se construya, como un módulo nuevo con su propio motor escrito en código (§7.9).

| # | Pregunta | Decisión |
|---|---|---|
| 1 | Fuente de datos | **Pendiente** (§10 n.º 13). Propuesta por defecto: no se elige proveedor hasta que se vaya a construir. El requisito es su confirmación por escrito de que la licencia permite el uso comercial en un producto de pago. Precio, límites de uso y condiciones se leen de sus términos vigentes, no de memoria. Sus cuotas sirven solo para el backtest interno y no se muestran al cliente, salvo que la licencia lo permita expresamente. |
| 2 | Alcance inicial | **Pequeño**: fútbol, un solo mercado (resultado final: local, empate o visitante) y pocas ligas. Las ligas concretas se eligen junto con el proveedor; la propuesta es la Liga BetPlay y una o dos ligas europeas. Más o menos goles, ambos marcan y hándicap quedan para después, y cada mercado nuevo se mide por separado. |
| 3 | Ingreso | **Mixto.** Calendario y resultados llegan automáticos desde el proveedor: un resultado mal escrito contaminaría la medición. La cuota la escribe el usuario, la de la casa donde apuesta, como hoy escribe los giros. Sin IA, sin OCR y sin lectura de pantallazos. |
| 4 | Qué es una recomendación y cómo se mide | El motor compara la probabilidad implícita en la cuota, sin el margen de la casa, con una estimación estadística propia hecha a partir de resultados anteriores. "Apostar: …" sale solo cuando la cuota que escribió el usuario paga más de lo que justifica esa estimación; si no, "No apostar este partido". Se mide con un backtest sobre temporadas que el modelo no vio: número de recomendaciones, resultado neto a la cuota tomada y caída máxima, contra la línea base del propio mercado (la cuota de cierre sin margen). **Deportes sale solo si ese backtest supera al mercado.** Si el resultado neto queda en el margen de la casa, que es lo esperable, no sale. El backtest necesita cuotas históricas, así que depende de la n.º 1. |
| 5 | Lenguaje | Los términos de deportes están en la tabla de §0 de `ARQUITECTURA_Y_ESTADISTICA.md`. **"Pronóstico" se permite en deportes** (decisión del usuario, tomada sabiendo que choca con la regla de lenguaje no predictivo). El alcance de esa excepción está abajo. |
| 6 | Marco regulatorio | **Pendiente del abogado** (§10 n.º 14). Propuesta por defecto: mientras no haya concepto escrito se supone que podría requerir autorización de Coljuegos o tener restricciones de publicidad, y deportes no sale sin ese concepto. |
| 7 | Gestión de banca | **Apuesta fija y proporcional** (un porcentaje fijo de la banca; **retiradas el 2026-12-26**: el capital y el monto son opcionales y no se sugiere ninguno, §8.5, "Ajustes finales del cliente"). En deportes no se ofrecen la martingala ni la de dos sectores: con una cuota distinta en cada partido la serie no tiene sentido y el riesgo de ruina crece. Tampoco el criterio de Kelly, que supone una ventaja que no se puede afirmar. Se conservan el límite de pérdida y el estado de parar de la ruleta, con la advertencia de que ninguna gestión cambia el margen de la casa. |

**Alcance de la excepción de "pronóstico"**

- Solo en el texto visible del módulo de deportes. En la ruleta sigue prohibida, igual que "predicción".
- Nunca acompañada de palabras de certeza: "pronóstico seguro", "pronóstico fijo" o "pronóstico garantizado" siguen prohibidos.
- Los nombres en código no cambian: `recommendation`, nunca `prediction` ni `forecast`. Es la lectura más conservadora de la decisión; si el usuario quiere otra, se cambia aquí y en `CLAUDE.md`.
- **Queda abierto para cuando se diseñe la tarjeta de deportes**: la línea fija de la tarjeta de la ruleta dice "No es una predicción". La de deportes se redacta entonces, y no puede llamar "pronóstico" a lo mismo que dice que no es una predicción.
- El abogado de la n.º 6 revisa también esta palabra, junto con los avisos.

**Lo que tiene que estar antes de empezar a construir deportes**

1. Proveedor elegido, con la licencia confirmada por escrito (n.º 1).
2. Concepto escrito del abogado (n.º 6).
3. El backtest fuera de muestra, y que supere al mercado (n.º 4). Es la condición para que salga, no para empezar: el backtest es lo primero que se construye.

**Qué no se hizo en el paso 8, a propósito**: no se crearon `backend/app/engine/sports/`, el prefijo `/sports` de la API ni la ruta `/deportes`. Una carpeta o una ruta vacía no reserva nada que el enum y los registros de módulos no reserven ya, y una pantalla que no hace nada sería una promesa en la interfaz.

### 8.5 Fase 6: lo decidido el 2026-11-24

El usuario abrió la Fase 6 (`HOJA_DE_RUTA.md` §5, "Fase 6"). Todo lo de §8.4 sigue vigente salvo lo que esta sección cambia: el alcance y los dos modos.

**Lo que cambia respecto de §8.4**

| Tema | §8.4 (2026-10-15) | Ahora (2026-11-24) |
|---|---|---|
| Modos | Uno: el usuario escribe la cuota de un partido | **Dos**. Primero el **partido elegido** (el de §8.4); después las **recomendaciones del día**, el mismo motor corrido sobre los partidos del día |
| Alcance | Fútbol, resultado final, pocas ligas | **Varios deportes**. Cada deporte lleva su propio modelo, su propio backtest y su propia condición de salida. El primero es el fútbol 1X2; los demás entran de a uno, y solo sale al cliente el que pase |
| Orden | Sin fecha | Por etapas: 0 documentos, 1 backtest, 2 partido elegido, 3 recomendaciones del día (`HOJA_DE_RUTA.md` §5) |

**Lo que no cambia**: el ingreso mixto (n.º 3), la medición contra la cuota de cierre (n.º 4), la apuesta fija y proporcional sin martingala, dos sectores ni Kelly (n.º 7; desde el 2026-12-26 el capital y el monto son opcionales y no se sugiere ninguno), los términos de §0 de `ARQUITECTURA_Y_ESTADISTICA.md` y la excepción acotada de "pronóstico". ~~Siguen pendientes el proveedor (§10 n.º 13) y el abogado (§10 n.º 14), que bloquean las etapas 2 y 3 pero no el backtest.~~ **Desde el 2026-12-03 (decisión del usuario) los mercados salen aunque su backtest no supere al mercado**, el proveedor se usa sin esperar su licencia por escrito y no se espera el concepto del abogado ("Respuesta del cliente", más abajo).

#### Qué significa "supera al mercado" (fijado antes de correr el backtest)

Se fija aquí, antes de ver un solo resultado, y **no se cambia después de verlos**. Si hiciera falta cambiarlo, el conjunto de prueba ya visto deja de servir y se espera a una temporada nueva.

1. **Partición por temporada, por deporte.** Las dos temporadas completas más recientes de cada liga son de **prueba**. Las dos anteriores son de **validación**, y todo lo previo es de entrenamiento. El modelo se ajusta caminando hacia adelante (walk-forward): cada partido se estima solo con lo ocurrido antes de su fecha.
2. **Parámetros solo con validación.** El decaimiento temporal, el umbral mínimo de la recomendación y el método para quitar el margen se eligen en validación. La prueba se corre **una sola vez**, con todo congelado.
3. **El mercado es la cuota de cierre sin margen.** El margen se quita con el método (proporcional o de Shin) que dé menor log-loss en validación. Es la línea base más fuerte de las dos, y la elección más conservadora.
4. **Condición primaria**: la log-loss media del modelo, menos la del mercado, en los partidos de prueba, con un intervalo bootstrap al 95 % (10.000 remuestreos por partido) que quede entero por debajo de 0.
5. **Condición secundaria**: el ROI de las recomendaciones a la cuota de cierre (una unidad por recomendación), con su intervalo bootstrap al 95 % entero por encima de 0, y **al menos 300 recomendaciones** en prueba. Con menos, el resultado es "no concluyente", que cuenta como no superar.
6. **Las dos condiciones**, por deporte, con todas sus ligas juntas. No se elige después la liga a la que mejor le fue: serían varias pruebas a la vez, y una pasaría por azar.
7. El informe trae además lo que no decide pero hay que ver: número de recomendaciones, ROI a la cuota de apertura si el conjunto la tiene, caída máxima, Brier y CLV.

La cuota de cierre es la más difícil de batir, y la del usuario será en general otra (la de su casa, a otra hora). Medir contra la de cierre es lo conservador.

**Fútbol, fijado por el usuario el 2026-11-24, antes de bajar un solo dato:**

- **Fuente**: los CSV de football-data.co.uk. Su aviso de responsabilidad y su `notes.txt` no dicen nada sobre el uso de los datos: ni lo permiten ni lo prohíben. **El usuario decidió usarlos solo para uso interno**: quedan fuera del repositorio (`backend/data/sports/`), no se redistribuyen y nada de ellos llega al cliente.
- **Mercado de cierre**: el **promedio del mercado al cierre**, columnas `AvgCH`, `AvgCD` y `AvgCA` (`notes.txt`: el sufijo "C" marca la cuota de cierre). Decisión del usuario: queda más cerca de lo que paga una casa típica que Pinnacle (`PSC*`), que era la opción más difícil de batir. El ROI de la condición secundaria se mide a esa cuota.
- **Cuota antes del cierre**: `AvgH`, `AvgD`, `AvgA`. Según `notes.txt` se toma el viernes por la tarde para los partidos del fin de semana y el martes para los de entre semana. Va en el informe como "apertura", sin decidir nada.
- Un partido sin las tres cuotas de cierre no se mide (cuenta como "sin cuota de cierre"), pero sí entra como historial del modelo.

**Resultado del fútbol (2026-11-24): no superado en validación; la prueba no se corrió.** Sobre cinco ligas (Inglaterra, España, Italia, Alemania y Francia), el mejor Dixon-Coles describe los resultados peor que el promedio de cierre: log-loss +0.023 por encima del mercado, con IC 95 % [+0.017, +0.029]. Y su ROI al cierre es −13.6 %, con IC 95 % [−19.1 %, −7.9 %]. El usuario decidió parar ahí sin correr la prueba. Las temporadas 2024/25 y 2025/26 quedan sin usar: solo sirven para medir un modelo nuevo **validado antes** en 2022/23 y 2023/24. **El fútbol no sale con este modelo.** Se sigue con el baloncesto.

**Baloncesto, fijado por el usuario el 2026-11-24, antes de mirar los datos completos:**

- **Mercado de cierre**: el **promedio de las casas al cierre** (las once del conjunto de Olivier Sports Data que tengan las dos cuotas del partido; Kalshi y Polymarket no entran), igual que en el fútbol. Es lo que hace `from-olivier-nba` por defecto. El ROI de la condición secundaria se mide a esa cuota.
- **Fuente**: sin decidir. El conjunto de Olivier Sports Data (licencia comercial explícita, muestra revisada) no se compra por ahora; el usuario busca primero una fuente gratuita.

#### Requerimientos del cliente y proveedor propuesto (2026-11-27)

El cliente mandó sus requerimientos (`docs/Bot_deportivo_requerimientos_final.docx`) y el equipo comercial los cotizó (`docs/Propuesta Proyecto Apuestas Deportivas.docx`). Los requerimientos piden cinco deportes y 28 mercados (6 de fútbol, 12 de baloncesto, de ellos 7 de jugadores de la NBA, 3 de tenis, 3 de tenis de mesa y 4 de voleibol), tres modalidades (mejor apuesta del día, analizar un partido, analizar mi apuesta), gestión de capital sin progresiones y un modo de simulación.

**Lo que el usuario le propuso al cliente el 2026-11-27** (pendiente de su respuesta):

- **Proveedor: api-sports.io.** Trae calendario, resultados, estadísticas por partido de fútbol (faltas, córners, tarjetas, árbitro) y cuotas previas de varias casas. Tiene API de fútbol, baloncesto, NBA y voleibol. Cobra **cada deporte por separado**, y su plan gratis (100 consultas al día por deporte, sin tarjeta) deja probar la cobertura antes de pagar.
- **Alcance: fútbol, baloncesto (con la NBA) y voleibol.** El tenis y el tenis de mesa quedan fuera: el tenis de api-sports está en beta y no tiene tenis de mesa, así que pedirían otro proveedor.
- Lo que se le dijo además: que cada deporte se activa solo si pasa su backtest (lo de arriba), que el fútbol 1X2 ya no pasó, y que la tarjeta mostraría la cuota mínima, porque las casas colombianas probablemente no están en el proveedor.

**Sin verificar** (su sitio rechaza la lectura automática; hay que revisarlo a mano):

- El precio por deporte. Fuentes de terceros dan de 19 a 39 USD al mes para API-Football (planes Pro, Ultra y Mega), y la cotización del equipo comercial, de 83 a 143. La conversión a pesos de esa cotización está mal (usa unos 930 COP por dólar, distinta en cada fila).
- La licencia: sus términos no dicen si permiten el uso comercial en un producto de pago ni mostrar sus cuotas. Sigue haciendo falta por escrito (§10 n.º 13).
- Si trae estadísticas del primer tiempo, y si conserva cuotas históricas (probablemente no: los históricos con cuota se compran aparte).

**Datos históricos por deporte** (pago único, precios de sus páginas públicas el 2026-11-27): fútbol, football-data.co.uk, gratis y ya en uso; NBA, BigDataBall, 170 USD por temporada de estadísticas de jugadores, y Olivier Sports Data para las cuotas (precio sin confirmar); voleibol, no se encontró un conjunto con cuotas a la venta.

**Alternativa evaluada y no propuesta**: Goalserve (Fandata Systems Limited, Chipre). Cubre los cinco deportes; paquete completo de 800 USD al mes o 4.000 USD al año en oferta, y el de tenis (incluye tenis de mesa) de 150 USD al mes. Sus términos no reembolsan, renuevan solos, dan el servicio "tal cual" y no traen licencia de datos. Queda como opción si algún día entran el tenis y el tenis de mesa.

**Diferencias entre los requerimientos o la cotización y las reglas vigentes, sin resolver** (se preguntan al usuario, no se deciden en silencio):

1. Tres modalidades contra los dos modos de esta sección. "Analizar un partido" y "Mejor apuesta del día" necesitan las cuotas del proveedor, así que dependen de la licencia (b).
2. La cotización ofrece un monto "según el nivel de confianza": choca con la apuesta fija y proporcional (§8.4 n.º 7).
3. La cotización ofrece un "modo DEMO con datos simulados" que pasa solo a datos reales: choca con el propio requerimiento de no presentar datos inventados.
4. La cotización habla de "predicciones" y de la "mejor apuesta del día con nivel de confianza": no cumple la regla de lenguaje (§0 de `ARQUITECTURA_Y_ESTADISTICA.md`).
5. Los 28 mercados contra el arranque con un solo mercado por deporte, cada uno medido aparte (§8.4 n.º 2).

#### Respuesta del cliente (2026-12-02) y lo decidido el 2026-12-03

El cliente respondió la propuesta del 30 de noviembre con una contrapropuesta (`docs/Propuesta_deportivas_y_afiliados_actualizada.pdf`). La versión del 30 de noviembre que él cita (USD 60 a 570 al mes; la "página 5" que recomienda fútbol, baloncesto y voleibol) no está en `docs/`: la que hay es la del 27 de noviembre.

**Lo que pide:**

- **Orden.** Contrata los dos desarrollos desde el inicio, con el deportivo primero. Afiliados se entrega después, con fecha propia, y su estructura técnica queda preparada desde el comienzo. Pide confirmar la fecha más próxima del deportivo, que él tiene prevista para el 15 de enero de 2027.
- **Tres modos**: mejor apuesta del día (general o por deporte), analizar un partido y analizar mi apuesta (mercado, línea y cuota). Los tres deben poder responder que no hay información suficiente o que no hay valor estadístico.
- **Funciones por detallar**: faltas y faltas del primer tiempo, y puntos, rebotes y asistencias por jugador.
- **Deportes: fútbol, baloncesto y tenis.** El voleibol queda como alternativa si el tenis resulta inviable. Pide comparar cuatro proveedores de tenis: Tennis API (SportsAPI365), TennisAPI.dev, Sportradar y API Tennis.
- **Mercados por deporte.** Fútbol: faltas, tarjetas, córners y goles, del partido y del primer tiempo, con estadísticas del árbitro. Baloncesto: totales y las estadísticas de cada jugador. Tenis: ganador del partido, ganador de set, total de juegos y hándicaps.
- **Calidad**: backtests verificables antes de la entrega, con rendimiento, ROI y registro de pérdidas y ganancias, sin presentar resultados simulados como reales. Costo mensual exacto de las API, los históricos y los servidores. Cómo se evalúa una cuota cuando su casa no está en la API: es la cuota mínima de "Las recomendaciones del día y la licencia del proveedor".
- **Comercial**: 9.000.000 COP en lugar de 10.000.000, pagados así: 2M antes del 25 de diciembre, 3M al entregar el deportivo y 4M un mes después. Pide confirmar si el valor incluye impuestos y la integración con las membresías.

**Decisiones del usuario (2026-12-03):**

1. **Qué se entrega el 15 de enero de 2027.** La plataforma deportiva completa en lo funcional: los tres modos, gestión de capital, estadísticas, admin, la integración con el proveedor y con los planes. Además, los informes de backtest de cada mercado.
   - **Sale sí o sí** (el usuario, el mismo día). Los mercados se encienden aunque su backtest no supere al mercado.
   - El backtest y su criterio siguen corriendo y se informan tal cual: el informe dice si el mercado pasó o no, y uno que no pasó nunca se presenta como validado.
   - En los tres modos, el motor sigue respondiendo "No apostar" cuando ninguna opción llega a su umbral.
   - **Cuota máxima y cómo se elige la opción** (decidido por el usuario el 2026-12-14; cambiado el 2026-12-24, "Ajustes finales del cliente" más abajo): la cuota máxima del mercado, 2,50 por defecto (`DEFAULT_MAX_ODDS`), editable por mercado y por liga en `/admin/deportes`, vale **solo en la recomendación del día** y no se le muestra al cliente. Entre las opciones que llegan a su umbral se elige primero por nivel y después la que más separa la estimación de la probabilidad de la cuota, y no la de mayor `edge`. Detalle y medición en §2.11 de `ARQUITECTURA_Y_ESTADISTICA.md`, fila de `evaluate.py`.
   - **Partidos en vivo** (decidido por el usuario el 2026-12-14): goles de fútbol en cualquier minuto hasta el 75, en "Analizar un partido" y "Analizar mi apuesta"; la recomendación del día sigue siendo de antes del partido. Vive en `core/sports_live.py`. Se consulta al proveedor solo mientras alguien mira un partido en juego, como mucho cada 30 segundos y para todos a la vez. La recomendación se retira con un gol, con las apuestas suspendidas o con una lectura de más de 90 segundos. Cada una se guarda (`mode='live'`, una vez por opción y marcador) y se liquida como las demás. Una apuesta simulada en vivo se registra solo con esa recomendación y el mismo marcador. Nunca se presenta como validado: no está medido contra las cuotas en vivo.
   - Esto retira la condición de salida de §8.4 y de esta sección.
2. **Proveedor y abogado** (el usuario, el mismo día). El proveedor se usa sin esperar su licencia por escrito, y el concepto del abogado se descarta. Cierra §10 n.º 13 y 14. Siguen las reglas de lenguaje de §0 de `ARQUITECTURA_Y_ESTADISTICA.md`, que no dependían del abogado.
3. **Los mercados sin cuotas históricas se miden con otro criterio**, el de la subsección siguiente.
4. **Se revisaron los proveedores de tenis** (subsección "Proveedores de tenis").

#### Mercados sin cuotas históricas: el criterio alterno (fijado el 2026-12-03, antes de correr nada)

Aplica a los mercados del catálogo del cliente que no tienen un conjunto histórico con cuotas que cumpla "Datos para el backtest":

- en el fútbol, faltas, tarjetas y córners, y las líneas de goles sin cuota histórica (football-data solo trae la de 2,5 del partido);
- en el baloncesto, los siete mercados de jugadores y los que no traiga el conjunto de cuotas que se compre;
- en el tenis, el total y el hándicap de juegos si no aparece su historial;
- el voleibol entero.

Un mercado con ese conjunto histórico sigue el criterio de "Qué significa supera al mercado", no este.

Se fija aquí, antes de ver un solo resultado, y no se cambia después de verlos. Tiene dos tramos, y un mercado tiene que pasar los dos para que su informe diga que pasó. **Desde la decisión n.º 1 el veredicto no enciende ni apaga el mercado**, que sale igual: decide lo que dice su informe. Donde abajo dice "enciende" o "queda apagado", léase "pasa" o "no pasa".

**Tramo A: histórico, sin cuotas.** Es la puerta de entrada al piloto.

1. **Partición y ajuste**: la misma partición por temporada y el mismo ajuste walk-forward de los n.º 1 y 2 de arriba.
2. **Línea base**: el mismo mercado estimado solo con el promedio de la liga hasta la fecha del partido, con la misma distribución que el modelo. En los mercados de jugadores, la línea base es el promedio del propio jugador en la temporada hasta esa fecha. El modelo tiene que aportar algo más que un promedio.
3. **Condición**: la log-loss media del modelo menos la de la línea base, en los partidos de prueba, con un intervalo bootstrap (10.000 remuestreos por partido) entero por debajo de 0. Hacen falta al menos 1.000 partidos en prueba.
4. **Pasar el tramo A no enciende el mercado.** Sin cuotas no hay ROI ni comparación con el mercado: solo deja entrar al tramo B.

**Tramo B: piloto hacia adelante, con cuotas reales.**

5. **Requisito**: el proveedor contratado tiene que traer las cuotas de ese mercado. Si no las trae, el mercado no se puede pilotar y queda apagado.
6. **Todo congelado al empezar.** Modelo y parámetros quedan fijos desde el inicio del piloto. El umbral es `min_edge` = 0,05 sobre la cuota con margen: se fija aquí porque, sin cuotas históricas, no hay una validación donde elegirlo.
7. **Captura de las cuotas**: se toman del proveedor y se guardan con su hora. La que cuenta es la última captura antes del inicio del evento, que hace de cuota de cierre. El margen se quita con el método proporcional, fijo aquí.
8. **El piloto son las recomendaciones que ya ven los clientes**, porque el mercado sale igual (decisión n.º 1). Se liquidan como cualquier otra, y para esta medición se toma la cuota capturada, no la que anotó cada usuario.
9. **Condiciones**: las dos de arriba, contra la cuota capturada.
   - Primaria: la log-loss del modelo menos la del mercado sin margen, sobre todos los eventos del piloto, con el intervalo entero por debajo de 0.
   - Secundaria: el ROI de las recomendaciones a la cuota capturada, una unidad por recomendación, con el intervalo entero por encima de 0 y al menos 300 recomendaciones.
10. **Una sola evaluación**, cuando el mercado llega a 300 recomendaciones. Mirar antes y parar cuando conviene inflaría los falsos positivos. Si no pasa, o no es concluyente, el mercado queda apagado, y un piloto nuevo pide un modelo nuevo que pase antes el tramo A.

**Comparaciones múltiples**, para los dos tramos. Los intervalos se calculan al nivel 1 − 0,05/k, donde k es el número de mercados de ese deporte en el catálogo del cliente:

| Deporte | k | Nivel |
|---|---|---|
| Fútbol | 6 (11 desde el 2026-12-24; 20 y después 30 desde el 2026-12-26) | 99,17 % (99,55 %; 99,75 %; 99,83 %) |
| Baloncesto | 12 (29 desde el 2026-12-26) | 99,58 % (99,83 %) |
| Tenis | 3 (4 desde el 2026-12-26) | 98,33 % (98,75 %) |
| Tenis de mesa | 3 | 98,33 % |
| Voleibol | 4 | 98,75 % |

Con una veintena de mercados probados al 95 %, alguno pasaría por azar. La misma corrección se aplica desde hoy a los mercados del catálogo que sí tienen cuotas históricas y que todavía no se han corrido. El 1X2 del fútbol, ya corrido, no cambia.

**Lo que implica:**

- **Ningún mercado de este grupo puede tener un veredicto el 15 de enero de 2027.** Sale igual, pero su informe dirá "sin medir" hasta que el piloto llegue a 300 recomendaciones, y eso lleva meses.
- **Lo más probable es que la mayoría no pase.** Con 300 recomendaciones y esos niveles, el ROI tiene que ser alto para que su intervalo quede entero por encima de 0. Es una salida válida, como la del fútbol 1X2.

**Mercados de jugadores de la NBA** (2026-12-11): una fila por jugador y partido, pero el intervalo se calcula **por partido** (la media de las filas de cada partido; los 10.000 remuestreos y el mínimo de 1.000 son de partidos): las filas de un mismo partido no son independientes, y contarlas una a una estrecharía el intervalo. La línea de cada fila es la mediana del jugador en la temporada hasta la fecha, al medio punto, y solo entran los jugadores que jugaron (el que no juega es devolución). Resultados en `HOJA_DE_RUTA.md` §5, "Fase 6": pasan el tramo A las asistencias y rebotes + asistencias; los otros cinco no.

**Ganador (1X2), doble oportunidad, ambos marcan y empate no válido** (fijado el 2026-12-24, antes de correr nada):

- **Modelo**: el mismo Dixon-Coles de los goles, con los mismos parámetros (`xi` 0,002; ventana de 1.095 días; 6 partidos por equipo). No se ajusta nada para estos mercados.
- **Ganador (1X2)**: tiene cuotas históricas y ya se midió con el criterio de "Qué significa supera al mercado", con estos mismos parámetros. **No superó al mercado** en validación, y la prueba no se corre. Su informe es ese resultado.
- **Doble oportunidad, ambos marcan y empate no válido**: football-data no trae sus cuotas, así que les toca el tramo A. Prueba: 2024/25 y 2025/26 de las cinco ligas, con ajuste semanal.
- **Línea base**: la frecuencia de cada resultado en la liga en los dos años anteriores, con Laplace (+1 por opción), como en el ganador del baloncesto.
- **Doble oportunidad**: en cada partido ganan dos de sus tres opciones, así que cada opción se mide como un sí o no. Un partido cuenta una vez, con la media de las tres, y se remuestrean partidos.
- **Empate no válido**: el empate es una salida más (la devolución), como en una línea entera. Su medida coincide entonces con la de los tres resultados.
- **k = 11** para el fútbol desde hoy: los 6 mercados de antes más los 5 que el cliente pidió el 2026-12-22 (estos cuatro y el hándicap asiático). Nivel, 99,55 %. Los informes del 2026-12-09 se quedan con k = 6, el que tenían al correrse.
- **Lo que esta prueba gasta**: doble oportunidad y empate no válido salen de la misma estimación del 1X2, así que 2024/25 y 2025/26 dejan de estar sin usar para un modelo nuevo de resultado.

Resultados, corridos una sola vez el 2026-12-24 (3.431 partidos; negativo = el modelo describe mejor que el promedio de la liga):

| Mercado | Diferencia de log-loss | Intervalo (99,55 %) | Tramo A |
|---|---|---|---|
| Doble oportunidad | −0,0465 | [−0,0567, −0,0363] | Pasa |
| Ambos marcan | +0,0039 | [−0,0049, +0,0125] | No pasa |
| Empate no válido | −0,0860 | [−0,1045, −0,0674] | Pasa |

Los dos que pasan le ganan al promedio de la liga, que no distingue a un equipo de otro: **no dice nada frente a las casas**, y salen de la misma estimación que en el 1X2 describió peor que el mercado. Los tres quedan "sin medir" contra cuotas y ninguno se presenta como validado. El 1X2 queda como "no supera al mercado": +0,0231 de log-loss y ROI de −13,6 % en la validación, sin la cuota máxima.

Lo que se vio al revisarlos (2026-12-24). Es descriptivo: no cambia ningún parámetro ni ningún veredicto.

- **El 1X2 con el umbral (0,05) y el tope (2,50) del producto**: 688 recomendaciones en la validación, ROI de −4,8 % [−12,0 %, +2,5 %]. El tope se decidió después de ver esa validación, así que no es una mejora medida.
- **La doble oportunidad y el empate no válido hacen que el motor hable más con la misma información.** El tope de cuota va por opción: un visitante a 4,00 queda fuera en el 1X2, pero la misma desviación del modelo entra como "empate o visitante" o como empate no válido, a menor cuota. Con cuotas de esos dos mercados **derivadas** del 1X2 de cierre (orientativo, no es un backtest), de 688 recomendaciones se pasa a 1.531, y el ROI es de −8,2 % [−13,0 %, −3,4 %]. Con una sola recomendación por día, −8,2 % [−18,6 %, +2,7 %].
- **Ambos marcan se inclina de más hacia el "no".** El modelo da al "sí" 52,0 % de media y salió 54,6 %. En los 506 partidos en que estima el "no" en 58 % o más, su media es 62,4 % y salió 50,6 %. Corregirlo pide datos que no se hayan mirado.

#### Proveedores de tenis (revisados el 2026-12-03)

Leídos de sus propias páginas el 2026-12-03. Ninguno se ha contratado ni se ha probado.

| Proveedor | Precio | Cuotas | Licencia | Notas |
|---|---|---|---|---|
| **TennisAPI.dev** (Cito API, citoapi.com) | Pro 59 USD/mes (472 al año); Scale 100; Business (CSV con todo el archivo) 299 | Previas y en vivo desde el plan Pro. Casas: Pinnacle, Unibet, BetRivers, Bovada, FanDuel, Polymarket y Kalshi. **Historial de cuotas de apertura a cierre** por partido ("for backtesting") | La más explícita. Permite el uso comercial y mostrar los datos en el producto propio. Prohíbe el uso por casas de apuestas, pero permite "tools for individual bettors (such as statistics, models, and odds comparison)". Prohíbe la redistribución. Ley de Illinois | ATP, WTA, Challenger e ITF; archivo desde 1968; Elo por superficie; marcador por set; SLA del 99,5 % (Pro). **Pero** dice que no es "an official or rights-cleared feed": compila fuentes públicas, sin garantía de no infracción. Eso no cumple el requisito del cliente de proveedores autorizados o fuentes oficiales (§15 de sus requerimientos). Desde qué año hay cuotas: sin confirmar |
| **Sportradar** | A cotizar; tiene acceso de prueba | Producto aparte (Odds Comparison); no revisado | Términos no públicos | **La única fuente oficial**, y solo para la ATP según su FAQ. ITF solo hasta 2024. Cumple el §15 del cliente; el precio decide |
| **API Tennis** (api-tennis.com) | 40, 60, 80 y 120 USD/mes; 14 días de prueba | Previas (bwin, bet365, Betsson, 1xbet…). En vivo solo desde 80 USD. Historial de cuotas: no lo dice | Los términos no dicen nada sobre el uso comercial ni sobre mostrar los datos. Datos "as is", sin reembolso. No dice qué empresa lo opera | Punto por punto, estadísticas de saque, rankings |
| **Tennis API / SportsAPI365** | Contradictorio: 10 y 39 USD/mes en una página, otros planes en RapidAPI | Pinnacle y Marathonbet, con un archivo histórico | **No tiene términos publicados** | Dos sitios que no coinciden en precios ni en casas. Sin licencia escrita no cumple el §10 n.º 13 |
| tennis-data.co.uk (históricos gratis) | Gratis | Se esperaba resultados con cuotas | Sin verificar | **Bloquea la lectura automática (403)**: hay que revisarlo a mano, como api-sports |

**Lectura:**

- **El tenis es más viable que el voleibol.** Del voleibol no se encontró ningún conjunto con cuotas. Del tenis hay al menos un proveedor con historial de cuotas, así que el ganador del partido se puede medir con el criterio de arriba y el Elo ya construido.
- **Decidido por el usuario el 2026-12-10: TennisAPI.dev (Cito), plan Pro** (59 USD al mes o 472 al año; el Starter no trae cuotas). Que no sea fuente oficial no importa (decisión del usuario): la plataforma nunca presenta sus datos como oficiales. Comprado el mismo día, **mensual**: 250.000 créditos al mes, pero solo 2.500 para los partidos de hace más de 90 días. **Por eso el tenis sale sin backtest** (decidido por el usuario el 2026-12-10, con la decisión n.º 1 de arriba): el criterio fijado pide dos temporadas de prueba y el historial de las dos anteriores, decenas de miles de partidos, y el plan anual, que no tiene ese límite, no se compra por ahora. Los cuatro mercados tienen una versión 1 sin medir (Markov por punto, con los parámetros por defecto), y su informe dice "sin medir". Confirmado además el 2026-12-10: al terminar un partido, Cito pone al ganador como jugador 1. **Verificado con la llave el 2026-12-10**: marcador por set con tie-break, superficie y a cuántos sets; el retiro como `status` `RETIREMENT`, con "RET" en el marcador; en `sets` vienen los sets terminados y, si el retiro fue en el primer set, también el set en curso (el adaptador se queda con los terminados); estadísticas de saque completas por partido (`/matches/{id}/stats`); cuotas de ganador, ganador de set, total y hándicap de juegos, y total y hándicap de sets, de Pinnacle, FanDuel, Bovada y una fuente de contratos entre usuarios (que no entra a las cuotas), con la de cierre aparte. Un partido de exhibición no tenía cuotas. Sin verificar (la prueba solo deja ver 30 días): el historial de cuotas desde 2021 que dice su página.
- ~~**La elección entre TennisAPI.dev y Sportradar es del cliente**: la licencia más clara y barata, que no es oficial, contra la fuente oficial, que es más cara y está sin cotizar.~~
- **Ninguno cubre las casas colombianas**, así que vale la cuota mínima.

#### Datos para el backtest

Un conjunto histórico con resultados y cuotas de cierre, cuyos términos permitan **uso interno de investigación**. La licencia se lee de sus términos vigentes y se verifica antes de bajarlo, nunca de memoria. Los archivos quedan fuera del repositorio si la licencia no deja redistribuirlos, y ningún dato del backtest se muestra al cliente. Si un deporte no tiene un conjunto así, espera al proveedor de la etapa 2.

#### Las recomendaciones del día y la licencia del proveedor

- **Desde el 2026-12-03** el proveedor se usa sin esperar su licencia ("Respuesta del cliente"): la recomendación lleva la cuota del proveedor y su hora, y además la cuota mínima que la justifica, como piden los requerimientos del cliente. Lo que sigue era la regla anterior.
- **Si la licencia deja mostrar sus cuotas**: la recomendación lleva la cuota del proveedor y su hora.
- **Si no**: la recomendación lleva la **cuota mínima** que la justifica ("Apostar: Local, si tu casa paga al menos 2,10"), y el usuario la compara con su casa. Usar las cuotas del proveedor para elegir los partidos del día también tiene que estar permitido por la licencia.
- En pantalla se llaman "Recomendaciones del día". Nunca "picks", "fijas" ni "tipster" (§0 de `ARQUITECTURA_Y_ESTADISTICA.md`). Si ningún partido llega al umbral, la lista lo dice y no publica nada.
- Lo publicado se congela al publicarse y se liquida y se mide aparte del partido elegido.

#### Publicación: "Próximamente" hasta que todo esté listo (2026-12-07)

- Decisión del usuario: lo de deportes se va mezclando a `main` y desplegando por etapas, pero **no se publica hasta que todo esté listo**.
- El juego `deportes` (`module='sports'`) lo crea una migración de datos con `status='coming_soon'`. El menú se lo muestra al cliente como "Próximamente", sin entrar (§7.7); el administrador entra para probar.
- **Lo hace cumplir el servidor**, no la pantalla: cada ruta de deportes, salvo el menú, responde a un cliente `404` si el juego está `hidden` y `409` si está `coming_soon`, como abrir una mesa de un juego de resultados discretos. Un administrador pasa en los dos estados.
- Pasarlo a `active` desde `/admin/juegos` es el lanzamiento, y lo hace el usuario.

#### Qué se crea en la etapa 1

Solo `backend/app/engine/sports/` (puro, sin DB ni red, `mypy` estricto, con tests) y `scripts/backtest_sports.py`. Nada de API, modelos ni frontend: el prefijo `/sports` y la ruta `/deportes` siguen sin crearse hasta la etapa 2, por lo mismo que en el paso 8.

---

**Goles y córners por equipo, segundo tiempo, y puntos por mitad y cuarto** (bloque O1; fijado el 2026-12-26, antes de correr nada). Ninguno tiene cuotas históricas, así que les toca el tramo A:

- **Qué se mide**, cada fila con su propio veredicto:
  - fútbol, 9: goles del segundo tiempo; goles del local y del visitante en el partido, el primer tiempo y el segundo; córners del local y del visitante en el partido;
  - baloncesto, 17: puntos de los dos en la segunda mitad y en cada cuarto; puntos del local y del visitante en cada mitad y en cada cuarto.
- **Modelos, sin ajustar nada para estos mercados**: los goles, el mismo Dixon-Coles (`xi` 0,002; 1.095 días; 6 partidos), con un ajuste por tramo; los de un equipo son el margen de su matriz. Los córners de un equipo, el mismo `CountModel` de los córners. Los puntos, el mismo `PointsModel` de la versión 2 (`xi` 0,01), con un ajuste por tramo.
- **Línea**: la mediana del dato en la liga en los dos años anteriores, al medio punto; en los de un equipo, la de su lado.
- **Línea base**: el promedio de la liga de ese lado y tramo, con la misma distribución. En los puntos va con el mismo `xi` que el modelo (0,01): con uno más lento, el modelo ganaría solo por seguir antes el nivel de anotación.
- **Prueba**: las dos últimas temporadas completas. Fútbol, 2024/25 y 2025/26 de las cinco ligas; NBA, 2024-25 y 2025-26 (historial desde 2022-23). El `xi` de los puntos se eligió con el partido completo de 2024-25, así que esa temporada no está limpia del todo: se informa también cada temporada por separado, sin que eso cambie el veredicto.
- **k desde hoy cuenta cada fila con veredicto propio**, y no solo cada mercado: con un tramo y un lado por fila, contar mercados dejaría pasar alguna por azar. Fútbol, 11 + 9 = **20** (99,75 %); baloncesto, 12 + 17 = **29** (99,83 %); tenis, 3 + 1 = **4** (98,75 %). Los informes anteriores guardan el k con que se corrieron.
- **La segunda mitad y el último cuarto del baloncesto van sin la prórroga**, y así se liquidan. El proveedor no lo dice en el nombre de la apuesta (sí en el total por equipo, "Including OT"). Se dedujo de las cuotas del 26 de diciembre (29 partidos de la NBA y 15 de la Euroliga; guardadas en `backend/data/sports/diagnostico-2026-12-26/`): la línea del partido supera a la suma de las dos mitades en 1,5 puntos de media en 1xBet y Marathon Bet, 1,2 en WilliamHill y 0,6 en Betano (NBA), y la prórroga aporta 1,3 por partido. La segunda mitad coincide con la suma del tercer y el cuarto cuarto, así que los dos van con la misma regla, salvo en WilliamHill, donde los cuartos suman un punto más. Es una deducción de dos ligas y un día, y queda en duda con Betano y con el último cuarto de WilliamHill: si una casa cuenta la prórroga, su liquidación puede ser otra, y la tarjeta lo avisa, también en las combinadas.
- **Total de sets del tenis**: sale sin backtest, como los otros cuatro mercados del tenis, y su informe dice "sin medir".

Resultado (2026-12-26, una sola corrida; diferencia de log loss contra la línea base, negativa a favor del modelo). **Pasan 10 de 26**:

| Mercado y período | Partidos | Diferencia | Intervalo | 1.ª temporada | 2.ª temporada | Tramo A |
|---|---|---|---|---|---|---|
| Fútbol, goles de los dos, segundo tiempo | 3.430 | +0,0045 | [−0,0051, +0,0146] | −0,0010 | +0,0100 | No pasa |
| Fútbol, goles del local, partido | 3.431 | −0,0387 | [−0,0547, −0,0217] | −0,0501 | −0,0273 | Pasa |
| Fútbol, goles del visitante, partido | 3.431 | −0,0200 | [−0,0357, −0,0038] | −0,0211 | −0,0188 | Pasa |
| Fútbol, goles del local, primer tiempo | 3.430 | −0,0168 | [−0,0322, +0,0018] | −0,0192 | −0,0145 | No pasa |
| Fútbol, goles del visitante, primer tiempo | 3.430 | +0,0016 | [−0,0116, +0,0149] | +0,0061 | −0,0028 | No pasa |
| Fútbol, goles del local, segundo tiempo | 3.430 | −0,0090 | [−0,0229, +0,0048] | −0,0176 | −0,0005 | No pasa |
| Fútbol, goles del visitante, segundo tiempo | 3.430 | −0,0086 | [−0,0213, +0,0053] | −0,0063 | −0,0108 | No pasa |
| Fútbol, córners del local, partido | 3.401 | −0,0298 | [−0,0483, −0,0115] | −0,0366 | −0,0231 | Pasa |
| Fútbol, córners del visitante, partido | 3.401 | −0,0127 | [−0,0300, +0,0064] | −0,0088 | −0,0165 | No pasa |
| Baloncesto, puntos de los dos, segunda mitad | 2.629 | −0,0290 | [−0,0444, −0,0135] | −0,0254 | −0,0326 | Pasa |
| Baloncesto, puntos de los dos, primer cuarto | 2.629 | −0,0044 | [−0,0183, +0,0086] | −0,0086 | −0,0002 | No pasa |
| Baloncesto, puntos de los dos, segundo cuarto | 2.629 | −0,0075 | [−0,0187, +0,0042] | −0,0107 | −0,0042 | No pasa |
| Baloncesto, puntos de los dos, tercer cuarto | 2.629 | −0,0180 | [−0,0317, −0,0042] | −0,0175 | −0,0184 | Pasa |
| Baloncesto, puntos de los dos, último cuarto | 2.629 | −0,0061 | [−0,0186, +0,0062] | −0,0019 | −0,0102 | No pasa |
| Baloncesto, puntos del local, primera mitad | 2.629 | −0,0204 | [−0,0354, −0,0046] | −0,0263 | −0,0146 | Pasa |
| Baloncesto, puntos del visitante, primera mitad | 2.629 | −0,0296 | [−0,0445, −0,0141] | −0,0328 | −0,0265 | Pasa |
| Baloncesto, puntos del local, segunda mitad | 2.629 | −0,0264 | [−0,0413, −0,0113] | −0,0264 | −0,0264 | Pasa |
| Baloncesto, puntos del visitante, segunda mitad | 2.629 | −0,0209 | [−0,0367, −0,0063] | −0,0141 | −0,0277 | Pasa |
| Baloncesto, puntos del local, primer cuarto | 2.629 | −0,0063 | [−0,0195, +0,0075] | −0,0052 | −0,0075 | No pasa |
| Baloncesto, puntos del visitante, primer cuarto | 2.629 | −0,0184 | [−0,0315, −0,0057] | −0,0179 | −0,0189 | Pasa |
| Baloncesto, puntos del local, segundo cuarto | 2.629 | −0,0077 | [−0,0192, +0,0040] | −0,0129 | −0,0025 | No pasa |
| Baloncesto, puntos del visitante, segundo cuarto | 2.629 | −0,0060 | [−0,0178, +0,0065] | −0,0059 | −0,0060 | No pasa |
| Baloncesto, puntos del local, tercer cuarto | 2.629 | −0,0115 | [−0,0250, +0,0026] | −0,0099 | −0,0131 | No pasa |
| Baloncesto, puntos del visitante, tercer cuarto | 2.629 | −0,0125 | [−0,0256, +0,0014] | −0,0149 | −0,0102 | No pasa |
| Baloncesto, puntos del local, último cuarto | 2.629 | −0,0023 | [−0,0138, +0,0099] | +0,0047 | −0,0092 | No pasa |
| Baloncesto, puntos del visitante, último cuarto | 2.629 | −0,0060 | [−0,0175, +0,0056] | −0,0064 | −0,0056 | No pasa |

- **Pasar no valida ninguno**: la línea base no distingue a un equipo de otro. Contra cuotas, los 26 siguen "sin medir", y así lo dice su informe.
- **En dos series el modelo describió peor que el promedio de la liga**: los goles del segundo tiempo y los del visitante en el primero. La diferencia no se distingue del azar.
- **El modelo exagera en todas las series** (descriptivo, no cambia ningún veredicto): la pendiente de calibración queda por debajo de 1 en las 26. Pasa en los cuartos y también en el fútbol, incluso en series que pasan. Cuando el modelo se aparta 10 puntos o más de la línea base, que es donde el motor recomienda:

  | Serie | Pendiente | Estimó | Se cumplió |
  |---|---|---|---|
  | Goles del visitante, primer tiempo | 0,55 | 67,8 % | 60,3 % |
  | Córners del visitante | 0,60 | 70,1 % | 63,4 % |
  | Puntos de los dos, último cuarto | 0,61 | 65,2 % | 59,6 % |
  | Puntos de los dos, segundo cuarto | 0,64 | 65,0 % | 60,3 % |
  | Goles del visitante, partido (pasa) | 0,70 | 70,2 % | 64,7 % |
  | Córners del local (pasa) | 0,72 | 70,9 % | 65,9 % |
  | Puntos de los dos, segunda mitad (pasa) | 0,90 | 67,1 % | 65,5 % |

  No se corrige con estos datos: las dos temporadas de prueba ya se miraron.
- **Por temporada**: las 10 que pasan son negativas en las dos, así que haber elegido el `xi` con 2024-25 no sostiene sola ninguna.
- **k del baloncesto**: contando también por fila las mediciones anteriores serían 13 + 17 = 30, y no 29. El nivel pasa de 99,828 % a 99,833 %; no se volvió a correr.
- **Cuatro series salen de la recomendación del día** (decidido por el usuario el 2026-12-26), por la misma razón que "Ambos marcan": el modelo describió peor que el promedio de la liga. Son los goles del primer tiempo, los del segundo, los del visitante en el primero y los córners del partido. Siguen en "Analizar un partido", en "Analizar mi apuesta" y en la foto que mide. La exclusión es por mercado, tramo y lado (`DAILY_EXCLUDED`).
- **Las demás entran**, como todo mercado encendido (decidido el 2026-12-23), también las que no pasaron. Con las cuotas del 26 de diciembre (29 partidos de la NBA, historial hasta el 14), los cuartos y las mitades habrían dado nivel fuerte entre el 24 y el 55 % de las veces, y el partido completo, entre el 38 y el 48 %: el motor se aparta mucho del mercado también en lo que ya estaba. Es un conteo de un solo día, no una medida de acierto.
- **Una casa publicaba un tramo por otro.** En esos 29 partidos, BetVictor daba como primer cuarto de cada equipo las líneas de la primera mitad (56,5 donde las demás daban 28,5). Habría salido como nivel fuerte falso. Desde hoy hay dos filtros:
  - Al leer las cuotas del baloncesto, un tramo que se aparta más del 40 % de lo que toca según la línea del partido completo no se guarda (`apisports_basketball._without_mislabeled`).
  - Al analizar, en los totales de los tres deportes, no se usa la casa que no concuerda con las demás: 15 puntos de probabilidad en la misma línea, o una línea principal a más del 25 % y de 1,5 unidades (`engine/sports/consensus.py`). Vale para los tres modos y para la foto que mide. Con dos casas que no concuerdan, salen las dos. En las cuotas de ese día quitó 10 de unas 5.900 series de casa y mercado en baloncesto, todas con una cuota muy distinta de las demás, y ninguna de 510 en fútbol.
  - Los dos cortes son de criterio, no medidos. **Queda un hueco**: una línea equivocada que ofrece una sola casa, fuera de los puntos del baloncesto, no se puede detectar.

**Construido** (O1, 2026-12-26, migraciones `a9c4e7b2d813` y `b1d6f8a3c925`): los tramos que el proveedor no manda se calculan con una sola función, para el historial y para la liquidación (`engine/sports/periods.py`). En "Analizar mi apuesta" se eligen por separado el mercado, el **ámbito** (los dos equipos, el local o el visitante), el **período** y la línea. En vivo no entra ninguno.

**Tiros, y faltas, amarillas y tiros por equipo** (bloque O2; fijado el 2026-12-26, antes de correr nada). Tampoco tienen cuotas históricas: les toca el tramo A.

- **Qué se mide**, cada fila con su propio veredicto, 10 en total: tiros y tiros a puerta de los dos equipos; y tiros, tiros a puerta, faltas y amarillas del local y del visitante. Todo del partido completo.
- **Modelo, sin ajustar nada para estos mercados**: el `CountModel` de los córners, las faltas y las amarillas (`xi` 0,002; 730 días; 6 partidos). El de un equipo es la distribución de su lado con el mismo ajuste.
- **Línea, línea base y prueba**: las del bloque O1. La mediana de la liga en los dos años anteriores, al medio punto; el promedio de la liga de ese lado, con la misma distribución; y 2024/25 y 2025/26 de las cinco ligas.
- **k del fútbol**: 20 + 10 = **30** (99,83 %). Los informes anteriores guardan el k con que se corrieron.
- **La serie en que el modelo describa peor que el promedio de la liga sale de la recomendación del día**, como las anteriores.
- **Los tiempos de los córners, las amarillas y los tiros no se miden**: football-data solo trae el partido completo. Van solo en "Analizar mi apuesta", con la cuota del usuario, aunque el proveedor dé cuotas de alguno.

Resultado (2026-12-26, una sola corrida; negativa a favor del modelo). **Pasan 6 de 10**:

| Serie | Partidos | Diferencia | Intervalo | 1.ª temporada | 2.ª temporada | Tramo A |
|---|---|---|---|---|---|---|
| Tiros de los dos | 3.401 | −0,0096 | [−0,0241, +0,0055] | −0,0043 | −0,0148 | No pasa |
| Tiros a puerta de los dos | 3.401 | −0,0031 | [−0,0176, +0,0122] | −0,0044 | −0,0018 | No pasa |
| Tiros del local | 3.401 | −0,0730 | [−0,0968, −0,0500] | −0,0735 | −0,0726 | Pasa |
| Tiros del visitante | 3.401 | −0,0561 | [−0,0791, −0,0328] | −0,0645 | −0,0477 | Pasa |
| Tiros a puerta del local | 3.401 | −0,0488 | [−0,0698, −0,0274] | −0,0497 | −0,0478 | Pasa |
| Tiros a puerta del visitante | 3.401 | −0,0412 | [−0,0598, −0,0219] | −0,0533 | −0,0292 | Pasa |
| Faltas del local | 3.401 | −0,0421 | [−0,0605, −0,0223] | −0,0334 | −0,0508 | Pasa |
| Faltas del visitante | 3.401 | −0,0405 | [−0,0595, −0,0210] | −0,0394 | −0,0415 | Pasa |
| Amarillas del local | 3.401 | −0,0014 | [−0,0146, +0,0116] | −0,0021 | −0,0006 | No pasa |
| Amarillas del visitante | 3.401 | −0,0062 | [−0,0190, +0,0071] | −0,0114 | −0,0010 | No pasa |

- **Pasar no valida ninguno**: la línea base no distingue a un equipo de otro. Contra cuotas, los 10 siguen "sin medir".
- **Las dos que tienen cuotas, tiros y tiros a puerta del partido, no pasaron.** Ninguna describió peor que el promedio de la liga, así que por la regla anterior habrían entrado en la recomendación del día. **El usuario decidió dejarlas fuera** (2026-12-26): en la Premier solo las daba una casa, sin otra que descubra una línea equivocada, y el modelo exagera cuando se aparta del promedio. Siguen en "Analizar un partido", en "Analizar mi apuesta" y en la foto que mide, que dirá más adelante si entran.
- **El modelo exagera también aquí** (descriptivo): la pendiente de calibración va de 0,56 a 0,82. Cuando se aparta 10 puntos o más de la línea base, en los tiros del partido estimó 68,3 % y se cumplió 62,1 %; en los tiros a puerta, 67,8 % y 60,4 %; en los tiros del local (pasa), 74,0 % y 70,8 %. No se corrige con estos datos: las dos temporadas ya se miraron.

**Construido** (2026-12-26, migración `d4e9b6c2a715`):

- **Tiros y tiros a puerta del partido**, en "Analizar un partido" donde haya cuota, y en "Analizar mi apuesta". En la Premier solo los daba Bet365: con una sola casa no hay con qué comparar una línea equivocada (`consensus.py`). Cuentan igual que nuestro dato: en 167 partidos de esta temporada el proveedor da 27,7 tiros y 8,9 a puerta de media, y las líneas principales de 10 partidos estaban entre 25,5 y 29,5 y entre 8,5 y 9,5.
- **Tiros, tiros a puerta, faltas y amarillas de cada equipo**: se evalúan solo en "Analizar mi apuesta", porque no hay cuotas que sirvan. En un partido sin cuotas, su estimación sale también en el análisis preliminar.
- **Tarjetas por equipo: solo amarillas.** Las cuotas que da el proveedor (apuestas 82 y 83) suman las rojas, y no se usan: en 339 partidos de la Premier y La Liga las rojas llegaron en null en el 72 % de los equipos. En esos partidos ninguno había tenido rojas, pero tomar un dato que no llega como cero es una suposición, y se prefirió no hacerla. Tampoco se sabe cuánto suma una roja en cada casa.
- **Los tiempos** (`OWN_BET_ONLY` en `engine/sports/markets.py`): el segundo es el partido menos el primero, para el historial y para la liquidación. No salen en el análisis del partido, ni en la foto, ni en el análisis preliminar. Medirlos pide el historial por tiempos que ya tiene la base de producción.
- **Las faltas por tiempo no se ofrecen** (cambiado el 2026-12-30: el primer tiempo sí, ver "Faltas del primer tiempo y valor ajustado" más abajo). El proveedor las mandó vacías en 154 de 164 equipos de ocho ligas (2026-12-26): no habría con qué estimarlas, y las apuestas se devolverían casi siempre. El cliente las pidió, y el primer tiempo venía de los requerimientos originales; sigue en el catálogo, sin modelo, por lo ya guardado. Los córners, las amarillas y los tiros sí llegan por tiempo: en esos partidos solo faltaron las amarillas de 4 equipos.
- **Los tiros del partido salen con más dispersión de la real** (descriptivo): el modelo supone que los de un equipo no dependen de los del otro, y se mueven al revés (correlación de −0,22 en lo que el modelo no explica). Cerca de la línea principal no se nota; a 8 tiros por encima estima 9,9 % y se cumplió el 8,2 %. No se corrige con estos datos: corregir solo eso empeoró el log loss.
- **Qué puede pasar con la exageración**: si contra las cuotas fuera como contra el promedio de la liga, una opción de tiros con un valor mostrado del 5 al 12 % no tendría ninguno. Lo mismo vale para goles y amarillas del partido, que ya estaban.

**Rebotes y asistencias por equipo, en la NBA** (bloque O2, segunda parte; fijado el 2026-12-26, antes de correr nada). Sin cuotas históricas: tramo A.

- **Qué se mide**, 4 series, cada una con su veredicto: rebotes del local y del visitante, y asistencias del local y del visitante. Partido completo, con la prórroga.
- **El dato**: la suma de los jugadores de cada equipo en el detalle de la API-NBA, el mismo de los mercados de jugador. Los rebotes "de equipo", que ningún jugador tiene, no entran.
- **Modelo, sin ajustar nada**: el `CountModel` del fútbol, con el `xi` 0,01 de los puntos de la NBA (versión 2), 730 días y 10 partidos por equipo, y la distribución hasta 100.
- **Línea, línea base y prueba**: la mediana de la liga en los dos años anteriores, al medio punto; el promedio de la liga de ese lado con la misma distribución y el mismo `xi`; y las temporadas 2024-25 y 2025-26, sin pretemporada.
- **k del baloncesto**: 29 + 4 = **33** (99,85 %).

Resultado (2026-12-26, una sola corrida; negativa a favor del modelo). **Pasan las cuatro**:

| Serie | Partidos | Diferencia | Intervalo | 2024-25 | 2025-26 | Tramo A |
|---|---|---|---|---|---|---|
| Rebotes del local | 2.643 | −0,0294 | [−0,0494, −0,0095] | −0,0109 | −0,0478 | Pasa |
| Rebotes del visitante | 2.643 | −0,0344 | [−0,0516, −0,0164] | −0,0274 | −0,0414 | Pasa |
| Asistencias del local | 2.643 | −0,0579 | [−0,0810, −0,0358] | −0,0642 | −0,0516 | Pasa |
| Asistencias del visitante | 2.643 | −0,0740 | [−0,0955, −0,0531] | −0,0841 | −0,0639 | Pasa |

- **Pasar no valida ninguna**: la línea base no distingue a un equipo de otro. Contra cuotas siguen "sin medir", y el proveedor no las da.
- **Detalles incompletos** (visto después, en la auditoría): en 95 de los 1.322 partidos de 2025-26, y en 31 de 2024-25, al detalle le faltan jugadores y la suma queda corta. La corrida de arriba los incluye. El código ya no los usa; sin ellos (2.517 partidos) las cuatro siguen pasando: −0,0243 [−0,0434, −0,0044], −0,0299 [−0,0483, −0,0115], −0,0574 [−0,0799, −0,0342] y −0,0747 [−0,0962, −0,0533], en el orden de la tabla. Es una comprobación, no otra medición: el veredicto registrado es el de la tabla.
- **Exagera menos que en el fútbol** (descriptivo): cuando se aparta 10 puntos o más de la línea base, en las asistencias del local estimó 71,3 % y se cumplió 70,7 %; del visitante, 71,1 % y 72,2 %; en los rebotes del local, 69,1 % y 64,5 %; del visitante, 68,6 % y 66,4 %.

**Hándicap asiático del fútbol** (fijado el 2026-12-26, antes de correr nada). Tiene cuotas históricas: se mide contra el mercado, con el criterio principal del 1X2.

- **Datos**: football-data, las cinco ligas de siempre, prueba en 2024/25 y 2025/26. La línea de cierre (`AHCh`) y el promedio de las casas al cierre (`AvgCAHH`, `AvgCAHA`).
- **Modelo, sin ajustar nada**: el `DixonColes` de los goles y del 1X2. Esas temporadas ya se usaron para medir los otros mercados del marcador; aquí no se elige ningún parámetro con ellas.
- **Líneas de cuarto** (−0,25, −0,75…): la mitad del monto va a cada línea vecina. Un partido pesa según la parte del monto que se decidió: 1 si fue entera, 0,5 si la otra mitad se devolvió, y nada si se devolvió todo.
- **Margen**: el proporcional, como en el producto. **Umbral**: 5 %.
- **Supera al mercado** solo si se cumplen las dos: el intervalo del 95 % de la log-loss del modelo menos la del mercado queda entero bajo 0; y el del ROI, entero sobre 0, con al menos 300 recomendaciones.
- **Para la recomendación del día**: si el modelo describe peor que el promedio de la liga (los goles medios del local y del visitante, con la misma distribución), queda fuera, como las demás series.

Resultado (2026-12-26, una sola corrida): **no supera al mercado**, como el 1X2.

| | Log-loss del modelo menos la del mercado | ROI de lo recomendado |
|---|---|---|
| Las dos temporadas | +0,0190 [+0,0129, +0,0252] | −7,3 % [−11,4, −3,2], 1.735 recomendaciones |
| 2024/25 | +0,0225 | −8,1 % (992) |
| 2025/26 | +0,0154 | −6,2 % (743) |

- 3.431 partidos con línea y cuota de cierre, 3.205 con algo decidido. Las líneas: 797 enteras, 1.752 de cuarto y 882 de medio. Caída máxima, 154,7 unidades.
- **Describe mejor que el promedio de la liga** (−0,0586 [−0,0734, −0,0436]). Por la regla fijada antes, **entra en la recomendación del día**, como todo mercado encendido, aunque lo recomendado perdió dinero en la prueba. Su informe lo dice y nunca se presenta como validado.
- **Se midió solo la línea de cierre de cada partido.** El producto evalúa todas las líneas que publique el proveedor, y las demás no están medidas.

**Tenis: juegos por jugador y por set.** Salen de la misma cadena que el total de juegos. Van sin medir, como todo el tenis, y solo en "Analizar mi apuesta".

**Construido** (2026-12-26, migraciones `e1a7c3f9b526` y `f5b2d8e4a163`):

- **La línea lleva dos decimales** en la base, y la liquidación tiene dos resultados nuevos: **media ganada** (se gana la mitad de lo que se ganaría) y **media perdida** (se devuelve la mitad del monto). Solo los da una línea de cuarto del hándicap asiático, también al corregir a mano; en cualquier otro mercado la línea va de medio en medio.
- **En la estimación de una línea de cuarto**, la probabilidad que se muestra es la parte de la apuesta que se espera ganar, y la devolución, la parte que se espera de vuelta. La tarjeta lo explica.
- **En la efectividad** y en las ganadas esperables por las cuotas, una media pesa media apuesta. Contada entera, como se había fijado primero, las dos cifras no miden lo mismo: con los cierres de 2024/25 y 2025/26, apostar siempre a −0,75 o −1,75 daba un 56,6 % de ganadas contra un 52,8 % esperable, sin ningún mérito. El desempeño del admin no compara las líneas de cuarto con lo esperado por el modelo ni las lleva a la calibración, y la pantalla y el Excel lo dicen.
- **Una combinada no acepta líneas de cuarto** (`quarter_line_in_parlay`): la cuota total después de una media ganada la calcula cada casa a su modo.
- **La línea del proveedor es la del local** en las dos opciones (apuesta 4 de API-Football): "Away −0.75" es el visitante con +0,75. El hándicap del primer tiempo no se lee.
- **Rebotes y asistencias por equipo**: la suma de los jugadores del detalle de la API-NBA, para el historial y para la liquidación (`engine/sports/periods.team_box`). Si a un jugador que jugó le falta el dato, o un lado no suma sus minutos (230), no hay dato: el partido no entra en el historial y la apuesta se devuelve a los 7 días. Solo en la NBA y la NBA Cup.
- **Casas que no concuerdan**: el hándicap también se compara entre casas (`consensus.py`), porque una línea con el signo al revés saldría primera.
- **Juegos por set**: un set que no llega a jugarse es devolución, y la estimación la descuenta.

**Mercados pedidos que no se construyen** (R4): aces del tenis y triples de la NBA.

#### Correcciones del cliente: lo decidido el 2026-12-23

Plan completo en `docs/superpowers/plans/2026-12-23-correcciones-del-cliente.md`. Rige cada punto cuando se construya su bloque.

- **La recomendación del día sigue mirando todos los mercados encendidos**, también los "sin medir". El cliente pedía dejarlos fuera y el usuario decidió seguir como hoy. Ninguno se presenta como validado. Desde el 2026-12-24 sale uno, "Ambos marcan" (más abajo).
- **Se publica a las 11:00 de Colombia** (reemplazado el 2026-12-26: se revisa todo el día, "Ajustes finales del cliente" más abajo), no con la primera consulta: antes de esa hora la NBA suele no tener cuotas. **Construido** (2026-12-23): lo hace el job de la ingesta (`core/sports_daily.py`); la hora es una sola para los tres deportes (`SPORTS_DAILY_HOUR`). "Todos" no elige ninguna mientras falte revisar un deporte. Si a las 11:30 el job no la ha revisado, la publica la primera consulta.
- **Escudos y fotos** (D7). **Construido** (2026-12-24): los sirve nuestra API desde una copia propia (`GET /images/sports/{id}`, pública, con un id al azar que solo aparece en las respuestas de `/sports`), para no meter un tercero en el navegador. Equipos y ligas de api-sports, y fotos de los tenistas de Cito; donde no hay, las iniciales. El derecho a usar los escudos de los clubes no está resuelto: es un riesgo que asume el usuario (2026-12-23). Las fotos son la imagen de una persona, otro derecho, tampoco resuelto.
- **Acceso e inicio** (bloque G, entrega 1). **Construido** (2026-12-24):
  - El acceso y el registro muestran los cuatro modos. "Próximamente" sale del estado real del juego (D8) por `GET /plans/games`, pública y sin los juegos ocultos.
  - El aviso +18 dice "Ninguna herramienta **asegura** ganancias": el documento pide "garantiza", que está prohibida también en negativo (usuario, 2026-12-21).
  - El inicio lleva el saludo, el estado de la membresía y un acceso por juego (`gameEntry` en `lib/game-modules.ts`), en el orden de `/admin/juegos`. Las mesas abiertas y cerradas están en `/juegos/<slug>` (`components/mesa/TableLists.tsx`), y lo de los últimos 7 días de deportes, en `/deportes`.
  - `/historial` junta las mesas cerradas y el enlace al historial de deportes. `/soporte` es pública y lleva los contactos de los términos (`lib/support.ts`): si cambian, cambian en los dos.
- **Un partido sin cuotas, con cuotas vencidas o sin estadísticas dice "Pendiente de análisis"**, no "No apostar". **Construido** (2026-12-23), con el análisis preliminar cuando hay historial y no cuotas. Desde el 2026-12-26, sin cuotas dice "Pendiente de cuotas" (bloque L, más abajo).
- **Mercados nuevos de fútbol**: 1X2, doble oportunidad, ambos marcan, empate no válido y hándicap asiático. El 1X2 ya se midió y no superó al mercado (−13,6 %), y su informe lo dice. Los intervalos de gol no se construyen: no aparecieron cuotas en los partidos revisados.
- **Textos**: "modelo estadístico" y nunca "IA"; "Apostar" solo si la opción llega a su mínimo, y si no, "Opción evaluada". ("Débil" pasó a "Nivel bajo" el 2026-12-23 y se retiró el 2026-12-24.)
- **Planes y pago** (bloque G, entrega 2). **Construido** (2026-12-24):
  - `/planes` dice qué incluye cada plan con los juegos reales y su estado (`components/billing/PlanGames.tsx`). El botón es "Elegir plan…". La moneda va en una síntesis, con "Ver detalle de monedas"; el aviso del cobro en dólares de Stripe sigue a la vista al elegir ese medio.
  - **Desde el 2026-12-31 la pantalla de pago no muestra "Datos de tu factura"** si la cuenta ya dio lo que hace falta: todo sale del registro, y se corrige en "Mi cuenta". El formulario queda solo para lo que falte (una cuenta anterior al 2026-12-18 sin documento, o la dirección con la emisión encendida).
  - Dirección y ciudad se siguen pidiendo, solo si faltan y dentro del mismo paso: el botón de pagar las guarda y abre el pago (D4). Si un dato está mal, no se abre ningún pago.
  - Las modalidades son "Pago único" (antes "Pago manual"; en código sigue siendo `manual`, y el admin lo sigue llamando así) y "Renovación automática". Ninguna entra marcada.
  - El aviso de renovación sale dos días antes del primer intento de cobro (D5).
  - El resultado dice "Tu membresía está activa" solo si el servidor ya da el acceso, y "Hemos enviado el comprobante" solo si consta en `payments.receipt_sent_at`, que se anota cuando el servidor de correo aceptó el recibo (`core/receipts.py`). Los pagos anteriores quedan sin esa constancia.
- El criterio de "supera al mercado" y el criterio alterno no cambian.

#### Ajustes finales del cliente: lo decidido el 2026-12-24

Decisiones R1 a R4 e interpretaciones N1 a N13 en §7 del mismo plan. Rige cada punto cuando se construya su bloque.

**Clasificación y combinadas** (bloque J). **Construido** (2026-12-26):

- **Niveles.** Fuerte desde 12 %; medio, del valor mínimo del mercado (5 %) al 12 %; bajo, por debajo, y nunca se recomienda. La banda débil desaparece: se recomendaba y en pantalla decía "Nivel bajo". El corte propio del nivel medio (`band_medium`) se quitó de la base y del admin, porque el medio empieza siempre en el mínimo. Las filas guardadas como `weak` se leen como medio.
- **Un solo orden** para la recomendación del día, la principal del partido y "Otras opciones": el nivel, la diferencia entre la estimación y la probabilidad de la cuota, y los desempates de siempre.
- **Cuota máxima (R1)**: solo en la recomendación del día, como criterio interno. En los otros dos modos, y en vivo, una cuota alta lleva su nivel real. Si en un día todas las opciones la pasan, la pantalla dice que no hay recomendaciones disponibles, sin nombrar los criterios de la del día y no muestra ninguna: enseñarla con nivel bajo sería falso.
- **"Ambos marcan" (R2)** no entra en la recomendación del día: su prueba no mejoró el promedio de la liga. Sigue en los otros dos modos. Desde el bloque O1 salen por lo mismo otras cuatro series (más arriba).
- **Combinada como conjunto**: el nivel sale de sus cifras, con el umbral más exigente de sus mercados, y nunca pasa del de su mejor selección. Sin ese tope, dos opciones medias parecerían una fuerte, y cuatro bajas, una recomendable.
- **Motivos en palabras**, sin cifras técnicas: "algo baja" si la cuota paga lo justo o algo más; "baja" si paga menos; "muy baja" desde un 25 % menos (ese corte solo elige las palabras). Para el fuerte el cliente pedía "La cuota y las estadísticas favorecen esta opción" y va "La cuota paga bastante más de lo que justifica la probabilidad calculada": en vivo las estadísticas no entran, y antes del partido podía contradecir a los últimos partidos de la misma tarjeta.
- **Hasta tres opciones por mercado y tramo**, contando la principal, una por línea.
- **Lo medido** con la regla final está en §2.11 de `ARQUITECTURA_Y_ESTADISTICA.md`. No es una mejora del rendimiento.

**La mejor apuesta del día y el calendario** (bloque K). **Construido** (2026-12-26; `core/sports_daily.py`):

- **Una vigente por deporte, sin hora fija.** El job de la ingesta la revisa cada 15 minutos desde las 00:00 de Colombia, así que entran los partidos de la mañana. Se mantiene hasta que empieza su partido, se vencen sus cuotas, deja de cumplir o aparece una de nivel superior. Otra del mismo nivel no la reemplaza: cambiaría cada cuarto de hora.
- **La misma opción se vuelve a emitir** si cambia de nivel o su cuota promedio se mueve más de 0,05, la misma tolerancia que al registrar una apuesta. Por debajo de eso la tarjeta sigue con la cuota con la que se emitió, y su hora.
- **Nada se emite sin confirmar**: el job vuelve a pedir las cuotas de ese partido, porque las de bloque llegan con retraso. Si el proveedor no responde, no emite; a los 30 minutos sin una revisión completa la hace la primera consulta, con lo guardado.
- **Medición**: todo lo emitido queda guardado y no se cambia; solo se anota cuándo y por qué terminó. En el desempeño del admin cada partido cuenta **una vez, con su primera recomendación**: elegir la última o la mejor sería escoger después de ver más datos. La lista del admin las trae todas y marca las que no cuentan. El "No apostar" se guarda una vez hasta la siguiente que se emita.
- **En pantalla**: "La mejor apuesta del día", con la hora de la última revisión. Sin ninguna, "Sin recomendaciones disponibles", y ya no la mejor evaluada como "Opción evaluada". El cliente pedía "No garantizan resultados" y va "No **aseguran** resultados" (N9).
- **Listados y búsquedas**: solo los próximos. Los de fútbol en juego van aparte, en "En vivo" (bloque E).

**Analizar un partido y el estado de los datos** (bloque L). **Construido** (2026-12-26):

- **Una recomendación por partido, si la hay.** Si no, la tarjeta avisa "No hay una recomendación viable en este partido" y la mejor evaluada va debajo como "Opción evaluada", con nivel bajo.
- **"Otras opciones y mercados"**: agrupada por tema (en el fútbol: resultado, goles, córners, faltas y tarjetas) y cerrada por defecto. Cada opción lleva su nivel, su probabilidad, su cuota y su motivo; al abrir su detalle se piden los últimos partidos. Se avisa que las de un mismo mercado dependen entre sí y no son para combinar.
- **Dos estados pendientes (N10)**: "Pendiente de cuotas" si no hay cuotas, y "Pendiente de análisis" si están vencidas o faltan estadísticas. En ninguno van nivel, cuota mínima, monto ni reglas de devolución. El análisis preliminar va plegado y solo con la probabilidad: la API ya no manda ahí la cuota mínima ni la justa. La pantalla vuelve a consultar cada 3 minutos y dice la hora de la última consulta de cuotas.
- **Textos de "Analizar mi apuesta" (N8)**: "Probabilidad de acertar", siempre con "Calculada por el modelo; no asegura el resultado.", y "¿Qué dice el bot?" con el motivo. El rótulo es el mismo en los tres modos. La cuota mínima y la justa pasan al detalle, junto a la probabilidad que implica la cuota.
- **Sin datos para la opción**: "Pendiente de análisis" y qué falta, también en la combinada, que nombra la selección.

**Capital y registro** (bloque M). **Construido** (2026-12-26; migración `f3b7d9e2a864`):

- **Ruleta**: la recomendación sigue con la banca agotada o el límite de pérdida alcanzado, sin montos.
- **Deportes, registro sin capital y sin monto (N7)**, en sencillas y combinadas. `stake_cents`, `currency` y `stage_id` aceptan null; la moneda va siempre con el monto. Sale la apuesta fija o proporcional, y con ella el monto sugerido.
- **Una sola moneda por cuenta.** El primer monto de una cuenta sin capital la pide (`currency_required`); después, otra se rechaza (`currency_locked`), también al configurar el capital. Con dos, el ROI sumaría cosas distintas.
- **Lo registrado sin capital no entra en ninguna etapa**, tampoco al configurar el capital después: se ve en "Mis estadísticas" con "Todas".
- **Un monto que pasa un límite se rechaza** (409) y la pantalla ofrece registrar sin él. El análisis sigue siempre: la opción va sin "Apostar" y con el aviso, que separa lo ya perdido de lo que está en juego.
- **Efectividad y ROI separados.** La efectividad son las ganadas entre las ganadas y las perdidas, sin pendientes ni devueltas, siempre con cuántas son y con las esperables por las cuotas. El ROI sale solo de las que tienen monto.
- **Corregir** permite agregar el monto a una registrada sin él, dentro de los límites.

**Menús** (bloque N). **Construido** (2026-12-26):

- **Menú del perfil (N12)**: Inicio, Mis herramientas, Mi historial, Mi cuenta, Mi suscripción, Planes, Ayuda y tutoriales, Administración (solo administradores) y Cerrar sesión. "Planes" no está en la lista del cliente: el usuario decidió dejarlo.
- **"Mis herramientas"** es `/juegos`, que antes redirigía al inicio: los bots de la cuenta, sin mesas. **"Mi suscripción"** es la sección de "Mi cuenta" (`/cuenta#suscripcion`).
- **"Ayuda y tutoriales"** es `/soporte`, que sigue pública. Con sesión y acceso, arriba van las guías de cada juego que las tenga.
- **Menú de deportes**: las tres modalidades, una por fila, con los textos del cliente y toda la tarjeta como enlace. Debajo, "Las recomendaciones no aseguran aciertos. Apostar implica riesgo." (N9: el cliente escribió "garantizan"). Se quita la introducción, que repetía lo mismo.

**Prepartido y en vivo** (bloque E). **Construido** (2026-12-26; migración `c8f2a5d1e739`):

- **Selector "Prepartido / En vivo"** en las tres pantallas. En vivo se listan los partidos de fútbol en juego con cuotas de goles de antes del inicio, una lectura de los últimos 90 segundos y sin pasar del minuto 75, con su minuto, su marcador y la hora de los datos. La combinada sigue siendo solo de partidos sin empezar.
- **Cobertura**: en vivo, solo los goles del fútbol. API-Basketball no da cuotas en vivo. Para el tenis, la documentación de Cito dice que el plan Pro trae el marcador y las cuotas en vivo de varias casas; el 2026-12-26 los endpoints respondieron, pero sin ningún partido en juego, así que **no se comprobó con datos reales**. Además pide un modelo propio, que parta del marcador. Los dos deportes dicen "Sin cobertura en vivo".
- **Mejor recomendación en vivo**: una sola entre los partidos en juego, con el orden de siempre (primero el nivel) y el `edge` mínimo de 0,10. Otra del mismo nivel no la reemplaza. Un gol, la suspensión o una lectura vieja la retiran. No se comprobó contra cuotas en vivo: sigue "sin medir".
- **Respeta la cuota máxima** del mercado (2,50 por defecto), como la del día y sin mostrarla. R1 no la nombraba, porque no existía; se aplica por la misma razón: al elegir una entre muchas, sin el tope se eligen cuotas altas, que en el 1X2 rindieron mucho peor. En "Analizar un partido" esa opción lleva su nivel real. Confirmado por el usuario el 2026-12-26.
- **Medición**: es la misma fila `live` de esa opción y ese marcador, con `featured_at` en `review_json`. En `/admin/motor/deportes` se mide aparte, y cada partido cuenta una vez, con la primera.
- **Interruptor en el admin**, por deporte y modalidad, con motivo y bitácora (`sports.modality.update`). Apagar quita listados, análisis y recomendación (409 `modality_off`); la ingesta, la liquidación y la medición siguen, y se puede anotar una apuesta hecha en la casa.
- **Consultas**: abrir "En vivo" consulta a API-Football, aunque no se elija un partido. Es la misma consulta compartida, una cada 30 segundos como mucho, y nunca baja de la reserva de 2.500.

**Administración de deportes** (bloque F, lo esencial). **Construido** (2026-12-26, sin migración):

- **Umbrales en porcentaje**: se escribe 5 para 5 %, con un decimal como mucho, y la pantalla explica que son el valor esperado según el modelo, no la probabilidad de ganar. La API sigue recibiendo la fracción (0,05).
- **Motor > Deportes** (`/admin/motor/deportes`): el desempeño salió de `/admin/deportes` y ahora tiene filtros por deporte, liga (todas sus temporadas), mercado, período, versión, cuota y fecha del partido. Da ganadas, perdidas, devueltas, pendientes, cuota promedio, ROI con su intervalo, caída máxima, calibración y comparación con la cuota.
- **Cuatro fuentes, sin sumarlas**: la del día, la mejor en vivo, todo lo recomendado en vivo y la foto de antes del partido. La foto se mide de un mercado a la vez, como mucho 92 días, y su cierre se calcula al consultar con `settle`. Ahí "recomendada" es la que llegaba al valor mínimo general de hoy.
- **Los filtros van después de elegir la que cuenta** de cada partido: filtrar por cuota nunca cambia la primera recomendación por una posterior.
- **Intervalos por partido**, no por opción, y solo desde 30 partidos cerrados. No cambian el criterio de §8.5, y la pantalla avisa que probando muchos filtros alguno sale bien por azar.
- **Excel** (D6; `GET /admin/sports/performance/export`, con `XlsxWriter`): los mismos filtros, en cinco hojas: resumen, por mercado, calibración, detalle de cada opción e informes de backtest con su veredicto tal cual.
- **Estado de las API** (`GET /admin/sports/status`), en `/admin/deportes`: por proveedor y paso, la última vez que salió bien, el error y las consultas del día; las del historial, lo que queda del vivo y los partidos por volver a pedir.
- **Queda aparte** (R4): vista previa y revertir un cambio, y el botón "Ejecutar backtest". El informe se sigue corriendo por script.

#### Revisión final del cliente (2026-12-30)

Documento de 18 páginas del 28 y 29 de diciembre. Diseño en `docs/superpowers/specs/2026-12-30-deportes-revision-final-design.md`, con lo que se pidió y no se construye. No cambia modelos, umbrales, el orden de las opciones ni la cuota máxima interna. Donde contradice a lo de arriba, rige esto. **Construido** (2026-12-30; migraciones `a9d3e7b1c524`, `b4e8d2f6a713` y `c7a1f5e3d982`):

- **Estados de las cuotas** (`odds_state`): "Pendiente de cuotas", "Cuotas no disponibles" si se pidieron y no llegaron, y "Actualizando cuotas" solo si están vencidas y la ingesta las está renovando. "Pendiente de análisis" queda para cuando faltan estadísticas. `/admin/deportes` cuenta los partidos de hoy con cuotas vencidas.
- **Una sola tarjeta** (`OptionBody`). El nivel se llama "Valor estadístico alto, medio o bajo", con la nota "Mide el valor de la cuota, no la probabilidad de acertar.", y el medio va en amarillo. "Probabilidad estimada" reemplaza a "Probabilidad de acertar", con "No asegura resultados.". En "Analizar mi apuesta" el título es siempre "Tu apuesta: …" y el veredicto va en "¿Qué dice el bot?". La línea "No es una predicción." va bajo el título, no al pie.
- **"¿Por qué se recomienda?"**: dos datos a la vista, también si van en contra; "Estadísticas relevantes" si no se recomienda. Los promedios van en el detalle.
- **"Ver análisis detallado"** dice las casas consultadas, los partidos usados, cómo sale el valor de la cuota y si el mercado se midió contra las cuotas. Ese estado sale de `MEASURED_AGAINST_ODDS` (hoy, el 1X2 y el hándicap asiático).
- **"Otras opciones y mercados"**: un bloque por mercado, equipo y tiempo (`lib/sports-blocks.ts`), y abrir uno cierra el anterior. Dos opciones por bloque; la tercera, solo si también se recomienda. Al final, "Mercados que no se pudieron evaluar", con su motivo.
- **Buscador**: las coincidencias salen debajo del texto, de todos los días. `GET /sports/competitions` da el catálogo de ligas encendidas con su próximo partido. En el tenis se elige el torneo (`sports_events.tournament`, que se llena con la ingesta siguiente al despliegue).
- **Formulario y combinadas**: "Equipo(s)", "Tiempo de juego", "Más o menos", "Cantidad de…" y "Cuota de tu casa". Cada selección completa queda en una fila, con "Editar" y "Quitar".
- **Mis estadísticas**: primero los conteos y la efectividad; "Capital" plegado; "Período de registro" en "Todas" por defecto, y el saldo solo con una etapa elegida; el historial se filtra por estado, deporte y mercado.
- **Árbitro**, en el detalle de faltas y amarillas: su nombre y su promedio en la liga, desde cinco partidos. Si no se conoce, "Árbitro sin confirmar". El modelo ya lo usaba.
- **Amarillas con línea de cuarto** (2,25 o 2,75), del partido completo y solo en "Analizar mi apuesta": las del proveedor se siguen descartando. La estimación es el promedio de las dos líneas vecinas, igual que lo que paga la liquidación. Sin medir.
- **Fuera de deportes**: el aviso único en Inicio; "Eliminar mesa" (`game_sessions.hidden_at`), que la cierra, la quita de la lista de la ruleta y la deja en "Mi historial" sin borrar nada; el aviso en la descripción de la ruleta; y un solo contacto de soporte, `@analista_spg`. Los términos y la política de datos publicados siguen nombrando a `@emi_1997`: cambiarlos pide una versión nueva.

#### Faltas del primer tiempo y valor ajustado (2026-12-30)

Dos pedidos del cliente, aprobados por el usuario ese día.

- **Faltas del primer tiempo**: solo en "Analizar mi apuesta", en sencillas y combinadas, con la cuota del usuario. Sin medir.
  - **Estimación** (`counts.CountShare`, versión 2 de `football.fouls`): la del partido completo por 0,45, con la misma dispersión. La parte se midió en 119 partidos de 18 ligas (45,1 % ± 1,9; χ² entre ligas 8,0 con 17 grados; la variación entre partidos es 0,93 veces la de un reparto binomial). El partido completo no cambia.
  - **Dato final** (`sports_ingest._step_first_half_fouls`): el proveedor puede retirarlo después del partido, así que la ingesta lo lee en el segundo tiempo y lo guarda. Cada partido, una vez, entre los minutos 75 y 95 desde el inicio; con una apuesta o un análisis pendiente de ese mercado, en cada corrida entre los 55 y los 180. Solo se guarda si el segundo tiempo ya empezó y los dos tiempos suman el partido. Si el resultado lo trae, ese queda.
  - Sin el dato a los 7 días, se devuelve, como en los demás mercados.
  - **No se contrató otro proveedor.** Sportmonks costaría unos 219 a 249 € al mes para 60 competiciones, y su documentación no confirma que las estadísticas por tiempo incluyan las faltas. Antes de pagarlo, medir en qué ligas falta el dato.
- **"Valor estadístico ajustado"** (gris): la cuota paga entre un 5 % menos de lo que justifica la estimación y el mínimo del mercado (`Shortfall.near`, `NEAR_MARGIN`). Antes salía como "bajo", igual que una cuota claramente mala, y eso golpeaba sobre todo a las cuotas bajas. En 3.498 partidos del 1X2, el "bajo" pasa del 97 % al 55 % de las opciones con cuota de menos de 1,30, y del 73 % al 50 % de todas.
  - **No cambia ninguna decisión**: no se recomienda, no lleva "Apostar", y en la base sigue siendo la banda `none`. Alto y medio conservan su exigencia.
  - En una combinada el margen se multiplica con cada selección (0,95 por cada una), como el de la casa.
  - Vale en los tres modos: la misma cuota no puede ser "ajustada" en una pantalla y "baja" en otra.

#### Ajustes finales de interfaz (2026-12-31)

Documento del cliente de 6 páginas, del 30 de diciembre. Solo presentación: no cambia modelos, umbrales, el orden de las opciones ni la API de análisis (se agrega `GET /sports/events/{id}`). Diseño en `docs/superpowers/specs/2026-12-31-ajustes-finales-interfaz-design.md`. Donde contradice a lo de arriba, rige esto.

- **Tarjeta**: título dorado arriba de los escudos; nivel a lo ancho; las cifras grandes en dorado `#E6AB2F`; un solo aviso; "¿Por qué se recomienda?" dentro de "Ver análisis detallado", que el mismo botón abre y cierra; y las reglas de devolución detrás de un enlace.
- **"No asegura" en lugar de "no garantiza"**: el texto del cliente trae "garantiza", que no va ni en negativo (usuario, 2026-12-21).
- **"¿Qué dice el bot?"**: los tres textos del cliente (alto, medio y bajo); el ajustado conserva el suyo. Con un límite de capital alcanzado no dice que la recomienda. En una combinada va uno, el del conjunto.
- **Otros mercados**: dos opciones como mucho; el título tocado no salta al cerrar el de arriba; "Mercados no evaluados" en dos grupos; y "Analizar mi apuesta" con el partido ya elegido.
- **Recomendaciones del día**: "Todos" muestra la vigente de cada deporte. La general (`GET /sports/daily/overall`) sigue diciendo cuál es la mejor de todas, pero la pantalla usa su lista `sports`. En vivo el título es "Mejor apuesta en vivo": es otra recomendación y se mide aparte.
- **Inicio, menú y ruleta**: nombre del cliente y títulos de las funciones en dorado, resultado de los 7 días en verde o rojo, ícono nuevo de la ruleta y "Eliminar mesa" en dorado.

#### Capital por etapas y movimientos (2026-12-22)

Pedido por el usuario: el capital inicial se podía cambiar, pero lo ganado y lo perdido quedaba fijo. Diseño completo en `docs/superpowers/specs/2026-12-22-deportes-capital-etapas-design.md`.

- **Etapas** (`sports_bankroll_stages`): la cuenta real y la simulada tienen las suyas, con una sola abierta. Empezar otra cierra la actual con su resultado y lleva las apuestas pendientes a la nueva. **Se abre de inmediato, también con el límite de pérdida alcanzado**: se propuso una espera de 24 horas y el usuario no la quiso.
- **Movimientos** (`sports_bankroll_movements`): recargas y retiros que anota el usuario; la plataforma no mueve dinero. Cambian el saldo, nunca el resultado, el rendimiento ni lo que queda del límite. Se anulan, no se borran.
- **El límite de pérdida es por etapa** y sale del resultado de las apuestas. La moneda y los límites siguen siendo comunes a las dos cuentas.
- **El capital inicial** se escribe la primera vez. Después solo cambia mientras la etapa no tenga apuestas con monto ni movimientos.
- **Estadísticas e historial** aceptan `stage`. Con todas las etapas no hay saldo ni evolución.
- **Rutas**: `POST /sports/bankroll/movements`, `POST /sports/bankroll/movements/{id}/void` y `POST /sports/bankroll/stages`. Esta última dice qué etapa ve el usuario y si está sin usar, y responde 409 `stage_changed` si algo cambió: un doble clic no abre dos, y una pantalla vieja no cierra una etapa sin mostrar el aviso.
- **Datos anteriores**: la migración `c9e5a2b7d384` los deja como etapa 1, con el mismo saldo.

## 9. Orden de construcción

Como en `CLAUDE.md`: no se avanza a un paso sin que el anterior tenga tests o una verificación manual funcionando. El orden pone primero lo que bloquea cobrar.

| # | Paso | Por qué en este lugar | Hecho cuando |
|---|---|---|---|
| 0 | **Preparación del stack** (§13) | Hay vulnerabilidades críticas abiertas en el frontend y no hay CI; las dos cosas se cierran antes de escribir código que maneja dinero. | Lista "Fase 0 hecha cuando" de §13.5 completa. |
| 1 | **Correo + verificación + restablecimiento + `token_version`** (§5) | Sin correo no hay recibos, avisos de cobro fallido ni recuperación de cuenta, y verificar el correo es requisito para pagar. | Tests de §5.8 en verde; correo real recibido desde el SMTP elegido. |
| 2 | **Legal**: documentos versionados, consentimientos en el registro, páginas públicas, onboarding (§6). La página de Juego Responsable se descartó el 2026-10-08 | No se puede cobrar sin T&C y política de datos aceptados. | Registro sin consentimientos → rechazado; versión nueva → re-aceptación. |
| 3 | **Modelo de acceso** (`has_access`, `RequireAccess`, migraciones de `access_type`) (§2) | Sin esto el pago no compra nada. Se hace antes de Wompi para probarlo con accesos manuales. | Tests de §2.4 en verde, incluido el que recorre todos los routers. |
| 4 | **Planes y cupones**: modelo, `billing/pricing.py`, CRUD en el admin, página `/planes` (§3.2, §3.3, §4.4, §4.5) | Wompi necesita algo que cobrar. | Cotizaciones correctas en todos los casos de cupón. |
| 5 | **Wompi**: alta, webhook, reconsulta, renovación, reintentos, cancelación, cambio de tarjeta, `/cuenta` (§3) | Es el núcleo del negocio y depende de 1-4. | Los 12 casos de §3.9 en verde + flujo completo probado a mano en el sandbox. |
| 6 | **Admin dashboard completo**: secciones, auditoría, resumen (§4) | Con dinero real circulando, operarlo y auditarlo es obligatorio. | Toda acción de acceso o dinero deja fila en `admin_audit_log`. |
| 7 | **Generalización multijuego** + fixture de dados (§7) | No bloquea vender ruleta; sí bloquea agregar juegos. | Tests de §7.6 en verde; la ruleta funciona igual en la ruta nueva. |
| 8 | **Base de deportivas** (§8) | Solo estructura y respuestas a §8.3. | Preguntas de §8.3 respondidas por el usuario y documentadas. **Documentadas el 2026-10-15 en §8.4**, con la n.º 1 y la n.º 6 como pendientes (§10 n.º 13 y 14). |
| 9 | **Lanzamiento comercial** | Con todo construido, lo que falta es operativo y no de código. | La lista "Antes del lanzamiento comercial" de abajo, completa. |

Dos precisiones sobre el orden (2026-10-05):

- **`admin_audit_log` (§4.6) se crea en el paso 3, no en el 6.** Otorgar o retirar acceso manual ya es una acción auditable, y el paso 3 se prueba justamente con accesos manuales. Desde ese paso, toda acción de admin sobre acceso escribe su fila.
- **Las pantallas de admin de cada área nacen con su paso**: `/admin/legal` en el 2, `/admin/planes` y `/admin/descuentos` en el 4. El paso 6 las reúne bajo la navegación lateral y agrega usuarios, suscripciones, pagos, auditoría y resumen.

Trámites con tiempo de espera externo, que se inician al empezar la Fase 0 y no cuando su paso llega:

- Cuenta de comercio en Wompi: llaves de sandbox y aprobación para producción (bloquea el paso 5).
- Abogado para los textos de §6 (bloquea el lanzamiento, no la construcción: se construye con textos de borrador).
- Compra del dominio, proveedor SMTP y registros DNS (bloquea el cierre del paso 1; mientras tanto se trabaja con `ConsoleEmailSender`).

Antes del lanzamiento comercial, además: probar el flujo completo en el sandbox de Wompi, configurar SPF/DKIM/DMARC del dominio remitente, programar el cron de renovaciones en Dokploy, restaurar un respaldo de la base en un entorno de prueba para confirmar que sirve, que un abogado haya revisado los textos de §6, y el aviso por correo de versiones nuevas de los documentos legales (§6.7). El estado de cada punto está en `HOJA_DE_RUTA.md` §5 (paso 5.6, desde el 2026-10-23; la historia del paso 9 en §6) y los pasos a mano en `DESPLIEGUE.md`, "Antes del lanzamiento comercial". El 2026-10-19 el usuario sumó a la lista el acabado del frontend (404, metadatos, `robots.txt`, `sitemap.xml`, móvil, estados de carga y errores de formulario) y una revisión de seguridad (llaves en los registros, aislamiento por cuenta, autenticación, manipulación de campos, cookies de sesión, rate limiting, bots, consultas, validación, cabeceras, HTTPS y dependencias).

---

## 10. Decisiones pendientes

Lo que este documento no puede cerrar y necesita respuesta del usuario (o de un abogado o contador):

| # | Decisión | Propuesta por defecto (la más conservadora) |
|---|---|---|
| 1 | Qué pasa con los usuarios `trial` actuales al activar el control de acceso | **Resuelta (2026-10-08): pasan a `invited` sin vencimiento**, sin correo de aviso. El administrador les retira el acceso a mano cuando exista el pago. La propuesta original (14 días y correo) se descartó porque el pago podía no estar listo en ese plazo. |
| 2 | Planes y precios iniciales (mensual, trimestral, anual; montos en COP) | **Resuelta (2026-10-09): dos planes**, mensual de 100.000 COP y de dos meses de 150.000 COP. No hay plan anual. El precio de referencia de 30 USD que se decidió el 2026-10-08 se descartó: se muestra y se cobra solo en COP. Ver §3.10. |
| 3 | Medios de pago que no se pueden tokenizar (PSE, transferencias) | **Cambia (2026-10-08):** con el pago manual mes a mes (§3.10) estos medios sí se pueden ofrecer: cada pago compra un período, sin tokenizar nada. **Resuelta (2026-10-13):** el pago manual usa el Web Checkout de Wompi, que ofrece los medios que el comercio tenga habilitados en su panel; se encienden y se apagan allá, no en el código. Ver §3.12. |
| 4 | Facturación electrónica ante la DIAN | **Resuelta (2026-10-20): hay obligación de facturar.** Cada pago aprobado lleva una factura electrónica (a cada comprador con su nombre y su documento, decidido el 2026-11-06: n.º 17), emitida con **Siigo** por su API (Dataico entre el 2026-10-23 y el 2026-11-05, descartado). Un pago en euros se factura en pesos con la tasa del día del pago (§3.17). El recibo por correo sigue siendo una constancia de pago, no una factura. **Sin construir.** El diseño propuesto y lo que falta antes de construir (IVA, cómo le llega la factura al cliente, la documentación oficial de la API de Siigo y sus credenciales; la cuenta de Siigo ya existe desde el 2026-11-05) están en §3.17. Bloquea el lanzamiento. |
| 5 | Si un cambio de precio del plan se traslada a las suscripciones vigentes | **Resuelta (2026-10-14): se construye la acción** (construida ese día, §4.10), en una entrega propia del paso 6, después de la 1: aviso por correo 30 días antes de cobrar el precio nuevo, a todas las suscripciones vigentes del plan en los dos modos (no a las canceladas), y el cupón que todavía descuenta sigue descontando sobre el precio nuevo. El plazo lo confirma el abogado. Ver §4.8. |
| 6 | Cupón que deja el total en cero (100 % de descuento) | **Resuelta (2026-10-09): no se permite.** El porcentaje va de 1 a 99 y un cupón de monto fijo que cubra todo el precio no aplica; una cortesía total se da como acceso `invited` desde el admin. Ver §3.11. |
| 7 | Reembolsos: manuales en el panel de Wompi o integrados por API | **Resuelta (2026-10-14): manuales en Wompi y registrados en el admin**, sin cambiar el pago ni el acceso. Una anulación (que Wompi sí reporta como estado de la transacción) retira sola el período que el pago había comprado. Ver §4.8. |
| 8 | Textos legales definitivos | Los redacta o revisa un abogado; el equipo entrega la estructura de §6.5. |
| 9 | Proveedor SMTP concreto | **Resuelta (2026-10-05): Resend**, enviando desde un subdominio propio. Resend confirmó que su política de uso admite el producto y el correo quedó encendido el 2026-10-07. Ver §13.6 y `DESPLIEGUE.md`. |
| 10 | Correo y responsable que figuran en la política de datos | **Correo resuelto (2026-10-07): `sebas.analisis.ia.com@gmail.com`**, una cuenta de Gmail, separada del remitente transaccional; no hay buzón en Hostinger. El responsable sigue pendiente: el usuario decidió el 2026-10-08 no ponerlo todavía, y los borradores publicados lo llevan como `[PENDIENTE]`. Bloquea el lanzamiento. |
| 11 | Servicio de monitoreo de errores | **Resuelta (2026-10-05): GlitchTip autohospedado** en el mismo VPS. Ver §13.6. |
| 12 | Mejoras opcionales de §13.4 (`ruff`/`mypy`, cabeceras CSP, refresh token en cookie) | `ruff` y `mypy`: **resueltas (2026-10-06)**, en el CI. Cabeceras CSP y refresh token en cookie: no se hacen hasta que el usuario lo diga. **El 2026-10-19 el usuario puso las cabeceras de seguridad y la protección de las cookies de sesión en la lista del paso 9**: las cabeceras se construyen en ese paso; el refresh token en cookie se decide ahí, porque hoy no hay cookies de sesión (los tokens viven en `localStorage`). **Resuelta (2026-10-20):** las cabeceras se construyeron, con una CSP con nonce (`frontend/proxy.ts`, `lib/csp.ts`). El refresh token **no** pasa a una cookie: los tokens siguen en `localStorage`, y lo que los protege es que la CSP no deja correr un script inyectado. Una cookie exigiría CORS con credenciales y protección CSRF, porque la API está en otro dominio. Los tests de frontend ya están decididos (§13.3). |
| 13 | Deportes: proveedor de calendario, resultados y cuotas, y presupuesto mensual (§8.3 n.º 1) | **Cerrada el 2026-12-03 por el usuario**: el proveedor se usa sin esperar su licencia por escrito (§8.5, "Respuesta del cliente"); queda elegirlo y contratarlo. Lo de antes: no se elige hasta que se vaya a construir deportes. Requisito: confirmación por escrito de que la licencia permite el uso comercial en un producto de pago; sus cuotas, solo para el backtest interno salvo que la licencia permita mostrarlas. Ver §8.4. Bloquea construir deportes, no el lanzamiento de la ruleta. **Desde el 2026-11-24 (§8.5)**: bloquea las etapas 2 y 3 de la Fase 6, no el backtest de la etapa 1, que usa un conjunto histórico propio. **El 2026-11-27** el usuario le propuso al cliente api-sports.io, solo para fútbol, baloncesto y voleibol (§8.5, "Requerimientos del cliente y proveedor propuesto"); falta la respuesta del cliente, el precio por deporte leído de su página y la licencia por escrito. |
| 14 | Deportes: si el análisis deportivo por suscripción requiere autorización de Coljuegos, qué avisos exige y si se puede usar la palabra "pronóstico" (§8.3 n.º 6) | **Descartada el 2026-12-03 por el usuario**: no se espera el concepto del abogado (§8.5, "Respuesta del cliente"). Lo de antes: lo responde el abogado. Mientras tanto se supone que podría requerirla, y deportes no sale sin concepto escrito. Ver §8.4. Bloquea que salga deportes, no el lanzamiento de la ruleta. **Desde el 2026-11-24 (§8.5)**: bloquea las etapas 2 y 3 de la Fase 6. |
| 15 | Qué exige Wompi, y PCI DSS, con un formulario de tarjeta propio (§3.16) | **Superada (2026-10-23):** Wompi salió y el formulario propio con él (§3.18). La pregunta pasa a la pasarela nueva (n.º 16). Lo que decía: preguntarle a Wompi antes de lanzar. Con el widget la tarjeta se escribía en una ventana de Wompi; con el formulario propio se escribe en nuestra página, y en general eso amplía lo que el comercio tiene que cumplir (de SAQ A a SAQ A-EP). Bloquea el lanzamiento, no la construcción en sandbox. |
| 16 | Pasarela nueva: las respuestas de Tipster Page al anexo técnico (medios y monedas, cobro por un monto propio, página alojada, tokenización o recurrencia suya, firma de los webhooks, id de evento, reconsulta, reembolsos, contracargos, sandbox, seguridad de pagos) | Pendiente de Tipster Page (anexo enviado el 2026-10-22). Decide el diseño del paso 5.3: si se conserva el calendario de cobros propio, la moneda de cobro, la forma de `PaymentSourceType` y `acceptance()`, sus orígenes en la CSP y las protecciones de arranque que salieron con Wompi (§3.18). Bloquea vender (5.3). |
| 17 | A quién va la factura electrónica: a consumidor final, o con el nombre y la identificación del cliente | **Resuelta por el usuario (2026-11-06): a cada comprador, con su nombre, su documento y todos los datos que pida Siigo; nunca a consumidor final.** Se piden al pagar (`/planes/pagar`; desde el 2026-12-18 los nombres, el documento y el país, al registrarse), con los tipos de documento aprobados por el usuario; Siigo exige además la dirección y la ciudad, que da el cliente. Falta la política de datos v2 (5.5) y lo que se conserva al eliminar la cuenta. §3.17, punto 8 del diseño del 5.4. |

---

## 11. Endpoints nuevos

```
Auth:      POST /auth/verify-email          POST /auth/resend-verification
           POST /auth/forgot-password        POST /auth/reset-password
           POST /auth/change-password        POST /auth/change-email
           PATCH /auth/me                    DELETE /auth/me
           GET  /auth/me/export
           (GET /auth/me suma el campo access)

Legal:     GET  /legal/:kind                 (última versión publicada, pública)
           GET  /legal/pending               (documentos que el usuario debe aceptar)
           POST /legal/accept                {legal_document_ids}

Billing:   GET  /plans                       (pública)
           POST /billing/quote               {plan_id, coupon_code?}   (con sesión)
           GET  /billing/availability        (pública: si hay pasarela configurada)
           GET  /billing/acceptance          (los contratos de la pasarela que se aceptan al guardar un medio)
           POST /billing/subscriptions       {plan_id, coupon_code?, renewal_mode?, payment_source_token?,
                                              payment_source_type?, acceptance_token?, personal_data_token?}
           GET  /billing/subscription
           POST /billing/subscription/cancel
           POST /billing/subscription/resume
           PUT  /billing/payment-method      {payment_source_token, payment_source_type,
                                              acceptance_token, personal_data_token}
           DELETE /billing/payment-method    (pasa a pago manual)
           GET  /billing/payments            GET /billing/payments/:id

Webhooks:  POST /webhooks/payments           (sin JWT; autenticado por firma. Era /webhooks/wompi hasta §3.18)

Admin:     GET  /admin/overview
           GET  /admin/users?query&filters&cursor     GET /admin/users/:id
           PATCH /admin/users/:id/access     PATCH /admin/users/:id/role
           PATCH /admin/users/:id/status     POST  /admin/users/:id/force-password-reset
           POST /admin/users/:id/resend-verification
           GET  /admin/users/:id/sessions     GET   /admin/sessions/:id   (solo lectura; §4.9, 2026-12-07)
           (force-password-reset lleva {reason}; ver §4.9)
           GET  /admin/subscriptions         GET   /admin/subscriptions/:id
           PATCH /admin/subscriptions/:id    {action: extend|cancel_at_period_end|cancel_now, days?, reason}
           GET  /admin/payments              GET   /admin/payments/:id
           POST /admin/payments/:id/requery  {reason}
           POST /admin/payments/:id/refunds  {amount_cents, refunded_at, provider_refund_id?, reason}
           GET|POST /admin/plans             PATCH /admin/plans/:id
           GET|POST /admin/plans/:id/price-transfer   {reason}   (§4.10)
           PUT  /admin/plans/:id/games       {game_ids, reason}   (§7.7; vacio = todos)
           GET  /admin/price-changes         POST  /admin/price-changes/:id/cancel   {reason}
           GET|POST /admin/coupons           PATCH /admin/coupons/:id
           GET  /admin/coupons/:id/redemptions
           GET|POST /admin/legal-documents   PATCH /admin/legal-documents/:id
           POST /admin/legal-documents/:id/publish
           GET  /admin/audit-log
           GET  /admin/games?status&module&q&limit&offset   (§7.7)
           (los de juegos y variantes existentes suman los campos de §7.2;
            GET /games pasa a ser el menu paginado, con el acceso de cada juego)
```

Todos los endpoints de juego existentes (`games`, `sessions`, `suggestions`, `recommendations`, `bankroll`, `bets`) pasan a exigir `RequireAccess` (§2.1).

---

## 12. Variables de entorno nuevas

Se agregan a `backend/.env.example` (solo nombres) y a la sección de variables de `docs/DESPLIEGUE.md`.

| Variable | Uso |
|---|---|
| `FRONTEND_BASE_URL` | Base de los enlaces en los correos (`https://sebasanalisis.com`). |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD` | Servidor de correo. |
| `SMTP_FROM` | Remitente (`Sebasanálisis <no-responder@…>`). |
| `SMTP_USE_TLS` | `true` en producción. |
| `EMAIL_BACKEND` | `smtp` \| `console` \| `file` (solo tests de punta a punta). |
| `EMAIL_FILE_DIR` | Carpeta donde `FileEmailSender` escribe los correos. Solo con `EMAIL_BACKEND=file`. |
| `PAYMENT_PROVIDER` | `none` (por defecto: sin pasarela, el pago apagado) \| `fake`, una pasarela simulada solo para desarrollo y tests de punta a punta (§3.12). Las `WOMPI_*` salieron con Wompi (§3.18); la pasarela nueva trae las suyas en el 5.3. |
| `API_PUBLIC_URL` | Solo con `PAYMENT_PROVIDER=fake`: dónde responde la API, para el enlace de la pasarela simulada. |
| `FORWARDED_ALLOW_IPS` | Direcciones del proxy de Dokploy de las que uvicorn acepta `X-Forwarded-For` (§13.1). |
| `SENTRY_DSN` | DSN del proyecto de la API en GlitchTip (§13.6). Vacío = desactivado (desarrollo y tests). |
| `NEXT_PUBLIC_SENTRY_DSN` | DSN del proyecto del frontend en GlitchTip. Va como build argument, igual que `NEXT_PUBLIC_API_BASE_URL`. |

Un despliegue nunca debe quedar con llaves de sandbox de la pasarela en producción. El arranque de la API registra en el log (sin mostrar ninguna llave) con qué pasarela quedó configurada.

---

## 13. Fase 0: preparación del stack

Revisado contra el código el 2026-10-05. No agrega funcionalidad: deja el proyecto en condiciones de recibir código que maneja dinero y datos personales. El stack no cambia de fondo (FastAPI, SQLAlchemy, PostgreSQL, Next.js, Tailwind).

### 13.1 Cambios necesarios

| # | Cambio | Por qué |
|---|---|---|
| 1 | **Subir `next` y `react`** a la última versión estable parchada. Hoy: `next 15.1.4`, `react 19.0.0`. | `npm audit --omit=dev` reporta severidad crítica, incluida ejecución remota de código sin autenticación en el protocolo de React Server Components (GHSA-9qr9-h5gf-34mp) y un bypass de autorización en middleware (GHSA-f82v-jwr5-mffw). Aplica también al despliegue actual del MVP, no solo a la Fase 4. |
| 2 | **IP real del cliente detrás del proxy.** `docker-entrypoint.sh` levanta uvicorn con `--proxy-headers --forwarded-allow-ips "$FORWARDED_ALLOW_IPS"`. | `auth.py` toma la IP de `request.client.host`. Detrás del proxy de Dokploy esa es la IP del proxy: el rate limit quedaría compartido entre todos los usuarios, y las IP de `user_consents` y `admin_audit_log` serían inútiles como evidencia. Nunca se confía en `X-Forwarded-For` de un origen que no sea el proxy. |
| 3 | **CI con GitHub Actions** (`.github/workflows/ci.yml`). Hoy no existe. | Corre en cada push: `pytest` con un servicio de PostgreSQL 16, `alembic upgrade head` sobre base limpia seguido de `alembic downgrade -1`, `npm run typecheck`, `npm run lint`, la comprobación de tipos generados (§13.2), `npm audit --omit=dev` y `pip-audit`. |
| 4 | **`httpx` pasa de `requirements-dev.txt` a `requirements.txt`.** | El cliente de Wompi lo usa en producción. Toda llamada lleva timeout explícito. Se hace en el paso 5, se anota aquí para que no se olvide. |
| 5 | **`jinja2`** para las plantillas de `backend/app/emails/`, con autoescape activado. | Los correos incluyen datos del usuario (nombre). El envío usa `smtplib` y `email.message` de la librería estándar: no se agrega dependencia para SMTP. Entra en el paso 1. |
| 6 | **`react-markdown`** para renderizar los documentos legales. | No interpreta HTML crudo por defecto, que es lo que exige §6.2. No se le agrega `rehype-raw`. Entra en el paso 2. |
| 7 | **Monitoreo de errores** en backend y frontend con GlitchTip (§13.6). | Un webhook que falla o un job de renovación que no corre es dinero perdido sin que nadie lo vea. Debe estar activo antes del paso 5. |
| 8 | **Playwright instalado** con un test de humo (§13.3). | Deja la infraestructura de tests de punta a punta lista para que cada paso sume su flujo. |

### 13.2 Generador de tipos (decidido el 2026-10-05)

Reemplaza la sincronización manual de `frontend/lib/types/` con los schemas Pydantic. La Fase 4 agrega cerca de 45 endpoints y mantenerlos a mano no escala.

**Cómo funciona:**

1. `backend/scripts/export_openapi.py` importa la app y escribe `app.openapi()` en `frontend/lib/api/openapi.json`, con las claves ordenadas para que el diff sea estable. No levanta el servidor ni toca la base.
2. `openapi-typescript` (devDependency del frontend) convierte ese archivo en `frontend/lib/api/schema.d.ts`.
3. Un solo comando hace las dos cosas: `npm run gen:types`.
4. **Los dos archivos generados se commitean.** Así el diff de un cambio de schema se ve en la revisión, y el build del frontend en Dokploy no necesita Python.
5. El CI vuelve a generar y corre `git diff --exit-code` sobre esos dos archivos: si alguien cambió un schema y no regeneró, el CI falla.

**Reglas:**

- Los archivos generados no se editan a mano.
- Todo endpoint declara su `response_model` (o su tipo de retorno): un endpoint sin él aparece en el OpenAPI sin forma, y el frontend volvería a tiparlo a mano.
- Los enums se declaran como `Literal` o `Enum` en Pydantic, para que lleguen al cliente como uniones y no como `string`.
- Todo schema hereda de `ApiModel` (`backend/app/schemas/base.py`), no de `BaseModel` (decidido el 2026-10-06). Sin eso, un campo de respuesta `X | None = None` se publica como opcional y el tipo generado dice que puede faltar, cuando la API siempre lo envía con `null`. Fue la única diferencia que la migración encontró entre los tipos manuales y el backend: 49 campos. Efecto secundario: un modelo que se usa a la vez en una petición y en una respuesta se publica dos veces (`-Input` y `-Output`); `lib/types/` reexporta la versión de salida.
- El generador evita que los tipos se desincronicen, pero **`apiFetch` sigue sin validar en runtime**. Un backend desplegado con una versión distinta a la del frontend todavía puede romper una pantalla; por eso backend y frontend siguen saliendo del mismo commit (`docs/DESPLIEGUE.md`).

**Migración** (parte de la Fase 0, sin cambiar comportamiento):

1. Generar `schema.d.ts` contra la API actual.
2. Cada archivo de `frontend/lib/types/*.ts` pasa a reexportar el tipo generado con el nombre que ya usan los componentes (`export type SessionResponse = components["schemas"]["SessionResponse"]`). Los componentes no se tocan.
3. `npm run typecheck` señala cada lugar donde el tipo manual ya se había desviado del backend. Cada diferencia se revisa y se corrige; son errores que hoy existen sin verse.
4. La skill `.claude/skills/api-schema-sync` se reescribe: su instrucción pasa a ser "corre `npm run gen:types` y commitea", y `CLAUDE.md` se actualiza para decir lo mismo.

### 13.3 Tests de frontend con Playwright (decidido el 2026-10-05)

Hoy el frontend no tiene ningún test. Se agregan tests de punta a punta (navegador real contra la API y una base de test), no tests unitarios de componentes: lo que interesa cubrir son los flujos donde un error cuesta una venta o un problema legal.

| Flujo | Se escribe en | Corre en CI |
|---|---|---|
| Humo: iniciar sesión, abrir una mesa, registrar un giro y ver la tarjeta de recomendación | Fase 0 | Sí |
| Registro con consentimientos → correo de verificación → cuenta verificada | Paso 1 (consentimientos se suman en el 2) | Sí |
| Restablecer contraseña y comprobar que la sesión anterior quedó cerrada | Paso 1 | Sí |
| Versión nueva de los términos → la mesa pide re-aceptar → se acepta y se entra | Paso 2 | Sí |
| Cuenta sin acceso → ve la página de planes y no la mesa | Paso 3 | Sí |
| Checkout completo contra el sandbox de Wompi | Paso 5 | **No**: se corre a mano antes de cada despliegue que toque pagos, con las llaves de sandbox. Depende de un servicio externo y no debe tumbar el CI. |

- Viven en `frontend/e2e/`, con `npm run test:e2e`.
- El CI levanta PostgreSQL, la API (con `EMAIL_BACKEND=file`) y el frontend ya construido; Playwright lee el enlace del correo desde `EMAIL_FILE_DIR` (§5.5).
- Los tests no comparten estado: cada uno registra su propio usuario.
- Los tests de punta a punta **no reemplazan** los de API de §2.4, §3.9, §5.8 y §7.6: las reglas de acceso y de dinero se prueban en el backend, que es donde se deciden.

### 13.4 Mejoras opcionales (sin decidir, #12 de §10)

| Mejora | Qué aporta | Cuándo convendría |
|---|---|---|
| `ruff` y `mypy` en el backend, dentro del CI | Errores de tipos y de estilo antes de la revisión. | **Hecho en la Fase 0 (decidido el 2026-10-06).** `ruff` revisa todo el backend (solo lint, sin formateador); `mypy` en modo estricto revisa `app/engine/`, y `app/billing/` se le suma al crearse. Configuración en `backend/pyproject.toml`. |
| Cabeceras `Content-Security-Policy` en `next.config.ts` | Los tokens viven en `localStorage` y, desde el 2026-10-19, la tarjeta se escribe en un formulario de nuestra página (§3.16). Una CSP limita qué puede ejecutar la página y a dónde puede enviar datos. | Paso 5. Con el formulario propio conviene antes del lanzamiento; sigue siendo decisión del usuario (§10 n.º 12). |
| Refresh token en cookie `httpOnly` en vez de `localStorage` | Lo saca del alcance de un script inyectado. Cambia el flujo de auth y la configuración de CORS. | Después del lanzamiento. |

### 13.5 Lo que no se agrega

- **Redis, Celery o cualquier cola en la aplicación.** El job de renovaciones es un script con cron de Dokploy, protegido por `pg_try_advisory_lock` y por restricciones únicas (§3.5). El rate limit, si hiciera falta compartirlo entre procesos, va a una tabla de Postgres (§5.6). GlitchTip trae sus propios servicios internos (§13.6); son suyos y la aplicación no los usa.
- **SDK no oficial de Wompi.** El cliente es propio, sobre `httpx`, escrito contra la documentación oficial (§3.1).
- **Reescritura a async.** Los endpoints y SQLAlchemy siguen síncronos.
- **Servidor de correo propio en el VPS.** Ver §13.6.

**Fase 0 hecha cuando:** `npm audit --omit=dev` sin vulnerabilidades críticas ni altas; CI en verde en `main`; tipos generados y `lib/types/` reexportando desde ellos; rate limit de login probado con dos IP distintas detrás del proxy; test de humo de Playwright corriendo en el CI; un error provocado a propósito en la API y otro en el frontend aparecen en GlitchTip; skill `api-schema-sync` y `CLAUDE.md` actualizados.

### 13.6 Correo y monitoreo: servicios elegidos

#### Correo: Resend (decidido el 2026-10-05)

El dominio `sebasanalisis.com` y el VPS están en Hostinger. Tres piezas distintas, que no se mezclan:

| Pieza | Qué se usa |
|---|---|
| **Correo transaccional** (verificación, recibos, cobros fallidos) | Resend, por su relay SMTP. El código solo conoce las variables `SMTP_*` (§12): los valores de host, puerto y usuario se copian de la documentación vigente de Resend al configurarlo, y la contraseña es la API key. Cambiar de proveedor no toca código. |
| **Buzón de personas** (soporte y contacto de la política de datos) | `sebas.analisis.ia.com@gmail.com`, una cuenta de Gmail (decidido el 2026-10-07; antes se preveía un buzón de Hostinger sobre el dominio). |
| **DNS** | En el panel de Hostinger: registros SPF, DKIM y DMARC que entrega Resend al dar de alta el dominio. |

- **No se envía desde el VPS** (Postfix o similar): una IP de VPS sin reputación cae en spam, y un correo de verificación que no llega es un cliente que no puede pagar.
- **No se usa un buzón de personas como remitente transaccional** (ni el de Gmail ni uno de Hostinger): tienen límites de envío pensados para personas.
- **Subdominio remitente** (por ejemplo `correo.sebasanalisis.com`): separa la reputación del correo automático de la del dominio principal.
- **Política de uso aceptable**: el producto es adyacente a juegos de azar y varios proveedores restringen ese contenido. Se confirma por escrito con Resend antes de configurar el dominio, describiendo el servicio como lo que es: análisis estadístico por suscripción, que no recibe apuestas. Si la respuesta es negativa, se cambia a otro relay SMTP (Brevo, Amazon SES) cambiando solo las variables.
- **Límites del plan**: se revisan los topes diario y mensual del plan contratado contra el volumen esperado antes del lanzamiento; un tope diario alcanzado deja sin correo de verificación a quien se registre ese día.

#### Monitoreo de errores: GlitchTip autohospedado (decidido el 2026-10-05)

- GlitchTip habla el protocolo de Sentry: la API usa `sentry-sdk` y el frontend `@sentry/nextjs`, apuntando al DSN de GlitchTip. No se envía nada a un tercero.
- Se despliega en Dokploy como un servicio aparte (plantilla o Docker Compose de la documentación vigente de GlitchTip), con **su propia base de datos**, nunca la de la aplicación, y su subdominio (por ejemplo `errores.sebasanalisis.com`) con HTTPS. El registro de usuarios nuevos queda cerrado tras crear la cuenta de administrador.
- Dos proyectos: uno para la API y otro para el frontend, cada uno con su DSN (§12).
- **Datos que no salen de la aplicación**: `send_default_pii` desactivado, y un filtro `before_send` que quita cabeceras `Authorization`, cuerpos de `/auth/*` y de `/billing/*`, y el cuerpo crudo de los webhooks. Ni contraseñas, ni tokens, ni referencias de pago llegan al monitoreo.
- **Alertas**: correo al administrador ante un error nuevo en producción. GlitchTip envía sus alertas por el mismo SMTP.
- **Job de renovaciones**: cada corrida termina llamando a un monitor de tipo *heartbeat* en GlitchTip; si pasan dos horas sin recibirlo, alerta.
- **Límite de tenerlo en el mismo VPS**: si el VPS se cae, el monitoreo se cae con él y no avisa. Se preveía cubrirlo con un chequeo externo gratuito de disponibilidad sobre `GET /health` de la API y sobre la página de inicio; **el usuario decidió no hacerlo (2026-10-07)** y acepta ese límite. Antes de instalarlo se confirma que el VPS tiene memoria libre suficiente para GlitchTip además de la aplicación.
- Retención de eventos limitada (90 días) para que no llene el disco.
