# Despliegue en VPS con Dokploy

## Un solo repositorio

Sebasanalisis va en **un repositorio**, con `backend/` y `frontend/` dentro. No en dos.

La razon no es comodidad, es una regla que ya existe en el proyecto: los tipos
de TypeScript del frontend se generan desde la API (`npm run gen:types`) y se
commitean **en el mismo commit** que el cambio de schema, pero el frontend no
valida las respuestas al recibirlas (ver `.claude/skills/api-schema-sync`). Con
dos repositorios ese "mismo commit"
deja de ser posible: el backend puede mezclarse a produccion con un campo nuevo
mientras el frontend sigue apuntando al viejo, y nadie lo nota hasta que un
usuario ve la pantalla rota.

Dokploy no obliga a lo contrario: cada aplicacion apunta al mismo repositorio
con un *Build Path* distinto.

## Piezas a crear en Dokploy

Tres, dentro de un mismo proyecto:

| Pieza | Tipo en Dokploy | Build Path |
|---|---|---|
| Base de datos | PostgreSQL 16 | — |
| API | Application (Dockerfile) | `/backend` |
| Web | Application (Dockerfile) | `/frontend` |

La base como servicio nativo de Dokploy y no como contenedor propio: asi el
panel se encarga de los respaldos, que es justo lo que no conviene improvisar
con las sesiones y apuestas de los usuarios adentro.

## Variables de entorno

### API (`Environment`)

```
DATABASE_URL=postgresql+psycopg://USUARIO:CLAVE@HOST_INTERNO:5432/sebasanalisis
JWT_SECRET_KEY=<cadena aleatoria de 32 caracteres o mas, distinta a la de desarrollo>
JWT_ALGORITHM=HS256
ACCESS_TOKEN_EXPIRE_MINUTES=30
REFRESH_TOKEN_EXPIRE_DAYS=30
CORS_ORIGINS=["https://sebasanalisis.com"]
SEED_ADMIN_EMAIL=<correo real del administrador>
SEED_ADMIN_PASSWORD=<clave fuerte>
FORWARDED_ALLOW_IPS=<red del proxy de Dokploy, ver abajo>
SENTRY_DSN=<DSN del proyecto de la API en GlitchTip; vacio hasta instalarlo>
FRONTEND_BASE_URL=https://sebasanalisis.com
EMAIL_BACKEND=smtp
SMTP_HOST=smtp.resend.com
SMTP_PORT=587
SMTP_USER=resend
SMTP_PASSWORD=<API key de Resend>
SMTP_FROM=Sebasanálisis <no-responder@correo.sebasanalisis.com>
SMTP_USE_TLS=true
EMAIL_DAILY_LIMIT=80
TURNSTILE_SITE_KEY=<llave de sitio del widget de Cloudflare Turnstile>
TURNSTILE_SECRET_KEY=<llave secreta del mismo widget>
```

`JWT_SECRET_KEY` es obligatoria: vacia, de menos de 32 caracteres o con el
valor de ejemplo que tuvo `.env.example` (`cambia-esto-en-produccion`), la API
no arranca (`core/config.check_secrets`, auditoria del 2026-11-12). Se genera
con `python -c "import secrets; print(secrets.token_urlsafe(48))"`. Cambiarla
cierra la sesion de todas las cuentas. `SEED_ADMIN_PASSWORD` puede quedar
vacia despues de crear el administrador, pero con la clave de ejemplo
(`cambia-esta-clave`) la API tampoco arranca, y el seed no crea el
administrador ni sin ella ni con ella.

Las dos `TURNSTILE_*` van juntas o ninguna: sin ninguna, el registro, el ingreso
y el olvido de contrasena no piden la verificacion contra bots; con una sola, la
API no arranca. Como crearlas, en "Antes del lanzamiento comercial", paso 8.

Pagos: sin `PAYMENT_PROVIDER` (vale `none`) la API arranca con el pago apagado
y el acceso se da a mano. Con `PAYMENT_PROVIDER=tipsterpage` cobra con Tipster
Page y pide `TSPAY_API_BASE_URL`, `TSPAY_MERCHANT_CODE`, `TSPAY_AUTH_BEARER` y
`TSPAY_SECRET_KEY`, y `API_PUBLIC_URL` (la URL publica de la API: ahi llegan
los avisos de pago). El detalle esta en "Pagos con Tipster Page" abajo. Las
`WOMPI_*` y `PAYMENT_PROVIDER=wompi` salieron con Wompi; con
`PAYMENT_PROVIDER=wompi` la API ya no arranca.

`FRONTEND_BASE_URL` es la base de los enlaces que viajan en los correos
(verificar el correo, restablecer la contrasena). Es la direccion **publica del
frontend**, sin barra final. Si queda el `localhost` por defecto, los correos
salen con enlaces que no abren.

`EMAIL_BACKEND=smtp` con las `SMTP_*` es lo que esta puesto en produccion desde
el 2026-10-07; el detalle esta en "Correo" abajo. Con `EMAIL_BACKEND=console` (o
sin la variable) la API **no envia correo**: lo imprime en su log.

Tres cosas que se rompen en silencio si se copian de desarrollo o se dejan vacias:

- **`FORWARDED_ALLOW_IPS` es la red de Docker desde la que el proxy de Dokploy
  (Traefik) le habla a la API.** Sin ella, la API ve a todos los usuarios con la
  IP del proxy: el limite de intentos de login queda compartido entre todos, y
  las IP que se guarden como evidencia no sirven. Se saca en el VPS con:

  ```
  docker network inspect dokploy-network --format '{{range .IPAM.Config}}{{.Subnet}}{{end}}'
  ```

  y se pone tal cual, en formato CIDR (por ejemplo `10.0.1.0/24`). **No se pone
  `*`**: con `*` cualquiera que alcance el puerto de la API puede escribir la
  cabecera `X-Forwarded-For` y hacerse pasar por otra IP. Comprobacion despues
  de desplegar: fallar el login 5 veces desde un equipo deja bloqueado ese
  correo solo desde ese equipo; desde otra red (el celular con datos) el mismo
  correo todavia responde "credenciales invalidas" y no "demasiados intentos".

- **`DATABASE_URL` lleva el prefijo `postgresql+psycopg://`**, no `postgres://`.
  Dokploy muestra la cadena en el formato corto; hay que adaptarla.
- **`CORS_ORIGINS` es JSON**, con corchetes y comillas. Y va el dominio del
  frontend, no el de la API. Si queda el `localhost` de desarrollo, la API
  responde bien a `curl` pero el navegador bloquea cada peticion antes de que
  salga: la aplicacion se ve viva y no funciona nada.

### Web (`Build Arguments`, no `Environment`)

```
NEXT_PUBLIC_API_BASE_URL=https://api.sebasanalisis.com
NEXT_PUBLIC_SENTRY_DSN=<DSN del proyecto del frontend en GlitchTip; vacio hasta instalarlo>
```

Next.js incrusta las variables `NEXT_PUBLIC_*` en el JavaScript del navegador
**durante el build**, no las lee al arrancar. Puesta solo como variable de
entorno del contenedor no tiene ningun efecto: el sitio queda apuntando al
`http://localhost:8000` por defecto y ningun usuario puede entrar. Cambiar este
valor obliga a reconstruir, no basta con reiniciar.

Este proyecto guarda la sesion en `localStorage` y llama la API desde el
navegador, asi que la URL tiene que ser la **publica** de la API — la direccion
interna de Docker no le sirve al navegador del usuario.

Las dos tambien arman la politica de seguridad del sitio (CSP, `lib/csp.ts`): el
navegador solo habla con la API, con GlitchTip y con Turnstile. Si
cambia el dominio de la API o el DSN del frontend, hay que reconstruir; si no,
el navegador bloquea esas peticiones.

## Dominios

- `sebasanalisis.com` -> aplicacion Web, puerto 3000
- `api.sebasanalisis.com` -> aplicacion API, puerto 8000

HTTPS activado en ambos. Con la API en `http://` el navegador bloquea las
peticiones desde una web `https://` por contenido mixto.

## Migraciones y seed

Las migraciones corren solas en cada arranque (`backend/docker-entrypoint.sh`).
No hay que hacer nada.

El seed **no** corre solo, a proposito: reactiva las variantes de ruleta
(`active=True`), asi que en cada despliegue pisaria en silencio una variante que
el administrador haya desactivado. Se corre una sola vez, en la terminal de la
aplicacion API dentro de Dokploy. La terminal abre en `/` y el codigo esta en
`/app`: sin el `cd`, Python no encuentra los modulos (`No module named
'app.core'`).

```
cd /app
python -m app.db.seed
```

Crea el administrador y precarga la ruleta europea y americana. Es idempotente:
si se vuelve a correr no duplica nada ni cambia la clave del administrador.

El administrador solo se crea si no existe ninguno. Si ya hay uno, con el correo
que sea, el seed no crea otro: `SEED_ADMIN_EMAIL` y `SEED_ADMIN_PASSWORD` son
solo para el primer arranque. Despues de entrar la primera vez, cambia la
contrasena desde "Mi cuenta": asi la del entorno deja de servir para entrar.

Para tener otro administrador: que la persona se registre, y desde
`/admin/usuarios` abrir su cuenta y usar "Nombrar administrador". Queda en la
bitacora. Conviene tener dos: el unico administrador activo no puede eliminar
su cuenta ni suspenderse, y si pierde el acceso al correo no hay relevo.

### Documentos legales (Fase 4, paso 2)

La migracion `c3f81a5d7e20` publica la version 1 de los cuatro documentos
legales (terminos, datos, reembolsos, cookies). Son **borradores** pendientes de
abogado y lo dicen en su primer parrafo. No hay que correr nada a mano.

Que pasa al desplegar este paso:

- El registro empieza a exigir las tres casillas (terminos, datos, mayoria de
  edad).
- **Toda cuenta que ya existia, incluido el administrador, ve la pantalla de
  aceptacion la proxima vez que entra a la mesa.** No pierde la sesion ni el
  acceso a `/cuenta`.
- El texto revisado por el abogado se publica desde `/admin/legal` como version
  nueva, marcando "exigir aceptacion": eso se lo vuelve a pedir a todas las
  cuentas.

#### Aviso por correo de una version nueva (Fase 4, paso 9)

Desde el paso 9, publicar una version que exige aceptacion y reemplaza a otra
manda ademas un correo a las cuentas con una suscripcion vigente (activa, en
mora o cancelada con acceso), activas y con el correo confirmado
(`PLATAFORMA_COMPLETA.md` §6.7). No le llega a quien ya acepto la version
nueva. La pantalla de aceptacion sigue igual.

- **Lo envia el job de renovaciones**, no la publicacion: hasta 40 por corrida
  (una por hora) y, por dia, hasta la mitad de `EMAIL_DAILY_LIMIT`. Con
  `EMAIL_DAILY_LIMIT=80` son 40 al dia: **antes de publicar el texto del
  abogado, pasar a Resend Pro y subir el tope** (ver "Antes del lanzamiento
  comercial").
- La migracion `7d82b3f54867` crea la tabla `legal_notices` al desplegar; no hay
  que correr nada a mano.
- Comprobacion despues de publicar: en la tarea "Renovaciones" de Dokploy, el
  log de cada corrida termina con `Avisos legales: enviados=N fallidos=M`, y
  `enviados` baja a 0 cuando ya se le aviso a todos. Si dice "(quedan para
  manana: tope diario)", sigue al dia siguiente solo. Cuantos faltan, en la
  terminal de la base:

  ```
  select count(*) from legal_notices where legal_document_id = '<id de la version>';
  ```

#### Version 2 de los textos legales (Fase 5, paso 5.5)

Que pasa al desplegar (`PLATAFORMA_COMPLETA.md` §6.8):

- La migracion `fbce7237bed1` agrega `users.loss_risk_acknowledged_at`. El
  registro pide una casilla mas: "Entiendo que las apuestas implican riesgo de
  perdida de dinero". **Toda cuenta que ya existia, incluido el administrador,
  la ve en la pantalla de aceptacion la proxima vez que entra a la mesa**, como
  paso con la mayoria de edad.
- La politica de reembolsos se retira en ese momento: sale del pie de pagina, y
  `/legal/reembolsos` lleva a los terminos. El pie suma el enlace a la SIC.
- La migracion `7b636895d186` deja la **version 2 de terminos, datos y cookies
  como borradores**. Hasta publicarlos rige la version 1.

El dia de la vigencia, en `/admin/legal`:

1. Revisar cada borrador con "Vista previa". ~~En la politica de datos, completar
   el pais del centro de datos de Hostinger~~ (hecho el 2026-11-11 en el borrador
   de produccion: Estados Unidos). En una base nueva, el texto de la migracion
   todavia dice `[PENDIENTE]`.
2. Si hacen falta mas de 40 avisos al dia, pasar antes a Resend Pro y subir
   `EMAIL_DAILY_LIMIT` (ver arriba).
3. Publicar los tres. Terminos y datos ya vienen con "exigir aceptacion" (se le
   piden otra vez a todas las cuentas, con aviso por correo); cookies, sin ella.
   Publicarlos uno tras otro, antes de la siguiente corrida del job (cada
   hora), hace que el correo sea uno solo por cuenta.

### Control de acceso (Fase 4, paso 3)

Que pasa al desplegar este paso:

- Las cuentas `trial` que ya existian pasan a `invited` sin vencimiento: siguen
  usando la mesa. La migracion lo hace sola.
- **Toda cuenta nueva queda sin acceso** hasta que un administrador se lo de en
  `/admin/usuarios` (buscar la cuenta, "Ver", tipo de acceso "Invitado", motivo,
  "Guardar acceso"). Mientras no exista el pago (paso 5) es la unica via.
- Cada cambio de acceso y cada suspension queda en `/admin/auditoria`.

### Pagos con Tipster Page (Fase 5, paso 5.3)

Integracion V2 de Tipster Page, sin su landing: el cliente elige su pais y el
medio de pago en `/planes/pagar`, la API crea la orden firmada y le entrega al
navegador la pagina que lo lleva al procesador (Redsys para tarjeta y Bizum,
EBANX para los medios locales). Como quedo construido:
`PLATAFORMA_COMPLETA.md` §3.19. Solo pago manual por periodo: Tipster Page no
tiene cobros recurrentes, asi que la renovacion automatica no se ofrece.

**Variables** (en `Environment` de la API y del job de renovaciones, que
reconsulta los pagos pendientes):

| Variable | Valor |
|---|---|
| `PAYMENT_PROVIDER` | `tipsterpage` |
| `TSPAY_API_BASE_URL` | Sandbox: `https://sandboxv2.ttpgpay.com/tspayv2`. Produccion: `https://paymentsv2.ttpgpay.com/tspayv2`. Otra URL no arranca |
| `TSPAY_MERCHANT_CODE` | El `MERCHANT_CODE` que da Tipster Page (va en la cabecera `X-TSPAY-USER`) |
| `TSPAY_AUTH_BEARER` | El `AUTH_BEARER` |
| `TSPAY_SECRET_KEY` | El `SECRET_KEY` (la clave HMAC de las firmas). Copiarlo tal cual, sin espacios al final; en un `.env` local, entre comillas simples |
| `API_PUBLIC_URL` | La URL publica de la API, por HTTPS (`https://api.<dominio>`). De ella salen la URL de los avisos (`/webhooks/payments`) y el enlace de la pagina de pago |

Son distintas por ambiente (sandbox y produccion). La API dice al arrancar
contra cual quedo: `Pagos: Tipster Page (sandbox)` o `Pagos: Tipster Page
(PRODUCCION)`. Con la URL de produccion **no arranca** si queda
`PAYMENT_PROVIDER=fake`, `EMAIL_BACKEND=file`, o `API_PUBLIC_URL` o
`FRONTEND_BASE_URL` sin HTTPS: el manual exige HTTPS en las URL de regreso y de
aviso. Si falta una de las cuatro `TSPAY_*`, tampoco arranca, y el error dice
cual.

En cualquier ambiente, `API_PUBLIC_URL` y `FRONTEND_BASE_URL` van completas,
con `https://` (`https://api.sebasanalisis.com`, no `api.sebasanalisis.com`).
Sin el esquema, Tipster Page rechaza cada orden con `HTTP 400 Invalid request
data` y el cliente ve "La pasarela no acepto el pago con esos datos" (paso en
el VPS el 2026-11-05); desde entonces la API no arranca asi.

**La URL de avisos no se configura en el panel de Tipster Page**: viaja en cada
orden (`notification_url`), armada con `API_PUBLIC_URL`. Desde un equipo local
el sandbox no puede avisar a `localhost`: en local los pagos se resuelven con
la reconsulta (la pantalla `/pago/:id` y el job). El aviso de verdad se prueba
en el VPS.

**El job de renovaciones** reconsulta cada hora los pagos manuales pendientes de
la ultima semana: si un aviso no llega, el pago se resuelve igual en la
corrida siguiente.

**Una orden abierta cuenta como un cobro en proceso durante 7 dias**
(`PENDING_PAYMENT_WINDOW`, `billing/schedule.py`): mientras tanto la cuenta no se
puede eliminar y el admin no extiende ni cancela su suscripcion. Pasada una
semana se da por abandonada: deja de bloquear y el job deja de reconsultarla.
Si Tipster Page la resuelve despues, lo trae su aviso.

**Precios**: la migracion `22780db115af` pasa los planes a 32 EUR (mensual) y
46 EUR (dos meses). Se detiene si hay suscripciones activas o en mora en COP, o
traslados de precio en COP sin aplicar. Los cupones de monto fijo en COP dejan
de aplicar: desactivarlos en `/admin/descuentos`.

**Desplegar** (en este orden):

1. Mezclar el PR y desplegar backend y frontend desde el mismo commit. Corren
   cuatro migraciones: tres de `payment_events` (la pasarela de cada evento, y
   la idempotencia por pasarela) y la de los precios.
2. En Dokploy, en la API y en el job: `PAYMENT_PROVIDER=tipsterpage`, las cuatro
   `TSPAY_*` del sandbox y `API_PUBLIC_URL`. Reiniciar y revisar la linea de
   arranque.
3. Probar en el sandbox lo de "Pruebas en el sandbox de Tipster Page", abajo.
4. Las llaves de produccion van al final, con Siigo y los textos legales v2
   (`HOJA_DE_RUTA.md` §5). Mientras el VPS tenga las del sandbox, cualquier
   cuenta obtiene acceso pagando con una tarjeta de prueba.

#### Pruebas en el sandbox de Tipster Page

Con las tarjetas de prueba de Redsys del manual V2 §11 (caducidad 12/34). Bizum
aprueba solo hasta 12 EUR en el sandbox, asi que los planes se prueban con
tarjeta. Las del 2026-11-05 se hicieron en local: la API con
`PAYMENT_PROVIDER=tipsterpage` y las llaves del sandbox, sobre una base
desechable (`sebasanalisis_sandbox_e2e`, armada con `prepare_e2e_db.py`), y el
frontend apuntando a ella, en Chrome.

| Caso | Resultado |
|---|---|
| Catalogo de medios por pais (`GET /payment-methods`, 2026-11-04) | **Responde.** Colombia: tarjeta (Redsys) y 6 medios de EBANX, todos piden el nombre; Espana: tarjeta y Bizum (el sandbox no le pide datos a Bizum, aunque el manual dice que nombre, apellidos y documento); Mexico: tarjeta y 4 de EBANX. Todos de 1 a 400 EUR. Logos en `cdntpfiles86236.tipsterpage.com`. Las cabeceras de autenticacion funcionan |
| Orden de un pais o un `order_id` que no existen (`GET /order-status`) | `404 Order not found` |
| Crear una orden (`POST /create-order-tspay`) | **Responde (2026-11-05).** El 2026-11-04 daba `400 Invalid signature`: el `SECRET_KEY` del sandbox estaba mal del lado de Tipster Page, que lo cambio en su documento compartido. El algoritmo no cambio: nuestra firma coincide con su script de referencia (`sign-tspay-order.js`) sobre su orden de ejemplo (`tests/payments/test_tipsterpage.py`). Acepta `url_ok`, `url_ko` y `notification_url` por `http://localhost`, asi que el flujo se prueba en local |
| El HTML de la pagina de pago | **Visto (2026-11-05).** Con tarjeta: una pagina sin `<script>`, con `<body onload="document.getElementById('form').submit()">` y un formulario `POST` a `https://sis-t.redsys.es:25443/sis/realizarPago` (`Ds_SignatureVersion`, `Ds_MerchantParameters`, `Ds_Signature`). La CSP de `/billing/checkout/{token}` deja correr solo ese `onload` (`'unsafe-hashes'` con su huella) y enviar a Redsys y al frontend: en Chrome el formulario se envio solo y llego a Redsys. En produccion el origen del TPV sera otro: lo saca la API de la pagina, no hay que configurarlo |
| Pago aceptado (4548 8120 4940 0004, 12/34, CVV 123) | **Aprobado (2026-11-05).** El sandbox le pide el desafio 3DS tambien a esta tarjeta ("Autenticacion con exito" en el simulador de `sis-d.redsys.es`). Redsys devuelve al navegador a `url_ok` (`/pago/:id`), que reconsulta: pago `approved`, suscripcion `active` por un mes, factura `pending` y los dos correos. La pantalla de Redsys muestra como comercio a "GGBAMARKETING SOLUTIONS S.L. (SPAIN)" (ver "Lo que ve el cliente", abajo) |
| Pago denegado (4548 8144 7972 7229, CVV 999) | **Denegado en Redsys (2026-11-05)**, con "el emisor de su tarjeta requiere autenticacion del titular... el comercio no tiene activada esta funcion". Redsys deja al comprador en su pagina para probar otra tarjeta con la misma orden: la orden sigue `pending` |
| Con desafio 3DS, autenticacion fallida (4548 8172 1249 3017, CVV 123, "Denegar autenticacion") | **Denegado (2026-11-05)**: "Error de Autenticacion", y otra vez la pagina para reintentar; la orden sigue `pending` |
| Cancelar en Redsys | **Rechazado (2026-11-05)**: "A peticion del usuario, se ha cancelado el pago (SIS9915)". Con "Continuar" vuelve a `url_ko` (`/pago/:id`): la reconsulta da `error`, el pago queda `declined`, sin acceso ni factura, y la pantalla dice "El pago no se completo" con el boton de volver a los planes |
| Con desafio 3DS, aceptado (4548 8172 1249 3017, CVV 123, "Autenticacion con exito") | **Aprobado (2026-11-05)**, con la misma cuenta del rechazo anterior (un pago nuevo). Sin pulsar "Continuar" en Redsys (el comprador cierra la pestaña): el job de renovaciones lo resolvio en la corrida siguiente (`reconsultas=1 aprobados=1 correos=2`), con la factura `pending` |
| Recargar la pagina de pago | **Probado (2026-11-05).** El enlace de la API ya usado responde 410 "Este enlace de pago ya se uso o vencio" y no crea otra orden |
| Repetir un `order_id` | **Se acepta (2026-11-05)**: responde 201 con una pagina nueva, y la orden queda con los datos de la ultima creacion, **monto incluido** (de 1,00 a 2,00 EUR en la reconsulta). No nos afecta: la referencia es una por pago y la orden se crea una vez. El transporte simulado de los tests hace lo mismo |
| `error_and_refund_payment` | **No se pudo provocar** con las tarjetas de Redsys del sandbox. Queda como no aprobado (sin acceso). Tipster Page no dijo como provocarlo: las devoluciones se piden por correo y se hacen a mano (2026-11-06) |
| Devolucion (`refund`) | Sin un aviso real todavia. Una devolucion manual pasa el `paid` a `refund` y avisa a la `notification_url` (Tipster Page, 2026-11-06). La API lo guarda y responde 200 `acknowledged` sin mover nada; la devolucion se anota a mano en el admin (`PLATAFORMA_COMPLETA.md` §3.19, "Devoluciones"). Cuando llegue la primera, revisar en el detalle del pago del admin que el evento quedo guardado |
| Bizum, medios de EBANX | Sin probar. Bizum aprueba hasta 12 EUR en el sandbox, y los planes son de 32 y 46 |
| Las mismas claves contra produccion (`https://paymentsv2.ttpgpay.com/tspayv2`, solo lectura, 2026-11-13) | **El comercio no esta activo en produccion.** `GET /health` responde `ok`; el catalogo responde 200 pero vacio (`[]`), con pais y sin pais. Con credenciales falsas da 401, asi que el token se reconoce; un catalogo vacio es lo que el manual v2.2 §4 describe para un `X-TSPAY-USER` desconocido (y crear una orden daria 400). Hasta que Tipster Page active `TSPAY-CLIENT-009` en produccion, no se cambia `TSPAY_API_BASE_URL`: `/planes/pagar` diria que no hay medios de pago. **Repetida el 2026-11-16 y el 2026-11-17, igual**: sandbox 47 medios sin pais y 13 con `CO`; produccion `/health` ok y catalogo `[]`. Tipster Page respondio el 2026-11-17 que no activa produccion hasta ver pruebas por la API en el sandbox; ese dia `GET /order-status` del sandbox devolvia `paid` (32 EUR, `mensual`) para la orden del 2026-11-13 hecha con `TSPAY-CLIENT-009`. **Activo desde el 2026-11-17 (tarde)**: con las mismas llaves, produccion responde `/health` ok, 48 medios sin pais, 14 con `CO` y 10 con `ES`, y el catalogo de suscripciones trae `solidgate`, igual que en el sandbox. Con un token falso, 401. Frente al sandbox, produccion suma `google-apple-pay` ("Google Pay" por Redsys, de 1 a 500.000 EUR, en AR, BO, BR, CL, CO, EC, ES y MX) y `vpay` cambia de rango (de 5-30.000 a 1-500.000). Solo lectura: no se creo ninguna orden |
| Claves nuevas del sandbox (`TSPAY-CLIENT-009`, manual v2.2) | **Probadas en local (2026-11-13).** Orden firmada aceptada y reconsultada; pago de 32 EUR con `cardtpv` y la tarjeta sin desafio 4548 8144 7972 7229 (12/34, CVV 123): `approved`, suscripcion `active`, factura `pending` y los dos correos. Los medios de cripto (`payid19`, `binancepay`) ya no se ofrecen. El aviso real con estas claves se probo en el VPS el mismo dia: un pago con la misma tarjeta, aprobado, con el aviso de Tipster Page recibido (usuario) |
| El webhook en local, con avisos armados como los del manual §9 y firmados con la llave del sandbox (2026-11-05) | Firma mala: 401, guardado sin verificar. Firma buena: `processed`; el mismo aviso otra vez: `duplicate`. Un `ok` bien firmado de la orden que Tipster Page da por `error`: se reconsulta y el pago sigue `declined`, sin factura. El monto reformateado (`32.00` firmado como `32`): 401 |
| Aviso de pago real de Tipster Page (`notification_url`) en el VPS | **Paso (2026-11-05).** Desplegado con las llaves del sandbox, un pago con tarjeta (Colombia, Redsys, 3DS) aprobado: el aviso de Tipster Page llego a `POST /webhooks/payments` y respondio `200`, con la firma verificada sobre el `amount` crudo que manda, antes de que el navegador volviera a `/pago/:id`. La cuenta entro a la mesa. El primer intento fallo con `400 Invalid request data` porque `API_PUBLIC_URL` estaba sin `https://`; desde entonces la API no arranca asi |

**Lo que ve el cliente en Redsys.** En el sandbox, el comercio que aparece en la pagina de pago es "GGBAMARKETING SOLUTIONS S.L. (SPAIN)", con "Url Comercio: https://www.tipsterpage.com", no Sebasanalisis. En produccion las pantallas de Redsys se personalizan y no los muestran, pero en el extracto y los justificantes del banco sale "GGBAMARKETING SOLUTIONS S.L." y no se puede cambiar (Tipster Page, 2026-11-06). Un cliente que no lo reconozca puede pedir un contracargo: hay que decirlo en la pantalla de pago, el recibo y los textos legales v2 (paso 5.5).

**El regreso de Redsys trae parametros.** Redsys devuelve al navegador a `url_ok`/`url_ko` con `Ds_SignatureVersion`, `Ds_MerchantParameters` y `Ds_Signature` en la URL. No llevan el numero de la tarjeta, ni el titular ni el CVV, pero si la marca, el pais y el tipo de la tarjeta, el codigo de autorizacion y el codigo de comercio de Redsys. La pagina `/pago/:id` no los usa (es la reconsulta la que decide) y los quita de la barra de direcciones al cargar, para que no queden en el historial; GlitchTip ya filtraba los parametros de toda URL.

### Factura electronica con Siigo (Fase 5, paso 5.4; en construccion)

Diseno y estado: `PLATAFORMA_COMPLETA.md` §3.17, "Paso 5.4". Lo que ya va en el despliegue:

- **Dos migraciones**: `c4faf46696b1` (tabla `exchange_rates`) y `750301b44179` (tabla `billing_profiles`). Solo DDL.
- **Desde este cambio, pagar pide los datos de facturacion**: la pantalla de pago los pide la primera vez y `POST /billing/subscriptions` responde 409 `billing_profile_required` sin ellos. **Desde el 2026-12-30, con `INVOICE_ISSUER=none` no se piden la direccion ni la ciudad**: la factura lleva unas genericas. La variable tiene que valer lo mismo en la API y en el job.
- **`DATOS_GOV_APP_TOKEN`** (opcional, en la API y en el job): un token de aplicacion de datos.gov.co, que va en la cabecera `X-App-Token` de la consulta de la TRM. Sin el, la consulta va por el limite compartido por IP. **No es una API key**: una API key (identificador y secreto) datos.gov.co la rechaza como token, y la API consulta entonces sin token y deja el aviso "datos.gov.co rechazo DATOS_GOV_APP_TOKEN" en el log. El secreto de la cuenta no se usa.
- **Una tercera migracion**, `a9ce7406f0b4` (columnas de la emision en `invoices`). Solo DDL.
- **La emision va apagada por defecto** (`INVOICE_ISSUER` ausente o `none`): las facturas se quedan `pending`, como hasta ahora. Para encenderla, en la API y en el job:

| Variable | Valor |
|---|---|
| `INVOICE_ISSUER` | `siigo` |
| `SIIGO_USERNAME`, `SIIGO_ACCESS_KEY` | Las credenciales de la API ("Alianzas" > "Mi Credencial API" en Siigo Nube). Secretas |
| `SIIGO_PARTNER_ID` | El nombre registrado de la aplicacion (`sebasanalisisp`) |
| `SIIGO_DOCUMENT_TYPE_ID` | El tipo de comprobante de factura electronica. En la empresa, `38043`. Tiene que tener asociada en Siigo Nube una resolución de la DIAN vigente. Desde el 2026-11-12 es la `18764084810641` (FV 501-1000), vigente hasta el 5 dic 2026; antes de esa fecha se asocia la `18764107841164` (FV 1001-1600, hasta el 29 mar 2028). Con una vencida, las facturas se quedan en `pending` |
| `SIIGO_SELLER_ID` | El usuario vendedor |
| `SIIGO_PAYMENT_TYPE_ID` | La forma de pago, activa y sin vencimiento, para facturas y para notas crédito. En la empresa, `8369`: Bancolombia (código 6 en Siigo Nube), activa y sin vencimiento para facturas y notas crédito (consultado el 2026-11-11 con `scripts/siigo_catalogs.py pagos pagos_nc`) |
| `SIIGO_PRODUCT_CODE` | El codigo del producto "suscripcion" (servicio, excluido de IVA) |
| `SIIGO_COST_CENTER_ID` | Opcional. El centro de costo, si el tipo de comprobante lo maneja: sin el, la emision no arranca |
| `SIIGO_TAX_ID` | Opcional. El impuesto de IVA del 0 % (su `id` en `/v1/taxes`, no el código de Siigo Nube), para que la factura muestre el IVA en 0 %. Tiene que ser de IVA, activo y del 0 %: si no, la emisión no arranca. Sin él, el ítem va sin impuestos. En la cuenta de la empresa es `13963` ("IVA 0%", código 22 en Siigo Nube; consultado el 2026-11-10) |
| `SIIGO_CREDIT_NOTE_DOCUMENT_TYPE_ID` | Opcional. El tipo de comprobante de nota crédito electrónica (`scripts/siigo_catalogs.py notas`). En la empresa, `11817` ("Nota Crédito", marcado como documento electrónico en Siigo Nube el 2026-11-11). Sin él, las notas crédito quedan pendientes y las facturas salen igual |
| `INVOICE_HOLD_HOURS` | Opcional, 0 por defecto. Horas que espera la factura después de aprobado el pago (lo propuso la contadora): un reembolso total o una anulación en ese plazo la cancela sin nota crédito. En producción, 0 (2026-11-11) |
| `SIIGO_MIN_INTERVAL_SECONDS` | Opcional. Espera entre peticiones: 1 por defecto; 8 en la empresa de pruebas (aun asi responde 429 de vez en cuando) |

  Los ids salen de `python scripts/siigo_catalogs.py` (solo lee). Sin una de las siete obligatorias, la API no arranca y el error dice cual. La linea de arranque dice `Factura electronica: Siigo (https://api.siigo.com)`.
- **La empresa de pruebas de Siigo es compartida** con otros desarrolladores: ahi solo clientes inventados.
- **Antes de encender `INVOICE_ISSUER=siigo` en la empresa real, apartar las facturas de los pagos de prueba.** Nada distingue un pago aprobado en el sandbox de Tipster Page de uno real: todos los de prueba del VPS tienen su factura `pending`, y con la emision encendida saldrian a la DIAN como facturas de verdad. Desde el contenedor de la API (migracion `d7a2e5c9f1b3`, que agrega el motivo `test_payment`):

  ```
  python scripts/cancel_test_invoices.py --antes-de <momento del paso a produccion, con Z>       --admin <correo de un administrador> --motivo "Pagos de prueba del sandbox"
  ```

  Sin `--aplicar` solo lista (pago, monto y fecha, sin datos del comprador); con `--aplicar` las pasa a `cancelled` con el motivo `test_payment` y deja una fila `invoice.cancel_test_payment` en la bitacora por cada una. Solo toca facturas `pending` que nunca se intentaron enviar, de pagos aprobados antes de `--antes-de`: si la pasarela todavia no paso a produccion, ese momento es ahora; si ya paso, es el momento del cambio, y la factura de un pago real posterior sigue `pending` y sale. Probado el 2026-11-13 en una base desechable (`core/sandbox_payments.py`, `tests/api/test_sandbox_payments.py`).
- **Una cuarta migracion**, `b5e2d8c41f07` (tabla `credit_notes` y el estado `cancelled` de `invoices`; Fase 5, paso 5.4, entrega 5). Solo DDL. Su downgrade pasa las facturas `cancelled` a `failed`, que tampoco se emiten solas.

### Pagos: sin pasarela (Fase 5, paso 5.1)

Desde el 2026-10-23 hasta que se encienda Tipster Page (arriba) no hay pasarela
de pagos: Wompi salio del proyecto. Mientras tanto:

- `PAYMENT_PROVIDER` no se pone en Dokploy (vale `none`). El arranque de la API
  dice `Pagos: sin pasarela configurada: el pago esta apagado`.
- `/planes` muestra el precio y "Suscribirme" deshabilitado. El acceso se da a
  mano en `/admin/usuarios` (prueba o cortesia).
- El webhook es `POST /webhooks/payments`. Sin pasarela responde `401` a todo y
  guarda el evento sin mover nada.
- El job de renovaciones sigue programado: vence las suscripciones y manda los
  avisos de las que pagaron a mano. Por eso las suscripciones de sandbox se
  cancelan antes de desplegar el retiro (abajo).
- `PAYMENT_PROVIDER=fake` es la pasarela simulada, solo para desarrollo y
  Playwright. **Nunca en produccion**: aprueba pagos sin cobrar. Con las llaves
  de produccion de Tipster Page la API no arranca con ella (paso 5.3); sin
  ellas no tiene como detectarlo.

**Desplegar el retiro de Wompi** (una sola vez, en este orden):

1. En Dokploy, en `Environment` de la API y **con el codigo viejo todavia
   corriendo**: borrar las cuatro `WOMPI_*` que hay (`WOMPI_PUBLIC_KEY`,
   `WOMPI_PRIVATE_KEY`, `WOMPI_EVENTS_SECRET`, `WOMPI_INTEGRITY_SECRET`;
   `WOMPI_API_BASE_URL` era opcional y nunca se puso) y reiniciar la API. El
   codigo viejo sin llaves apaga el pago, asi que desde ese momento nadie
   puede pagar en el sandbox. `PAYMENT_PROVIDER` tampoco se puso nunca: el
   codigo nuevo arranca con `none`. Si algun dia aparece, se borra la linea
   entera: con `wompi` o vacia, la API nueva no arranca. El job de
   renovaciones usa las mismas variables: revisar que tampoco tenga
   `WOMPI_*` por su cuenta.
2. En `/admin/suscripciones`: cancelar, con motivo, las suscripciones de
   sandbox que sigan vigentes. Para listarlas, de solo lectura:

   ```sql
   SELECT s.id, u.email, s.status, s.renewal_mode, s.current_period_end
   FROM subscriptions s JOIN users u ON u.id = s.user_id
   WHERE s.provider = 'wompi' AND s.status NOT IN ('canceled', 'expired');
   ```

3. Mezclar el PR y desplegar backend y frontend desde el mismo commit. No hay
   migracion.
4. En el panel de Wompi: desactivar la URL de eventos y, si se quiere, cerrar
   la cuenta.

### Pagos con Wompi (Fase 4, paso 5, entrega 1)

> **Historia.** Wompi salio del proyecto el 2026-10-22 y su codigo se retiro el 2026-10-23 (paso 5.1 de la Fase 5, `PLATAFORMA_COMPLETA.md` §3.18). Lo que sigue queda como registro de lo que se construyo y se probo con el; las variables y las rutas que nombra ya no existen. Lo vigente esta en "Pagos: sin pasarela".

Construido contra la documentacion oficial de Wompi consultada el 2026-10-13.

**Prueba contra el sandbox, en local (2026-10-13).** Con las llaves de sandbox
en `backend/.env`, una base aparte y el frontend abierto por `localtest.me`:

- La API arranco como `Wompi, ambiente sandbox`. El comercio figura activo,
  solo en COP.
- `POST /billing/subscriptions` abrio el pago del plan mensual (100.000 COP) y
  el Web Checkout **acepto la firma de integridad**: abrio en "MODO DE
  PRUEBAS" con tarjeta, Nequi, DaviPlata, QR, Transferencia Bancolombia, PSE,
  corresponsales y los dos creditos.
- Pago con la tarjeta de prueba aprobada (`4242 4242 4242 4242`): Wompi
  devolvio a `/pago/:id?id=<transaccion>&env=test`.
- La reconsulta con la llave privada trajo la transaccion aprobada por el
  monto esperado; el pago quedo `approved`, la suscripcion `active` con su
  periodo de un mes, la cuenta entro a la mesa y salieron la bienvenida y el
  recibo.

**Prueba en el VPS, con llaves de sandbox (2026-10-13).** Desplegada la
entrega 1 y con la URL de eventos puesta en el panel de Wompi, el usuario hizo
dos pagos aprobados con la tarjeta de prueba, cada uno con una cuenta distinta,
por la interfaz:

- `POST /billing/subscriptions` respondio `202` y el checkout cobro.
- **Llego el webhook de Wompi y respondio `200`** las dos veces, antes de que
  el navegador volviera del checkout: la firma de un evento real pasa la
  verificacion (habria sido `401`) y la reconsulta responde (habria sido
  `502`).
- La pantalla mostro "Pago aprobado" en la primera consulta, la cuenta entro
  a la mesa y llegaron los correos de bienvenida y de recibo.

El log de la API no muestra el cuerpo de la respuesta, asi que no distingue si
la suscripcion la activo el webhook o la consulta de la pantalla que llego
enseguida (las dos pasan por la misma funcion). Se confirma leyendo la base:

```sql
SELECT e.event_type, e.status, e.signature_verified,
       e.payment_id IS NOT NULL AS unido_al_pago,
       p.status AS pago, p.resolved_at, e.processed_at
FROM payment_events e LEFT JOIN payments p ON p.id = e.payment_id
ORDER BY e.created_at DESC LIMIT 5;
```

**Falta probar** (requisito para cerrar el paso 5): un pago rechazado
(`4111 1111 1111 1111`), un medio que no responde de inmediato (PSE o Nequi),
que es el caso en que el webhook resuelve el pago sin ayuda de la pantalla, y
que `/planes` marque "Tu plan actual" despues de pagar.

**Mientras el VPS tenga llaves de sandbox, cualquier cuenta puede obtener
acceso pagando con la tarjeta de prueba, sin que se mueva dinero.** Antes de
abrir el producto al publico hay que pasar a las llaves de produccion, y
retirar el acceso de las suscripciones de prueba.

**Wompi rechaza una direccion de regreso con `localhost` o `127.0.0.1`**: el
checkout responde `403` antes de mostrar nada. En produccion no afecta
(`FRONTEND_BASE_URL` es el dominio). Para probar pagos en local:
`FRONTEND_BASE_URL=http://localtest.me:3000`, ese mismo origen en
`CORS_ORIGINS`, y abrir el frontend por `http://localtest.me:3000`
(`localtest.me` es un nombre publico que apunta al propio equipo;
`next.config.ts` ya lo admite en `next dev`). La sesion se guarda por origen:
hay que iniciar sesion en esa direccion, no en `localhost`.

**Guardar un medio de pago (renovacion automatica) es al reves: en local solo
funciona desde `http://localhost:3000`.** Nuestro formulario cifra la tarjeta
en el navegador antes de mandarla a Wompi (`PLATAFORMA_COMPLETA.md` §3.16), y
el cifrado del navegador (WebCrypto) solo existe en un contexto seguro (https o
`localhost`); desde `http://localtest.me` el formulario dice "Tu navegador no
pudo cifrar la tarjeta en esta pagina". (Con el widget, hasta el 2026-10-19,
pasaba lo mismo.) Nequi no cifra nada, pero se prueba igual por `localhost`.
Para probar los dos modos en local, `CORS_ORIGINS` lleva los
dos origenes: el pago manual se prueba por `localtest.me` y la renovacion
automatica por `localhost`. En produccion, con https, no hay diferencia.

Que pasa al desplegar esta entrega:

- Tres migraciones corren solas: amplian `subscriptions`, crean `payments` y
  cambian `payment_events`. La de datos se detiene si encuentra una suscripcion
  puesta a mano con un plan que no existe; en produccion la tabla esta vacia.
- **Sin las `WOMPI_*`, nada cambia para el usuario**: `/planes` sigue mostrando
  el boton apagado con "El pago estara disponible pronto", y la unica via de
  acceso sigue siendo el acceso manual.
- Con las llaves puestas, el boton "Suscribirme" abre el pago en la pagina de
  Wompi (Web Checkout). Alli se ofrecen los medios que el comercio tenga
  habilitados en su panel de Wompi: encender o apagar un medio se hace alli,
  no en el codigo.

Para encender el pago:

1. En el panel de comercios de Wompi, "Desarrolladores": copiar la llave
   publica, la privada, el secreto de eventos y el de integridad **del mismo
   ambiente** a las variables de la API. `WOMPI_API_BASE_URL` puede quedar
   vacia (se deduce de las llaves); si se pone, debe ser la de ese ambiente.
2. En el mismo panel, poner la **URL de eventos** de ese ambiente:
   `https://api.sebasanalisis.com/webhooks/wompi`. Sandbox y produccion tienen
   cada uno la suya.
3. Reiniciar la API y mirar su log. Debe decir contra que ambiente quedo, sin
   mostrar ninguna llave:

   ```
   INFO:     app - Pagos: Wompi, ambiente sandbox (https://sandbox.wompi.co/v1)
   ```

**La API no arranca** si falta alguna de las cuatro llaves, si mezclan sandbox
y produccion, o si `WOMPI_API_BASE_URL` no es la del ambiente de las llaves. Es
a proposito: un despliegue de produccion nunca debe quedar con llaves de
sandbox a medias (el mensaje dice cual variable esta mal, sin su valor).

Como se confirma un pago (lo que hay que tener presente al mirar un problema):

- Wompi avisa por el webhook. La API verifica la firma, guarda el evento en
  `payment_events` (tambien los de firma invalida, con
  `signature_verified = false`) y **vuelve a preguntarle a Wompi** por la
  transaccion. Solo esa respuesta activa la suscripcion.
- Si la API responde algo distinto de `200`, Wompi reintenta a los 30 minutos,
  a las 3 horas y a las 24 horas. Un `401` en el log del webhook es una firma
  invalida: o alguien esta probando, o `WOMPI_EVENTS_SECRET` no es el del
  ambiente que esta enviando.
- Mientras el cliente espera en la pantalla de resultado, la aplicacion
  tambien reconsulta la transaccion, asi que un webhook demorado no lo deja
  esperando.
- Los reembolsos se hacen en el panel de Wompi. La aplicacion no los registra
  todavia: un pago aprobado que despues se anula o se reembolsa **no quita el
  acceso solo**; hay que retirarlo a mano (pendiente del admin de pagos).

### Job de renovaciones (Fase 4, paso 5, entrega 2)

**Desde que esta entrega se despliega con las llaves de Wompi puestas, la
pantalla de pago ofrece la renovacion automatica.** Sin el job programado, esas
suscripciones no se cobran nunca: el cliente pierde el acceso al terminar su
primer periodo sin que nadie le haya cobrado ni avisado. Hay que programarlo en
el mismo despliegue.

**Programado en Dokploy el 2026-10-13.** Como se crea (los nombres de los
campos salen del codigo fuente de Dokploy, rama `canary`, leido ese dia; pueden
variar con la version):

1. Aplicacion API -> pestana "Schedules" -> crear una tarea ("Create Schedule").
2. Task Name: `Renovaciones`. Schedule: `0 * * * *` (cada hora). Timezone:
   vacia (UTC). Shell Type: `Bash`. Command:

```
cd /app && python scripts/run_renewals.py
```

3. Guardar, dejarla habilitada y correrla una vez a mano desde la lista para
   ver el resumen en su log.

La tarea vive en la base de datos de Dokploy, no en el contenedor de la API:

- **Sobrevive a un deploy y a un reinicio del contenedor.** En cada ejecucion
  Dokploy busca el contenedor que este corriendo por el nombre de la aplicacion
  y corre el comando ahi (`docker exec`): usa el codigo y las variables del
  deploy vigente.
- **Sobrevive a un reinicio del VPS o de Dokploy**: al arrancar vuelve a cargar
  las tareas habilitadas.
- **Se pierde si se borra la aplicacion API** en Dokploy y se crea de nuevo.
- Una ejecucion que cae durante un deploy o con el VPS apagado no se repone. No
  hace falta: la siguiente corrida hace lo atrasado, de a un cobro por corrida.
- Nadie avisa si la tarea deja de correr: conviene mirar su log de vez en
  cuando.

Que hace cada corrida: avisa por correo antes de cada cobro automatico (2 dias
antes del primer intento) y antes de cada vencimiento del pago manual; cobra las
renovaciones que toquen (48 h, 24 h y 0 h antes del vencimiento); y deja
vencidas las suscripciones cuyo periodo termino. Desde el paso 6 (entrega 3)
tambien envia los avisos de un traslado de precio, hasta 40 por corrida, y
aplica cada precio nuevo cuando llega su fecha. Usa las mismas variables de
entorno de la API, incluidas las `SMTP_*`: los correos los envia el job.

Se puede correr a mano en la terminal de la API cuantas veces se quiera: es
idempotente. Dos corridas a la vez no cobran dos veces (la segunda sale diciendo
"ya hay otra corrida en curso"). La ultima linea resume lo que hizo:

```
INFO: app.renewals - Renovaciones: avisos=0 cobros=0 aprobados=0 fallidos=0 vencidas=0 errores=0 correos=0
INFO: app.renewals - Traslados de precio: avisos=0 fallidos=0 cerrados=0
```

Sale con codigo 1 si alguna suscripcion fallo (`errores` mayor que cero); el
detalle queda en el log y en el monitoreo de errores.

**Prueba contra el sandbox (2026-10-13, en local, llaves de prueba):**

- Tarjeta `4242 4242 4242 4242` escrita por el usuario en la ventana de Wompi:
  medio guardado, primer cobro aprobado, cuenta con acceso, y en la base solo
  la referencia de la fuente de pago, `VISA` y `4242`.
- Job con el vencimiento adelantado en la base de la prueba, tres corridas: la
  primera aviso por correo y no cobro; la segunda cobro a la tarjeta guardada
  (`cobros=1`); la tercera encontro el cobro aprobado, extendio el periodo un
  mes desde el vencimiento anterior y envio el recibo (`aprobados=1`).
- Tarjeta `4111 1111 1111 1111`: el medio se guarda, el cobro queda rechazado
  y la cuenta no entra.

**Prueba de la entrega 3 contra el sandbox (2026-10-13, en local):** cambiar
el medio de pago, pasar de un modo al otro, el reintento al cambiar la tarjeta
con un cobro rechazado, la exportacion y el borrado de la cuenta. El detalle
esta al final de `PLATAFORMA_COMPLETA.md` §3.15. El usuario probo ademas las
acciones de `/cuenta` con la ventana de Wompi, con tarjeta y con Nequi:

- Nequi `3992222222` guardado: el job cobro y el cobro quedo rechazado; la
  suscripcion paso a "Cobro pendiente" sin perder el acceso.
- Nequi `3991111111` guardado despues: el reintento salio de inmediato y
  quedo aprobado; el periodo se extendio.

Los numeros de prueba "de rechazo" de Wompi rechazan el cobro, no el
guardado: guardar uno de esos en `/cuenta` siempre funciona, porque ahi no se
cobra nada. Para ver el rechazo hay que cobrarle: en el alta, o adelantando el
vencimiento en una base de prueba y corriendo el job.

El 2026-10-13 la entrega 3 quedo desplegada y el usuario la probo en el VPS,
con llaves de sandbox. **Sin probar**: tarjetas con 3D Secure, y un cobro con
llaves de produccion.

### Jobs de deportes (Fase 6, tarea 7)

Tres tareas en la aplicacion API, como la de renovaciones ("Schedules" ->
"Create Schedule", Shell Type `Bash`, Timezone vacia = UTC):

| Task Name | Schedule | Command |
|---|---|---|
| `Deportes: ingesta` | `*/15 * * * *` | `cd /app && python scripts/run_sports_ingest.py` |
| `Deportes: ligas` | `37 5 * * *` | `cd /app && python scripts/run_sports_ingest.py --competitions` |
| `Deportes: liquidacion` | `5 * * * *` | `cd /app && python scripts/run_sports_settlement.py` |

**Puesta en marcha** (planes pagos comprados el 2026-12-10: api-sports para
futbol, baloncesto y NBA, y Cito Pro mensual para el tenis):

1. Variables en la aplicacion API: `SPORTS_PROVIDER=apisports` (**sin ella la
   ingesta no hace nada**, aunque esten las llaves), `APISPORTS_KEY` y
   `CITO_API_KEY`. `SPORTS_FIXTURE_DAYS` no hace falta: el valor por defecto,
   7 desde el 2026-12-23, es el de los planes pagos. **Si estaba puesta en 3, hay que quitarla.** `SPORTS_DAILY_HOUR`
   ya no existe (2026-12-26): si estaba puesta, se puede quitar. El job de la ingesta
   revisa la recomendacion del dia en cada corrida, desde las 00:00 de Colombia; si
   lleva 30 minutos sin hacerlo, la revisa la primera consulta. El mismo job guarda la foto de cada partido por empezar (`sports_market_snapshots`) y baja
   los escudos y las fotos que falten (hasta 150 por corrida, `sports_images`; no
   gastan la cuota de api-sports, y cada tenista cuesta un credito de Cito). Los
   logos de las ligas llegan con el job de las ligas. Redeploy para que las tome.
2. Los tres jobs de la tabla de arriba.
3. Las ligas: correr una vez `python scripts/run_sports_ingest.py --competitions`
   (o esperar al job de las 05:37 UTC) y encender las que se quieran en
   `/admin/deportes`. Tambien se puede a mano en la base; para el tenis:
   `UPDATE sports_competitions SET enabled = true WHERE sport = 'tennis' AND provider = 'cito';`
   Para el baloncesto, las ligas que elija el cliente (D3); la NBA es la liga
   `12` de api-sports:
   `UPDATE sports_competitions SET enabled = true WHERE sport = 'basketball' AND provider = 'apisports' AND provider_ref = '12';`
   (la Euroliga es la `120`). El `--competitions` del baloncesto trae unas 430
   ligas, todas apagadas. **La NBA Cup es otra liga, la `422`**: sus partidos
   (cuartos, semifinales y final) no estan en la `12`, asi que para verlos hay
   que encenderla tambien, en `/admin/deportes`.
   Las dos comparten historial (la "familia NBA", `core/sports_players.py`).
4. El historial del tenis, una vez: `cd /app && python scripts/load_sports_history.py tennis`.
   Trae los partidos terminados de los ultimos 89 dias con su saque (unos
   6.000, en unos 7 minutos y del orden de 100 creditos de Cito; probado el
   2026-12-10 contra una base desechable). Se puede repetir sin duplicar. Sin
   el, el tenis responde "informacion insuficiente" hasta que cada jugador
   junte 5 partidos en la superficie.
5. El historial del futbol y del baloncesto **se carga solo** (desde el
   2026-12-14): no hay que correr nada al encender una liga. Ver abajo,
   "Historial automatico".

**Historial automatico (futbol y baloncesto).** Al final de cada corrida, la
ingesta carga por partes los ultimos 730 dias (la ventana de los modelos) de las
ligas encendidas que no lo tengan completo (`app/core/sports_history.py`). En la
NBA (`12`) y la NBA Cup (`422`), tambien el detalle de los jugadores, de la
API-NBA; comparten historial, asi que encender una carga las dos. Sin el
historial, una liga responde "informacion insuficiente" hasta juntar 100
partidos.

- **Como se ve**: en `/admin/deportes`, cada liga encendida dice si esta
  cargando (cuantos partidos van), completa, en pausa por el tope del dia, en
  espera por un fallo (y desde cuando se reintenta) o apagada (tope en 0). Con
  SQL: `SELECT * FROM sports_history_loads;` y `SELECT * FROM sports_api_usage;`
  (las consultas que gasto la carga cada dia).
- **Topes**, por API de api-sports: 150 consultas y 5 minutos por corrida; **3.000 al dia**
  (UTC), que se cambian con `SPORTS_HISTORY_DAILY_REQUESTS` (0 apaga la carga;
  con la NBA, no menos de 100: una temporada de jugadores son unas 32 seguidas);
  y se detiene si al dia le quedan **2.500 o menos**, que son de la ingesta. Con
  el plan vencido (100 al dia) gasta como mucho una consulta al dia por API: la
  que dice cuantas quedan.
- **Cuanto tarda**: en el futbol, una consulta por partido. La Premier son unos
  760 partidos: 6 corridas, una hora y media; unas 4 ligas al dia. El baloncesto
  trae una temporada entera por consulta: la NBA con sus jugadores (unas 125
  consultas) va en una corrida de unos minutos.
- **Los partidos en vivo** (`core/sports_live.py`) comparten el plan de
  API-Football y la misma reserva de 2.500. Gastan una consulta cada 30 segundos
  (`SPORTS_LIVE_SECONDS`; 0 los apaga) solo mientras alguien tiene abierto "En vivo"
  o un partido en juego: unas 120 por hora, sin importar cuantas personas ni partidos. Con la
  reserva alcanzada, la pantalla dice "Sin datos recientes" hasta el dia
  siguiente (UTC). Cuantas quedan: en `/admin/deportes`,
  "Estado de las API", o `SELECT * FROM sports_live_fetches;`.
- **Datos nuevos** (2026-12-24: tiros y rojas del futbol, cuartos del baloncesto): las
  ligas ya completas vuelven a decir que estan cargando, y sus partidos se piden otra vez,
  una sola. Cuantos faltan: `SELECT count(*) FROM sports_events WHERE status = 'finished'
  AND stats_version = 0;` (los del tenis y los de mas de 730 dias se quedan en 0).
- **No repite**: un partido con sus estadisticas o con su detalle de jugadores
  no se vuelve a pedir; tampoco uno del que el proveedor ya dijo que no las
  tiene (volver a encender la liga en el admin si vuelve a pedir el detalle de
  jugadores que faltaba). Las ligas cargadas a mano antes del 2026-12-14 quedan completas con unas
  4 consultas cada una.
- **Encender desde `/admin/deportes`, no con SQL**: al encenderla, la liga revisa
  su historial otra vez y llena el hueco de cuando estuvo apagada. Con un
  `UPDATE` en la base, una liga que ya habia terminado no lo hace.
- **Encender la NBA y la NBA Cup juntas**: con una sola, el historial de la otra se
  carga, pero la ingesta no le suma los partidos nuevos ni el detalle de jugadores
  de sus ultimos 7 dias.
- Un partido cuya consulta falla se reintenta a las 6 horas; a la tercera vez que
  falla se guarda sin estadisticas. Igual con uno de la NBA que llega sin los
  jugadores de un equipo. El log lo dice y la corrida sale con 1.

**La carga a mano** (`cd /app && python scripts/load_sports_history.py ...`)
queda para el tenis (paso 4, que no tiene carga automatica) y para no esperar:
con `football` o `basketball` hace lo mismo de una vez, sin tope por corrida ni
por dia. Tambien salta lo ya guardado y se detiene cuando quedan 2.500 consultas.
Mientras corre, la ingesta de cada 15 minutos no corre.

**Dominios permitidos de api-sports** (en su dashboard): dejar la lista vacia.
Las llamadas salen del servidor, nunca del navegador, asi que la llave no esta
expuesta; con dominios cargados, las llamadas del servidor (que no mandan un
dominio) podrian quedar bloqueadas.

Variables: `SPORTS_PROVIDER=apisports` y `APISPORTS_KEY` (la llave del
dashboard de api-sports: una sola para todos sus deportes; va en la cabecera,
nunca en un log ni en una URL). Sin ellas (`SPORTS_PROVIDER` ausente o `none`)
la ingesta no hace nada y sale con 0.

**Tenis, version 2** (2026-12-15): la version 2 de los cuatro mercados usa el
ranking de cada jugador, que Cito da en el detalle del partido y en la lista
del historial, no en el calendario. Despues de desplegarla, correr una vez
`cd /app && python scripts/load_sports_history.py tennis`, que vuelve a traer
los ultimos 89 dias ya con el ranking (unos 6.000 partidos; datos recientes,
del cupo grande). Hasta entonces la version 2 responde "informacion
insuficiente" casi siempre. Para volver a la version 1, en `/admin/deportes`.
**Partidos retirados**: un partido de tenis cuyo detalle ya no existe, o que
sigue por jugar seis horas despues de su inicio, se busca en el calendario de
su dia y de los dos vecinos (unos 3 o 4 creditos por dia, una vez por corrida).

**Tenis** (tarea 6): con `SPORTS_PROVIDER=apisports`, el tenis va con Cito
(TennisAPI.dev) y pide `CITO_API_KEY` (la llave del dashboard de citoapi.com,
en la cabecera `x-api-key`, nunca en un log ni en una URL). Sin ella, la
ingesta salta el tenis y sigue con lo demas. Pide el plan Pro (250.000
creditos al mes; comprado el 2026-12-10, mensual): la cuenta gratis da 500 y
la ingesta de cada 15 minutos los gasta en horas. Cuenta aproximada con el
Pro: el calendario cuesta un credito por pagina de 50
partidos (todos los circuitos, ITF incluido) y por dia, en cada corrida; el
resultado, uno por partido terminado; las cuotas, uno por partido que empieza
en 72 horas (24 hasta el 2026-12-14), cada 3 horas. Del orden de 3.000 al dia con
unos 150 partidos diarios del circuito, y como mucho unos 5.400 si el calendario
trajera los tres dias completos (unos 162.000 al mes, dentro del plan); un partido suspendido, o uno abierto despues de las 48
horas (en cualquier deporte), se vuelve a pedir como mucho cada hora hasta que
termine o se cumplan 7 dias (entonces se devuelve). Las ligas del tenis son los circuitos `ATP` y `WTA` por
anio, y se encienden como las demas.

- **Ligas**: `--competitions` trae las ligas del proveedor y las deja
  apagadas. Se encienden en `/admin/deportes`. Solo se ingesta lo de las ligas
  encendidas.
- **Minuto del job de ligas**: `37` y no `30`, para no caer en el mismo minuto
  que la ingesta de cada 15: las dos usan el mismo candado, y la que pierde sale
  sin hacer nada.
- **Cuota diaria**: los planes Pro de api-sports (comprados el 2026-12-10 para
  futbol, baloncesto y NBA) dan **7.500 consultas al dia por API** y 300 por
  minuto; el dia se reinicia a las 00:00 UTC y lo que no se usa se pierde. Con
  eso la ingesta va cada 15 minutos sin problema (del orden de 400 de
  calendario al dia, mas resultados y cuotas). El baloncesto gasta lo mismo
  de calendario, una consulta por partido terminado (el resultado trae los
  cuartos; no hay consulta de estadisticas) y una por partido que empieza en
  72 horas, cada 3 horas. Sus cuotas no traen la hora de la casa: se guardan
  con la de la consulta, y una que no cambio no se vuelve a guardar (un
  partido de la NBA son unas 1.600 cuotas de nueve casas la primera vez). La
  API-NBA (detalle de jugadores) gasta, por cada dia con partidos terminados
  de la NBA en los ultimos 7 dias, una consulta de partidos del dia y una por
  partido; lo que no llego se vuelve a pedir como mucho cada hora: del orden
  de 30 al dia, de sus propias 7.500. Las cuotas de jugador salen en la misma
  consulta de cuotas del partido, sin gasto aparte. Lo que sigue es del plan
  gratis, como registro: **100 consultas al dia por
  deporte** y 10 por minuto (comprobado con la llave el 2026-12-09). Ademas,
  solo deja ver ayer, hoy y manana: con el plan gratis, `SPORTS_FIXTURE_DAYS=1`.
  **Desde el 2026-12-23** las cuotas del futbol se piden por dia (unas 18
  consultas cada dia de cuotas, cada 3 horas) y las del baloncesto por liga (una,
  cada hora), no por partido, salvo los que empiezan en menos de 3 horas, que se
  piden uno por uno cada hora; y el calendario llega a 7 dias: los 4 primeros en
  cada corrida, los otros cada 6 horas. Lo gastado queda en `sports_sync_status`.
  Lo que gastaba la ingesta antes de eso:
  - una por dia del calendario en cada corrida, con todas las ligas
    (`SPORTS_FIXTURE_DAYS` + 1: dos con el plan gratis), sin importar cuantas
    ligas esten encendidas;
  - dos por partido terminado (resultado y estadisticas), una vez; si al
    terminar no llegaron estadisticas, se reintenta cada 3 horas durante 48;
  - una por partido abierto de dias anteriores que el calendario ya no trae;
  - una por partido que empieza en 72 horas, como mucho cada 3 horas (8 al dia por
    partido).
  Con 10 partidos en un dia, cada 15 minutos son 192 de calendario, ~20 de
  resultados y hasta 240 de cuotas: no alcanza. **Con el plan gratis,
  programar la ingesta cada 2 o 3 horas** (24 o 16 de calendario) y subir a
  cada 15 minutos al contratar el plan pago. Si se acaban las consultas del
  dia, la ingesta deja de pedir y sale con 1; los resultados que faltaron se
  piden en la corrida siguiente.
- **Cuotas a 72 horas** (desde el 2026-12-14): se piden desde 3 dias antes, pero
  solo hay las que las casas ya publicaron. Visto ese dia con las API reales: las
  ligas grandes de futbol las traen desde antes de las 72 horas (a veces sin
  corners); la NBA, solo las del mismo dia; el tenis, cuando sale el cuadro, con
  pocas casas al principio. Con `SPORTS_FIXTURE_DAYS` menor que 3 la ventana se
  recorta a los dias del calendario.
- Las dos son idempotentes y tienen su propio candado: dos corridas a la vez no
  duplican partidos ni cuotas, ni liquidan dos veces.
- La liquidacion deja pendiente lo que no puede decidir por un dato que falta
  (por ejemplo, faltas del primer tiempo en null) y lo anota en el log; no
  inventa ceros.
- **Ligas sin estadisticas**: las ligas menores no traen corners, faltas ni
  tarjetas de sus partidos. El job de ligas guarda si cada una las trae
  (`sports_competitions.has_statistics`); en una que no, esos mercados no se
  pueden liquidar.

### Pasar de sandbox a produccion

> **Historia.** Wompi salio del proyecto el 2026-10-22 y su codigo se retiro el 2026-10-23 (paso 5.1 de la Fase 5, `PLATAFORMA_COMPLETA.md` §3.18). Lo que sigue queda como registro de lo que se construyo y se probo con el; las variables y las rutas que nombra ya no existen. Lo vigente esta en "Pagos: sin pasarela".

La URL de la API de Wompi no se configura: sale del prefijo de las llaves. Con
las cuatro de produccion (`pub_prod_`, `prv_prod_`, `prod_events_`,
`prod_integrity_`) la API usa `https://production.wompi.co/v1`, y el arranque
lo dice en el log: `Pagos: Wompi, ambiente production (...)`. La pagina de pago
no cambia de direccion: Wompi decide el ambiente por la llave publica. El
formulario de tarjeta y Nequi recibe la URL de la API de Wompi desde
`GET /billing/availability`, asi que tambien cambia solo.

1. **Antes de cambiar las llaves, retirar las suscripciones de prueba.** Las de
   renovacion automatica tienen fuentes de pago del sandbox, que en produccion
   no existen: el job intentaria cobrarles, fallaria tres veces y las dejaria
   vencidas, con correos de cobro fallido. Y todas dan acceso sin que nadie
   haya pagado. Se cancelan de inmediato desde `/admin/suscripciones`; la
   consulta para encontrarlas y la comprobacion estan en "Antes del lanzamiento
   comercial", punto 6.
2. Poner las cuatro llaves de produccion. **Las cuatro**: con llaves mezcladas
   la API no arranca, a proposito.
3. Si `WOMPI_API_BASE_URL` esta puesta con la URL del sandbox, borrarla. Si no
   coincide con las llaves, la API tampoco arranca.
4. En el panel de Wompi, **en modo produccion**, configurar la URL de eventos
   (`https://api.<dominio>/webhooks/wompi`): se guarda aparte para cada
   ambiente, y el secreto de eventos de produccion es otro.
5. Redesplegar, mirar la linea del log, y hacer un pago real de punta a punta
   antes de anunciar nada.

`PAYMENT_PROVIDER=fake` enciende una pasarela simulada (una pagina de la API
con "aprobar" y "rechazar") para desarrollo y para los tests de punta a
punta. **Nunca en produccion**: aprueba pagos sin cobrar, y la API no tiene
como detectarlo (la proteccion dependia de las llaves de Wompi y vuelve con la
pasarela nueva). En desarrollo va junto con `API_PUBLIC_URL` si la API no esta
en `http://localhost:8000`.

## Comprobacion despues del primer despliegue

1. `https://api.sebasanalisis.com/health` devuelve `{"status":"ok"}`.
2. `https://api.sebasanalisis.com/docs` lista los endpoints.
3. Entrar a la web con el correo del administrador.
4. Abrir una mesa de ruleta y registrar un numero — esto confirma de una vez
   que el CORS y la URL de la API quedaron bien.

## MVP sin dominio propio (dominios gratuitos de Dokploy)

Mientras no se compre `sebasanalisis.com`, se puede desplegar igual con los
subdominios gratuitos que Dokploy genera para cada aplicacion (tipo
`algo-random.sslip.io`). **Estos dominios son solo HTTP**: `sslip.io` no
soporta HTTPS/SSL y Dokploy lo advierte al generarlos — el toggle de "HTTPS"
no tiene ningun efecto ahi, a diferencia de `traefik.me` en otras instancias.

Esto no es un problema mientras **las dos aplicaciones queden en HTTP por
igual**. El bloqueo por contenido mixto solo aparece cuando se mezclan
protocolos distintos entre frontend y API — con ambas en HTTP no hay
inconsistencia.

Con los dominios generados, las variables cambian de valor y de protocolo:

```
# API - Environment
CORS_ORIGINS=["http://DOMINIO-WEB-GENERADO.sslip.io"]

# Web - Build Arguments
NEXT_PUBLIC_API_BASE_URL=http://DOMINIO-API-GENERADO.sslip.io
```

### Migrar al dominio real cuando se compre

No basta con cambiar el dominio en Dokploy. Hay que repetir estos dos pasos o
la aplicacion queda viva pero rota:

1. Actualizar `CORS_ORIGINS` en la API al nuevo dominio del frontend, y de
   paso pasar de `http://` a `https://` — el dominio real si va con HTTPS.
2. Cambiar `NEXT_PUBLIC_API_BASE_URL` en los Build Arguments del Web (tambien
   a `https://`) y **reconstruir** — un reinicio no alcanza, porque Next.js
   incrusta esa variable en el JavaScript durante el build, no la lee al
   arrancar.

Repetir la comprobacion de la seccion anterior despues de migrar.

**Hecho el 2026-10-07.** En el primer intento las dos URL quedaron cruzadas
(`CORS_ORIGINS` con el dominio de la API y `NEXT_PUBLIC_API_BASE_URL` con el del
frontend) y `/health` respondia bien igual, porque no pasa por el CORS del
navegador. Dos comprobaciones que si lo detectan:

```
# Debe responder 200. Un 400 "Disallowed CORS origin" es CORS_ORIGINS mal puesto.
curl -s -o /dev/null -w "%{http_code}\n" -X OPTIONS https://api.sebasanalisis.com/auth/login \
  -H "Origin: https://sebasanalisis.com" -H "Access-Control-Request-Method: POST"
```

Y en el navegador, al intentar entrar, la pestana Red debe mostrar la peticion
saliendo hacia `https://api.sebasanalisis.com/auth/login`, no hacia
`https://sebasanalisis.com/auth/login`.

No se usa `www.sebasanalisis.com`: el registro se borro del DNS. Si algun dia se
quiere, se agrega en Dokploy como dominio del Web con redireccion al principal;
un registro DNS sin dominio en Dokploy responde con error de certificado.

## Correo

La API envia correos de verificacion, de restablecimiento de contrasena y de
aviso. El codigo solo conoce SMTP generico; el proveedor elegido es Resend.

### Como quedo encendido (2026-10-07)

Resend confirmo que su politica de uso admite el producto (analisis estadistico
por suscripcion, que no recibe apuestas). Si algun dia hay que cambiar de relay
(Brevo, Amazon SES), solo cambian las variables `SMTP_*` y los registros DNS.

- **Dominio remitente**: el subdominio `correo.sebasanalisis.com`, dado de alta
  en Resend. No el dominio principal: separa la reputacion del correo automatico.
- **Registros en el DNS de Hostinger.** Los valores se copian del panel de
  Resend (cambian con la region y con el tiempo; los de su guia publica ya no
  coincidian). En el campo *Name* de Hostinger va el nombre **sin** el dominio:

  | Para que | Tipo | Name | Valor |
  |---|---|---|---|
  | SPF (ruta de retorno) | MX | `send.correo` | el del panel de Resend, prioridad 10 |
  | SPF | TXT | `send.correo` | el `v=spf1 ...` del panel de Resend |
  | DKIM | TXT | `resend._domainkey.correo` | la clave `p=...` completa del panel |
  | DMARC | TXT | `_dmarc` | `v=DMARC1; p=none;` |

  El DMARC va en el dominio raiz y cubre tambien el subdominio. Empieza en
  `p=none`, como recomienda Resend. Queda **sin `rua`**: el correo de soporte es
  una cuenta de Gmail (decidido el 2026-10-07), y los reportes DMARC hacia un
  dominio ajeno solo se entregan si ese dominio los autoriza en su DNS, cosa que
  con Gmail no se puede. Si algun dia hay un buzon en el dominio propio, se
  agrega `rua=mailto:...` y con los reportes se decide subirlo a `p=quarantine`.
- **Variables de la API**: las del bloque de "Variables de entorno". Host,
  puertos y usuario salen de `resend.com/docs/send-with-smtp` (leida el
  2026-10-07): host `smtp.resend.com`, usuario `resend`, contrasena la API key.
  El 587 cifra con STARTTLS y el 465 es TLS desde el inicio; los dos funcionan
  con `SMTP_USE_TLS=true`. **No usar el 2465 ni el 2587**: el codigo solo trata
  como TLS directo el 465. Si el VPS no deja salir por el 587, se cambia a 465.
- **API key**: con permiso solo de envio (*Sending access*) y restringida a ese
  dominio. Vive unicamente en Dokploy.
- **Seguimiento de aperturas y de clics: apagado.** El de clics reescribe los
  enlaces de verificacion.
- **Recepcion (*Enable Receiving*)**: no hace falta. El remitente es
  `no-responder@` y los correos recibidos gastan la misma cuota. Si esta
  encendida, hay un MX en `correo` que se borra al apagarla.

### Cuota y `EMAIL_DAILY_LIMIT`

El plan gratuito de Resend da **100 correos al dia y 3.000 al mes**; el dia se
cuenta en UTC, igual que el tope de la API. `EMAIL_DAILY_LIMIT=80` deja margen
porque la cuota de Resend cuenta todo lo que salga de la cuenta (tambien las
alertas de GlitchTip cuando usen el mismo relay) y porque el contador de la API
vive en memoria: un reinicio lo pone en cero.

Al llegar al tope la API deja de enviar hasta el dia siguiente y lo registra
como error, que llega al monitoreo: es la senal de que alguien esta abusando del
registro o de que el plan ya queda corto. **Antes del lanzamiento comercial se
pasa al plan Pro** (sin tope diario) y se sube `EMAIL_DAILY_LIMIT`: con 100
diarios, un dia de muchos registros deja gente sin correo de verificacion.

### Comprobacion

Hecha el 2026-10-07 con una cuenta nueva: registro, "¿Olvidaste tu contraseña?"
y aviso de cuenta eliminada llegaron y sus enlaces funcionaron. Se repite cada
vez que se toque el dominio, el DNS o las `SMTP_*`:

1. Registrar una cuenta con un correo propio: llega el correo y el enlace, que
   empieza por `https://sebasanalisis.com/verificar-correo`, confirma la cuenta.
2. "¿Olvidaste tu contraseña?" y eliminar la cuenta desde `/cuenta`.
3. En Gmail, "Mostrar original": SPF, DKIM y DMARC en `PASS`.

Si no llega nada: el log de la API en Dokploy y la tabla *Emails* de Resend.

**Entrega conocida**: en Gmail llego a la bandeja principal; en Hotmail llego a
**correo no deseado**. Es frecuente con un dominio recien estrenado y sin
historial de envio, y no se arregla con una variable. Las pantallas le dicen al
usuario que revise esa carpeta. **Vuelto a probar el 2026-10-19**: en Hotmail
el correo de verificacion llego a la bandeja principal.

### Modo oscuro y colores (2026-10-20)

Los correos son oscuros, con los colores de la app. Cada cliente los trata
distinto en modo oscuro (Litmus, "The Ultimate Guide to Dark Mode for Email
Marketers", y caniemail.com, leidos el 2026-10-20):

- **Gmail web, Apple Mail**: como estan disenados, en los dos modos.
- **Gmail en Android, Outlook.com y Outlook movil**: oscurecen solo los fondos
  claros; un correo oscuro queda igual.
- **Gmail en iPhone con el telefono en modo oscuro**: invierte todos los
  colores y lo muestra **claro**. Es lo que se vio el 2026-10-20. No hay forma
  documentada de evitarlo salvo un truco que solo conserva texto blanco; se
  decidio aceptarlo y que esa version clara se lea bien. Con el telefono en
  modo claro se ve oscuro.

**Comprobacion de cada tipo de correo**, despues de desplegar la rama que lo
cambio. Con una cuenta propia en `https://sebasanalisis.com` (llaves de
sandbox):

| Correo | Como provocarlo |
|---|---|
| Confirma tu correo | Registrar una cuenta nueva |
| Restablece tu contraseña | "¿Olvidaste tu contraseña?" en el ingreso |
| Tu contraseña cambió | `/cuenta`, Contraseña |
| Confirma tu nuevo correo y el aviso al anterior | `/cuenta`, Correo |
| Bienvenida y recibo | Suscribirse en `/planes` con la tarjeta `4242 4242 4242 4242` |
| Medio de pago cambiado | `/cuenta`, "Cambiar el medio de pago" |
| Paso a pago manual | `/cuenta`, pasar a pago manual |
| Renovacion cancelada | `/cuenta`, cancelar la renovacion |
| Extendimos, cancelamos la renovacion, termino | `/admin/suscripciones` sobre esa cuenta |
| Elige una contraseña nueva | `/admin/usuarios`, forzar el restablecimiento |
| Cuenta eliminada | `/cuenta`, Eliminar cuenta (al final) |

Los avisos del job (cobro, periodo por vencer, cobro fallido, vencida, cambio
de precio, aviso legal) usan la misma plantilla: si los de arriba se ven bien,
esos tambien. En cada uno: abrirlo en la app de Gmail del iPhone en modo claro
(debe verse oscuro) y en modo oscuro (claro, legible, con el boton y el enlace
escrito debajo), y en Hotmail; el logo tiene que cargar, y en Gmail web
"Mostrar original" debe seguir con SPF, DKIM y DMARC en `PASS`.

### Sin proveedor

Con `EMAIL_BACKEND=console` (o sin la variable) no se envia nada: cada correo
sale en el log de la API, con su enlace. Sirve para probar el flujo a mano en
desarrollo, pero un usuario real no recibe nada.

`EMAIL_BACKEND=file` y `RATE_LIMIT_ENABLED=false` son solo para los tests de
punta a punta. **Nunca van en produccion.**

## Monitoreo de errores con GlitchTip

La API (`sentry-sdk`) y el frontend (`@sentry/nextjs`) ya traen el monitoreo,
**apagado mientras no tengan DSN**. Encenderlo fue instalar GlitchTip en el VPS
y pegar dos DSN. GlitchTip habla el protocolo de Sentry y corre en el mismo
VPS: los errores no salen a ningun tercero.

Lo que el codigo nunca envia, haya el error que haya: cabeceras
`Authorization` y cookies, cuerpos de `/auth/*`, `/billing/*` y `/webhooks/*`,
variables locales de los tracebacks, y desde el navegador ningun cuerpo de
peticion (`backend/app/core/monitoring.py`, `frontend/lib/monitoring.ts`).

El VPS tiene 8 GB de RAM (confirmado el 2026-10-06), suficiente para GlitchTip
junto a la aplicacion. Antes de instalar, mirar igual la memoria libre real con
`free -h`.

### Como quedo instalado (2026-10-07)

GlitchTip corre en `https://errores.sebasanalisis.com`, como un servicio
*Compose* aparte dentro del mismo proyecto de Dokploy.

1. **DNS.** En Hostinger, un registro `A` con Name `errores` hacia la IP del VPS.
2. **Compose.** Es el de ejemplo de la documentacion oficial de GlitchTip
   (`glitchtip.com/assets/compose.sample.yml`, leido el 2026-10-07; al
   actualizar de version mayor se vuelve a leer, porque los servicios que trae
   han cambiado entre versiones), con tres cambios: los secretos salen de
   variables, Postgres lleva contrasena, y el puerto 8000 **no se publica** en
   el VPS (`expose` en lugar de `ports`): publicado, GlitchTip quedaria abierto
   por HTTP sin pasar por el proxy.

   ```yaml
   x-environment: &default-environment
     DATABASE_URL: postgres://postgres:${POSTGRES_PASSWORD}@postgres:5432/postgres
     VALKEY_URL: redis://valkey:6379
     SECRET_KEY: ${SECRET_KEY}
     EMAIL_URL: ${EMAIL_URL}
     GLITCHTIP_DOMAIN: https://errores.sebasanalisis.com
     DEFAULT_FROM_EMAIL: alertas@correo.sebasanalisis.com
     ENABLE_USER_REGISTRATION: "False"
     ENABLE_ADMIN: "False"
     ENABLE_OPENAPI: "False"
     GLITCHTIP_ENABLE_MCP: "False"
     GLITCHTIP_ENABLE_DUCKDB: "False"

   services:
     postgres:
       image: postgres:18
       environment:
         POSTGRES_PASSWORD: ${POSTGRES_PASSWORD}
       restart: unless-stopped
       volumes:
         - pg-data:/var/lib/postgresql
     valkey:
       image: valkey/valkey:9
       restart: unless-stopped
     web:
       image: glitchtip/glitchtip:6
       depends_on:
         - postgres
         - valkey
       expose:
         - "8000"
       environment:
         <<: *default-environment
         SERVER_ROLE: all_in_one
       restart: unless-stopped
       volumes:
         - uploads:/code/uploads

   volumes:
     pg-data:
     uploads:
   ```

3. **Base de datos propia.** GlitchTip usa el PostgreSQL de su compose.
   **Nunca** se le da la `DATABASE_URL` de Sebasanalisis.
4. **Secretos**, en la pestana *Environment* del servicio:

   ```
   SECRET_KEY=<openssl rand -hex 32; distinta a JWT_SECRET_KEY>
   POSTGRES_PASSWORD=<openssl rand -hex 24>
   EMAIL_URL=smtp+tls://resend:<API key de Resend>@smtp.resend.com:587
   ```

   La contrasena de Postgres va en hexadecimal porque viaja dentro de una URL.
   La API key de Resend es **una aparte** de la de la aplicacion, solo de envio:
   se puede revocar sin tocar la API. Las alertas salen por el mismo dominio
   remitente y gastan la misma cuota diaria de Resend.
5. **Registro cerrado desde el inicio.** Con `ENABLE_USER_REGISTRATION: "False"`
   GlitchTip deja registrar solo a la primera cuenta: no hace falta redesplegar
   despues de crearla.
6. **Dominio y HTTPS.** En *Domains* del servicio: `errores.sebasanalisis.com`,
   servicio `web`, puerto 8000, HTTPS.
7. **Dos proyectos**: `sebasanalisis-api` (Python/FastAPI) y `sebasanalisis-web`
   (JavaScript/Next.js). Cada uno muestra su DSN.
8. **Los DSN**:
   - `SENTRY_DSN` en *Environment* de la API -> redesplegar;
   - `NEXT_PUBLIC_SENTRY_DSN` en *Build Arguments* del Web -> **reconstruir**
     (se incrusta en el build, igual que `NEXT_PUBLIC_API_BASE_URL`).
9. **Alertas.** En cada proyecto, una alerta "1 evento en 1 minuto" con correo a
   los miembros del equipo del proyecto. GlitchTip no distingue errores nuevos:
   alerta por cantidad en una ventana. Si un error ruidoso gasta la cuota de
   correo, se sube la ventana. La casilla de monitores de disponibilidad queda
   marcada, para el monitor del job de renovaciones del paso 5.
10. **Retencion**: 90 dias, el valor por defecto (`GLITCHTIP_RETENTION_DAYS`).
11. **Chequeo externo de disponibilidad.** El 2026-10-07 se decidio no
    tenerlo; **el 2026-10-19 el usuario decidio ponerlo antes del lanzamiento**,
    con UptimeRobot: GlitchTip vive en el mismo VPS, y si el VPS entero se cae,
    se cae con el y nadie recibe aviso. Los pasos estan en "Antes del
    lanzamiento comercial", punto 7.

### Comprobacion (cierra el paso 0 de la Fase 4)

Hecha el 2026-10-07: los dos eventos llegaron a su proyecto y el correo de
alerta tambien. Se repite cada vez que se toquen los DSN o GlitchTip. Un error
provocado a proposito en cada lado tiene que aparecer en su proyecto:

- **Frontend**: abrir `https://sebasanalisis.com/login`, y en la consola del
  navegador ejecutar
  `setTimeout(() => { throw new Error("prueba de monitoreo web") }, 0)`.
  Debe aparecer en `sebasanalisis-web` en menos de un minuto.
- **API**: en la terminal de la aplicacion API en Dokploy, **desde `/app`**
  (la terminal abre en `/`, y desde ahi el comando falla sin enviar nada):
  `cd /app && python -c "from app.main import app; import sentry_sdk; sentry_sdk.capture_exception(RuntimeError('prueba de monitoreo api')); sentry_sdk.flush()"`.
  Debe aparecer en `sebasanalisis-api`.
- Abrir cada evento y confirmar que **no** trae cabecera `Authorization` ni
  cuerpos de peticion.

Si no llega nada: revisar que el DSN use `https://` y el dominio publico, que
el Web se haya reconstruido (no solo reiniciado), y que el navegador no este
bloqueando la peticion a `errores.sebasanalisis.com` (pestana Red).

## Antes del lanzamiento comercial (Fase 5, paso 5.6; antes Fase 4, paso 9)

La lista de `PLATAFORMA_COMPLETA.md` §9, con el estado del 2026-10-19 en
`HOJA_DE_RUTA.md` §5 (paso 5.6). Aqui van los pasos a mano y como comprobar que quedaron
bien. El orden importa: **respaldos, monitor externo y correo primero**, llaves
de produccion al final, cuando lo demas este hecho.

Lo que no es operativo y tambien bloquea (no se resuelve aqui): los textos
legales revisados por el abogado, el responsable del tratamiento, la
facturacion electronica (con Siigo; a quien va, por definir; la base esta construida y la emision no) y lo que exige la pasarela nueva
en seguridad de pagos (`PLATAFORMA_COMPLETA.md` §10 n.º 4, 8, 10 y 16).

### 1. Respaldos de la base y prueba de restauracion

Hoy no hay evidencia de que la base tenga respaldos: Dokploy los hace solo si
se le configura un destino S3. Es lo primero, porque sin respaldo un error de
disco o un borrado no tiene vuelta.

**Destino: un bucket privado de Cloudflare R2.** Gratis hasta 10 GB al mes;
despues, US$0,015 por GB (pagina de precios de R2, leida el 2026-10-19). Los
pasos de los dos lados salen de la guia de Dokploy "Cloudflare R2"
(`docs.dokploy.com/docs/core/cloudflare-r2`, leida el 2026-10-19); si la
version de Dokploy del VPS muestra otros nombres, valen los de la pantalla.

1. **En Cloudflare**: *R2 Object Storage* -> *Create bucket*, con un nombre como
   `sebasanalisis-respaldos`. Sin acceso publico: el respaldo tiene correos,
   pagos y datos personales.
2. *R2 Object Storage* -> *Manage API tokens* -> crear un **Account API
   token** (no el *User API token*: el de cuenta no depende de que un usuario
   siga en la cuenta) con permiso **Object Read & Write**, **limitado a ese
   bucket**, sin vencimiento o con uno anotado en el calendario. Copiar el
   *Access Key ID* y el *Secret Access Key* (los de "S3 clients"; el *Token
   value* no se usa) y el *Endpoint* (`https://<id de la cuenta>.r2.cloudflarestorage.com`,
   sin `eu` ni el nombre del bucket): el secreto se muestra una sola vez. No
   pegar las llaves en ningun chat ni archivo del repositorio.
3. **En Dokploy**, en los destinos S3 (`/dashboard/settings/destinations`):
   *Access Key Id*, *Secret Access Key*, *Endpoint*, *Bucket* y *Region*. La
   guia de Dokploy pide la region de R2 (`WNAM`, `ENAM`...); si la prueba de
   conexion falla, probar con `auto`. Probar la conexion antes de guardar.
4. **En la base de Sebasanalisis** (el servicio PostgreSQL de Dokploy, no la de
   GlitchTip) -> pestana *Backup* -> crear el respaldo:
   - *Select Destination S3 Bucket*: el destino del paso 3.
   - *Database Name*: `sebasanalisis-db` (el nombre de la base en el VPS, el
     final de su `DATABASE_URL`; con `sebasanalisis` falla con "database does
     not exist").
   - *Schedule Cron*: `0 8 * * *` (todos los dias a las 8:00 UTC, las 3 a. m.
     en Colombia).
   - *Prefix*: `produccion/`.
   - *Enabled*: encendido.
5. Usar *Test* y comprobar en el bucket de R2 que aparecio un archivo bajo
   `produccion/`.
6. **Cuanto se guarda**: si la pantalla del respaldo tiene un campo para
   conservar las ultimas N copias, poner `14`. Si no lo tiene, en el bucket de
   R2 crear una regla de ciclo de vida que borre los objetos de mas de 30 dias.
   Sin ninguna de las dos, los respaldos se acumulan (es poco espacio, pero son
   datos personales guardados sin plazo).

**Prueba de restauracion, sin tocar la base de produccion.** Se restaura en una
base aparte y se comparan cifras. **Nunca se usa *Restore* desde la pestana
*Backup* de la base de produccion**: restauraria encima de los datos vigentes.

1. En el mismo proyecto de Dokploy, crear un servicio PostgreSQL 16 nuevo,
   `sebasanalisis-restauracion`, con una contrasena cualquiera. No se conecta a
   ninguna aplicacion.
2. En **ese** servicio nuevo: pestana *Backup* -> *Restore*:
   - *Select Source S3 Bucket*: el destino de R2.
   - *Search for Backup File*: escribir `produccion/` y elegir el mas reciente.
   - *Database Name*: `sebasanalisis-db`.
   - *Restore*.
3. En la terminal de cada una de las dos bases (produccion y la restaurada),
   correr lo mismo y comparar:

   ```
   psql -U <usuario> -d sebasanalisis-db -c "select version_num from alembic_version;"
   psql -U <usuario> -d sebasanalisis-db -c "select (select count(*) from users) usuarios, (select count(*) from subscriptions) suscripciones, (select count(*) from payments) pagos, (select count(*) from spins) giros, (select max(created_at) from payments) ultimo_pago;"
   ```

   Tiene que coincidir la version de la migracion, y las cifras tienen que ser
   iguales o un poco menores en la restaurada (lo que entro despues del
   respaldo). Si la restaurada esta vacia o falla, el respaldo no sirve: se
   revisa antes de seguir.
4. Borrar el servicio `sebasanalisis-restauracion`: tiene una copia de los datos
   personales y no hace falta.
5. Anotar la fecha de la prueba en `HOJA_DE_RUTA.md` §5 (paso 5.6). Repetirla
   cada vez que cambie la version de PostgreSQL o el destino.

### 2. Resend Pro y `EMAIL_DAILY_LIMIT`

Con 300 a 800 registros al abrir, el plan gratuito (100 correos al dia) deja a
gente sin correo de verificacion. Y el aviso legal (§6.7) envia hasta la mitad
del tope por dia.

1. En el panel de Resend, en facturacion, pasar al plan **Pro**: US$20 al mes
   por 50.000 correos, sin tope diario; el excedente se cobra por miles
   (pagina de precios de Resend, leida el 2026-10-19).
2. En *Environment* de la API: `EMAIL_DAILY_LIMIT=1500`. Es un freno ante un
   abuso del registro, no la cuota: 50.000 al mes son unos 1.600 al dia.
   Redesplegar la API. El job de renovaciones lee la misma variable.
3. Comprobacion: registrar una cuenta con un correo propio y ver el correo en la
   tabla *Emails* de Resend; en el log de la API no debe aparecer "Tope diario de
   correos alcanzado". El plan vigente se ve en la facturacion de Resend.

El contador del tope vive en memoria y por proceso: la API y el job llevan cada
uno el suyo y un redespliegue lo pone en cero. Por eso no es un limite exacto.
El aviso legal no depende de ese contador: cuenta sus envios en la base.

### 3. Correo: SPF, DKIM, DMARC y la entrega en Hotmail

Configurados el 2026-10-07 (ver "Correo"). Antes de abrir, comprobar que siguen
asi y repetir la prueba en Hotmail, donde el correo llego a no deseado.

1. En el panel de Resend, *Domains*: `correo.sebasanalisis.com` en *Verified*.
2. Desde cualquier equipo:

   ```
   nslookup -type=TXT _dmarc.sebasanalisis.com
   nslookup -type=TXT resend._domainkey.correo.sebasanalisis.com
   nslookup -type=TXT send.correo.sebasanalisis.com
   ```

   Deben responder `v=DMARC1; p=none;`, la clave `p=...` del panel de Resend y el
   `v=spf1 ...`, respectivamente.
3. Registrar una cuenta con un correo de Gmail y otra con uno de Hotmail u
   Outlook. En Gmail, "Mostrar original": SPF, DKIM y DMARC en `PASS`.
4. En Hotmail, si llega a no deseado: marcarlo como "No es correo no deseado" y
   repetir unos dias despues. Las pantallas ya le dicen al usuario que revise
   esa carpeta. Subir el DMARC a `p=quarantine` solo con reportes (`rua`), que
   hoy no hay.

### 4. Job de renovaciones: comprobar que sigue corriendo

Programado el 2026-10-13 (ver "Job de renovaciones"). Nadie avisa si deja de
correr.

1. Dokploy -> aplicacion API -> *Schedules* -> "Renovaciones": habilitada, con
   `0 * * * *`.
2. Abrir el log de la ultima ejecucion: debe ser de la ultima hora y terminar
   con tres lineas, `Renovaciones: ...`, `Traslados de precio: ...` y, desde el
   paso 9, `Avisos legales: ...`.
3. Correrla una vez a mano desde la lista y ver las mismas tres lineas.

### 5. Formulario de tarjeta y Nequi en el VPS (sandbox)

> **Superado.** El formulario era de Wompi y salio con el el 2026-10-23 (paso
> 5.1). La prueba equivalente con la pasarela nueva se escribe en el 5.3.

**Probado el 2026-10-19 por el usuario**: el alta con la tarjeta `4242` quedo
aprobada y el cambio a Nequi funciono. Los pasos, por si hay que repetirlo con
las llaves de sandbox, desde `https://sebasanalisis.com`:

1. Cuenta nueva, correo confirmado -> `/planes` -> "Suscribirme" -> "Renovacion
   automatica" -> aceptar los dos documentos de Wompi -> tarjeta
   `4242 4242 4242 4242`, vencimiento futuro, CVC de 3 digitos. Debe terminar en
   "Pago aprobado" y entrar a la mesa.
2. En `/cuenta`, "Cambiar el medio de pago" con el Nequi `3991111111`: sale la
   espera de la aprobacion y despues la caja verde "Medio de pago actualizado:
   Nequi".
3. En el log de la API no debe aparecer ningun dato de la tarjeta, y en
   GlitchTip tampoco.
4. Esta cuenta es de prueba: se retira con las demas en el paso 6.

### 6. Llaves de produccion de Wompi

> **Superado.** Wompi salio del proyecto (paso 5.1). Las llaves de produccion de
> la pasarela nueva y su URL de eventos se escriben en el 5.3; el webhook ya es
> `POST /webhooks/payments`.

**Al final**, con lo anterior hecho, Wompi habiendo aprobado el comercio para
produccion y la respuesta de Wompi sobre PCI DSS (§10 n.º 15). El procedimiento
esta en "Pasar de sandbox a produccion" (seccion "Pagos con Wompi"). Lo que se
agrega:

1. **Listar las suscripciones de prueba**, en la terminal de la base:

   ```
   select u.email, s.status, s.renewal_mode, s.current_period_end
   from subscriptions s join users u on u.id = s.user_id
   where s.status in ('pending', 'active', 'past_due', 'canceled');
   ```

   Con llaves de sandbox todas son de prueba. A cada una: en
   `/admin/suscripciones`, "Cancelar de inmediato", con el motivo "Suscripcion
   de prueba del sandbox". Quita el acceso y la referencia del medio de pago, y
   deja su fila en la bitacora. Repetir la consulta: no debe quedar ninguna
   `active`, `past_due` ni `canceled` con el periodo vigente.
2. Cambiar las cuatro llaves y redesplegar, como dice esa seccion. El log de
   arranque debe decir `Pagos: Wompi, ambiente production
   (https://production.wompi.co/v1)`.
3. `https://api.sebasanalisis.com/billing/availability` debe responder la llave
   `pub_prod_...` y `"api_base_url": "https://production.wompi.co/v1"`.
4. URL de eventos en el panel de Wompi, **en modo produccion**:
   `https://api.sebasanalisis.com/webhooks/wompi`.
5. **Un pago real pequeno de punta a punta.** En `/admin/descuentos`, un cupon
   del 99 % para el plan mensual, con un solo uso: el cobro queda en 1.000 COP.
   La documentacion leida no dice el monto minimo de Wompi: si rechaza uno tan
   bajo, usar un porcentaje menor.
   Suscribirse con una tarjeta propia en renovacion automatica, ver "Pago
   aprobado", el correo de bienvenida y el pago en `/admin/pagos`. Despues:
   desactivar el cupon, cancelar esa suscripcion desde el admin, reembolsar el
   pago en el panel de Wompi y registrarlo en `/admin/pagos`.
6. Mirar el log del webhook en el panel de Wompi: la respuesta debe ser `200`.

### 7. Monitor externo de disponibilidad (UptimeRobot)

Decidido el 2026-10-19. GlitchTip avisa de errores, pero vive en el mismo VPS:
si el VPS se cae, nadie se entera. Un servicio de afuera revisa cada pocos
minutos que la aplicacion responda y avisa por correo si no.

**Plan**: el gratuito de UptimeRobot da 50 monitores, revisa cada 5 minutos y
avisa por correo (pagina de precios, leida el 2026-10-19). La misma pagina lo
describe "para proyectos de hobby y sin fines de lucro": antes de depender de
el, revisar sus terminos de servicio, y si no admiten un producto por
suscripcion, pasar al plan pago mas barato. Los nombres de los campos pueden
variar con la version de su panel.

1. Crear la cuenta en `uptimerobot.com` con el correo que tiene que recibir los
   avisos, y confirmarlo. Si se usa el de soporte
   (`sebas.analisis.ia.com@gmail.com`), el aviso llega al mismo lugar que las
   consultas de los clientes.
2. *Add New Monitor*, tipo **HTTP(s)**:
   - Nombre: `API - health`.
   - URL: `https://api.sebasanalisis.com/health`.
   - Intervalo: 5 minutos.
   - Contacto de alerta: el correo del paso 1.
3. Otro igual para el sitio:
   - Nombre: `Web`.
   - URL: `https://sebasanalisis.com`.
4. No hace falta vigilar `errores.sebasanalisis.com`: si cae solo GlitchTip, la
   aplicacion sigue funcionando.

**Configurado y comprobado el 2026-10-19** por el usuario: los dos monitores quedaron en verde, y con la API detenida llegaron los correos de *Down* y de *Up*. Los terminos de UptimeRobot, revisados por el usuario, admiten el plan gratuito para este uso.

**Comprobacion**:

- Los dos monitores aparecen en verde (*Up*) a los pocos minutos.
- Prueba de una caida, en un horario sin usuarios: en Dokploy, detener la
  aplicacion API (*Stop*). En 5 a 10 minutos tiene que llegar el correo de
  *Down*. Volver a iniciarla (*Start*) y esperar el correo de *Up*. Si no
  llega nada, revisar el contacto de alerta y la carpeta de no deseado.

### 8. Verificacion contra bots (Cloudflare Turnstile)

Decidido el 2026-10-20. El registro, el ingreso y el olvido de contrasena le
piden al navegador un token de Turnstile, que la API valida contra Cloudflare
(`app/core/bot_check.py`). Casi siempre es invisible; a veces muestra una
casilla. No hace falta mover el DNS a Cloudflare. Los nombres de los campos del
panel pueden variar con su version.

1. Crear una cuenta en `dash.cloudflare.com` (o entrar con una existente).
2. En el menu, **Turnstile** > *Add widget*:
   - Nombre: `Sebasanalisis`.
   - Hostnames: `sebasanalisis.com`.
   - Modo: **Managed**.
3. Al guardar, el panel muestra dos llaves: la de sitio (*Site Key*) y la secreta
   (*Secret Key*). No pegarlas en ningun chat ni en el repositorio.
4. En Dokploy, en la API (*Environment*), agregar `TURNSTILE_SITE_KEY` y
   `TURNSTILE_SECRET_KEY` con esos valores y redesplegar la API. El frontend no
   necesita nada: la llave de sitio la entrega la API.

**Configurado y comprobado el 2026-10-20** por el usuario: widget en modo
*Managed* para `sebasanalisis.com`, sin pre-clearance (el sitio no pasa por el
proxy de Cloudflare). El log dice `Turnstile`, el widget aparece en las tres
pantallas y los tres formularios funcionan.

**Comprobacion**:

- El log de arranque de la API dice `Verificacion contra bots: Turnstile`. Si
  dice `apagada`, falta alguna de las dos variables; si la API no arranca, se
  puso una sola.
- En `https://sebasanalisis.com/login` aparece el widget de Cloudflare encima del
  boton *Entrar*, y el boton espera a que termine. Entrar con una cuenta real
  funciona.
- Registrar una cuenta de prueba y pedir el enlace de "olvide mi contrasena"
  funcionan igual.

### 9. Cabeceras de seguridad y CSP: comprobar despues de desplegar

Desde el paso 9 (2026-10-20) el sitio manda una CSP con nonce y las dos
aplicaciones mandan HSTS, `nosniff`, `X-Frame-Options` y `Referrer-Policy`. Un
recurso que la CSP no contemple deja de funcionar sin error visible en la
pagina: por eso se comprueba en produccion.

**Comprobado el 2026-10-20** por el usuario, despues de desplegar el PR #34: las
cabeceras, ninguna violacion de la CSP en la consola, y el cambio a tarjeta y a
Nequi en el sandbox.

1. Desde cualquier equipo:

   ```
   curl -sI https://sebasanalisis.com/login
   curl -sI https://api.sebasanalisis.com/health
   ```

   El sitio tiene que mostrar `content-security-policy` (con `'nonce-...'`),
   `strict-transport-security: max-age=31536000`, `x-frame-options: DENY` y ya no
   `x-powered-by`. La API, las mismas tres y ya no `server: uvicorn`.
2. En el navegador, con la consola de desarrollador abierta (F12), recorrer el
   ingreso, la mesa, Mi cuenta y el admin: no tiene que aparecer ningun error
   que diga `Content Security Policy`.
3. Cuando la pasarela nueva hable con el navegador (paso 5.3), repetir su flujo
   en `/cuenta`: es lo primero que la CSP romperia si falta su origen en
   `lib/csp.ts`.

## Antes del primer despliegue

- El repositorio **no** debe llevar `backend/.env`: tiene la clave JWT y la del
  administrador. Ya esta en `.gitignore`; verificalo con `git status` antes del
  primer commit.
- `docker-compose.yml` de la raiz es solo para desarrollo local. En el VPS no
  se usa.
