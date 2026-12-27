# Sebasanálisis — Hoja de ruta

> Punto de entrada a la documentación. Dice qué es el producto hoy, qué se construyó, qué decisiones cambiaron por el camino y qué se construye ahora. No define reglas ni fórmulas: apunta al documento que las define.
>
> **Se actualiza cada vez que se cierra un paso o se toma una decisión de rumbo.** Última actualización: 2026-12-14 (Fase 6: goles de fútbol en vivo; y el historial de una liga de fútbol o de baloncesto se carga solo al encenderla, con tope diario de consultas; §5, "Fase 6"). Antes: 2026-12-11 (Fase 6: mercados de jugador de la NBA con la API-NBA, NBA Cup con el historial de la NBA y su tramo A; §5, "Fase 6"). Antes: 2026-12-10 (Fase 6: tenis con Cito, plan Pro mensual; sale con una versión 1 sin backtest, §5, "Fase 6"). Antes: 2026-12-03 (Fase 6: contrapropuesta del cliente; entrega del 15 de enero definida, criterio alterno para los mercados sin cuotas históricas y proveedores de tenis revisados; §5, "Fase 6"). Antes: 2026-11-27 (Fase 6: requerimientos del cliente recibidos y proveedor propuesto, api-sports.io, solo para fútbol, baloncesto y voleibol). Antes: 2026-11-24 (Fase 6 decidida: recomendaciones deportivas, empezando por un backtest fuera de muestra). Antes: 2026-11-17 (Fase 5: lanzamiento hecho, venta abierta con Tipster Page y Siigo en producción; la renovación automática, paso 5.3b, cerrada y probada en producción).

---

## 1. El producto hoy

Sebasanálisis es una plataforma web por suscripción. El usuario registra a mano los números que salen en una mesa de ruleta y, después de cada giro, la plataforma le entrega **una recomendación** para el giro siguiente (qué apostar, o no apostar), con un Signal Score de 0 a 100, su banda, y el monto que pide cada gestión de banca.

La recomendación sale de reglas estadísticas sobre los resultados registrados. **No es una predicción**: cada giro es independiente y ninguna gestión de banca cambia la ventaja de la casa. Esa regla de lenguaje es la más importante del proyecto (`ARQUITECTURA_Y_ESTADISTICA.md` §0).

**Dónde está:** el núcleo (motor, mesa de ruleta, admin básico) está construido y aprobado. La Fase 4 (acceso, pagos, correo, legal, admin completo, multijuego) quedó construida. El cobro se construyó con Wompi y **solo se probó contra su sandbox: nunca se cobró dinero real y no hay clientes que migrar**. El 2026-10-22 Wompi salió del proyecto porque no admite el modelo de negocio, y lo reemplaza **Tipster Page**, que respondió el anexo técnico y mandó su documentación (2026-11-03, §5, "Paso 5.3"). La integración quedó construida y probada en su sandbox el 2026-11-05 (paso 5.3 cerrado); las llaves de producción esperan a la facturación con Siigo y a los textos legales v2. Hasta entonces, la única vía de acceso real es la manual del administrador, y **no se vende**.

**Hacia dónde va:** la Fase 5 (§5) deja la aplicación lista para vender:
- retirar Wompi;
- integrar Tipster Page, que cobra en euros;
- facturar cada pago con Siigo, convertido a pesos con la tasa del día;
- publicar los textos legales revisados;
- lanzar.

Después viene la **Fase 6** (§5, "Fase 6"): recomendaciones de apuestas deportivas. Empezó por un backtest fuera de muestra. Desde el 2026-12-03 se construye ya, para entregar el 15 de enero de 2027, y sale aunque el backtest no supere al mercado.

---

## 2. Mapa de documentos

| Documento | Qué define | Cuándo se lee |
|---|---|---|
| `CLAUDE.md` | Reglas de trabajo vigentes: lenguaje, stack, convenciones, qué no hacer. | Siempre, antes de escribir código. |
| `docs/HOJA_DE_RUTA.md` (este) | Estado, historia y rumbo. | Para ubicarse. |
| `docs/ARQUITECTURA_Y_ESTADISTICA.md` | Filosofía y terminología (§0), motor estadístico y de recomendación (§2), arquitectura y modelo de datos del núcleo (§3), alcance por etapas (§4). | Al tocar el motor, la mesa o el modelo de juego. |
| `docs/PLATAFORMA_COMPLETA.md` | Especificación de la Fase 4: acceso, pagos, admin, auth, legal, multijuego, preparación del stack. La Fase 5 la sigue usando: el núcleo de cobro se conserva, y la facturación con Siigo está en §3.17. | Al tocar cualquiera de esas áreas. |
| `docs/DESPLIEGUE.md` | Despliegue en el VPS con Dokploy, variables de entorno, dominios. | Al desplegar o agregar una variable. |
| `docs/design/` | Mockups de login, registro y mesa. | Al construir o cambiar esas pantallas. |
| `docs/reference/` | Insumos que no se modifican: estrategia verificada por un analista, boceto estadístico previo, comparativo que originó la Fase 3. | Como fuente; nunca como especificación vigente. |

**Si dos documentos se contradicen:** gana `ARQUITECTURA_Y_ESTADISTICA.md` sobre `CLAUDE.md` y sobre `PLATAFORMA_COMPLETA.md`, y se le pide al usuario que lo aclare antes de asumir.

---

## 3. Lo que ya se hizo

### Etapa 1 — MVP: analizador estadístico de ruleta (construido)

Ocho pasos, en este orden:

1. Schema de base de datos con Alembic y seed (usuario admin, ruleta europea y americana con su `categories_json`).
2. Auth: registro, login, refresh, perfil.
3. Admin: CRUD de juegos y variantes con formulario simple.
4. Menú principal y selector de juegos.
5. Mesa de ruleta con ingreso manual de números giro a giro.
6. Motor estadístico núcleo: frecuencia con shrinkage, recencia, χ², racha, EV, ranking top-3, auto-evaluación.
7. Motor de bankroll: martingala, d'Alembert, Fibonacci, plana y modo dos sectores.
8. Carga inicial de números al abrir una sesión.

Definido en `ARQUITECTURA_Y_ESTADISTICA.md` §2.1 a §2.9, §3 y §4.

### Fase 2 — Pagos con Wompi (decidida el 2026-09-17, no construida como fase aparte)

Se fijaron las reglas de pagos (firma, reconsulta, idempotencia, centavos, acceso en el servidor) y los cuatro tests obligatorios. **No se llegó a construir**: la Fase 3 entró antes, y la Fase 4 absorbió los pagos con un alcance mayor. Las reglas siguen vigentes tal cual y viven en `CLAUDE.md` y en `PLATAFORMA_COMPLETA.md` §3.1.

"Fase 2" también se usó para nombrar las **señales avanzadas del motor** (transición condicional, k-gramas, ciclo, señales de pleno). Esas siguen fuera de alcance y no tienen fecha (§6).

### Fase 3 — Motor de recomendación (decidida el 2026-09-22, construida)

El producto dejó de ser un analizador descriptivo y pasó a recomendar una sola jugada por giro. Entregó:

- `engine/recommendation.py`: catálogo de mercados desde `categories_json`, Signal Score, decisión y desempate determinista.
- La mesa muestra las tres gestiones de banca a la vez (plana, martingala, dos sectores); la sesión ya no elige una.
- `statistical_suggestions` se escribe: una fila por recomendación emitida, incluido el `NO_BET`.
- Backtest interno (`engine/backtest.py`, CLI y endpoint de admin).

Ajustes posteriores, ya construidos:

- **2026-09-23:** la vista deja de pintar el top-3, las señales por categoría, la racha y la tasa de coincidencia (los endpoints siguen). Un escalón de progresión solo avanza si el usuario apostó con esa gestión.
- **2026-09-24:** cuatro estados de salida (FUERTE, MEDIA, DÉBIL, SIN SEÑAL) con umbrales por variante; calibración vigente (`Z_MAX` 1.6, pesos 0.58/0.32/0.10); estado de parar de la mesa (banca agotada, límite de pérdida).
- **2026-11-19:** un mismo mercado se recomienda como mucho tres veces seguidas; la cuarta pasa al mejor de otra categoría, o a NO APOSTAR si ninguno llega al umbral débil (`MAX_REPEATS`, `ARQUITECTURA_Y_ESTADISTICA.md` §2.10, "Variación tras tres repeticiones"). Pedido del usuario, ya con la venta abierta: es el primer cambio del motor en la Fase 5.
- **2026-11-20:** más variación, por quejas de clientes. Un mercado amplio (color, paridad, alto/bajo) se refina en la docena o columna donde más cayeron sus resultados, si alguna llega al umbral débil. Y como mucho dos recomendaciones seguidas de la misma categoría (antes, tres del mismo mercado). Se descartó jugar solo a dos docenas o dos columnas: sube el acierto pero bajan las sesiones en positivo. La coincidencia baja del 47,6 % al 44,8 % y el ROI no cambia (`ARQUITECTURA_Y_ESTADISTICA.md` §2.10, "Más variación: refinamiento y racha por categoría").

Definido en `ARQUITECTURA_Y_ESTADISTICA.md` §2.10. El origen del cambio está en `docs/reference/Comparativo_Software_Actual_vs_Software_Deseado.md`.

---

## 4. Decisiones que cambiaron

Lo que un documento viejo o un trozo de código antiguo puede seguir sugiriendo, y ya no vale:

| Antes | Ahora | Desde |
|---|---|---|
| Producto descriptivo: mostraba estadísticas y un ranking top-3. | Motor de recomendación: una jugada por giro, o no apostar. | Fase 3 |
| Banner fijo de disclaimer en toda pantalla con sugerencias. | Retirado. Quedan dos líneas obligatorias en la tarjeta de recomendación; el resto lo cubren los términos. | Fase 3 |
| La sesión elegía una progresión al crearse. | La mesa muestra las tres; el usuario sigue la que quiera. | Fase 3 |
| Cinco gestiones de banca. | Tres: plana, martingala, dos sectores. D'Alembert y Fibonacci salieron del producto. | Fase 3 |
| Las progresiones avanzaban con el cierre de la recomendación, apostara o no el usuario. | Un escalón solo avanza si el usuario apostó con esa gestión. | 2026-09-23 |
| Tres bandas de señal. | Cuatro estados, con DÉBIL limitada a gestión plana. | 2026-09-24 |
| El motor recomendaba siempre el mercado de mayor score, aunque fuera el mismo giro tras giro (el 37 % de las recomendaciones eran la 4.ª seguida o más). | Como mucho tres veces seguidas el mismo mercado; la cuarta pasa al mejor de otra categoría o a NO APOSTAR. La tarjeta no avisa que es una variación (decisión del usuario). | 2026-11-19 |
| Como mucho tres veces seguidas el mismo mercado; un mercado 1:1 se recomendaba tal cual. | Como mucho dos seguidas de la misma categoría. Un mercado amplio se refina en la docena o columna donde más cayeron sus resultados, si alguna llega al umbral débil. La tarjeta no avisa de ninguna de las dos cosas. | 2026-11-20 |
| Lectura de pantallazos con un modelo de visión para cargar números. | Descartada. Todo número lo ingresa el usuario a mano; el proyecto no llama a ninguna IA. | MVP |
| Prueba gratuita (`access_type = trial`). | Desaparece. Cuenta nueva sin acceso hasta pagar, o acceso manual del admin. | Fase 4 |
| Cualquier cuenta registrada usa la mesa. | El acceso lo decide una sola función en el servidor, en todos los endpoints de juego. | Fase 4, paso 3 |
| Tipos TypeScript del cliente API mantenidos a mano. | Generados desde el OpenAPI de FastAPI. | Fase 4, paso 0 |
| Pagos como "Fase 2" independiente. | Parte de la Fase 4, con renovación automática, planes y cupones. | Fase 4 |
| Cobro solo con renovación automática y tarjeta tokenizada; PSE y transferencias descartados. | Dos modos: renovación automática con fuente tokenizada, y pago manual mes a mes para quien no tokeniza. | 2026-10-08 |
| Varios planes (mensual y anual). | Dos planes: mensual de 100.000 COP y de dos meses de 150.000 COP (el 2026-10-08 se había decidido uno solo). Se muestra y se cobra solo en COP. | 2026-10-09 |
| Mostrar además un precio fijo de 30 USD, solo visual (2026-10-08). | No se muestra: un solo precio, el que se cobra. | 2026-10-09 |
| Buzón de soporte en Hostinger sobre el dominio (`soporte@sebasanalisis.com`). | El correo de soporte y de contacto es una cuenta de Gmail: `sebas.analisis.ia.com@gmail.com`. | 2026-10-07 |
| Sin chequeo externo de disponibilidad: si el VPS se cae, no hay aviso (2026-10-07). | Monitor externo con UptimeRobot sobre `/health` de la API y la página de inicio, antes del lanzamiento: con clientes pagando, una caída del VPS tiene que avisar. Lo configura el usuario (`DESPLIEGUE.md`, "Antes del lanzamiento comercial"). | 2026-10-19 |
| Página de Juego Responsable (`/legal/juego-responsable`), exigida por §0 del documento de arquitectura. | Descartada por decisión del usuario: no se construye. Los documentos legales son cuatro (términos, datos, reembolsos, cookies). | 2026-10-08 |
| `GET /admin/users` devolvía todas las cuentas y el acceso se cambiaba con un desplegable, sin dejar rastro. | `/admin/usuarios` pagina, busca y filtra en el servidor; cada cambio de acceso pide un motivo y queda en la bitácora. | Fase 4, paso 3 |
| El registro pedía correo y contraseña. | Exige además aceptar los términos y la política de datos vigentes y declarar la mayoría de edad. | Fase 4, paso 2 |
| Un juego nuevo de resultados discretos se crearía completo desde el admin, sin escribir código (`PLATAFORMA_COMPLETA.md` §7.3). | El producto sale solo con la ruleta. Cada juego futuro tendrá su propio motor, escrito en código, y entrará como un módulo nuevo. El alta de juegos y de variantes del admin queda oculta, no borrada. | 2026-10-14 |
| La primera recomendación salía con 10 números registrados (la ventana más corta). | Sale con 11, y el formulario de mesa nueva lo avisa antes de abrir. | 2026-10-15 |
| Las apuestas de la sesión se contaban por casilla, y el porcentaje de ganadas solo se veía al cerrar. | Se cuentan por giro, con lo esperable por azar al lado, el resultado neto, el mejor momento y la peor caída, también con la mesa abierta. | 2026-10-15 |
| La ficha de un usuario en el admin repetía las acciones sobre su suscripción. | Las acciones viven solo en `/admin/suscripciones`; la ficha resume y enlaza. | 2026-10-15 |
| Sin facturación electrónica: el correo de cada pago es una constancia de pago. | Además, una factura electrónica por cada pago aprobado, emitida con Siigo. Sin construir. (Que fuera a consumidor final dejó de estar decidido el 2026-10-23.) | 2026-10-20 |
| La tarjeta se escribía en el widget de Wompi, en modo tokenización. | Se escribe en un formulario propio que la tokeniza contra la API de Wompi, cifrada, desde el navegador. Nequi se tokeniza por la API. La llave de cifrado la pide el backend, porque Wompi no deja pedirla desde el navegador. Construido y probado a mano contra el sandbox el 2026-10-19. **Retirado con Wompi el 2026-10-23 (paso 5.1).** | 2026-10-19 |
| Wompi como pasarela, con el sandbox probado y las llaves de producción como último paso del lanzamiento. | **Tipster Page** reemplaza a Wompi: Wompi no admite el modelo de negocio. Se retira el código propio de Wompi y se conserva el núcleo de cobro. Nunca se cobró dinero real, así que no hay clientes que migrar. **Retirado el 2026-10-23 (paso 5.1)**: sin pasarela configurada (`PAYMENT_PROVIDER=none`, el valor por defecto) el pago está apagado; el webhook es `POST /webhooks/payments`. | 2026-10-22 |
| Facturación electrónica con Siigo. | Con **Dataico**, por su API. Una factura por pago aprobado. | 2026-10-23 |
| Facturación electrónica con Dataico. | **De nuevo con Siigo** (Siigo Nube), por su API. Dataico queda descartado por completo; no se le había escrito código. Ya hay cuenta de Siigo, y las credenciales de la API son de una aplicación de Desarrollo propio, subcategoría Facturación de ventas. | 2026-11-05 |
| Factura a consumidor final, sin nombre ni cédula. | **Por definir**: podría hacer falta pedirle al cliente su nombre y su identificación. Lo responde el contador (`PLATAFORMA_COMPLETA.md` §10 n.º 17). | 2026-10-23 |
| Factura con destinatario por definir. | **A cada comprador, con su nombre, su documento y todos los datos que pida Siigo; nunca a consumidor final** (decisión del usuario). Falta el formulario y el documento de un cliente de fuera de Colombia (`PLATAFORMA_COMPLETA.md` §3.17, punto 8 del diseño del 5.4). | 2026-11-06 |
| Se cobra y se muestra un solo precio, en COP. | Tipster Page cobra en **euros**. La factura va en pesos, convertida con la tasa del día del pago (hora de Colombia): de euros a dólares con la tasa del día, y de dólares a pesos con la TRM (Decreto 1625 de 2016). El precio en pantalla y los planes se redefinen al integrar Tipster Page (paso 5.3). | 2026-10-23 |
| El lanzamiento era el paso 9 de la Fase 4. | La Fase 4 se da por cerrada en lo construido. Lo que faltaba del paso 9 pasa a la Fase 5, junto con el cambio de pasarela y la facturación. | 2026-10-23 |
| Sin pasarela, el acceso manual del admin era una vía provisional mientras llegaba el cobro. | **No se vende hasta integrar Tipster Page y la facturación electrónica** (Siigo desde el 2026-11-05). Mientras tanto solo hay accesos manuales de prueba o de cortesía, y no hay ventas que facturar. | 2026-10-23 |
| Dos planes en pesos: 100.000 COP el mensual y 150.000 COP el de dos meses. | Precios fijos en euros: **32 EUR el mensual y 46 EUR el de dos meses**. Se muestra y se cobra ese precio. Con tarjeta o Bizum el cliente paga en euros; con un medio local de EBANX paga el equivalente en su moneda, convertido por Tipster Page. Los planes se cambian con una migración de datos en el paso 5.3. | 2026-11-03 |
| Dos modos de cobro: renovación automática con fuente tokenizada y pago manual por período. | Con Tipster Page **solo pago manual por período**: su recurrencia está en desarrollo. El código de la renovación automática se conserva, apagado, para cuando una pasarela la ofrezca. | 2026-11-03 |
| Con Tipster Page solo pago manual por período (2026-11-03). | **Vuelve la renovación automática**, con las suscripciones de Tipster Page (Solidgate, solo tarjeta, en euros; el comercio decide cuándo cobrar). Se construye ya, sin frenar el lanzamiento, porque su producción tampoco está activa todavía (decisión del usuario). El pago manual con todos los medios sigue. Paso 5.3b | 2026-11-17 |
| PremiumPay descartada como base del cobro porque no se le veía API ni webhooks (2026-10-08). | Ya tiene API, con cobros recurrentes por token, pero sigue sin servir: sus avisos no van firmados, no hay forma de consultar un pago y no reintenta los avisos (§5, "Evaluación de PremiumPay"). | 2026-11-03 |
| Los datos de facturación se piden al pagar, no al registrarse (2026-11-06). Cada pago aprobado se factura solo con Siigo. | **El registro pide nombres, documento, país y correo, obligatorios** (las cuentas anteriores los dan antes de entrar a un juego); la dirección y la ciudad, al pagar. **La facturación automática se apaga por un tiempo** (`INVOICE_ISSUER=none`): las facturas quedan pendientes y se factura a mano con los datos que el admin ve en la ficha del cliente y en el detalle del pago. Las pendientes se revisan antes de volver a encender la emisión (requerimientos del cliente, punto 1) | 2026-12-18 |
| Login y registro sin texto bajo el logo ni aviso al pie. | Bajo el logo: "Plataforma de análisis inteligente para apuestas deportivas y ruleta." (sale ya, aunque deportes siga en "Próximamente"). Bajo el formulario, en letra pequeña: "+18. Ninguna herramienta puede anticipar resultados ni asegura ganancias. Apostar implica riesgo de pérdida y aplican los Términos y Condiciones", con el enlace a los términos. El texto del cliente decía "predice" y "garantiza": se reescribió sin ellas (requerimientos del cliente, punto 4) | 2026-12-21 |
| Deportes: salen solo si el backtest supera al mercado, y la pantalla espera al proveedor con licencia escrita y al abogado (§8.5, 2026-11-24). | **Se construye ya y sale sí o sí**: entrega el 15 de enero de 2027, con los tres modos del cliente. El backtest se informa, pero no decide la salida; no se espera ni la licencia escrita del proveedor ni al abogado (§5, "Fase 6") | 2026-12-03 |
| Deportes: la recomendación del día se congela con la primera consulta; cuotas pedidas por partido; aviso de renovación 7 días antes. | **Correcciones del cliente del 22 de diciembre**, plan aprobado: la del día se publica a las 11:00 de Colombia, con todos los mercados encendidos (el cliente pedía dejar fuera lo "sin medir"; el usuario decidió seguir como hoy); cuotas en bloque; ligas y mercados nuevos; aviso de renovación 2 días antes. Por construir, en ocho bloques (`docs/superpowers/plans/2026-12-23-correcciones-del-cliente.md`) | 2026-12-23 |
| Deportes, fuera de alcance: solo fútbol 1X2 y el partido que elige el usuario, el día que se construyera (§8.4, 2026-10-15). | **Fase 6, por etapas**: dos modos (primero el partido que elige el usuario, después las recomendaciones del día) y **varios deportes**, cada uno con su modelo y su propio backtest. Se construye primero el backtest. La pantalla espera a que supere al mercado, al proveedor y al abogado (§5, "Fase 6") | 2026-11-24 |

---

## 5. Lo que se construye ahora: Fase 5 — Salida al mercado

Decidida el 2026-10-23. Deja la aplicación lista para vender. No toca el motor, salvo la variación de la recomendación que pidió el usuario el 2026-11-19 y amplió el 2026-11-20 (§3, Fase 3). Parte de tres hechos:
- Wompi salió (2026-10-22). Se probó solo contra su sandbox, nunca con dinero real.
- Tipster Page lo reemplaza y cobra en euros.
- Cada pago aprobado lleva una factura electrónica emitida con Siigo (desde el 2026-11-05; Dataico quedó descartado).

**Regla de la fase: no se vende hasta tener los pasos 5.3 y 5.4.** Mientras tanto, el acceso es solo manual y de prueba o de cortesía, y por eso no hay ventas que facturar a mano. **Cumplida: la venta se abrió el 2026-11-17** (paso 5.6, abajo).

No se avanza a un paso de código sin que el anterior tenga tests o una verificación manual funcionando. Las fechas las ponen los terceros: Tipster Page, el contador y el abogado. Por eso cada paso dice qué lo bloquea, y lo que no está bloqueado se hace en paralelo.

| # | Paso | Qué entrega | Bloqueado por | Se cierra cuando | Estado |
|---|---|---|---|---|---|
| 5.1 | **Retiro de Wompi** | Se borra lo que solo existe por Wompi: el proveedor, sus variables, la llave de cifrado, el formulario de tarjeta y Nequi, `jose`, sus orígenes en la CSP y sus tests de firma. Se conserva el núcleo: `PaymentProvider`, `apply_transaction`, renovaciones, precios, cupones, traslado de precios, admin de pagos y pasarela simulada. El webhook pasa a `POST /webhooks/payments`, genérico. Un doble de pruebas nuevo, `tests/api/pasarela_double.py`. Las reglas de pagos de `CLAUDE.md` quedan para cualquier pasarela. Detalle en `PLATAFORMA_COMPLETA.md` §3.18 (salió del documento "Cambio de pasarela: de Wompi a Tipster Page", Claude Docs, 2026-10-22) | Nada: se puede empezar ya | Los doce casos de §3.9 en verde sobre el doble nuevo. En local sin pasarela, el pago se ve apagado y el acceso manual funciona. Desplegado en el orden del documento, con las suscripciones de sandbox canceladas en el admin | **Cerrado (2026-10-23)** en la rama `fase-5-retiro-wompi`: los doce casos de §3.9 y los cuatro obligatorios en verde sobre el doble nuevo, sin migración (las filas del sandbox quedan como historia). **Desplegado el 2026-10-23** (PR #41): el usuario quitó las cuatro `WOMPI_*` en Dokploy, canceló las suscripciones de sandbox y desactivó la URL de eventos en el panel de Wompi. En producción, `/billing/availability` responde `{enabled: false, tokenizer: null}` y `/billing/card-encryption-key` ya no existe |
| 5.2 | **Base de la facturación, sin proveedor** | `billing/fx.py` (puro y con tests): la fecha de la operación en hora de Colombia, la conversión de euros a dólares a pesos con `Decimal` y los montos en centavos. La tabla `invoices`, única por pago. La fila pendiente que crea `apply_transaction` al aprobar un pago, en la misma transacción. El estado de la factura en el detalle del pago del admin. La emisión queda apagada | 5.1 (los tests van sobre el doble nuevo). El redondeo lo confirma el contador, pero no frena la construcción | Tests en verde. Un pago aprobado con la pasarela simulada deja una factura pendiente, y un webhook repetido no deja dos | **Cerrado (2026-10-23)** en la rama `fase-5-facturacion-base`: tests de `fx.py` y de las facturas en verde (`tests/billing/test_fx.py`, `tests/api/test_invoices.py`), y el detalle del pago del admin muestra "Pendiente de emitir". El redondeo es provisional hasta el contador. Detalle en `PLATAFORMA_COMPLETA.md` §3.17, "Paso 5.2" |
| 5.3 | **Integración de Tipster Page** | Un `TipsterPageProvider` detrás de `PaymentProvider`, con la firma, la reconsulta y la idempotencia leídas de su documentación oficial. Si se conserva nuestro calendario de cobros o se usa su recurrencia: preguntas 6 y 7 del anexo. Los precios de los planes en la moneda que cobra Tipster Page (migración de datos), con la regla del precio en pantalla reescrita. Sus orígenes en la CSP. Los tests de API con el proveedor real sobre transporte simulado; el doble de 5.1 se retira | Las respuestas de Tipster Page al anexo y su sandbox | Los doce casos de §3.9 y los cuatro obligatorios de `CLAUDE.md` en verde con el proveedor real. Flujo completo en el sandbox de Tipster Page en el VPS: alta, renovación si aplica, cancelación, anulación | **Cerrado el 2026-11-05** (lo dio por cerrado el usuario): construido, mezclado y probado en el sandbox, en local y en el VPS.<br>**Código (2026-11-04):** proveedor, página de pago de un solo uso, precios en euros, idempotencia por pasarela y formulario por país y medio. Backend y Playwright en verde con el proveedor real sobre transporte simulado.<br>**Sandbox (2026-11-05):** la firma fallaba por la llave, y Tipster Page la cambió; nuestra firma coincide con su script de referencia. En Chrome, contra el sandbox, pasaron:<br>• aprobado con y sin desafío 3DS;<br>• denegado, autenticación fallida y cancelado;<br>• la recarga del enlace (410) y el `order_id` repetido (se acepta y reemplaza la orden);<br>• el pago resuelto por el job;<br>• el webhook local con avisos firmados.<br>**VPS (2026-11-05):** desplegado con las llaves del sandbox; un pago con tarjeta aprobado, con el aviso real de Tipster Page recibido (`200`) antes de que volviera el navegador. El primer intento falló porque `API_PUBLIC_URL` estaba sin `https://`: desde entonces la API no arranca así.<br>**Falta:** `error_and_refund_payment` (no se pudo provocar); un aviso real de devolución (`refund`, pregunta 7: se acepta con 200 sin mover nada); Bizum y los medios de EBANX sin probar. Mientras el VPS tenga las llaves del sandbox, cualquier cuenta puede obtener acceso con una tarjeta de prueba. Detalle en `PLATAFORMA_COMPLETA.md` §3.19 y en `DESPLIEGUE.md`, "Pruebas en el sandbox de Tipster Page" |
| 5.3b | **Renovación automática con las suscripciones de Tipster Page** | Las 14 rutas `/tspayv2/subscriptions` del OpenAPI y `tspay-subscriptions.md` (firma canónica, avisos, tarjetas de prueba de Solidgate), recibidos el 2026-11-17, conectados al código de la renovación automática que quedó apagado. Entrega 1, la firma canónica y la verificación de sus avisos, con tests sobre los dos ejemplos del documento: construida el 2026-11-17 (`payments/tipsterpage_signing.py`). Entregas 2 (proveedor, alta, webhook, cobro en el job) y 3 (3DS, rechazo sin reintento, cambio de tarjeta, de pago manual a automática, borrar la tarjeta), construidas el mismo día: `PLATAFORMA_COMPLETA.md` §3.20. Alta y cobros comprobados en producción con 3,50 EUR reales. Entrega 4 (frontend; fuera el token del navegador), construida el mismo día. Falta la prueba real desde la aplicación y Solidgate en la política de datos (entrega 5) | — | Alta, renovación, reintento, 3DS y cambio de tarjeta probados en su sandbox | **Cerrado el 2026-11-17**: desplegado (PR #75) y probado por el usuario en producción desde la aplicación: alta con renovación automática pagada en Solidgate, cambio de tarjeta y paso a pago manual |
| 5.4 | **Emisión con Siigo** | `InvoiceIssuer` con `SiigoIssuer` (y uno simulado). Las tasas de cambio: la TRM de la Superfinanciera y la tasa de euros a dólares que diga el contador, guardadas en la base con su fuente. La emisión desde el job de cada hora, con reintentos y la tasa congelada en la factura. "Reintentar emisión" en el admin, con motivo y bitácora. La nota crédito, si el contador la pide. Todo leído de la documentación oficial de la API de Siigo y citado | 5.2. Las respuestas del contador. Las credenciales de la API de Siigo y la resolución de la DIAN configurada allá (la cuenta existe desde el 2026-11-05) | Una factura de un pago en euros emitida con la tasa y la fecha correctas, aceptada por la DIAN, visible en Siigo Nube y en el admin. Si Siigo no tiene ambiente de pruebas, cómo se prueba sin emitir una factura real se decide al leer su documentación | Dataico descartado el 2026-11-05; Siigo con cuenta. **Diseño escrito el 2026-11-06** sobre la documentación oficial (`PLATAFORMA_COMPLETA.md` §3.17, "Paso 5.4: diseño sobre la documentación de Siigo"). Hallazgo que cambia el plan: Siigo no acepta una factura electrónica con fecha anterior a hoy, así que se emite enseguida después del pago, con el job como respaldo. **Consolidado el 2026-11-09** con lo de la rama `fase-5-siigo-diseno`: factura en pesos, excluida de IVA, fecha de emisión con la TRM del día del pago, valor en euros, nota crédito en el reembolso, tipos de documento aprobados y la lista de ciudades de Siigo revisada. **Credenciales de la empresa de pruebas recibidas el 2026-11-09.** Tasa de euros a dólares: la del BCE (decidido el 2026-11-09). **2026-11-10**: el IVA del 0 % (`SIIGO_TAX_ID`), probado en la empresa de pruebas: Siigo lo acepta sobre el producto excluido y el PDF muestra la línea; la lista de ciudades sale del reporte de la empresa en Siigo Nube; el documento del comprador, fuera del log del job y de los breadcrumbs de GlitchTip. Queda para la contadora la nota crédito. El IVA puede ir al 0 % (respondido el 2026-11-10), y el impuesto de la empresa es el `13963` "IVA 0%" (`SIIGO_TAX_ID=13963` en producción). Una ciudad creada en Siigo Nube la acepta la API, y los códigos de país de los 20 países hispanohablantes también (probado el 2026-11-10). Un error de ciudad al crear el tercero deja fallida solo esa factura, sin frenar las demás. **2026-11-11, la nota crédito, construida** con las respuestas de la contadora: motivo 2 en un reembolso total y 1 en uno parcial; el valor en pesos de la factura, con sus tasas; la factura no se emite si se devolvió todo antes; y `INVOICE_HOLD_HOURS`, la espera que propuso ella (rama `fase-5-siigo-nota-credito`; `PLATAFORMA_COMPLETA.md` §3.17, entrega 5). La forma de pago es Bancolombia (código 6 en Siigo Nube, `id` `8369` en la API), activa y sin vencimiento, para facturas y para notas crédito (`SIIGO_PAYMENT_TYPE_ID=8369`; corrección del usuario el 2026-11-11, después de descartar "Pagos en línea" y "sebasanalisis"). El tipo de nota crédito de la empresa es el `11817`, marcado como documento electrónico en Siigo Nube por el usuario (`SIIGO_CREDIT_NOTE_DOCUMENT_TYPE_ID=11817`). **La contadora, el 2026-11-11**: el redondeo queda como está, el "IVA 0%" usa las cuentas del 19 %, las cuentas del 38043 son las correctas, y `INVOICE_HOLD_HOURS` queda en 0. La resolución de la DIAN del 38043 está vencida: la renueva ella |
| 5.5 | **Textos legales, versión 2** | Tres documentos (2026-11-09): los términos del abogado, tal cual el PDF, que incluyen la cancelación y los reembolsos; y las políticas de datos y de cookies, escritas a partir de lo que la plataforma hace hoy. La política de reembolsos se retira. Casilla obligatoria nueva: el riesgo de pérdida, junto a la mayoría de edad. Enlace a la SIC en el pie. Se publica una vez para no pedir dos veces la aceptación (§6.7 envía el aviso) | ~~Abogado~~ (los términos llegaron el 2026-11-09) | Publicada en producción, con el aviso enviado a las cuentas que correspondan | **Construido** (rama `fase-5-textos-legales`, `PLATAFORMA_COMPLETA.md` §6.8): la versión 2 queda como borrador. Falta publicarla desde `/admin/legal` el día de la vigencia. ~~Completar en la política de datos el país del centro de datos de Hostinger~~ (Estados Unidos, Boston: lo puso el usuario en el borrador de producción el 2026-11-11) |
| 5.6 | **Lanzamiento** | Lo que quedaba del paso 9 de la Fase 4, más la pasarela y la facturación en producción: ver la lista abajo | 5.3, 5.4 y 5.5 | La lista de abajo completa, con un pago real de punta a punta | **Cerrado el 2026-11-17**: venta abierta, con pagos reales, factura emitida y textos legales v2 publicados. Lo que queda abierto, arriba de la lista |

**Venta abierta desde el 2026-11-17.** Ese día quedaron en producción:
- el cobro con Tipster Page, con pagos reales aprobados;
- la factura con Siigo, en la empresa real; la primera fue la FV-2-501;
- la renovación automática, probada desde la aplicación;
- los textos legales v2, publicados por el usuario;
- las variables de producción, puestas en Dokploy.

Con eso el paso 5.6 queda cerrado. Lo que sigue abierto no frena la venta:

| Qué | Por qué importa | Cuándo |
|---|---|---|
| La frase de "apostar el mínimo" del formulario de mesa nueva | Pendiente del abogado | Cuando responda |
| La primera devolución, con su nota crédito | Es lo único del ciclo de pago que nunca se ha probado con dinero real | Con la primera devolución |
| La primera renovación automática real, cobrada por el job | El cobro se probó en producción por script, no lo ha hecho el job | Un mes después del alta de prueba del usuario (2026-11-17) |
| La factura del pago de 28,80 EUR (`customer_mismatch`) | Lo pagó el propio proveedor: ¿se le factura al emisor? Si no, se devuelve y la factura queda `cancelled` | Cuando conteste la contadora |
| Asociar en Siigo la resolución `18764107841164` | Con la vigente vencida, las facturas se quedan en `pending` | **Antes del 2026-12-05** |
| ~~La excepción de `picomatch` en el CI (`frontend/scripts/npm-audit.mjs`)~~ | **Cerrado el 2026-12-21**: GitHub retiró el aviso el 2026-11-18, así que la excepción ya no tapaba nada y se quitó | — |
| La excepción de Pillow en el CI (`CVE-2026-137940`, `backend/scripts/audit_dependencies.py`) | Sin versión corregida al 2026-12-24, y no nos alcanza: no usamos `ImageMath` ni abrimos TIFF. Al salir la corrección se actualiza Pillow y se quita. Decidida por el usuario el 2026-12-24 | **2027-01-15**: desde ese día el CI vuelve a fallar |
| La contraseña inicial del admin | Una de las pistas de la auditoría del 2026-11-12: confirmar que ya no sirve | Ya |

**Lista del lanzamiento (paso 5.6)**, heredada del paso 9 con lo que cambió:

| Punto | Estado | Tipo |
|---|---|---|
| Respaldos de la base y una restauración probada en una base aparte | **Hecho el 2026-11-12** (`DESPLIEGUE.md`, "Respaldos de la base y prueba de restauracion"): bucket privado `sebasanalisis-respaldos` en Cloudflare R2, con un Account API token limitado a él; destino `r2-respaldos` en Dokploy; respaldo diario de la base `sebasanalisis-db` a las 8:00 UTC con el prefijo `produccion/`, conservando los 14 más recientes (*Keep the latest*; los que se corren a mano también cuentan). **Restauración probada ese día** en el servicio aparte `sebasanalisis-restauracion`, borrado después: misma migración (`b5e2d8c41f07`) y mismos conteos que producción (11 usuarios, 6 suscripciones, 15 pagos, 725 giros, último pago el 2026-11-05). Se repite si cambia la versión de PostgreSQL o el destino | Operativo (usuario) |
| Resend Pro y `EMAIL_DAILY_LIMIT` (propuesta: 1500) | ~~Resend Pro~~ (pagado el 2026-11-12, US$20 al mes) y ~~`EMAIL_DAILY_LIMIT=1500` en Dokploy~~ (puesto por el usuario el 2026-11-12). **Comprobado el 2026-11-12**: un restablecimiento de contraseña a una cuenta de Hotmail salió por Resend (200), llegó a la bandeja de entrada y el log de la API quedó sin "Tope diario de correos alcanzado" | Operativo (usuario) |
| Descripciones de los planes en `/admin/planes` ("un mes", no "30 días") | Hecho por el usuario el 2026-11-12 | Operativo (usuario) |
| Guías de la ruleta: dos videos en YouTube y un PDF en Cloudinary, en una ventana que sale una vez en el inicio y en el apartado "Guías" del juego (`PLATAFORMA_COMPLETA.md` §7.10) | **Construido el 2026-11-12**, con los dos videos (no listados, inserción comprobada) y el PDF en `core/guides.py`. Falta agregar YouTube y Cloudinary a los borradores v2 de cookies y de datos **antes de publicarlos**. Si las guías salen después de la vigencia de la v2, hace falta una v3 de las dos | Código y operativo (usuario) |
| Auditoría de seguridad con la skill de Cloudflare (perfil rápido, solo lectura del código; reporte fuera del repo, en `~/security-audit-skill/sebasanalisis/run-1/`) | **Hecha el 2026-11-12**: 4 pistas por validar. (1) Clave de los JWT y contraseña del admin inicial con valores de ejemplo públicos que nada rechaza al arrancar: desde el 2026-11-13 la API no arranca con una `JWT_SECRET_KEY` vacía, de menos de 32 caracteres o de ejemplo, ni con la `SEED_ADMIN_PASSWORD` de ejemplo, y el seed no crea el administrador sin clave o con la de ejemplo (`core/config.check_secrets`, `DESPLIEGUE.md`); falta revisar en Dokploy `JWT_SECRET_KEY` y que el admin no entre con la clave de ejemplo (usuario). (2) ~~Un cambio de correo pendiente sobrevivía a la recuperación de la contraseña y permitía retomar la cuenta~~: confirmado con tests y arreglado el 2026-11-12 (`PLATAFORMA_COMPLETA.md` §5.3). (3) ~~Un cupón de un solo uso se aplica varias veces si se abren varios pagos antes de aprobar el primero~~: confirmado con tests y arreglado el 2026-11-12 (reserva al abrir, decidida por el usuario; `PLATAFORMA_COMPLETA.md` §3.12). (4) ~~El cliente de Siigo se reutiliza solo por número de documento~~: confirmado con tests y arreglado el 2026-11-12 (la factura se aparta si el tercero no coincide, decidido por el usuario; `PLATAFORMA_COMPLETA.md` §3.17, punto 8; la comparación, probada con la respuesta real de la empresa de pruebas el 2026-11-13). Notas de mejora del reporte (§5), 2026-11-13: ~~el mensaje de un error de Siigo, que puede nombrar al comprador, llegaba al log y a GlitchTip~~ (ahora va solo a la factura, para el admin; al log, el estado y los códigos: `IssuerError.detail`); ~~un motivo de solo espacios pasaba a la bitácora~~ (`schemas/base.Reason` quita los espacios antes de contar); ~~el pago aprobado se quedaba sin factura si la cuenta se borraba antes de prepararla~~ (el comprador se copia a la factura al aprobar el pago, decidido por el usuario; `PLATAFORMA_COMPLETA.md` §3.17, punto 8) | Código y operativo (usuario) |
| Revisar un correo de cada tipo en modo claro y oscuro | **Revisado el 2026-11-12** el de restablecer la contraseña en Hotmail, en los dos modos: se ve bien. Los 23 correos usan la misma plantilla (`emails/templates/base.html`) y el mismo botón, así que eso cubre a casi todos. El único con colores y una tabla propios es el recibo (`payment_receipt.html`): se revisa con el pago real del lanzamiento (`DESPLIEGUE.md`, "Correo") | Operativo (usuario) |
| Precio en pantalla: si incluye impuestos, IVA, ley de consumo para clientes de fuera | IVA resuelto por la contadora: la suscripción va **excluida de IVA** (art. 476 num. 21 E.T.), así que los 32 y 46 EUR son el total. Lo de la ley de consumo para clientes de fuera sigue con el abogado. Antes: Ahora en euros: va con 5.3 | Abogado y contador |
| La frase de "apostar el mínimo" del formulario de mesa nueva | Pendiente | Abogado |
| Qué exige Tipster Page en seguridad de pagos (antes era la pregunta de PCI DSS a Wompi, §10 n.º 15) | Depende de cómo se cobre: con una página suya, la tarjeta no pasa por la nuestra | Tipster Page |
| Llaves de producción de Tipster Page en Dokploy y su URL de eventos | **Hecho el 2026-11-17**: el usuario cambió `TSPAY_API_BASE_URL` a producción en la API y en el job (log de arranque: `Pagos: Tipster Page (PRODUCCION)`). Tipster Page activó el comercio esa tarde. Desde ese momento la venta está abierta | Tipster Page y usuario |
| Apartar las facturas de los pagos de prueba del sandbox antes de encender Siigo | **Hecho el 2026-11-17**, antes de encender Siigo: `cancel_test_invoices.py --antes-de 2026-11-17T19:00:00Z` listó 4 (dos del 2026-11-05 y dos del 2026-11-13, todas del sandbox) y las apartó con `--aplicar` | Código y operativo (usuario) |
| Siigo emitiendo en producción | **Encendido el 2026-11-17** (`INVOICE_ISSUER=siigo`, empresa real; log: `Factura electronica: Siigo (https://api.siigo.com)`). Primera factura: **FV-2-501**, enviada a la DIAN | Operativo (usuario) |
| **Un pago real de punta a punta**, hecho por el usuario: cobro, acceso, factura validada por la DIAN y recibo. Después, su anulación o reembolso, con la nota crédito si aplica | **Hecho el 2026-11-17**, con dos pagos reales: cobro con tarjeta en producción, aviso con la firma válida, acceso, correos y conversión a pesos (TRM y BCE). El de 32 EUR es una **venta real**: factura FV-2-501, a la espera de que la DIAN la acepte. El de 28,80 EUR (con cupón) lo hizo el propio proveedor, y su factura quedó en `customer_mismatch`: el tercero de Siigo con esa cédula no coincide con los datos de facturación. **Pendiente**: preguntarle a la contadora si se le factura al propio emisor; si no, se devuelve y la factura queda `cancelled`. Falta probar una devolución con su nota crédito | Operativo (usuario) |
| Ya hecho en el paso 9: SPF, DKIM y DMARC; job de renovaciones en Dokploy; UptimeRobot; acabado del frontend; seguridad; diseño móvil; aviso de versiones legales | Hecho (ver §6, "Paso 9: estado") | — |

### Paso 5.3: lo que respondió Tipster Page y lo decidido (2026-11-03)

La respuesta al anexo y los dos manuales están en `docs/docs tipsterpage/`: `Anexo Requisitos y Preguntas.pdf` (lo que se preguntó), `Respuesta Sebastian API.pdf` (lo que respondieron), `MANUAL_INTEGRACION_API_PAGOS_TSPAY_LANDING.pdf` (v16.2, con su página de pago) y `MANUAL_INTEGRACION_API_PAGOS_TSPAY_V2_NO_LANDING.pdf` (v2.0, del 2026-10-29, con el formulario de pago propio).

**Lo que respondieron:**

| Tema | Respuesta |
|---|---|
| Integración | Dos formas: con su página de pago (landing) o con un formulario de pago nuestro (V2) |
| Renovación automática | "Está actualmente en desarrollo" |
| Avisos de pago | Las dos formas avisan a la URL que indiquemos. Solo la V2 tiene un endpoint para consultar el estado de una orden |
| Reembolsos, anulaciones y contracargos | A mano, por tickets de correo. Por la URL de avisos solo llegan los cambios de estado que reporte cada procesador |
| Pruebas | Sandbox y producción separados, sin límites de uso de la API |
| Datos de tarjeta | Nunca pasan por ellos ni por nosotros: el cliente los escribe en la página de cada procesador |
| Datos para empezar | Solo un correo, al que mandan las credenciales del sandbox |

**Lo que dice el manual V2:**
- El monto va siempre **en euros**, con dos decimales.
- Con Redsys (tarjeta, Bizum) se cobra en euros sin conversión. Con EBANX (medios locales de Colombia, México, Brasil y otros) se cobra en moneda local, convertida por la plataforma desde los euros.
- El catálogo de medios se pide por país (`GET /payment-methods`). Cada medio dice qué datos del comprador necesita: nombre, apellidos, documento o teléfono.
- La orden se crea desde el backend (`POST /create-order-tspay`), con firma HMAC-SHA256. La respuesta es una página HTML que lleva al cliente al procesador.
- El aviso de pago (`notification_url`) va firmado con HMAC-SHA256 sobre el estado, la orden y el monto tal como llega. Se reintenta si no respondemos 2xx. No trae un id de evento propio.
- La consulta de estado es `GET /order-status/{orderId}`, con los estados `pending`, `paid`, `error`, `error_and_refund_payment`, `expired` y `fraud`. Ojo: un `error` puede pasar a `paid` si el comprador reintenta la misma operación.

**Decidido:**

| Decisión | Por qué |
|---|---|
| **Integración V2, sin landing** | La de landing no tiene cómo consultar una orden, y sin reconsulta no se concede acceso (regla de pagos de `CLAUDE.md`) |
| **Solo pago manual por período** | No hay recurrencia. El código de la renovación automática se conserva apagado |
| **Precios fijos en euros: 32 EUR mensual, 46 EUR dos meses** | Tipster Page solo recibe euros. Un solo precio, el que se cobra |
| **Todos los medios del catálogo** | Los datos que pida cada medio (nombre, documento, teléfono) se mandan a Tipster Page y no se guardan en la base ni en los registros. Son datos personales nuevos: entran en los textos legales v2 (paso 5.5) |
| **El país lo elige el cliente** en la pantalla de pago | No depende de la IP ni de un proxy, y el cliente lo puede corregir |
| `order_id` = la referencia del pago; `product_id` = el código del plan (`plans.code`) | Los dos son identificadores nuestros. Al reconsultar se comparan el monto y el plan |
| Idempotencia del aviso por (orden, resultado) | El aviso no trae un id propio |
| Un pago rechazado puede pasar a aprobado si la reconsulta lo dice | Por el `error` que pasa a `paid`: si no, alguien pagaría y se quedaría sin acceso |
| La página de pago se entrega desde la API con un enlace de un solo uso | La respuesta de la orden es HTML y la sesión del navegador no viaja en una navegación a la API |

**Preguntas abiertas para Tipster Page, con lo que dijo el usuario el 2026-11-03:**

| # | Pregunta | Estado | Cómo queda el código |
|---|---|---|---|
| 1 | Credenciales del sandbox (`MERCHANT_CODE`, `AUTH_BEARER`, `SECRET_KEY`) y del Swagger (`apiekans.tipster.page/tspayv2/docs`) | Llegan el 2026-11-04 | Van solo en variables de entorno |
| 2 | ¿Se puede repetir un `order_id` (el cliente recarga la página de pago)? | **Sí (sandbox, 2026-11-05)**: se acepta y la orden queda con los datos nuevos, monto incluido | No depende de la respuesta: la orden se crea una vez por pago y el enlace de la página de pago es de un solo uso |
| 3 | ¿El monto del aviso y de la consulta va siempre en euros? | **En euros** | La reconsulta compara el monto en euros contra el del pago. No se sabe cuánto pagó el cliente en su moneda local, y no se muestra |
| 4 | ¿Cuántas veces reintentan el aviso, y por cuánto tiempo? | No lo dicen | No se depende de los reintentos: el job de cada hora también reconsulta los pagos manuales que sigan `pending`, para que un aviso perdido no deje a un cliente pagado y sin acceso |
| 5 | ¿`product_id` es libre? | **Sí, es nuestro** | `product_id` = `plans.code` |
| 6 | ¿Con qué codificación firman los textos con tildes? | **Se mandan sin tildes** | `product_name` y `product_description` van sin tildes ni caracteres fuera de ASCII. Los nombres de los planes ("Acceso Mensual", "Acceso Bimestral") ya no llevan |
| 7 | ¿Qué es `error_and_refund_payment`, y un `paid` puede cambiar después (anulación o contracargo)? | **Respondida en parte (2026-11-06).** Sobre `error_and_refund_payment` no dijeron cómo provocarlo: las devoluciones se piden por correo y se hacen a mano. **Un `paid` sí cambia**: con una devolución manual pasa a `refund`, y llega un aviso a la `notification_url` de la orden. `refund` no está en el manual V2 (§9 solo trae `ok` y `ko`; §10 no lo lista) | `error_and_refund_payment` sigue como no aprobado. **Decidido el 2026-11-06: un `refund` solo se registra**: no anula el pago ni quita el acceso, que sigue hasta el fin del período o hasta que el admin cancele la suscripción (la regla de reembolsos de §4.8). **Construido el 2026-11-06**, sin esperar el formato exacto (decisión del usuario): un aviso con un `paid_status` distinto de `ok`/`ko` se guarda y responde 200, con firma válida o sin ella, sin reconsultar ni mover nada (`ProviderEvent.notice_only`). Si llega como `ko`, la reconsulta ve un estado desconocido y tampoco mueve nada. La devolución se anota a mano en el admin |
| 8 | Liquidación: en qué moneda y cada cuánto pagan a la empresa, qué comisión cobran, si emiten un documento por ella | Pendiente | No cambia el 5.3: es la base de la factura del 5.4, con el contador. Es información comercial: no se puede probar en el sandbox |

**El comercio en el extracto** (respondido el 2026-11-06): en producción las pantallas de Redsys se personalizan y no muestran tipsterpage.com ni "GGBAMARKETING SOLUTIONS S.L."; en el extracto y en los justificantes del banco sale "GGBAMARKETING SOLUTIONS S.L." y eso no se puede cambiar. Un cliente que no reconozca el cargo puede pedir un contracargo: se avisa en la pantalla de pago, en el recibo y en los textos legales v2 (paso 5.5, con el abogado).

En el sandbox, Bizum aprueba solo hasta 12 €: los planes de 32 y 46 EUR se prueban con las tarjetas de prueba de Redsys (§11 del manual V2).

### Evaluación de PremiumPay (2026-11-03)

El usuario la propuso como posible segunda pasarela. Se revisaron la guía comercial (`premiumpay-api-guide.netlify.app`), el portal para desarrolladores (`developers.premiumpay.pro`), su OpenAPI (v1.1.1) y el PDF de la API de pagos.

**Qué ofrece:**
- Crear un cobro (`POST /api/v1/makepayment`) con monto, moneda ISO, número de pedido nuestro, correo e IP del cliente (la IP decide el país). Devuelve un enlace a su página de pago.
- Medios por país y monto (`POST /available_methods`): Stripe, tarjeta, Bizum, AstroPay, Payretailers, PayU, PayPal y Coinbase.
- **Cobros recurrentes**: con `tokenizer: true` el aviso del primer pago devuelve un token, y los cobros siguientes se hacen con ese token sin el cliente. Es lo que necesita nuestra renovación automática.

**Por qué no sirve hoy:**

| Regla de pagos | PremiumPay |
|---|---|
| Aviso firmado, con el algoritmo documentado | No hay firma: el aviso trae en la cabecera la misma llave de API que usamos nosotros, y eso no protege su contenido |
| Reconsulta antes de conceder acceso | No hay endpoint para consultar el estado de un pago |
| Reintentos del aviso | No hay: "no se esperará un resultado satisfactorio de la llamada" |
| Reembolsos | No documentados |

Sin firma y sin reconsulta, la aplicación tendría que creerle al aviso tal como llega: un aviso falso daría acceso gratis. Sin reintentos, un aviso perdido deja a un cliente con el pago hecho y sin acceso. El propio PDF dice que es la base para construir la API.

**Para volver a evaluarla, le falta:**
1. Un endpoint de estado del pago por `paymentId` o por nuestro `clientOrderId`.
2. Avisos firmados con HMAC sobre su contenido.
3. Reintentos del aviso.
4. Saber qué monedas acepta además del euro, cómo maneja 3-D Secure en un cobro por token, si se puede borrar un token, y confirmar la comisión (7 % a 11 %) y la retención de saldos de hasta 180 días vistas el 2026-10-08 (`PLATAFORMA_COMPLETA.md` §3.10).

Mientras tanto, el paso 5.3 deja lista la entrada de una segunda pasarela: cada aviso queda guardado con su pasarela, y no se procesa dos veces el mismo aviso de una misma pasarela.

**Lo que se puede hacer ya, en paralelo:**
- ~~**Código**: el paso 5.3~~ (cerrado el 2026-11-05).
- **Usuario con Tipster Page**:
  - ~~recibir las credenciales del sandbox y del Swagger~~ (2026-11-04);
  - ~~preguntar cómo provocar `error_and_refund_payment`, si un `paid` puede cambiar después y qué comercio ve el cliente en su extracto~~ (respondido el 2026-11-06: pregunta 7 y "El comercio en el extracto");  - preguntar lo de la liquidación y la comisión (pregunta 8 de "Paso 5.3"), que hace falta para el 5.4.
- **Usuario con PremiumPay** (si quiere mantenerla como opción): las preguntas de "Evaluación de PremiumPay".
- **Usuario con Siigo** (la cuenta ya existe, 2026-11-05): confirmar que el plan incluye la API, crear las credenciales (Desarrollo propio, Facturación de ventas), configurar la resolución de facturación de la DIAN y crear el producto o servicio "suscripción".
- ~~**Código**: leer la documentación oficial de la API de Siigo y escribir el diseño del 5.4 sobre ella~~ (2026-11-06; la emisión no se construye hasta el contador).
- **Usuario con Siigo**: pedir a soporte la empresa de pruebas, con el NIT (no hay sandbox público).
- **Contador**:
  - factura en euros con la tasa o directamente en pesos;
  - de dónde sale la tasa de euros a dólares y cómo se redondea;
  - el IVA;
  - si la comisión de Tipster Page cambia el valor de la factura;
  - si una anulación o un reembolso piden nota crédito.
- **Abogado**: la versión 2 de los textos.
- **Usuario**: respaldos y Resend Pro.

### Pendiente de terceros y del usuario (Fase 5)

| Quién | Qué | Bloquea |
|---|---|---|
| Tipster Page | ~~Las 18 preguntas del anexo y la documentación de la API~~ (respondidas el 2026-11-03). Credenciales del sandbox y del Swagger recibidas el 2026-11-04; ~~el `SECRET_KEY` del sandbox~~ (corregido por ellos el 2026-11-05, con su script de referencia de la firma). La pregunta 2 se resolvió en el sandbox (un `order_id` repetido se acepta y reemplaza la orden). Respondido el 2026-11-06: un `paid` pasa a `refund` con una devolución manual, y avisa (pregunta 7); el extracto del banco dice "GGBAMARKETING SOLUTIONS S.L." y no se personaliza | Cerrar el 5.3; el texto de la pantalla de pago y del 5.5 |
| Tipster Page | Moneda y frecuencia de la liquidación, comisión, documento por la comisión (la moneda que ve el cliente ya la contesta el manual V2) | 5.4 (base de la factura) |
| PremiumPay (opcional) | Endpoint de estado, avisos firmados, reintentos, monedas, 3-D Secure, borrado de tokens, comisión y retención ("Evaluación de PremiumPay") | Nada: solo si se quiere como segunda pasarela |
| Contador | **Respondido** (`PLATAFORMA_COMPLETA.md` §3.17, "Decisiones y respuestas de la contadora"): la factura va en pesos, excluida de IVA (art. 476 num. 21 E.T.), con la fecha de emisión y la TRM del día del pago, con el valor en euros, y con nota crédito en el reembolso. ~~La fuente de la tasa de euros a dólares~~ (el BCE, decidido por el usuario el 2026-11-09). ~~La nota crédito (motivo, anulación de la pasarela, reembolso antes de emitir y su valor en pesos)~~ (respondida el 2026-11-11). ~~El redondeo, las cuentas contables del "IVA 0%" y las del 38043~~ (respondidos el 2026-11-11). ~~La resolución de la DIAN del 38043~~ (asociada la `18764084810641` el 2026-11-12, hasta el 5 dic 2026). **Queda**: asociar la `18764107841164` antes del 5 dic 2026. Lista original: Moneda de la factura, fuente de la tasa de euros a dólares y redondeo, IVA (incluida la exclusión por computación en la nube, `PLATAFORMA_COMPLETA.md` §3.17), comisión, nota crédito (también la de un pago anulado que ya tiene factura pendiente) y a quién va la factura: consumidor final, o con nombre e identificación (§10 n.º 17). Nuevas del diseño del 5.4 (2026-11-06): **qué fecha lleva la factura si se emite otro día que el pago** (Siigo no admite una anterior a hoy), si la TRM de datos.gov.co sirve como fuente, y qué documento y responsabilidad fiscal lleva cada comprador (la factura va a cada uno, decidido el 2026-11-06) | 5.4 |
| Usuario con Siigo | ~~La cuenta~~ (existe desde el 2026-11-05). Plan con API, credenciales de la API (Desarrollo propio, Facturación de ventas), resolución de la DIAN y un tipo de comprobante electrónico configurados en Siigo, el producto "suscripción", el impuesto si aplica, y **la empresa de pruebas, que se le pide a soporte con el NIT** | 5.4 |
| Soporte de Siigo | ~~La empresa de pruebas~~ (credenciales recibidas el 2026-11-09). ~~La ciudad que falta, el documento de un cliente de fuera, la `Idempotency-Key` y los estados~~ (respondidos el 2026-11-09: `PLATAFORMA_COMPLETA.md` §3.17, "Respuestas de soporte de Siigo"). ~~Si el IVA del 0 % choca con un producto excluido~~ (la API lo acepta, probado el 2026-11-10). Queda: si el correo sale solo con la DIAN aceptada, ~~si la API acepta una ciudad creada en Siigo Nube~~ (sí, 2026-11-10) y el cuerpo del envío por correo | 5.4 (no frena el diseño) |
| Abogado | Textos legales revisados, datos del responsable del tratamiento, precio en pantalla, frase de "apostar el mínimo" | 5.5 y 5.6 |
| Usuario | ~~Respaldos con Cloudflare R2 y su prueba de restauración~~ (2026-11-12); ~~Resend Pro y `EMAIL_DAILY_LIMIT=1500`~~ (2026-11-12) | 5.6 |
| Usuario | Facturación manual (2026-12-18): confirmar con la contadora las obligaciones de facturación antes de apagar la emisión, como pide el cliente; poner `INVOICE_ISSUER=none` en Dokploy; publicar desde `/admin/legal` la versión nueva de la política de datos, porque el registro ahora pide el documento a toda cuenta; y revisar las facturas pendientes antes de volver a encender la emisión | Facturar a mano |

### Fase 6 — Recomendaciones deportivas (decidida el 2026-11-24)

Decidida por el usuario el 2026-11-24. Agrega un apartado de deportes con dos modos:

- **Partido elegido**: el usuario elige un partido, escribe la cuota de su casa y el motor responde "Apostar: …" o "No apostar este partido".
- **Recomendaciones del día**: cada día se publican unas pocas recomendaciones sobre los partidos de los deportes aprobados.

Las reglas que ya estaban (ingreso mixto, apuesta fija y proporcional, términos de deportes, la excepción acotada de "pronóstico") siguen en `PLATAFORMA_COMPLETA.md` §8.4 y en `ARQUITECTURA_Y_ESTADISTICA.md` §0. Lo decidido el 2026-11-24 está en §8.5 del primero.

| Pregunta | Decisión (2026-11-24) |
|---|---|
| Qué modo | **Los dos, primero el partido elegido.** El de las recomendaciones del día reusa el mismo motor y se construye después |
| Alcance | **Varios deportes.** Cada deporte lleva su modelo, su backtest y su propia condición de salida. El primero es el fútbol (1X2), porque es el que tiene más resultados históricos con cuota de cierre. Los demás entran de a uno |
| Condición de salida | **Retirada el 2026-12-03** (tabla siguiente). Antes: un deporte salía solo si su backtest fuera de muestra superaba al mercado, con el criterio fijado antes de correrlo (`PLATAFORMA_COMPLETA.md` §8.5). Lo más probable es que un modelo estadístico simple no lo supere, y ese resultado es una salida válida de la fase |
| Proveedor y abogado | **Ya no bloquean** (2026-12-03, tabla siguiente) |

| Pregunta | Decisión (2026-12-03, tras la contrapropuesta del cliente del 2026-12-02) |
|---|---|
| Qué se entrega el 15 de enero de 2027 | **La plataforma deportiva completa en lo funcional**: tres modos, gestión de capital, estadísticas, admin, integración con el proveedor y con los planes. Va con los informes de backtest de cada mercado. **Sale sí o sí**: los mercados se encienden aunque su backtest no pase, y los informes dicen tal cual si pasó o no |
| Mercados sin cuotas históricas | **Criterio alterno**: un tramo histórico contra una línea base y un piloto hacia adelante con cuotas reales capturadas, visible solo en el admin. Lleva corrección por comparaciones múltiples (`PLATAFORMA_COMPLETA.md` §8.5, "Mercados sin cuotas históricas"). Ninguno puede estar encendido el 15 de enero |
| Proveedor y abogado | **No se espera a ninguno** (decisión del usuario): el proveedor se usa sin su licencia por escrito, y el concepto del abogado se descarta. Cierra §10 n.º 13 y 14 de `PLATAFORMA_COMPLETA.md` |
| Publicación | **Al final, de una vez** (decisión del usuario del 2026-12-07). Los PR se mezclan y se despliegan a medida que se construye, pero el juego `deportes` está en "Próximamente" (`coming_soon`): el cliente lo ve en el menú y no entra, y solo el administrador lo prueba. El servidor niega a un cliente toda ruta de deportes mientras no esté `active`. El usuario lo pasa a `active` en `/admin/juegos` cuando todo esté listo |
| Tenis o voleibol | **Proveedores de tenis revisados** (`PLATAFORMA_COMPLETA.md` §8.5, "Proveedores de tenis"). El tenis es más viable que el voleibol porque hay historial de cuotas. ~~La elección entre TennisAPI.dev (licencia clara, fuente no oficial) y Sportradar (oficial, sin cotizar) es del cliente~~. **Decidido por el usuario el 2026-12-10: TennisAPI.dev (Cito), plan Pro**, aunque no sea fuente oficial; comprado el mismo día, mensual (verificado: §8.5) |
| Cambio de temporada de una liga | **La temporada nueva de una liga elegida entra encendida** (decisión del usuario del 2026-12-09): el proveedor la trae como una liga aparte, y sin esto la ingesta se quedaba sin partidos en silencio, justo en enero. La temporada vieja no se apaga sola, porque puede tener partidos pendientes; apagarla cuando termine ahorra una consulta por corrida (`core/sports_ingest.sync_competitions`) |

**Etapas** (no se salta una sin que la anterior tenga sus tests y su verificación):

| Etapa | Qué | Estado |
|---|---|---|
| 0 | Documentar el rumbo y fijar el criterio de "supera al mercado" antes de correr nada. Arrancan los trámites con el abogado y con los proveedores | **Hecha el 2026-11-24** |
| 1 | Backtest fuera de muestra, en código puro (`backend/app/engine/sports/`): quitar el margen de la cuota, un modelo por deporte, la regla de recomendación y el backtest. Informe por deporte con el veredicto | **Código construido el 2026-11-24** (`ARQUITECTURA_Y_ESTADISTICA.md` §2.11): Dixon-Coles para el fútbol, Elo para los deportes sin empate, y `scripts/backtest_sports.py`, probado sobre ligas simuladas. **Falta correrlo con datos reales**: hace falta un conjunto histórico de resultados y cuotas de cierre cuya licencia permita el uso interno, verificada antes de bajarlo. De football-data.co.uk el usuario pegó el 2026-11-24 su aviso de responsabilidad y su `notes.txt`. **Ninguno dice nada sobre el uso de los datos**: ni lo permiten ni lo prohíben, ni hablan de redistribución. El usuario decidió usarlos solo internamente, contra el promedio de cierre (`PLATAFORMA_COMPLETA.md` §8.5). **Validación del fútbol corrida el 2026-11-24**: cinco ligas (Inglaterra, España, Italia, Alemania y Francia), de 2015/16 a 2025/26; validación 2022/23 y 2023/24. El mejor modelo (Dixon-Coles, `xi` 0.002) describe los resultados **peor** que el mercado: log-loss 0.989 contra 0.966, diferencia +0.023, con IC 95 % [+0.017, +0.029]. Y el ROI de sus recomendaciones al cierre es −13.6 %, con IC 95 % [−19.1 %, −7.9 %]. **El usuario decidió parar el fútbol ahí** (2026-11-24): no supera al mercado en validación y la prueba **no se corrió**, así que 2024/25 y 2025/26 siguen intactas por si algún día hay un modelo con más información que los goles. Sigue el **baloncesto**, con Elo |
| 2 | El partido elegido: datos del proveedor, la consulta con la cuota del usuario, banca fija y proporcional, liquidación automática y su pantalla | **En marcha desde el 2026-12-03**, para el 15 de enero de 2027, con los tres modos del cliente. Ya no espera al backtest, al proveedor ni al abogado |
| 3 | Recomendaciones del día: el mismo motor sobre los partidos del día, congeladas al publicarse y medidas aparte | Junto con la 2, para el 15 de enero de 2027 (la "mejor apuesta del día" del cliente). Muestra la cuota del proveedor con su hora y la cuota mínima (`PLATAFORMA_COMPLETA.md` §8.5) |

**Tramo A del criterio alterno, corrido una vez el 2026-12-09** (tarea 5; `PLATAFORMA_COMPLETA.md` §8.5). Log-loss del modelo menos la de la línea base (el promedio de la liga con la misma distribución), en las dos últimas temporadas de cada liga, con el intervalo al nivel corregido (fútbol 99,17 %, k = 6; baloncesto 99,58 %, k = 12). Pasar el tramo A **no valida** un mercado: solo lo deja entrar al tramo B, el piloto con cuotas reales, y su informe sigue diciendo "sin medir". Los informes están en `sports_model_versions`, versión 1.

| Mercado | Partidos | Diferencia | Intervalo | Tramo A |
|---|---|---|---|---|
| Fútbol, goles del partido | 3.431 | −0,0022 | [−0,0126, +0,0081] | No pasa |
| Fútbol, goles del primer tiempo | 3.430 | +0,0053 | [−0,0039, +0,0148] | No pasa |
| Fútbol, córners | 3.401 | +0,0019 | [−0,0081, +0,0117] | No pasa |
| Fútbol, faltas | 3.401 | −0,0369 | [−0,0538, −0,0199] | Pasa |
| Fútbol, amarillas | 3.401 | −0,0045 | [−0,0169, +0,0072] | No pasa |
| Baloncesto, ganador | 2.626 | −0,0725 | [−0,0938, −0,0507] | Pasa |
| Baloncesto, total del partido | 2.626 | −0,0432 | [−0,0595, −0,0263] | Pasa |
| Baloncesto, total de la primera mitad | 2.626 | −0,0274 | [−0,0417, −0,0133] | Pasa |
| Baloncesto, puntos del local | 2.626 | −0,0486 | [−0,0648, −0,0319] | Pasa |
| Baloncesto, puntos del visitante | 2.626 | −0,0458 | [−0,0627, −0,0284] | Pasa |
| Baloncesto, hándicap | 2.626 | −0,0735 | [−0,0900, −0,0553] | Pasa |

Fútbol: football-data, cinco ligas, de 2015/16 a 2025/26 (prueba 2024/25 y 2025/26). Las faltas, los córners y las amarillas del primer tiempo no se midieron: football-data no trae el dato. Baloncesto: la NBA de api-sports con el plan gratis, de 2022-23 a 2024-25 (prueba 2023-24 y 2024-25), por partido y no por posesión (opción (a), decidida por el usuario el 2026-12-09). **Goles del partido mezcla líneas**: la regla de la mediana dio 2,5 en Italia y España (1.483 partidos) y 3,5 en Alemania, Inglaterra y Francia. Más/Menos 2,5 sí tiene cuotas históricas en football-data, así que le toca el criterio con cuotas de §8.5, no este; y como Dixon-Coles ya se vio en esa línea en 2024/25 y 2025/26, esas temporadas ya no están intactas para probarlo con cuotas (lo vio la revisión de la rama, y el informe lo dice en `note`). Cada informe trae las líneas por liga (`lines_by_competition`). Ojo al leerlo: en el baloncesto la línea base es débil (el promedio de la liga deja casi 50 % en cada lado de la línea), así que pasar el tramo A ahí dice poco frente a una casa de apuestas, que es lo que mide el tramo B.

**API de los tres modos** (tarea 8, 2026-12-09): `/sports/events`, `/sports/events/{id}/analysis` (analizar un partido), `/sports/daily` (recomendación del día, congelada con la primera consulta del día por deporte) y `/sports/evaluate` (analizar mi apuesta). Solo el administrador entra mientras deportes esté en "Próximamente". La cuota de cada mercado es el promedio de las casas; el día, el de Bogotá. **Ojo**: el modelo de cada mercado pide 100 partidos de la liga con el dato (el mínimo del tramo A), y la base solo tiene lo que la ingesta trae desde que se encendió, así que al principio casi todo responderá "información insuficiente". Pendiente de decidir: cargar historial (en el plan gratis de api-sports, los goles de temporadas pasadas salen baratos: una consulta por liga y temporada; los córners, faltas y tarjetas piden una consulta por partido).

**Tenis** (tarea 6, 2026-12-10): el proveedor es Cito (TennisAPI.dev, `CITO_API_KEY`), con el plan Pro mensual, comprado el 2026-12-10. Los circuitos ATP y WTA son las ligas, sin ITF, dobles ni exhibiciones. El modelo es una cadena de Markov por punto, juego, tie-break, set y partido, con lo que cada jugador gana al saque y al resto en la superficie, encogido hacia el promedio; sirve a los cuatro mercados (ganador, ganador de un set, total y handicap de juegos). La alternativa del ganador es un Elo por superficie. **Sin backtest** (decidido por el usuario el 2026-12-10): el Pro mensual da solo 2.500 créditos al mes para los partidos de hace más de 90 días, y el criterio fijado pide dos temporadas de prueba con el historial de las dos anteriores; el anual, que no tiene ese límite, no se compra por ahora. Los cuatro mercados salen con una versión 1 sin medir (Markov, parámetros por defecto; migración `e7a3c9d1f254`), y su informe lo dice. Cito pone al ganador como jugador 1 al terminar el partido (confirmado el 2026-12-10): la ingesta alinea el resultado con el partido guardado. Un partido suspendido se sigue hasta el final y se devuelve solo si a los 7 días sigue suspendido (decidido por el usuario). La fuente de contratos entre usuarios de Cito no entra al promedio de cuotas (decidido por el usuario). **Historial del tenis** (decidido por el usuario el 2026-12-10): `scripts/load_sports_history.py tennis` carga los últimos 89 días de Cito (unos 6.000 partidos con su saque), que Cito cobra como datos recientes. **Partidos sin terminar** (decidido por el usuario el 2026-12-10): en cualquier deporte, un partido que a los 7 días de su inicio sigue abierto o suspendido se devuelve; un suspendido del tenis se consulta como mucho cada hora. **Planes pagos de api-sports** (fútbol, baloncesto y NBA) comprados el 2026-12-10: 7.500 consultas al día por API. **Adaptador del baloncesto** (pedido por el usuario el 2026-12-10, fuera de las tareas del plan): API-Basketball de api-sports (`sports_data/apisports_basketball.py`), con la documentación leída ese día desde el navegador y probado con la llave: calendario, resultado con los cuartos (el total incluye la prórroga; la primera mitad, los dos primeros cuartos) y cuotas de ganador, hándicap, total del partido y de la primera mitad y puntos de cada equipo. El número del hándicap de api-sports es la línea del local (no lo dice la documentación; lo muestran las cuotas). `scripts/load_sports_history.py basketball` carga 730 días de las ligas encendidas (la NBA, unos 2.700 partidos en menos de un minuto). Las ligas del baloncesto siguen siendo decisión del cliente (D3). **Visto en la prueba** (tres partidos de la NBA del 2026-12-11): en los totales, el modelo queda varios puntos por encima del mercado (el total del partido y el de la primera mitad); el ganador y el hándicap quedan cerca. La versión 1 pasó el tramo A pero nunca se midió contra el mercado. Como sus cuotas no traen la hora de la casa, la ingesta no repite una cuota que no cambió y la marca vista en cada consulta (`sports_odds.last_seen_at`, migración `b2f6d8e4a913`); el análisis solo usa las de la última consulta del partido, así una línea que la casa retiró no sigue como vigente (vale para todos los deportes).

**Gestión de capital y registro de apuestas** (tarea 9, 2026-12-10): `/sports/bankroll` (capital inicial, moneda, apuesta fija o proporcional, límite de pérdida y exposición máxima), `/sports/bets` (registro con la cuota y el monto reales, real o simulado), `PATCH /sports/bets/{id}` (corrección con motivo) y `/sports/stats` ("Mis estadísticas", por deporte y mercado, con la evolución del saldo). Las reales y las simuladas llevan cuentas separadas con el mismo capital. El límite de pérdida se mira en el peor caso (si todo lo abierto se perdiera); se avisa al 80 %. Si la cuota escrita se aleja más de 0,05 de la analizada, se vuelve a evaluar antes de registrar. **Desde el 2026-12-26 el capital y el monto son opcionales y ya no hay apuesta fija ni proporcional** (bloque M). **Son datos personales nuevos**: piden una versión nueva de la política de datos antes de abrir deportes a los clientes (no publicada; la decide el usuario).

**Pantallas de /deportes** (tarea 11, 2026-12-11): el menú con las tres modalidades y las dos funciones complementarias (Recomendaciones del día, Analizar un partido, Analizar mi apuesta, Gestión de capital y Mis estadísticas). La tarjeta muestra la opción, la estimación estadística junto a la probabilidad de la cuota, la cuota consultada y la mínima, el nivel, los factores, el monto que permiten los límites, las reglas de devolución y, al pie, la misma línea fija de la ruleta (D5, decidido por el usuario el 2026-12-11). Un partido aplazado, cancelado, en juego o terminado muestra su estado y no deja registrar; con el capital real en estado de parar, ese estado ocupa el lugar de la recomendación, como en la ruleta (cambiado el 2026-12-26: el análisis sigue y sale un aviso, y no hay ningún monto).

**Historial del fútbol** (pedido del usuario el 2026-12-11): `scripts/load_sports_history.py football` carga los últimos 730 días de las ligas encendidas desde API-Football, con las estadísticas de cada partido (córners, faltas y amarillas, del partido y del primer tiempo). Sin él, una liga recién encendida tardaba unas 10 semanas en juntar los 100 partidos que piden sus modelos. Cuesta una consulta por partido. **Desde el 2026-12-14 ya no hace falta correrlo**: ver el párrafo siguiente.

**Historial automático** (decidido por el usuario el 2026-12-11, topes aprobados el 2026-12-14; rama `deportes-historial-automatico`): la primera carga del fútbol en producción gastó unas 7.200 de las 7.500 consultas del día, y llegar al límite deja al fútbol sin calendario, resultados ni cuotas. Desde ahora la ingesta de cada 15 minutos carga sola, por partes, el historial de 730 días de cada liga encendida de fútbol y de baloncesto (la NBA y la NBA Cup, con su detalle de jugadores). Por cada API: 3.000 consultas al día como mucho, nunca por debajo de 2.500 restantes, y 150 por corrida. No vuelve a pedir lo ya guardado, y `/admin/deportes` muestra el estado de cada liga. El script queda para el tenis y para no esperar. Se descartó subir al plan Ultra de API-Football: la carga es una sola vez por liga y el gasto diario cabe en el Pro. Se probó si una consulta de 20 partidos (`/fixtures?ids=`) lo abarataba: no trae las estadísticas del primer tiempo. Diseño: `docs/superpowers/specs/2026-12-14-deportes-historial-automatico-design.md`. Detalle: `DESPLIEGUE.md`, "Historial automático". En producción desde el 2026-12-14: las 14 ligas encendidas quedaron completas (12 de fútbol, la NBA y la NBA Cup). Los pendientes menores de su revisión se cerraron ese mismo día (rama `deportes-historial-pendientes`): los intentos se cuentan por partido, un detalle de la NBA que llega a medias se reintenta, y el panel dice si la carga está apagada o en espera por un fallo.

**Cuotas a 72 horas** (pedido del usuario el 2026-12-14; rama `deportes-cuotas-72-horas`): la ingesta pide las cuotas desde 72 horas antes del partido, y no 24. En la NBA las casas todavía no publican con esa anticipación. Detalle: `DESPLIEGUE.md`, "Cuotas a 72 horas".

**Comprobación en producción de la NBA y del tenis** (pedida por el usuario el 2026-12-14; rama `deportes-analisis-rapido`). Los tres modos responden en los dos deportes. Lo que salió:

- **La NBA tardaba unos 9 segundos por partido** (11 partidos, de 8,8 a 12,6). Se releía y reajustaba todo el historial en cada consulta. Ahora los ajustes se guardan en memoria mientras el historial no cambie (`core/sports_fit_cache.py`) y la lectura trae solo las columnas que usa. Medido en una base local del mismo tamaño: de 9,2 a 3,1 segundos la primera consulta y 0,5 las siguientes, con las mismas estimaciones.
- **El modelo de puntos de la NBA estima de más esta temporada** (versión 2 el 2026-12-15, ver abajo): 3,6 puntos por partido de media (± 1,9, 370 partidos del 20 de octubre al 13 de diciembre). La temporada anterior el error medio era de −1,3. La anotación bajó de unos 233 a unos 225 puntos por partido en esas fechas y el modelo lo sigue despacio (`xi` 0,004). Eso empuja las recomendaciones de puntos hacia "más de".
- **El modelo de tenis no distingue mejor que una moneda** (versión 2 el 2026-12-15, ver abajo). En 570 partidos del 9 de noviembre al 13 de diciembre con cuota de cierre y con estimación, su log loss del ganador es 0,6925; el de una moneda, 0,6931; el de las casas, 0,6316; y el de un `Elo` por superficie, 0,6717. En las 206 recomendaciones que habría dado, estimaba un 69 % y se cumplió el 45 %, con un ROI de −19 % (± 13). La causa probable es que cuenta los puntos de saque y de resto sin mirar la fuerza del rival. Es un diagnóstico con 12 semanas de datos, no el backtest con el criterio de §8.5: el tenis sigue "sin medir".
- **Partidos de tenis que el proveedor retira** (por ejemplo, porque cambió el rival): siguen en la lista como por jugar hasta los 7 días. Corregido el 2026-12-15, ver abajo.

**Diseño general de deportes** (pedido por el usuario el 2026-12-15; rama `deportes-diseno-general`, diseño en `docs/superpowers/specs/2026-12-15-deportes-diseno-general-design.md`). Es solo frontend, sin cambios de API:
- **Inicio:** "Tus apuestas deportivas" muestra las pendientes, el saldo y los últimos 7 días, solo de las apuestas reales. Va arriba si es lo último que usó la cuenta y, si no, después de "Mesas de ruleta cerradas". Una cuenta que no entra a deportes no le pide nada a `/sports`.
- **Ícono:** el de deportes pasa a ser una cancha vista desde arriba.
- **Menú de `/deportes`:** las tres modalidades van arriba con ícono, y debajo "Tu cuenta", con el saldo y las pendientes.
- **"Mis estadísticas":** muestra tres cifras (las ganadas, siempre con las esperables por las cuotas), un gráfico del saldo, el detalle por mercado plegado y un filtro del historial.
- **Combinadas:** el usuario pidió registrarlas y analizarlas, no recomendarlas. Se diseñaron aparte y ya están construidas (2026-12-15): ver «Apuestas combinadas» más abajo.

**Segunda comprobación, tenis v2, NBA v2 y partidos retirados** (pedidos por el usuario el 2026-12-15; rama `deportes-tenis-fuerza-del-rival`):

- **Comprobación en producción, solo mirando.** La recomendación en vivo de Juventus–Monza (más de 3 goles a 2,45) terminó 1-2: tres goles exactos, y quedó devuelta, como toca. Las 12 apuestas del usuario del 14 de diciembre se cerraron bien contra los resultados reales (5 ganadas, 7 perdidas). Las recomendaciones del día cerradas cuadran en el resumen del admin, pero el admin no lista las de cada día una por una, así que no se compararon partido por partido (pendiente: una lista en el admin, o una consulta en la base). Un retiro real de tenis (Purcell–Peliwo, 11 de diciembre) quedó devuelto. Se vieron partidos de tenis del 13 al 15 de diciembre que siguen "por jugar" o "en juego" aunque ya se jugaron, con otro rival o con otro número de Cito: lo corrige el último punto.
- **Tenis, versión 2** (`tennis_ranked`, migraciones `f2c7a9e4b618` y `a4d6e8f1c293`): cada punto se estima con lo que el jugador gana al saque y el rival al resto, **corregido por el ranking de los dos** (que Cito da en el detalle de cada partido y ahora se guarda en `sports_events.home_rank` y `away_rank`); los jugadores con pocos partidos quedan cerca de lo que dice su ranking. La misma cadena de Markov sirve a los cuatro mercados. Elegida entre cuatro opciones con partidos del 19 de octubre al 8 de noviembre (log loss 0,6502, frente a 0,6931 de una moneda y 0,6207 de las casas en los mismos partidos), con el protocolo fijado antes de medir. **Prueba limpia: partidos del 14 de diciembre al 12 de enero de 2027**; con los primeros 50, 0,676 (moneda 0,693, casas 0,684), que no dice nada todavía. Sigue "sin medir". **Después de desplegar hay que correr una vez** `python scripts/load_sports_history.py tennis` para que el historial tenga el ranking; hasta entonces la versión 2 responde "información insuficiente" casi siempre. Se usa sola por ser la versión más alta; se puede volver a la 1 desde `/admin/deportes`. Diseño y mediciones: `docs/superpowers/specs/2026-12-15-tenis-fuerza-del-rival-design.md`. **El tenis sale sí o sí** (decidido por el usuario el 2026-12-15): la medición del 12 de enero se corre y se informa tal cual, pero ya no decide si sale. El ranking se cargó en producción el 2026-12-15 (`load_sports_history.py tennis`: 5.873 partidos, 5 rechazados por traer otros jugadores con el mismo número; ver abajo).
- **NBA, versión 2 de los puntos** (migración `b9e3c5a7d410`): el mismo modelo con `xi` 0,01 (antes 0,004), para que siga más rápido los cambios de anotación. Elegido en la temporada 2024-25 entre tres opciones, con el protocolo fijado antes; prueba limpia del 14 de diciembre al 12 de enero. Sigue "sin medir". Diseño: `docs/superpowers/specs/2026-12-15-nba-nivel-de-anotacion-design.md`.
- **Partidos de tenis que Cito retira o renumera**: su detalle ya no existe. Ahora, una hora después del inicio (o seis, si sigue "por jugar"), la ingesta busca en el listado del día: si está con otro número, toma su resultado; si no está, queda cancelado y la apuesta se devuelve. Los que ya están atascados en producción deberían resolverse en la primera corrida tras el despliegue, si empezaron hace menos de 7 días: hay que confirmarlo mirando la lista, porque no se pudo ver qué número de Cito tienen guardado. **No alcanzaba** (visto en la carga del ranking del 2026-12-15): Cito a veces **conserva el número y cambia un jugador**, y la base rechazaba el resultado por "otros participantes". Dos casos: el mismo jugador con otro identificador (Milev–Piatti; Lucas Trigo pasa a `atp_itf_…`), que ahora se reconoce por el nombre y toma su resultado; y otro jugador de verdad (Cengiz–Kladivova pasó a Cengiz–Kucmova), donde el nuestro, si sigue abierto, se cancela (la apuesta se devuelve) y suelta el número para guardar el corregido. Uno ya cerrado nunca se pisa, y en el fútbol y el baloncesto otro equipo sigue siendo un error. Rama `deportes-tenis-jugador-cambiado`. **Revisado en producción el 2026-12-15**, después de mezclar y de volver a cargar el historial (5.878 partidos, sin errores): Peliwo–Srisen, Uchiyama–Delaney, Cigarran–Ribeiro, Demin–Dellavedova y Cengiz–Kladivova quedaron cancelados (ninguno está en el calendario de Cito; los jugadores jugaron con otros rivales); Milev–Piatti, Trigo y Deckers–Mirarchi, terminados con su resultado. Forti–Debru y Manzano–Cazaux, del 15, también quedaron cancelados: Debru jugó con Milev, y Manzano–Cazaux no está en Cito (no se pudo confirmar por otra fuente). **Quedaba uno**: un segundo "Cengiz v Kucmova" por jugar. Lo guardamos con un número alternativo de Cito (`m_4921591`), y su detalle responde con el principal (`m_2026_4921591`): la ingesta escribía el resultado en el otro partido. Ahora el resultado va siempre al partido que se pidió, y el partido se queda con el número principal. **Partidos guardados dos veces** (pedido del usuario el 2026-12-15, misma rama `deportes-tenis-numero-alternativo`): el mismo partido podía quedar con el número alternativo y con el principal, y los dos se mostraban y contaban en el historial. Ahora, en el tenis, un partido que llega con otro número y los mismos dos jugadores (por identificador o por nombre), en la misma gira y a menos de un día, es el mismo: se actualiza y toma el número nuevo, sin duplicarse (un cancelado no se reutiliza). Los repetidos que ya existen se resuelven cuando Cito responde el alternativo con el principal: se borra el registro sin apuestas ni recomendaciones (con sus cuotas y estadísticas); si los dos tienen, se quedan los dos y cada uno se cierra con el resultado. En el fútbol y el baloncesto no cambia nada.

**Apuestas combinadas** (pedidas por el usuario el 2026-12-15; **construidas**; diseño en `docs/superpowers/specs/2026-12-15-deportes-combinadas-design.md`). En "Analizar mi apuesta" hay un modo "Sencilla / Combinada": el usuario arma de 2 a 6 selecciones de partidos distintos que no han empezado, la analiza y la registra. No se recomiendan combinadas: el producto las analiza y las anota.
- **Veredicto, opción A** (reemplazado el 2026-12-24: hoy se evalúa como conjunto, bloque J)**:** "Apostar" solo si cada selección lo es por sí sola; si no, "No apostar" con las que fallan. El tope de cuota (2,50 por defecto) es por selección; no hay umbral ni tope para la combinada entera, ni banda.
- **Cifras conjuntas:** `edge = Π(1 + edge_i) − 1`, probabilidad estimada `Π p_i` y probabilidad de la cuota `Π q_i`. Si una selección no tiene estimación, las tres son nulas. La cuota total es el producto de las cuotas del usuario, a 3 decimales (`ROUND_HALF_UP`).
- **Registro:** real o simulada, y una combinada cuenta una sola vez en el capital (su monto es uno). El mismo análisis registrado dos veces da dos combinadas. Una real se registra aunque un partido ya haya empezado; una simulada se rechaza con `event_started`.
- **Liquidación** (`core/sports_settlement.py`): una selección perdida pierde la combinada de inmediato, aunque otras no se hayan jugado. Una devuelta sale: la cuota vigente es la total entre el producto de las cuotas de las devueltas, a 3 decimales y nunca por debajo de 1; si todas se devuelven, la combinada queda devuelta. Corregir el resultado la saca de la liquidación automática; corregir la cuota total reemplaza la registrada.
- **Límites técnicos:** cuota total con `Numeric(22, 3)`; una combinada cuya ganancia posible no cabe en un entero de 64 bits se rechaza con `payout_too_large`.
- Entran al historial y a las estadísticas como "Combinadas" (deporte y mercado `parlay`).

**Cuota máxima de 2,50 y mejor criterio de elección** (decidido por el usuario el 2026-12-14; rama `deportes-cuotas-y-horas`): casi todas las recomendaciones salían con cuotas de 4 a 10. La causa era la regla de elección: ganaba la opción con mayor `edge` entre cientos, y en una cuota alta un error chico de la estimación pesa mucho. Ahora hay una cuota máxima (editable en `/admin/deportes`) y se elige la opción donde la estimación más se separa de la de la cuota. Medido en 72 partidos reales de la Premier, La Liga, la Serie A, la Bundesliga y la NBA (54 terminados): la cuota típica pasó de 4,35 a 1,89 en el fútbol y de 6,56 a 1,84 en la NBA. En los 52 con recomendación ya cerrados, los aciertos pasaron de 14 a 26. **No es una mejora demostrada del rendimiento**: con cuotas más bajas se acierta más seguido y se gana menos en cada una, y la muestra no alcanza para distinguir el ROI de cero con ninguna de las dos reglas. La misma medición mostró que la estimación se pasa de confiada en lo que recomienda (decía 35 aciertos y hubo 26, lo que implicaban las cuotas). Promediarla con la del mercado se le ofreció al usuario y no se eligió.

**Horas de Colombia en pantalla** (pedido del usuario el 2026-12-14; misma rama): las fechas y horas de deportes ya salían en hora de Bogotá; ahora las pantallas lo dicen.

**Partidos en vivo** (decidido por el usuario el 2026-12-14; rama `deportes-en-vivo`, construido ese día): goles de fútbol, del partido y del primer tiempo, en cualquier minuto hasta el 75, en "Analizar un partido" y "Analizar mi apuesta". La estimación parte de las **cuotas de antes del partido**, no de nuestro modelo de goles: medido en 1.216 partidos, es mejor punto de partida. El umbral en vivo es más alto (`edge` de 0,10). **No está medido contra las cuotas en vivo**, porque no hay historial de ellas: cada recomendación se guarda y `/admin/deportes` muestra cómo les va, aparte de la del día. En 22 partidos reales del 2026-12-14 el cálculo quedó a unos 3 puntos de las cuotas en vivo y recomendó en uno. API-Basketball no da cuotas en vivo. Diseño y mediciones: `docs/superpowers/specs/2026-12-14-deportes-en-vivo-design.md`.

**Mercados de jugador de la NBA y la NBA Cup** (pedido del usuario el 2026-12-11; rama `deportes-jugadores-nba`): los siete del cliente (puntos, rebotes, asistencias, puntos + rebotes, puntos + asistencias, rebotes + asistencias y los tres juntos). El detalle de jugadores de cada partido sale de la **API-NBA** pagada (`sports_data/apisports_nba.py`), unido al partido de API-Basketball por fecha y equipos; las cuotas de jugador, de API-Basketball (Betano y Bet365, por el nombre de la apuesta y del jugador; "Player Runs" de Betano son rebotes, y un hito "15 o más" se guarda como "más de 14,5"). La ingesta de cada 15 minutos trae el detalle de los partidos terminados; `load_sports_history.py basketball` trae el de las temporadas de la ventana. El modelo proyecta los minutos del jugador y su ritmo por minuto (últimos 5, 10 y 20 partidos), ajusta por el rival y usa una binomial negativa; responde "minutos" si el jugador se perdió el último partido de su equipo, jugó menos del 70 % de los 10 últimos, lleva más de 21 días sin jugar, sus minutos varían mucho o se proyecta con menos de 15, y "jugador" si tiene menos de 10 partidos. Un jugador que no juega es devolución; la prórroga cuenta. El detalle de un partido solo deja liquidar cuando los dos equipos suman al menos 230 minutos, o a las 24 horas del partido (API-NBA a veces lo da a medias), y una apuesta de jugador que a los 7 días sigue sin poder liquidarse se devuelve. Si API-NBA tiene local y visitante al revés (la copa en cancha neutral), el detalle se alinea con el partido. **La NBA Cup** (liga `422` de API-Basketball, aparte de la `12`) comparte el historial de la NBA; hay que encenderla en `/admin/deportes` (`docs/DESPLIEGUE.md`). Analizar mi apuesta pide el jugador de una lista del partido (`GET /sports/events/{id}/players`).

**Tramo A de los mercados de jugador, corrido una vez el 2026-12-11** (`scripts/tramo_a_players.py`; reglas fijadas antes en el registro de la tarea): API-NBA, temporadas 2022-23 a 2025-26, regular y playoffs; prueba en las dos últimas; ajuste diario con lo anterior a cada partido; línea base = el promedio del jugador en la temporada hasta la fecha; línea = la mediana del jugador en la temporada, al medio punto; k = 12 (99,58 %); bootstrap de 10.000 remuestreos **por partido** (las filas de jugadores de un partido no son independientes). 2.352 partidos y 27.281 filas de jugador en prueba. Ningún mercado tiene veredicto contra el mercado ("sin medir").

| Mercado | Diferencia | Intervalo | Tramo A |
|---|---|---|---|
| Puntos | +0,0009 | [−0,0053, +0,0076] | No pasa |
| Rebotes | −0,0011 | [−0,0067, +0,0042] | No pasa |
| Asistencias | −0,0103 | [−0,0158, −0,0050] | Pasa |
| Puntos + rebotes | −0,0001 | [−0,0068, +0,0070] | No pasa |
| Puntos + asistencias | +0,0003 | [−0,0067, +0,0074] | No pasa |
| Rebotes + asistencias | −0,0063 | [−0,0122, −0,0001] | Pasa |
| Puntos + rebotes + asistencias | −0,0013 | [−0,0090, +0,0065] | No pasa |

Lectura: en cinco de los siete, el modelo no se distingue del promedio del jugador en la temporada. Salen igual (decisión del 2026-12-03) con su informe tal cual, en la versión 1 (migración `d8f2b4a6c135`).

**Admin de deportes** (tareas 10 y 12, 2026-12-11): `/admin/deportes` con los ajustes de cada mercado (encender o suspender, umbrales y versión del modelo, también volver a una anterior), los informes de backtest por versión con su veredicto tal cual, las ligas (encender o suspender) y el desempeño de la recomendación del día. Todo cambio pide motivo y queda en la bitácora. Una liga suspendida sigue trayendo el resultado de lo que quedó pendiente. **D4** (decidido por el usuario el 2026-12-11): deportes entra en los planes vigentes; antes de activarlo, comprobar que los planes de producción no tengan filas en `plan_games` que lo dejen fuera. **Correcciones auditadas** (decidido por el usuario el 2026-12-11): cada corrección de una apuesta queda con lo que cambió, de qué valor a cuál, el motivo y la hora (`sports_bet_corrections`), y la cuenta la ve en Mis estadísticas. **Política de datos**: el borrador de la versión nueva está en `docs/borradores/politica-de-datos-deportes.md`, sin publicar y sin revisión de un abogado; se publica desde `/admin/legal` antes de pasar deportes a `active`.

**Comparación con los requerimientos finales del cliente** (pedida por el usuario el 2026-12-18; rama `deportes-dia-general-y-lista`):

- **Comprobado en producción, solo mirando (2026-12-18).** `plan_games`: los dos planes ("Acceso Mensual", activo, y "Acceso Bimestral", desactivado) dicen "todos los juegos", así que deportes entra en los dos (D4). Tenis del 11 al 17 de diciembre: ningún partido de días pasados sigue "por jugar" ni "en juego"; los que no terminaron están como cancelados o retiros.
- **Recomendación del día general** (el cliente la pide "general o por deporte"): `GET /sports/daily/overall` y la pestaña "Todos", que es la de entrada en "Recomendaciones del día". Elige entre las recomendaciones del día ya publicadas de cada deporte con la misma regla que dentro de un deporte (`engine/sports/evaluate.rank_key`: la mayor diferencia entre la estimación y la probabilidad de la cuota). No guarda nada aparte: queda tan congelada como las de cada deporte y se mide con ellas. Si ningún deporte tiene recomendación, dice "No apostar".
- **Lista en el admin, una por una** (el pendiente de la comprobación del 2026-12-15): `GET /admin/sports/recommendations` y la tabla "Recomendaciones emitidas, una por una" de `/admin/deportes`, del día o en vivo, con el partido, el marcador, el dato del mercado si el proveedor lo dio para los dos lados (córners, faltas, goles...), la decisión y el cierre. La del día se filtra por su día de Bogotá; como mucho 62 días por consulta.

**Pausa de la cuenta** (pedida por el usuario el 2026-12-18, de los criterios de aceptación del cliente): desde "Mi cuenta" la cuenta pide no entrar a ningún juego durante 24 horas, 7, 30 o 90 días (`POST /auth/me/pause`, `users.paused_until`, migración `c5e1a9d7f382`). La decide `has_access` (motivo `paused`, justo después de la suspensión, también para un administrador). Solo se alarga y la cuenta no la levanta; un administrador sí, con motivo y bitácora (`POST /admin/users/{id}/lift-pause`). No toca la suscripción, y la pantalla lo dice. Plazos, alcance (todos los juegos) y que no se acorte son valores por defecto a confirmar con el usuario. Es un dato nuevo de la cuenta: va en la próxima versión de la política de datos.

**Capital por etapas y movimientos** (pedido por el usuario el 2026-12-22; **construido** y mezclado a `main` ese día, PR #128; diseño en `docs/superpowers/specs/2026-12-22-deportes-capital-etapas-design.md`). El usuario puede anotar retiros y recargas y empezar una etapa nueva, sin borrar lo ganado o perdido antes. El límite de pérdida pasa a ser por etapa. Decisión del usuario: la etapa nueva se abre de inmediato, también con el límite alcanzado. Las reglas, en §8.5 del documento de la Fase 4. Pendiente del usuario: la política de datos de deportes suma las etapas y los movimientos (`docs/borradores/politica-de-datos-deportes.md`).

**Documentos de deportes** (pedidos por el usuario el 2026-12-18, tras comparar con los requerimientos finales del cliente): `docs/deportes/cobertura-costos-y-backtest.md` (para el cliente: cobertura de los 28 mercados, proveedores con costos y licencias, e informe del backtest tal cual; le faltan el costo de api-sports, marcado **[completar]**), `docs/deportes/manual-de-deportes.md` (borrador del manual para el usuario final; todavía no está en `core/guides.py`) y la propuesta de la incertidumbre de la estimación (`docs/superpowers/specs/2026-12-18-deportes-incertidumbre-design.md`), **descartada por el usuario el 2026-12-18**: la tarjeta no muestra un rango de la estimación ni hay filtro de «incertidumbre elevada». El borrador de la política de datos de deportes suma las combinadas y la pausa de la cuenta. **El 2026-12-21 se sumó `docs/deportes/capacidades-y-limites.md`** (requerimientos del cliente, punto 5): consultas por usuario y por deporte, antes del partido y en vivo, apuestas propias, cupos de los proveedores (por proveedor, no compartidos) y usuarios simultáneos, que **no se han medido**. Hoy no hay tope de consultas por usuario; ponerlo, o hacer la prueba de carga, lo decide el usuario.

**Devolución a los 7 días en cualquier mercado** (decidido por el usuario el 2026-12-18): un partido de fútbol con prórroga no guardaba las estadísticas del partido completo, y sus córners, faltas y amarillas quedaban pendientes para siempre. Ahora, lo que a los 7 días del partido sigue sin poder liquidarse se devuelve en cualquier mercado, como ya pasaba con los de jugador (`core/sports_settlement.py`). La tarjeta y el manual lo dicen.

**Correcciones del cliente (22 de diciembre de 2026)**: 16 áreas, ordenadas en ocho bloques (A a H) en `docs/superpowers/plans/2026-12-23-correcciones-del-cliente.md`, aprobado por el usuario el 2026-12-23. El primero es el A, datos y cuotas (`docs/superpowers/specs/2026-12-23-deportes-datos-y-cuotas-design.md`), en tres entregas. **La 1 está construida** (2026-12-23, rama `deportes-cuotas-en-bloque`): cuotas en bloque, calendario de 7 días, hora de la primera cuota de cada partido y registro de sincronización (`sports_sync_status`). Comprobado con la API real: el 26 de diciembre entero son 18 consultas para 180 partidos con cuotas, y los seis comparados uno por uno dan lo mismo. **El bloque llega con retraso cerca del inicio** (cuotas de cuatro horas antes en algunos partidos), así que los que empiezan en menos de 3 horas se piden solos. **La 2 está construida** (2026-12-23, rama `deportes-estados-y-publicacion`): estado de los datos de cada partido ("Pendiente de análisis" en lugar de "No apostar" cuando faltan cuotas o estadísticas), análisis preliminar sin cuotas y publicación de la recomendación del día a las 11:00 de Colombia desde el job. **La 3 está construida** (2026-12-23, rama `deportes-captura-para-medir`): una foto de cada partido antes del inicio con la estimación y la cuota de cada mercado encendido, para medir los mercados "sin medir" (`sports_market_snapshots`). Cuenta desde que se despliega; el informe que la lee está por hacer. Con ella queda construido el bloque A. **El bloque B está construido** (2026-12-23, rama `deportes-ligas-activas`): 60 competiciones de fútbol y 29 de baloncesto encendidas de fábrica, con una migración que respeta lo que apagó el administrador, y la matriz con lo que queda fuera y su motivo (`docs/deportes/ligas-habilitadas.md`). El historial son unas 32.000 consultas de fútbol: unos 11 días con el tope de 3.000. Los goles quedan listos primero, porque los marcadores de todas se cargan antes que las estadísticas. **Del bloque D está construida la entrega 1** (2026-12-23, rama `deportes-pantallas`): una sola tarjeta con el nivel grande y lo técnico plegado, "Opción evaluada" cuando nada llega al mínimo, búsqueda por equipo en todo el calendario, mercados en desplegables con filtro por rango de cuota, y registro de cualquier opción. **La entrega 2** (rama `deportes-por-que`) agrega "¿Por qué recomendamos esta apuesta?": los últimos 10 partidos de cada equipo o del jugador, sus promedios y en cuántos se cumplió la opción. **La entrega 3** (2026-12-24, rama `deportes-escudos`) agrega los escudos de equipos y ligas y las fotos de los tenistas, servidos por nuestra API con copia propia, y las iniciales donde no hay. Con ella queda construido el bloque D (mezclada ese día, PR #138). **Bloque G, entrega 1** (2026-12-24, rama `acceso-planes-inicio`): el acceso con los cuatro modos, el inicio con saludo, membresía y un acceso por juego, las mesas en la página de la ruleta, `/historial` y `/soporte`. **Entrega 2** (2026-12-24, rama `planes-y-pago`): qué incluye cada plan, los datos de factura dentro del paso del pago, el aviso de renovación dos días antes del primer intento y el resultado del pago con constancia del recibo enviado. Con ella queda construido el bloque G. **Bloque C, entrega 1** (2026-12-24, rama `deportes-mercados-futbol`): ganador (1X2), doble oportunidad, ambos marcan y empate no válido, encendidos con su informe tal cual: el 1X2 no supera al mercado, y de los otros tres, sin cuotas históricas, ambos marcan no pasa el tramo A. El usuario renueva api-sports antes del 10 de enero.

**Ajustes finales del cliente (24 de diciembre de 2026)**: documento de 13 páginas que cambia varias cosas ya construidas, y un pedido del usuario: las recomendaciones siguen aunque se acabe el capital. El contraste con el código, la cobertura medida de los mercados nuevos, las decisiones del usuario (R1 a R4, tomadas ese día) y los bloques I a O están en §7 del mismo plan, con el orden vigente. **El bloque I está construido** (2026-12-24, rama `deportes-datos-nuevos`, migraciones `a4c9e1f7b352` y `b7d3f5a9c164`): se guardan los tiros, los tiros a puerta y las rojas del fútbol, y los puntos de cada cuarto, mitad y prórroga del baloncesto. Los partidos ya cargados se completan solos, una vez cada uno y dentro de los topes. De paso, los córners y las amarillas de un partido con prórroga ya tienen el dato de los 90 minutos (la suma de los dos tiempos) y se liquidan en lugar de devolverse a los 7 días. **El bloque J está construido** (2026-12-26, rama `deportes-clasificacion-combinadas`, migración `c5e8a1f3d746`): tres niveles sin la zona débil, un solo orden que empieza por el nivel, la cuota máxima solo en la recomendación del día y sin mostrarla, "Ambos marcan" fuera de ella, la combinada evaluada como conjunto, los motivos en palabras y hasta tres opciones por mercado. La medición de la regla está en §2.11 de `ARQUITECTURA_Y_ESTADISTICA.md`: no mejora el rendimiento, en el 1X2 el nivel fuerte rindió peor que el medio y, sin el tope, lo recomendado rindió peor que lo no recomendado. **El bloque K está construido** (2026-12-26, rama `deportes-recomendacion-vigente`, sin migración): la recomendación del día se revisa en cada corrida del job desde las 00:00 y se mantiene mientras siga vigente, en lugar de publicarse a las 11:00 y quedar congelada; cada partido cuenta una vez en el desempeño; los terminados salen de los listados; y la pantalla pasa a "La mejor apuesta del día". **El bloque L está construido** (2026-12-26, rama `deportes-analizar-partido`, sin migración): una recomendación por partido o el aviso de que no la hay, las demás opciones por tema y cerradas, los estados "Pendiente de cuotas" y "Pendiente de análisis" que se actualizan solos, y los textos nuevos de "Analizar mi apuesta", sencilla y combinada. **El bloque M va en dos entregas.** La primera está construida (2026-12-26, rama `ruleta-recomendacion-siempre`, sin migración): en la mesa de ruleta la recomendación sigue con la banca agotada o el límite de pérdida alcanzado, sin montos y con el aviso de parar. La segunda está construida (2026-12-26, rama `deportes-registro-sin-monto`, migración `f3b7d9e2a864`): en deportes el capital y el monto son opcionales, sale la apuesta fija o proporcional con su monto sugerido, el análisis sigue al llegar a un límite, y la efectividad va separada del ROI. Con ella queda construido el bloque M. **El bloque N está construido** (2026-12-26, rama `menus-perfil-y-deportes`, sin migración): el menú del perfil del cliente, "Mis herramientas" con los dos bots, "Ayuda y tutoriales", y las tres tarjetas de deportes con sus textos, más bajas y con flecha. **La entrega O1 está construida** (2026-12-26, rama `deportes-mercados-nuevos`, migraciones `a9c4e7b2d813` y `b1d6f8a3c925`): goles por equipo y del segundo tiempo, córners por equipo, puntos por mitad y por cuarto (de los dos y por equipo) y total de sets, con el ámbito y el período por separado en "Analizar mi apuesta". Pasaron el tramo A 10 de 26 series; ninguna está medida contra cuotas (`PLATAFORMA_COMPLETA.md` §8.5). **El bloque E está construido** (2026-12-26, rama `deportes-en-vivo-separado`, migración `c8f2a5d1e739`): "Prepartido" y "En vivo" por separado en las tres pantallas, la mejor recomendación en vivo del fútbol, medida aparte, y un interruptor por deporte y modalidad en el admin. Baloncesto y tenis dicen "Sin cobertura en vivo". **Lo esencial del bloque F está construido** (2026-12-26, rama `deportes-admin-desempeno`, sin migración): umbrales en porcentaje, Motor > Deportes con el desempeño filtrado y su Excel, y el estado de las API en `/admin/deportes`. Quedan aparte, por R4, la vista previa, revertir y el botón "Ejecutar backtest". **El fútbol del bloque O2 está construido** (2026-12-26, rama `deportes-mercados-o2`, migración `d4e9b6c2a715`): tiros y tiros a puerta; faltas, amarillas y tiros por equipo; y los dos tiempos de los córners, las amarillas y los tiros, solo en "Analizar mi apuesta" (las faltas por tiempo no: el proveedor no las manda). Pasan el tramo A 6 de 10 series. Los tiros y los tiros a puerta quedan fuera de la recomendación del día (decidido por el usuario). Falta lo de baloncesto y tenis: rebotes y asistencias por equipo, y juegos por jugador y por set.

**Cierre de los ajustes del cliente** (2026-12-26, rama `deportes-cierre-final`, migraciones `e1a7c3f9b526` y `f5b2d8e4a163`). Con esto quedan construidos los bloques A a O. **Mercados**: hándicap asiático con líneas de cuarto (medido contra el cierre: **no supera al mercado**, ROI de −7,3 %), rebotes y asistencias por equipo de la NBA (las cuatro series pasan el tramo A) y juegos por tenista y por set. **Entrega**: videotutoriales en el inicio y en deportes, que aparecen solos cuando haya videos; el recorrido completo de un cliente en un celular como prueba de Playwright; y la lista de aceptación, punto por punto, en `docs/deportes/aceptacion.md`. **Quedó fuera** (R4): aces, triples, la vista previa y revertir un cambio en el admin, y el botón de correr el backtest. **Falta, y lo hace el usuario**: publicar la política de datos (`docs/borradores/`), agregar los videos cuando el cliente los grabe y pasar `deportes` a `active`.

**Pendiente de terceros (Fase 6)**

| Quién | Qué | Bloquea |
|---|---|---|
| ~~Abogado~~ | ~~Si el análisis deportivo por suscripción pide autorización de Coljuegos, qué avisos exige, la palabra "pronóstico" y la línea fija de la tarjeta de deportes~~. **Descartado por el usuario el 2026-12-03** | Nada |
| Proveedor de datos (propuesto: api-sports.io) | **La licencia por escrito ya no se espera** (2026-12-03): el usuario lo usa igual. Queda elegirlo y contratarlo. Lo de antes: por escrito, si su licencia permite (a) el uso comercial en un producto de pago y (b) mostrar sus cuotas al cliente. Precio por deporte y límites, leídos de sus términos vigentes (su sitio rechaza la lectura automática: se revisa a mano) | Etapa 2; la (b) decide cómo se muestra la etapa 3 |
| Cliente | ~~Responder la propuesta del 2026-11-27~~ (contrapropuesta del 2026-12-02, `docs/Propuesta_deportivas_y_afiliados_actualizada.pdf`). Pide deportes primero y afiliados después; tres modos; fútbol, baloncesto y tenis, con el voleibol como alternativa; faltas del primer tiempo y mercados por jugador; y 9M COP en lugar de 10M. Resumen en `PLATAFORMA_COMPLETA.md` §8.5, "Respuesta del cliente". **Queda**: la respuesta del equipo con el alcance, el cronograma de los dos módulos (con la fecha de afiliados) y los costos; y que el cliente elija el proveedor de tenis | Etapa 2 |
| Usuario | Elegir el proveedor de la lista corta, y decidir si deportes va en los planes actuales o en uno aparte (`plan_games`) | Etapa 2 |
| Usuario | **Baloncesto** (2026-11-24): comprar "NBA Opening & Closing Odds" de Olivier Sports Data (Whop o Gumroad; pago único). Su licencia dice: *"Single commercial user. Use the data as you wish, including the models … and products you sell. Redistribution and resale … are not permitted."* Su muestra gratis (20 partidos) se revisó: trae las columnas, las temporadas 2018/19 a 2025/26 con el marcador y la cuota de cierre de once casas, y el script ya la convierte (`from-olivier-nba`). "El mercado" quedó fijado: el promedio de las casas al cierre (§8.5). El usuario no lo compra por ahora: busca antes una fuente gratuita | Etapa 1, baloncesto |

---

## 6. Fase 4 — Plataforma comercial (construida; cerrada el 2026-10-23)

Especificación completa en `PLATAFORMA_COMPLETA.md`. No toca el motor. El orden puso primero lo que bloquea cobrar, y no se avanzó a un paso sin que el anterior tuviera tests o una verificación manual funcionando. El 2026-10-23 se dio por cerrada en lo construido:
- El paso 5 se construyó y se probó con Wompi, que salió del proyecto. Lo superan los pasos 5.1 y 5.3 de la Fase 5.
- Lo que faltaba del paso 9 pasó al paso 5.6.

| # | Paso | Detalle | Estado |
|---|---|---|---|
| 0 | Preparación del stack: actualización de Next.js y React, CI, generador de tipos, IP real tras el proxy, Playwright, GlitchTip | §13 | **Cerrado el 2026-10-07.** Construido y en `main` el 2026-10-06; GlitchTip instalado y comprobado el 2026-10-07 (ver abajo) |
| 1 | Correo, verificación, restablecimiento de contraseña, revocación de sesiones | §5 | **Cerrado el 2026-10-07.** Construido el 2026-10-06 (rama `fase-4-paso-1-correo`); correo real encendido con Resend sobre `correo.sebasanalisis.com` y comprobado por el usuario con una cuenta nueva: registro, restablecimiento y aviso de cuenta eliminada (ver `DESPLIEGUE.md`, "Correo"). Queda anotado: en Hotmail el correo llegó a no deseado |
| 2 | Legal: documentos versionados, consentimientos, páginas públicas, onboarding | §6 | **Construido el 2026-10-08** (rama `fase-4-paso-2-legal`), con tests de backend y de punta a punta (ver abajo). Los textos son borradores: la revisión del abogado y los datos del responsable bloquean el lanzamiento, no este paso |
| 3 | Modelo de acceso (`has_access`, `RequireAccess`) y bitácora de auditoría | §2, §4.6 | **Construido el 2026-10-08** (rama `fase-4-paso-3-acceso`), con los tests de §2.4 y de punta a punta (ver abajo) |
| 4 | Planes y cupones, cálculo de precios, página de planes | §3.2, §3.3, §3.11, §4.4, §4.5 | **Construido el 2026-10-09** (rama `fase-4-paso-4-planes`), con tests de backend y de punta a punta (ver abajo). No cobra: eso es el paso 5 |
| 5 | Wompi: alta, webhook, renovación automática, cancelación, cambio de tarjeta, página de cuenta | §3, §3.12 | **Superado (2026-10-22): Wompi salió del proyecto** y el cambio de pasarela es la Fase 5 (5.1 y 5.3). Lo que sigue es la historia. Cerrado el 2026-10-13, en tres entregas. Entrega 1 (alta con pago manual, webhook y reconsulta) construida el 2026-10-13 en la rama `fase-4-paso-5a-alta-y-webhook`, con tests, y mezclada y desplegada ese día; pagos de prueba aprobados en el sandbox de Wompi, en local y en el VPS, con el webhook recibiendo eventos reales (ver abajo). Entrega 2 (tokenización y renovación automática, con cancelar y reanudar) construida el 2026-10-13 en la rama `fase-4-paso-5b-renovacion`, con los doce casos de §3.9 en verde y probada con tarjeta contra el sandbox (falta Nequi). Entrega 3 (cambiar el medio de pago, pasar de un modo al otro, borrado y exportación de la cuenta con pagos) construida el 2026-10-13 en la rama `fase-4-paso-5c-cuenta-y-cierre` y probada contra el sandbox. El job de renovaciones quedó programado en Dokploy ese día. El usuario desplegó la entrega 3, la probó en el VPS y dio el paso por cerrado. **Sigue con llaves de sandbox**: el paso a producción está en `DESPLIEGUE.md`. Las acciones del admin sobre suscripciones y pagos son del paso 6 |
| 6 | Admin dashboard completo por secciones | §4, §4.8, §4.9, §4.10 | **Cerrado el 2026-10-14.** Entrega 1 (suscripciones y pagos en el admin) construida el 2026-10-14 en la rama `fase-4-paso-6a-suscripciones-y-pagos` y mezclada ese día (PR #17). Entrega 2 (navegación lateral, resumen, `/admin/juegos` y `/admin/motor`, forzar el restablecimiento y reenviar la verificación) construida el 2026-10-14 en la rama `fase-4-paso-6b-navegacion-y-resumen` y mezclada ese día (PR #18). Entrega 3 (traslado de un precio nuevo a las suscripciones vigentes) construida el 2026-10-14 en la rama `fase-4-paso-6c-traslado-de-precio`, con tests (ver abajo), y mezclada ese día (PR #19). Con ella quedó construido todo el paso. El usuario desplegó la entrega 3 y la probó en el VPS el 2026-10-14 con un plan de prueba: una subida con su aviso, la cancelación del traslado y una bajada, con los avisos enviados por el job y correo real. Dio el paso por cerrado ese día |
| 7 | Generalización multijuego, con dados como fixture de test | §7, §7.7, §7.8, §7.9 | **Cerrado el 2026-10-14.** Entrega 1 (backend y admin: metadatos del juego, registro de módulos, `plan_games` y la regla n.º 7 de `has_access` con `403 game_not_in_plan`, juegos por plan en `/admin/planes`, campos nuevos en `/admin/juegos`, fixture de dados por la API) construida el 2026-10-14 en la rama `fase-4-paso-7a-multijuego-backend`, con tests, y mezclada ese día (PR #21). Entrega 2 (la mesa en `/juegos/[slug]/mesa/[sessionId]` con la redirección de la ruta vieja, `components/mesa/*`, el teclado desde `possible_outcomes` y la pista `display`, el menú de juegos, la página de cada juego, los juegos incluidos en `/planes` y el fixture de dados en Playwright) construida el 2026-10-14 en la rama `fase-4-paso-7b-mesa-y-menu`, con tests, y mezclada ese día (PR #22). Ese mismo día el usuario decidió salir solo con la ruleta y dejar los juegos futuros para código (§7.9; el alta de juegos del admin quedó oculta, PR #23). El usuario lo desplegó y lo probó en el VPS el 2026-10-14 y dio el paso por cerrado |
| 8 | Base para apuestas deportivas: solo estructura y preguntas respondidas | §8, §8.4 | **Documentado el 2026-10-15** (rama `fase-4-paso-8-deportivas`), sin código. Las siete preguntas de §8.3 respondidas en §8.4; la fuente de datos y el marco regulatorio quedan pendientes (§10 n.º 13 y 14) y bloquean construir y sacar deportes, no el lanzamiento de la ruleta. Los espacios de nombres quedan reservados solo en el documento. Ver abajo |
| 9 | Lanzamiento comercial | §9, párrafo final | **Pasó a la Fase 5, paso 5.6 (2026-10-23).** En curso desde el 2026-10-19 (rama `fase-4-paso-9-lanzamiento`). Lo único con código, el aviso por correo de una versión nueva de los documentos legales (§6.7), está construido y con tests. Lo demás es operativo (del usuario) o depende del abogado o del contador: ver "Paso 9: estado" abajo. Se cierra cuando esa lista esté completa |

### Paso 0: qué quedó hecho

Construido en la rama `fase-4-paso-0-stack` y mezclado a `main` (2026-10-06):

- Next.js 16.3.8 y React 19.3.0; `npm audit --omit=dev` sin vulnerabilidades. Next 16 retiró `next lint`: el script `lint` llama a ESLint.
- FastAPI 0.142.2, PyJWT 2.15.1 y python-multipart 0.0.32; `pip-audit` sin vulnerabilidades conocidas. No estaba en la lista original: lo exigió el `pip-audit` del CI.
- IP real del cliente tras el proxy (`--proxy-headers`, `FORWARDED_ALLOW_IPS`), con tests del rate limit de login.
- Tipos del cliente API generados (`npm run gen:types`); `lib/types/` reexporta. Los schemas heredan de `ApiModel`.
- CI en GitHub Actions: backend, frontend y punta a punta. Incluye `ruff` sobre todo el backend y `mypy` estricto sobre `app/engine/`.
- Playwright con el test de humo.
- `sentry-sdk` y `@sentry/nextjs` con el filtro de datos sensibles, apagados sin DSN.

La lista "Fase 0 hecha cuando" de `PLATAFORMA_COMPLETA.md` §13.5 quedó completa el 2026-10-07: GlitchTip está instalado en `errores.sebasanalisis.com`, y un error provocado en la API y otro en el frontend aparecieron cada uno en su proyecto, con su correo de alerta (prueba manual del usuario; el detalle de la instalación está en `DESPLIEGUE.md`).

El chequeo externo de disponibilidad que pedía §13.6 **no se hace** (decidido por el usuario el 2026-10-07). Se acepta que, si el VPS entero se cae, GlitchTip se cae con él y nadie recibe aviso.

Ya comprobado: CI en verde en `main` (commit `cf456bb`, 2026-10-06) y rate limit de login con dos IP detrás del proxy real de Dokploy, con `FORWARDED_ALLOW_IPS` puesto (prueba manual del usuario, 2026-10-06).

Quedó sin hacer, a propósito: las dos reglas nuevas de `react-hooks` que marcan `lib/session.tsx` y los formularios están como advertencia en `eslint.config.mjs`; y `npm audit` completo (con dependencias de desarrollo) sigue reportando avisos altos por la cadena de Tailwind 3, que solo se cierran migrando a Tailwind 4.

### Paso 2: qué quedó hecho

Construido el 2026-10-08 en la rama `fase-4-paso-2-legal`. El detalle y las decisiones de implementación están en `PLATAFORMA_COMPLETA.md` §6.7.

- Tablas `legal_documents` y `user_consents`, y `users.adult_confirmed_at` y `users.onboarding_completed_at`. Dos migraciones: el DDL, y aparte la que publica la versión 1 de los cuatro documentos.
- Los cuatro documentos (términos, datos, reembolsos, cookies) como **borradores**, marcados como tales en su primer párrafo y con lo que depende de un abogado señalado en el propio texto.
- `/admin/legal`: borrador en Markdown con vista previa; publicar lo congela.
- Páginas públicas `/legal/terminos`, `/legal/privacidad`, `/legal/reembolsos` y `/legal/cookies`, y pie con esos enlaces en todas las pantallas.
- Registro con tres casillas obligatorias; el servidor rechaza el registro sin ellas y guarda un consentimiento por documento con IP y navegador.
- **`core/access.py` nace en este paso** (adelantado del paso 3, confirmado por el usuario), solo con la regla de consentimiento: `RequireAccess` ya está en todos los routers de juego y responde `403 consent_required`. El paso 3 agrega las demás reglas en esa misma función.
- Onboarding scroll-to-accept la primera vez que se entra a la mesa.
- `GET /auth/me/export` y, en `/cuenta`, los documentos aceptados y la descarga de los datos.

Las cuentas que ya existían no reciben consentimientos por migración: se les piden, junto con la mayoría de edad, la próxima vez que entren a la mesa. Incluye a los administradores.

Comprobado: 628 tests de backend, entre ellos "registro sin consentimientos → rechazado", "versión nueva → re-aceptación" y el que recorre todos los routers de juego; 16 tests de Playwright, entre ellos registro con las casillas, página legal pública, onboarding y re-aceptación tras publicar desde `/admin/legal`.

Quedó para después, a propósito: la fila de `admin_audit_log` al publicar un documento (la tabla es del paso 3) y la sección de pagos de la exportación (paso 5).

### Paso 3: qué quedó hecho

Construido el 2026-10-08 en la rama `fase-4-paso-3-acceso`. El detalle está en `PLATAFORMA_COMPLETA.md` §2.5.

- `has_access` con todas las reglas de §2.2 menos la de juego incluido en el plan (paso 7): cuenta suspendida, consentimiento, administrador, acceso `full`, acceso `invited` con vencimiento, suscripción con el período vigente.
- `users.access_type` pasa a `none | invited | full`, con `access_expires_at` e `is_active`. Tres migraciones: DDL, backfill y retiro de `trial`. **Las cuentas `trial` pasaron a `invited` sin vencimiento.**
- `GET /auth/me` (y toda respuesta con la cuenta) trae `access: {granted, reason, until}`.
- `admin_audit_log`, escrito en la misma transacción que el cambio. Publicar un documento legal ya deja su fila.
- `/admin/usuarios` (adelantado del paso 6 por decisión del usuario): lista paginada con búsqueda y filtros, detalle de la cuenta, otorgar o retirar acceso y suspender o reactivar, todo con motivo. `/admin/auditoria` muestra la bitácora.
- Una cuenta sin acceso, con el acceso vencido o suspendida ve un aviso en lugar de la mesa. Era provisional: el paso 4 lo reemplazó por la página de planes.

**Efecto al desplegar:** toda cuenta nueva queda sin acceso hasta que un administrador le dé `invited` desde `/admin/usuarios`. Entre este paso y el 5 nadie entra por su cuenta (decisión del usuario).

Comprobado: 654 tests de backend, entre ellos los de §2.4 y el que recorre todos los routers de juego con una cuenta sin acceso; 18 tests de Playwright, entre ellos "cuenta sin acceso → no ve la mesa hasta que el administrador le da acceso" y "cuenta suspendida".

Ajustes hechos al probarlo el usuario (2026-10-08): el acceso manual no aplica a un administrador; un cambio que no cambia nada se rechaza; el seed no crea un segundo administrador y el único administrador activo no puede eliminar su cuenta; y el cambio de rol se adelantó del paso 6, porque sin él no había forma de nombrar otro administrador.

Quedó para después, a propósito: reenviar la verificación y forzar el restablecimiento desde el admin (paso 6); el filtro por estado de suscripción y la suscripción y los pagos en el detalle de la cuenta (paso 5); la navegación lateral del admin (paso 6).

### Paso 4: qué quedó hecho

Construido el 2026-10-09 en la rama `fase-4-paso-4-planes`. El detalle y las decisiones están en `PLATAFORMA_COMPLETA.md` §3.11.

- Tablas `plans`, `coupons`, `coupon_plans` y `coupon_redemptions`. Tres migraciones: el DDL, y aparte las dos que siembran los planes: **Acceso Mensual** (100.000 COP al mes) y **Acceso Bimestral** (150.000 COP cada dos meses).
- `backend/app/billing/pricing.py`, puro y con `mypy` estricto: `quote(plan, coupon, now)` con subtotal, descuento, total y moneda, o el motivo por el que el cupón no aplica. El porcentaje redondea hacia abajo.
- `GET /plans` (pública) y `POST /billing/quote` (con sesión). El cliente manda plan y código; un monto que mande se ignora. Límite de intentos en la cotización con código: 10 cada 15 minutos por cuenta y 30 por hora por IP.
- `/admin/planes` y `/admin/descuentos`: crear, editar, activar y desactivar, y ver las redenciones de un cupón. No hay borrado. Todo cambio pide motivo y deja fila en la bitácora.
- **Página `/planes`**, pública. La cuenta sin acceso o con el acceso vencido llega allí en lugar del aviso provisional del paso 3. Muestra un solo precio, `100.000 COP / mes`, y la nota de que el cobro es en pesos colombianos y el banco de quien paga con tarjeta de otro país convierte a su tasa. El botón "Suscribirme" está deshabilitado hasta el paso 5.
- No existe el cupón del 100 %: el porcentaje va de 1 a 99.

Comprobado: 810 tests de backend, entre ellos cada caso de cupón (vencido, agotado, de otro plan, ya usado por el usuario, de otra moneda, inactivo) y "un monto enviado por el cliente se ignora"; 24 tests de Playwright, entre ellos "cuenta sin acceso: ve /planes con el precio que se cobra". Las tres migraciones se subieron, se bajaron y se volvieron a subir sobre una base desechable, y `alembic check` no reporta diferencias con los modelos.

Quedó para después, a propósito: cobrar y redimir un cupón de verdad, el correo de aviso antes de cada cobro, el campo de cupón en la pantalla de pago, y `subscriptions.plan_id` como llave foránea (paso 5); `plan_games` (paso 7). La redacción del precio la revisa el abogado antes del lanzamiento.

### Paso 5, entrega 1: qué quedó hecho

Construido el 2026-10-13 en la rama `fase-4-paso-5a-alta-y-webhook`. El detalle y las decisiones están en `PLATAFORMA_COMPLETA.md` §3.12. **El paso 5 no está cerrado**: faltan las entregas 2 y 3.

- Interfaz `PaymentProvider` (`backend/app/payments/`), con la implementación de Wompi, una pasarela simulada para desarrollo y Playwright, y el estado "sin configurar" cuando no hay llaves.
- `subscriptions` ampliada (plan como llave foránea, precio y moneda congelados, cupón, períodos, `renewal_mode`), tabla `payments`, y `payment_events` con suscripción opcional y `payment_id`. Tres migraciones: DDL, datos y cierre. **Una cuenta no puede tener dos suscripciones `pending`, `active` o `past_due`**: lo impide un índice único de la base.
- `POST /billing/subscriptions`: abre el pago manual de un período y devuelve el enlace al Web Checkout de Wompi. Exige correo confirmado y documentos aceptados; el total sale de `billing/pricing.quote`.
- `POST /webhooks/wompi`: verifica la firma, guarda todo evento, reconsulta la transacción contra Wompi y solo con esa respuesta mueve la suscripción. `GET /billing/payments/:id` pasa por la misma función.
- El pago aprobado activa la suscripción, fija `current_period_end`, registra la redención del cupón y sube su contador. Correos de bienvenida y de recibo.
- `/planes` con el botón funcionando, `/planes/pagar` con cupón y total del servidor, y `/pago/:id`, que espera el resultado.
- Variables `WOMPI_*` en `.env.example` y en `DESPLIEGUE.md`. La API registra al arrancar contra qué ambiente de Wompi quedó, y no arranca con llaves incompletas o mezcladas.

**Efecto al desplegar:** ninguno para el usuario mientras no se pongan las llaves de Wompi; `/planes` sigue con el botón apagado. Las tres migraciones corren solas.

Comprobado: de los doce casos de §3.9, los ocho de esta entrega (firma inválida, evento duplicado, transacción declinada, suscripción vencida, reconsulta que contradice al evento, referencia desconocida, monto enviado por el cliente y cupón rechazado con motivo), más "cuenta sin correo confirmado no puede suscribirse" y "un pago aprobado registra una sola redención"; y en Playwright, "una cuenta sin acceso se suscribe con la pasarela simulada y entra a la mesa". Las migraciones se subieron, se bajaron y se volvieron a subir sobre una base desechable, con filas viejas puestas a mano.

**Prueba contra el sandbox (2026-10-13, en local, con las llaves que puso el usuario):** un pago de prueba aprobado de punta a punta. Wompi aceptó la firma de integridad, devolvió al cliente con el id de la transacción, y la reconsulta activó la suscripción y envió los correos. **Prueba en el VPS (2026-10-13, llaves de sandbox):** dos pagos aprobados por la interfaz; el webhook de Wompi llegó y respondió `200` las dos veces, la pantalla mostró "Pago aprobado" y llegaron los correos. **Falta:** un pago rechazado y un medio que no responde de inmediato (PSE o Nequi). Detalle en `DESPLIEGUE.md`, "Pagos con Wompi".

**Entrega corta (2026-10-13, rama `fase-4-paso-5a2-suscripcion-en-cuenta-y-admin`)**, adelantada de la entrega 3 por decisión del usuario; detalle en `PLATAFORMA_COMPLETA.md` §3.13. Todo de solo lectura: `/cuenta` muestra la suscripción y el historial de pagos; `/admin/usuarios` filtra por suscripción (vigente, vencida, pago sin completar, nunca abrió un pago) y muestra la suscripción y los pagos de cada cuenta; el formulario de acceso manual explica qué hace sobre una cuenta que paga; y `/planes` deja de ofrecer un pago que el servidor rechazaría.

Quedó para después, a propósito: tokenización, renovación automática, estados `past_due` y `expired`, avisos antes del cobro y el descuento de los cupones `repeating` en las renovaciones (entrega 2); cancelar, cambiar el medio de pago, `/cuenta`, el admin de suscripciones y pagos, eliminar la cuenta con pagos y la prueba en el sandbox (entrega 3).

### Paso 5, entrega 2: qué quedó hecho

Construido el 2026-10-13 en la rama `fase-4-paso-5b-renovacion`. El detalle y las decisiones están en `PLATAFORMA_COMPLETA.md` §3.14. **El paso 5 no está cerrado**: falta la entrega 3.

- **Renovación automática** con una tarjeta o un Nequi guardados. El cliente los escribe en la ventana de Wompi; a la aplicación solo llega un token, y solo se guardan la referencia de Wompi, la marca y los últimos cuatro dígitos.
- La pantalla de pago deja elegir entre **pago manual** y **renovación automática**, sin ninguno marcado.
- `backend/app/billing/schedule.py` (puro): intentos de cobro a 48 h, 24 h y 0 h antes del vencimiento, y avisos 7 días antes.
- `backend/scripts/run_renewals.py`: el job que avisa, cobra, reintenta y deja vencidas las suscripciones. Idempotente por un candado de Postgres y por una referencia por (suscripción, período, intento).
- Estados `past_due` (conserva el acceso hasta el fin del período) y `expired` (sin período de gracia).
- Correos: aviso antes de cada cobro, período por vencer en el pago manual, cobro fallido, suscripción vencida y renovación cancelada.
- El cupón `repeating` descuenta un período en cada renovación aprobada, también en el pago manual del período siguiente.
- **Cancelar y reanudar** la renovación desde `/cuenta` (adelantado de la entrega 3: no se enciende un cobro que el cliente no pueda detener).

**Al desplegar hay que programar el job** (`DESPLIEGUE.md`, "Job de renovaciones"). Sin él no se cobra ninguna renovación ni salen los avisos.

Comprobado: los doce casos de §3.9 en verde (los cuatro que faltaban: dos corridas sobre el mismo período, cancelación, precio congelado y tres intentos fallidos); renovación automática de punta a punta en Playwright con la pasarela simulada; la migración subida, bajada y vuelta a subir en una base desechable; y el script del job corrido allí, también con el candado tomado.

**Prueba contra el sandbox (2026-10-13, en local):** el usuario guardó la tarjeta de prueba en el widget de Wompi y el primer cobro quedó aprobado; el job, con el vencimiento adelantado en la base de la prueba, avisó, cobró a la tarjeta guardada y extendió el período; la tarjeta que Wompi rechaza no dio acceso. De ahí salieron dos cosas: la marca de la tarjeta viene en la transacción y no en la fuente de pago (corregido), y el widget solo tokeniza desde https o `localhost`. **Sin probar:** Nequi y tarjetas con 3D Secure. El detalle está al final de §3.14.

### Paso 5, entrega 3: qué quedó hecho

Construido el 2026-10-13 en la rama `fase-4-paso-5c-cuenta-y-cierre`. El detalle está en `PLATAFORMA_COMPLETA.md` §3.15.

- **Cambiar el medio de pago** de una renovación automática desde `/cuenta`. No cobra nada; si la suscripción tenía un cobro sin aprobar, lo reintenta de inmediato con el medio nuevo.
- **Pasar de un modo al otro** sobre la misma suscripción y sin perder el período: de pago manual a renovación automática (guardando un medio de pago, sin cobro), y de automática a pago manual (se borra la referencia del medio de pago).
- **Reanudar una renovación cancelada con otro medio de pago.**
- **Eliminar la cuenta con pagos**: la suscripción se borra (eso cancela la renovación), los pagos quedan sin cuenta, sus eventos se reducen a lo que explica el pago, y el uso de un cupón queda sin cuenta (`coupon_redemptions.user_id` pasó a `SET NULL`). Con un cobro en proceso no se elimina todavía.
- **Exportar los datos** trae la suscripción y los pagos.
- Correos: cambio del medio de pago y paso a pago manual.

Lo que el encargo del paso 5 listaba en la entrega 3 y ya había entrado antes: cancelar y reanudar y el correo de cancelación (entrega 2); la suscripción y los pagos en `/cuenta` y en el detalle del admin, y el filtro por suscripción (entrega corta).

Comprobado: los tests de `tests/api/test_subscription_changes.py`; tres recorridos nuevos en Playwright; la migración subida, bajada y vuelta a subir en una base desechable; y la prueba contra el sandbox que está al final de §3.15.

El usuario probó además en `/cuenta`, con la ventana de Wompi, las acciones nuevas con tarjeta y con Nequi, y un cobro a Nequi rechazado y otro aprobado (§3.15).

Mezclada y desplegada el 2026-10-13 (PR #14); el usuario la probó en el VPS y dio el paso 5 por cerrado ese día.

**Sin probar:** tarjetas con 3D Secure, y un cobro con llaves de producción. **Fuera del paso 5:** las acciones del admin sobre suscripciones y pagos (paso 6).

### Paso 9: estado (2026-10-19)

> Historia. Desde el 2026-10-23, lo que quedó sin hacer está en la lista del paso 5.6 (§5). Las filas que nombran a Wompi o a Siigo describen lo que se decidió entonces (Siigo volvió a ser el proveedor de la factura el 2026-11-05; lo vigente está en §5).

La lista "Antes del lanzamiento comercial" (`PLATAFORMA_COMPLETA.md` §9), con el estado comprobado en el repositorio y en los documentos. Los pasos a mano de cada punto operativo y su comprobación están en `DESPLIEGUE.md`, "Antes del lanzamiento comercial".

| Punto | Estado | Tipo |
|---|---|---|
| Flujo completo en el sandbox de Wompi | Hecho: paso 5 en local y en el VPS (2026-10-13); el formulario propio de tarjeta y Nequi en local y, **en el VPS el 2026-10-19** (PR #29 desplegado, llaves de sandbox), por el usuario: alta con la tarjeta `4242` aprobada y cambio a Nequi `3991111111` | Hecho |
| SPF, DKIM y DMARC | Hecho el 2026-10-07. **Comprobado otra vez el 2026-10-19** por el usuario: `correo.sebasanalisis.com` en *Verified* en Resend y `PASS` en los tres en Gmail. En Hotmail, donde el 2026-10-07 llegó a no deseado, el correo de verificación de una cuenta nueva llegó a la bandeja principal | Hecho |
| Cron de renovaciones en Dokploy | Hecho el 2026-10-13. **Comprobado el 2026-10-19**: la tarea corre y su log termina sin errores (`Pagos: Wompi, ambiente sandbox`, todo en cero). La línea `Avisos legales: ...` aparece cuando se despliegue este paso: comprobarla entonces | Hecho |
| Restaurar un respaldo en un entorno de prueba | Sin hacer, y sin evidencia de respaldos configurados. **Pendiente por decisión del usuario (2026-10-19)**: Cloudflare R2 pide vincular una tarjeta para activarse y por ahora no se puede. Salidas evaluadas: Backblaze B2 (10 GB gratis, compatible con S3; no se confirmó si pide tarjeta) y un script que baje cada día una copia (`pg_dump` por SSH) al PC del usuario, que sirve solo como medida temporal (depende de que el PC esté prendido y deja datos personales en ese equipo). **El 2026-10-20 el usuario decidió esperar a R2.** Comprobar en hPanel que el respaldo semanal incluido del VPS de Hostinger esté activo | Operativo (usuario) |
| Resend Pro y `EMAIL_DAILY_LIMIT` | Sin hacer | Operativo (usuario) |
| Monitor externo de disponibilidad (UptimeRobot), decidido el 2026-10-19 | **Configurado el 2026-10-19**: los monitores `API - health` (`https://api.sebasanalisis.com/health`) y `Web` (`https://sebasanalisis.com`) quedaron en verde. Prueba de caída hecha ese día por el usuario: con la API detenida en Dokploy llegaron los correos de *Down* y de *Up*. El usuario revisó los términos de UptimeRobot y admiten el plan gratuito para este uso | **Hecho** |
| Llaves de producción de Wompi | Sin hacer. Al final, con lo demás hecho y la respuesta de Wompi sobre PCI DSS | Operativo (usuario) |
| Aviso por correo de versiones nuevas de los documentos legales | **Construido** el 2026-10-19 (§6.7), con tests | Código |
| Facturación electrónica (§10 n.º 4) | **Decidida el 2026-10-20**: factura electrónica a consumidor final, sin nombre ni cédula, con Siigo por su API. Sin construir. Antes: IVA, cómo le llega la factura al cliente, la documentación oficial de la API de Siigo, y la cuenta de Siigo con la resolución de la DIAN | Código y operativo (usuario) |
| Textos legales revisados (§10 n.º 8), responsable del tratamiento (n.º 10), PCI DSS con el formulario propio (n.º 15), precio en pantalla e IVA, la frase de "apostar el mínimo" del formulario de mesa nueva | Sin respuesta | Abogado, contador o Wompi |

**Acabado del frontend** (agregado a la lista por el usuario el 2026-10-19). **Construido el 2026-10-20** en la rama `fase-4-paso-9-acabado-frontend` (PR #33, mezclado y desplegado ese día): **cerrado**. Salió de un inventario con Playwright: 31 rutas a 360 px y a 768 px, como visitante, con acceso, sin acceso y como administrador, más el envío de datos inválidos en cada formulario del cliente. Las decisiones del usuario ese día: los metadatos van en un `layout.tsx` de servidor por carpeta (las páginas no se tocan), la URL pública es una constante (`lib/site.ts`, sin variable en Dokploy), la carga se muestra con una silueta del contenido, y entran además los mensajes en español, las etiquetas de los campos, el encabezado en el celular y los textos sueltos. Tests en `e2e/acabado.spec.ts` y `tests/core/test_validation_errors.py`.

| Punto | Lo que se encontró | Lo que quedó | Tipo |
|---|---|---|---|
| Página 404 personalizada | La de Next, en inglés y con fondo blanco, también en `/legal/<slug>` inexistente | `app/not-found.tsx` con el estilo de la aplicación, dentro del layout (con el pie) y enlace a `/`. Un solo `app/error.tsx` para errores de pantalla, que reporta a GlitchTip; `global-error.tsx` queda para el layout y usa `retry()` (Next 16.3) | **Hecho** |
| Título meta por página | Uno global para las 31 rutas | Un `layout.tsx` de servidor por carpeta con la plantilla `"%s · Sebasanálisis"`; las privadas llevan además `noindex, nofollow`. El layout del admin pasó su navegación a `components/admin/AdminShell.tsx`. Un layout con carpetas adentro (admin, juegos, planes) repite la plantilla con `sectionTitle`: si pone su título como texto, las de adentro la pierden | **Hecho** |
| Descripción meta por página | La global era anterior al motor de recomendación, y salía también como subtítulo del encabezado | Global nueva, más las de ingreso, registro, planes y documentos legales. El subtítulo del encabezado cambió | **Hecho** |
| `robots.txt` | No existía | `app/robots.ts`: bloquea las rutas de `PRIVATE_PATHS` y apunta al sitemap | **Hecho** |
| `sitemap.xml` | No existía. No hay página de inicio pública: `/` redirige a `/login` | `app/sitemap.ts`: ingreso, registro, planes y los cuatro documentos legales. `/` no va, porque es una redirección | **Hecho** |
| Cortes para móvil | Ninguna ruta se desbordaba, salvo la mesa con "Gestión de banca" abierta (420 px a 360). El encabezado ocupaba unos 145 px en tres filas. El menú del admin y los últimos números del inicio se desplazaban sin dar señal | La cuadrícula de la mesa con `grid-cols-1`. Encabezado en dos filas en el celular. Desvanecido al borde del menú del admin y de los últimos números, y la sección abierta del admin se desplaza a la vista | **Hecho** |
| Estados de carga | 15 de 31 rutas quedaban en blanco mientras llegaban la sesión y los datos. `loading.tsx` no lo resuelve: la espera es del navegador, no del servidor | `components/PageSkeleton.tsx`: silueta con la forma de la pantalla (página, mesa o lista del admin) y `InlineSkeleton` para planes, pago y documentos legales | **Hecho** |
| Errores de formulario visibles | Los errores de validación de la API llegaban en inglés (un correo `a@b`, que el navegador acepta). Los campos con "?" de ayuda quedaban sin nombre accesible. En la mesa nueva el error salía lejos del campo, con el botón deshabilitado | `core/validation_errors.py` traduce los 422 y ya no devuelve lo que mandó el cliente. `Field` asocia la etiqueta con `htmlFor`. La mesa nueva marca el campo y dice junto al botón dónde mirar. Mensajes de la API con sus tildes ("Correo o contraseña incorrectos", "Sesión no encontrada") | **Hecho** |

Textos sueltos corregidos de paso: la mesa decía "European" (ahora "Europea") y la pantalla de pago decía "Pagas mes de acceso ahora" (ahora "un mes"). **Sin comprobar:** las pantallas de suscripciones y pagos del admin con datos reales (en la base de prueba estaban vacías), y los formularios del admin enviando datos inválidos (solo se leyó el código: usan `ErrorBox`).

**Seguridad** (agregado a la lista por el usuario el 2026-10-19). **Revisada y construida el 2026-10-20** en la rama `fase-4-paso-9-seguridad` (PR #34). **Desplegada y comprobada en producción ese mismo día por el usuario: cerrada.** Primero un inventario con evidencia: sondas contra la API y la base de prueba, el historial de git, `pip-audit` y `npm audit`, y `curl` a producción. Las sondas quedaron como tests permanentes: `tests/api/test_seguridad.py`, `tests/api/test_bot_check.py`, `tests/core/test_bot_check.py` y `e2e/seguridad.spec.ts`. Decisiones del usuario ese día: el aislamiento entre cuentas se cubre con tests (sin Row-Level Security); los tokens siguen en `localStorage`, protegidos por una CSP con nonce; protección contra bots con Cloudflare Turnstile.

| Punto | Evidencia | Estado | Tipo |
|---|---|---|---|
| Ocultar todo registro de llaves de API | Los 141 commits de todo el historial: solo valores de prueba y marcadores de `.env.example`. Los 19 logs del backend escriben ids, nunca llaves, tokens ni cuerpos (dos escriben el correo del destinatario cuando falla un envío: dato personal, no secreto). Los 422 ya no devuelven lo que mandó el cliente (PR #33) | **Hecho.** El 2026-10-20 el usuario revisó los logs de la API y de la tarea "Renovaciones" en Dokploy: no aparecen llaves, tokens ni contraseñas. El log de arranque solo dice el ambiente de Wompi y si la verificación contra bots está activa | Revisión (usuario) |
| Row-Level Security | No se agrega (decisión del usuario): el aislamiento lo hace el código, y lo garantizan los tests de acceso cruzado | **Decidido** | Decisión |
| Forzar autenticación | Test que recorre todas las rutas del OpenAPI sin sesión: todas responden 401, salvo una lista explícita de 12 públicas (`PUBLICAS`) | **Hecho** | Test |
| Restringir acceso a registros | Test: otra cuenta pide cada ruta de una mesa ajena (lectura y escritura, con cuerpos válidos) y recibe 404, y la mesa queda intacta. Test: una cuenta normal recibe 403 en las 38 rutas del admin. Pagos: `test_un_pago_ajeno_no_se_ve` | **Hecho** | Test |
| Bloquear manipulación de campos | Test: `role`, `access_type`, `email_verified`, `user_id`, `bankroll_current` y `status` enviados por el cliente se ignoran. Ninguna ruta del cliente acepta rol, acceso, dueño ni precio | **Hecho** | Test |
| Proteger cookies de sesión | No hay cookies de sesión. Los tokens siguen en `localStorage` (decisión del usuario, §10 n.º 12), protegidos por la CSP | **Decidido** | Decisión |
| Rate limiting | Los que había, más uno en `GET /billing/card-encryption-key`, que salía a Wompi en cada llamada (20 cada 15 minutos por cuenta). No hay un límite general por IP: una avalancha la frenaría el proxy, no la API | **Hecho** | Código y test |
| Protección contra bots | Cloudflare Turnstile en el registro, el ingreso y el olvido de contraseña (`core/bot_check.py`, `components/BotCheck.tsx`). La API valida el token contra Cloudflare y falla cerrado. Sin llaves queda apagado | **Hecho.** El 2026-10-20 el usuario creó el widget (modo *Managed*, hostname `sebasanalisis.com`, sin pre-clearance) y puso las dos llaves en la API: el log de arranque dice `Verificacion contra bots: Turnstile`. El widget aparece en ingreso, registro y olvido de contraseña, y los tres formularios funcionan | Código y operativo (usuario) |
| Parametrizar queries | Sin SQL armado como texto: todo por el ORM o con parámetros. La búsqueda de juegos del admin tomaba `%` y `_` como comodines; ahora los busca literales, como las demás | **Hecho** | Código y test |
| Validar inputs | Todo cuerpo pasa por Pydantic; los errores salen en español (PR #33) | **Hecho** | Revisión |
| Cabeceras de seguridad | Antes, ninguna. Ahora: CSP con nonce en el sitio (`proxy.ts`, `lib/csp.ts`; todas las páginas se generan al pedirlas); HSTS de un año sin subdominios, `nosniff`, `X-Frame-Options: DENY` y `Referrer-Policy` en el sitio y en la API; sin `X-Powered-By` ni `Server`. Tests de Playwright: CSP con nonce distinto por petición, ninguna violación en las pantallas clave ni en el formulario de tarjeta, un script inyectado no corre | **Hecho.** Comprobado en producción el 2026-10-20 por el usuario (`DESPLIEGUE.md`, paso 9): las cabeceras con `curl`, ningún error de CSP en la consola al recorrer las pantallas, y el cambio a tarjeta y a Nequi en el sandbox | Código y operativo (usuario) |
| Forzar HTTPS | `curl` a producción: `http://` responde 301 a `https://` en los dos dominios. HSTS agregado. `www.sebasanalisis.com` no resuelve (no hace falta) | **Hecho** | Revisión |
| Escanear dependencias | `pip-audit` y `npm audit --omit=dev`: sin vulnerabilidades. El `npm audit` completo: 9 (7 altas) en herramientas de desarrollo de la cadena de Tailwind 3. Escaneo semanal nuevo (`.github/workflows/auditoria-semanal.yml`, lunes 7:00 en Bogotá) | **Hecho** | CI |

**Revisión de diseño, móvil primero** (pedida por el usuario el 2026-10-20). **Construida el 2026-10-20** en la rama `fase-4-paso-9-diseno-y-correos`, sin desplegar. Salió de un inventario con Playwright: 41 pantallas a 360, 768 y 1280 px, como visitante, con acceso, sin acceso y como administrador, con la mesa en FUERTE, DÉBIL, SIN SEÑAL, banca agotada y cerrada. Lo que se encontró: a 360 px el teclado de la mesa empezaba a unos 1.500 px (dos pantallas por debajo de la recomendación); casi ningún control llegaba a 44 px ("Aposté esto" medía 30 de alto, las teclas 39 de ancho); tres encabezados distintos; Inter se cargaba pero el texto salía en la fuente del sistema; tarjetas dentro de tarjetas; en el admin, cinco filtros apilados antes del primer resultado. Decisiones del usuario ese día:

- **La mesa en el celular**: la recomendación compacta arriba y el teclado justo debajo; dos columnas desde 768 px. Cambia la jerarquía del mockup `ruleta.jpeg`, a propósito. El teclado es de seis columnas con los resultados que sobran en una fila a lo ancho (el 0; el 0 y el 00 en la americana), sin suponer la ruleta. Cada gestión es un botón de 48 px que anota "Aposté esto"; las que no aplican van en una línea con el motivo en un "?".
- **Tipografía**: Barlow para el texto y Barlow Condensed para títulos y cifras (una sola familia). Se quitó Inter.
- **Las etiquetas en mayúsculas se quedan** (SEÑAL FUERTE, SIN SEÑAL, HOY...).
- **Un solo encabezado** en toda la app: logo y nombre, y el menú de la cuenta (Mis mesas, Mi cuenta, Planes, Administración, Salir; cambiado el 2026-12-26, bloque N); sin sesión, "Entrar" y "Crear cuenta". Los datos de la mesa van en una franja propia de la mesa.
- Lo demás de la propuesta: controles de 44 px como mínimo; menos tarjetas (las secciones plegables son filas; el resumen al cerrar, la cuenta y los indicadores del admin, sin cajas); el inicio con las mesas cerradas de a cinco; el admin con selector de sección, filtros plegados y filas que se abren al tocarlas.

Tests en `e2e/diseno.spec.ts`. Las dos líneas de la tarjeta de recomendación, la CSP y `engine/` no cambiaron.

**Correos con fondo blanco** (2026-10-20). Diagnóstico: el usuario los veía en la app de Gmail en iPhone con el teléfono en modo oscuro. Esa app invierte todos los colores, también los de un correo que ya es oscuro, y no hay forma documentada de evitarlo salvo un truco que solo conserva texto blanco (Litmus, guía de modo oscuro; hteumeuleu.com; caniemail.com, leídos ese día). **Decisión del usuario: aceptar la versión clara que arma Gmail en iPhone en modo oscuro** y que se lea bien. Hecho en `base.html` y `_button.html`: los colores de la app (`#0a1120`, `#101a2e`, `#1e2a44`, `#dda520`), `bgcolor` además del `style` en cada fondo, las metas `color-scheme` y `supported-color-schemes`, y el enlace del botón escrito debajo. **Falta**: que el usuario reciba un correo de cada tipo y lo revise en los dos modos (`DESPLIEGUE.md`, "Correo").

**Correos que no salen** (2026-10-21, PR #37 y rama `fase-4-paso-9-aviso-vence`, sin desplegar). Salió de un `SMTPServerDisconnected` (timeout leyendo la respuesta de Resend) que llegó a GlitchTip el 2026-10-19 con un correo de verificación. Revisión: cada correo se intentaba una sola vez y, en el job de renovaciones, el aviso antes del cobro se anotaba como enviado **antes** de enviarlo, así que con el SMTP caído el cobro podía salir sin aviso. Arreglado: el aviso se anota solo si salió y sin él no se cobra (PR #37); si el período termina sin que haya salido, la suscripción vence en su fecha (decisión del usuario del mismo día); y `SmtpEmailSender` reintenta dos veces los fallos pasajeros (`PLATAFORMA_COMPLETA.md` §3.14 y §5.5). Sin decidir: los recibos y la bienvenida que fallan después de los reintentos siguen sin reenvío.

**Respaldos**: el usuario decidió el 2026-10-20 esperar a poder activar Cloudflare R2 (pide tarjeta) en lugar de las alternativas.

**Decisiones del usuario sobre el aviso legal (2026-10-19)**: solo a cuentas con una suscripción vigente, al publicar (sin antelación), y solo a correos confirmados.

**Infraestructura.** Decidido el 2026-10-19: primero los respaldos con su prueba de restauración (Cloudflare R2) y el monitor externo (UptimeRobot), configurados por el usuario con los pasos de `DESPLIEGUE.md`. Propuestas todavía sin decidir (no se cambió nada): Resend Pro (US$20 al mes); que el job de renovaciones avise a un monitor de GlitchTip en cada corrida; revisar la memoria del VPS (`free -h`, `docker stats`). Un solo proceso uvicorn alcanza para la carga esperada: pasar a varios exige mover a Postgres los límites de intentos y el tope de correo, que hoy viven en memoria.

### Decisiones tomadas para la Fase 4

- **Facturación electrónica (2026-10-20)**: hay obligación de facturar. Cada pago aprobado lleva una factura electrónica a consumidor final, sin el nombre ni la cédula del comprador, emitida con Siigo por su API. El recibo por correo sigue siendo una constancia de pago. Sin construir: antes hay que resolver el IVA, cómo le llega la factura al cliente y la cuenta de Siigo, y leer la documentación oficial de la API. Diseño propuesto, pendientes y la consulta sobre la exclusión de IVA por computación en la nube en `PLATAFORMA_COMPLETA.md` §3.17.
- **Tokenización con un formulario propio (2026-10-19), construida ese día en la rama `fase-4-tokenizacion-formulario-propio`** (detalle en `PLATAFORMA_COMPLETA.md` §3.16, "Cómo quedó construido"). Al construir, el endpoint de la llave de cifrado de Wompi resultó no admitir llamadas desde el navegador: el usuario decidió que esa llave la pida el backend (`GET /billing/card-encryption-key`); la tarjeta sigue yendo cifrada del navegador directo a Wompi. El JWE lo arma `jose` 6.2.12 (decisión del usuario). Tests de backend y de Playwright en verde. **Probado a mano contra el sandbox ese día**: alta con tarjeta en `/planes/pagar`, y en `/cuenta` el ciclo de mora completo (tarjeta que rechaza, Nequi que rechaza, Nequi que aprueba con el reintento inmediato); el usuario lo dio por bueno. Motivo de la decisión: en la ventana del widget de Wompi los medios de pago se ven deshabilitados aunque funcionan, no se puede corregir desde nuestra página, y abrirlo en modo tokenización por JavaScript no está documentado. La tarjeta pasa a un formulario nuestro que la manda cifrada directo a Wompi (`POST /v1/tokens/cards`), y Nequi se tokeniza por la API (`POST /v1/tokens/nequi`, esperando la aprobación en la app). La fuente de pago, el cobro y el job no cambian. Queda por preguntarle a Wompi qué exige PCI DSS con la tarjeta escrita en nuestra página. Detalle en `PLATAFORMA_COMPLETA.md` §3.16.
- **Ajustes de la mesa y del admin (2026-10-15)**, pedidos por el usuario tras la revisión de lanzamiento:
  - **11 números para la primera recomendación** (`MIN_SPINS_FOR_SIGNAL`, antes 10). El formulario de mesa nueva lo avisa: tomarlos del historial de la mesa y, si la mesa obliga a apostar para ver un giro, apostar solo el mínimo que acepte la casa. Detalle en `ARQUITECTURA_Y_ESTADISTICA.md` §2.10. A revisar con el abogado: la frase le pide al cliente apostar dinero real antes de usar la herramienta.
  - **"Apuestas de esta sesión" cuenta por giro**, con lo esperable por azar con esas mismas apuestas al lado (regla de §2): "Giros con ganancia 29 de 66 · 43.9 %" va junto a, por ejemplo, "Lo esperable por azar 45.1 %". Suma el resultado neto, el mejor momento y la peor caída, y el resumen al cerrar usa las mismas cifras. No se llama "efectividad": describe lo que pasó, no una capacidad del motor (`engine/session_stats.py`).
  - **Usuarios y Suscripciones siguen siendo dos secciones del admin**: una responde quién es la persona y la otra filtra por estado, plan y modo. Lo repetido eran las acciones: la ficha del usuario ya no las tiene y enlaza a `/admin/suscripciones?query=<correo>`, que abre con el detalle desplegado.
  - **Al llegar al límite de pérdida** (pregunta, sin cambio): la mesa deja de aceptar apuestas, pero se pueden seguir anotando números y deshacer el último. El límite no se sube con la sesión abierta; para volver a apostar hay que abrir otra mesa.
- **Un período se cobra con un solo precio (2026-10-15)**: los tres intentos del cobro automático de un período van con el precio que corre en el primero, el mismo que dice el aviso de 7 días; una subida que empieza a correr entre intentos queda para el período siguiente, y una bajada sí alcanza al reintento. `/cuenta`, el admin y el correo de la subida dicen desde qué cobro se paga el precio nuevo. Salió de una prueba en el VPS (bajada a 99.000 y vuelta a 100.000). Detalle en `PLATAFORMA_COMPLETA.md` §4.10.
- **Solo la ruleta, y juegos futuros escritos en código (2026-10-14)**: crear un juego desde cero en el admin resultó difícil de hacer bien. La configuración tiene que describir resultados equiprobables (la suma de dos dados no lo es, y Baccarat tampoco), y la martingala y los dos sectores están pensados para los pagos de la ruleta (1:1 y 2:1). El producto se lanza con la ruleta. Cada juego que venga tendrá su motor propio, como un módulo nuevo del registro de módulos. En `/admin/juegos` se ocultan "Nuevo juego" y "+ Variante" (interruptor `ALTA_DE_JUEGOS`) para poder volver a abrirlos en una versión futura; la API de alta se conserva. **La martingala se deja como está**: se sigue ofreciendo también sobre una docena o una columna (2:1), con el monto calculado con el pago real.
- **Logo (2026-10-13)**: el hexágono dorado que entregó el usuario reemplaza al círculo amarillo en el login, los encabezados, el icono de la pestaña y los correos. El original (`docs/design/logo-original.webp`) es dorado sobre negro, sin transparencia; `frontend/scripts/make-logo.mjs` le quita el fondo y genera los archivos. El texto del logo dice "Análisis Sebastián" y el producto se llama "Sebasanálisis": se usa solo el hexágono, con el nombre escrito al lado como antes. Los correos cargan el logo desde `<FRONTEND_BASE_URL>/logo-email.png`, así que el `Dockerfile` del frontend ahora copia `public`.
- **Paso 5, entrega 2 (2026-10-13)**: se pueden guardar tarjetas y Nequi; la tarjeta se escribe en el widget de Wompi; cancelar y reanudar entran en esta entrega; y en la pantalla de pago ningún modo entra marcado.

- **Wompi confirmó** que acepta esta categoría de negocio y tarjetas internacionales (lo informó el usuario el 2026-10-13). Las llaves de sandbox ya están en `backend/.env`.
- **El acceso manual sobre un suscriptor queda como está** (2026-10-13): Invitado o Completo pasan por encima de la suscripción y mientras duren no se le ofrece pagar; Sin acceso manual no le quita la mesa, para eso se suspende la cuenta. El formulario del admin lo explica.
- **Paso 5 (2026-10-13)**: el pago manual usa el Web Checkout de Wompi, con los medios que el comercio habilite en su panel; un pago hecho antes del vencimiento extiende desde el vencimiento; el modo de pago es `subscriptions.renewal_mode`; los dos planes se ofrecen en los dos modos; el aviso antes del cobro automático va 7 días antes; la nota de la tasa de cambio se repite en la pantalla de pago y en el recibo; al eliminar una cuenta se conservan sus pagos sin usuario; y en `/planes` un administrador o una cuenta con acceso manual no ve el botón de pago, mientras que un suscriptor ve su plan marcado como actual.

- Cobro con renovación automática y fuente de pago tokenizada en Wompi, **y además pago manual mes a mes** para quien no tokeniza (2026-10-08).
- El público es internacional. Los cupones se mantienen (2026-10-08).
- Wompi es la pasarela principal y el paso 5 se construye detrás de una interfaz de proveedor. Premium Pay se evaluó y no sirve como base del cobro; queda como posible canal manual para clientes internacionales sin tarjeta (2026-10-08). Detalle en `PLATAFORMA_COMPLETA.md` §3.10.
- Correo transaccional con Resend por SMTP. El correo de soporte y de contacto es `sebas.analisis.ia.com@gmail.com` (2026-10-07); no hay buzón en Hostinger.
- Monitoreo de errores con GlitchTip autohospedado en el VPS, en `errores.sebasanalisis.com` desde el 2026-10-07.
- Tests de frontend de punta a punta con Playwright.
- Tipos del cliente API generados con `openapi-typescript`.
- Dominio `sebasanalisis.com`, en Hostinger junto con el VPS. Desde el 2026-10-07 la aplicación corre en `sebasanalisis.com` y `api.sebasanalisis.com`, con HTTPS.
- Resend en el plan gratuito (100 correos al día) mientras se construye, con `EMAIL_DAILY_LIMIT=80`; se pasa al plan Pro antes del lanzamiento comercial.
- El VPS tiene 8 GB de RAM (confirmado el 2026-10-06): alcanza para GlitchTip junto a la aplicación.
- No hay página de Juego Responsable (2026-10-08).
- Las cuentas `trial` pasan a `invited` sin vencimiento y sin correo de aviso; el administrador les retira el acceso a mano cuando exista el pago (2026-10-08).
- El paso 3 se despliega sin esperar al pago: las cuentas nuevas entran solo con acceso manual (2026-10-08).
- La pantalla de una cuenta sin acceso no muestra correo de contacto: solo dice que no tiene acceso activo y que las suscripciones estarán disponibles pronto (2026-10-08).
- `/admin/usuarios` con búsqueda, filtros, paginación y detalle se adelanta del paso 6 al 3 (2026-10-08).
- El cambio de rol (nombrar o quitar administradores) también se adelanta al paso 3. Al quitar el rol, la cuenta conserva el acceso manual que tenía guardado (2026-10-08).
- **Se muestra un solo precio: 100.000 COP.** El precio de referencia de 30 USD decidido el 2026-10-08 se descartó; el plan no guarda un precio de presentación. Bajo el precio queda la nota de que el cobro es en pesos colombianos y el banco de quien paga con tarjeta de otro país convierte a su tasa (2026-10-09).
- **Dos planes**: mensual de 100.000 COP (`mensual`, **Acceso Mensual**) y de dos meses de 150.000 COP (`bimestral`, **Acceso Bimestral**). El de dos meses es un plan aparte, no un cupón. Los siembran migraciones (2026-10-09).
- **Aviso por correo antes de cada cobro automático**, con el monto y la fecha, que remite al apartado de suscripción del perfil para dudas o para gestionarla. Se construye en el paso 5; los días de anticipación están por definir (2026-10-09).
- No existe el cupón del 100 %: el porcentaje va de 1 a 99 y un cupón nunca deja el total en cero (2026-10-09).
- Mientras no exista el pago, `/planes` muestra el precio con el botón "Suscribirme" deshabilitado y sin campo de cupón (2026-10-09).
- Cotizar exige sesión; solo se cobra en COP; todo cambio de plan o cupón pide motivo; no hay borrado; el código de un cupón no se edita (2026-10-09).
- Las cuentas anteriores al paso 2 aceptan los documentos y declaran la mayoría de edad al volver a la mesa; no se les crean consentimientos por migración (2026-10-08).
- La versión 1 de los documentos legales se publica como borrador marcado; el texto del abogado entra como versión 2 y pide re-aceptación a todas las cuentas (2026-10-08).

### Pendiente del usuario (Fase 4, historia)

> Superada el 2026-10-23 por "Pendiente de terceros y del usuario (Fase 5)" (§5). Las filas de Wompi ya no aplican. Las de Siigo se reemplazan por las de §5: Siigo volvió el 2026-11-05.

La lista completa, con la propuesta por defecto de cada una, está en `PLATAFORMA_COMPLETA.md` §10. Las que bloquean un paso:

| Decisión | Bloquea |
|---|---|
| Textos legales revisados por abogado: los cuatro publicados son borradores y lo dicen (retracto de la Ley 1480, conformidad con la Ley 1581, limitación de responsabilidad, jurisdicción, plazos de conservación). Datos del responsable del tratamiento y prestador del servicio: nombre o razón social, identificación y domicilio figuran como `[PENDIENTE]` (decisión del usuario del 2026-10-08: todavía no se ponen) | Lanzamiento |
| Pasar Resend al plan Pro y subir `EMAIL_DAILY_LIMIT` (propuesta: 1500). Antes de publicar el texto del abogado: con el tope actual el aviso legal sale a 40 cuentas por día. Pasos en `DESPLIEGUE.md` | Lanzamiento |
| Configurar los respaldos de la base (Dokploy hacia un bucket privado de Cloudflare R2) y probar una restauración en una base aparte. Hoy no hay evidencia de respaldos. Pasos en `DESPLIEGUE.md` | Lanzamiento |
| Preguntarle a Wompi qué exige (PCI DSS) con la tarjeta escrita en un formulario de nuestra página (`PLATAFORMA_COMPLETA.md` §3.16 y §10 n.º 15) | Lanzamiento |
| Revisión del abogado del precio en pantalla (100.000 COP): si debe decir que incluye impuestos y si aplica IVA, y qué ley de consumo aplica a clientes de fuera de Colombia (`PLATAFORMA_COMPLETA.md` §3.11) | Lanzamiento |
| Pasar el VPS de las llaves de sandbox a las de producción antes de abrir al público (con las de sandbox, cualquier cuenta obtiene acceso con la tarjeta de prueba). Cuenta de comercio en Wompi: llaves de sandbox ya puestas en Dokploy y en `backend/.env`, y la URL de eventos en su panel (`DESPLIEGUE.md`, "Pagos con Wompi"). Qué medios de pago se habilitan en el panel de Wompi. Facturación electrónica: decidida el 2026-10-20 (consumidor final con Siigo), sin construir; falta la cuenta de Siigo con acceso a la API | Cierre del paso 5 (la entrega 1 se construyó sin llaves) |

### Paso 6, entrega 1: qué quedó hecho

Construido el 2026-10-14 en la rama `fase-4-paso-6a-suscripciones-y-pagos`. El detalle y las decisiones están en `PLATAFORMA_COMPLETA.md` §4.8. **El paso 6 no está cerrado.**

- `/admin/suscripciones`: lista paginada con filtros en el servidor (estado, plan, modo, correo), detalle con pagos y bitácora, y tres acciones con motivo: **extender** el período (sin cobrar; en la renovación automática se corren el cobro y su aviso), **cancelar al final del período** y **cancelar de inmediato** (el acceso cae en el acto, no se devuelve nada). Al cliente le llega un correo en las tres.
- `/admin/pagos`: todos los cobros con filtros, la cadena de eventos de Wompi de cada uno (también los de firma inválida), **reconsultar en Wompi** (la misma función del webhook) y **registrar un reembolso** hecho en el panel de Wompi.
- **Un pago aprobado que Wompi anula después pierde su período**: si era el último, el acceso cae en el acto. Si ya hay un período posterior pagado, no se toca nada y queda la nota para revisarlo a mano.
- Las acciones sobre la suscripción también desde el detalle de la cuenta en `/admin/usuarios`, que muestra además la bitácora de su suscripción y sus pagos.
- Una migración, solo DDL: `payments.reversed_at`, `payments.reversal_note` y la tabla `payment_refunds`.

Decisiones del usuario (2026-10-14): la anulación quita el acceso sola y el reembolso se registra a mano (cierra §10 n.º 7); cancelar de inmediato quita el acceso sin devolver; extender corre el cobro y el aviso; se avisa por correo en las tres acciones; el resumen de la entrega 2 compara el mes calendario en curso contra el mismo tramo del anterior, en hora de Bogotá; y **el traslado de un precio nuevo a las suscripciones vigentes se construye** (§10 n.º 5), en una entrega propia: aviso 30 días antes, a todas las vigentes del plan, con el cupón descontando sobre el precio nuevo.

Comprobado: 1108 tests de backend (54 nuevos en `tests/api/test_admin_payments.py`: cada acción con su fila y su motivo y rechazada sin motivo, su efecto sobre `has_access` y sobre el job de renovaciones, reconsultar un pago resuelto sin dar otro período, las anulaciones, los reembolsos, `403` para quien no es administrador); 37 tests de Playwright, entre ellos "el administrador encuentra una suscripción, la extiende con motivo y la ve en la bitácora"; la migración subida, bajada con filas puestas y vuelta a subir en una base desechable.

**Sin probar:** una anulación real en el sandbox de Wompi (se probó con el doble) y qué hace Wompi con un reembolso.

### Paso 6, entrega 2: qué quedó hecho

Construido el 2026-10-14 en la rama `fase-4-paso-6b-navegacion-y-resumen`. El detalle y las decisiones están en `PLATAFORMA_COMPLETA.md` §4.9. **El paso 6 no está cerrado**: falta la entrega del traslado de precio.

- **Navegación lateral** del admin con las secciones de §4.1 (una fila desplazable en el celular).
- **`/admin` es el Resumen**. Hoy: ingreso recurrente mensual y suscripciones por estado. Del mes en curso frente al mismo tramo del anterior: cobrado (neto de reembolsos), altas, cancelaciones con su tasa, cobros fallidos, registros y correos confirmados. Todo calculado en el servidor, en centavos y en hora de Bogotá. Sin gráficos.
- El CRUD de juegos pasó a **`/admin/juegos`** y el backtest a **`/admin/motor`**.
- **Forzar el restablecimiento de la contraseña** desde `/admin/usuarios`: cierra las sesiones, la contraseña anterior deja de servir y la cuenta recibe el enlace para elegir otra. Con motivo y fila en la bitácora.
- **Reenviar el correo de confirmación** desde `/admin/usuarios`, con fila en la bitácora.

Decisiones del usuario (2026-10-14): la contraseña anterior deja de servir al forzar el restablecimiento; reenviar la verificación no pide motivo pero deja fila; el recurrente cuenta las vigentes que siguen, de los dos modos; y se agrega lo cobrado en el mes, neto de reembolsos.

Comprobado: 22 tests nuevos de backend (10 sin base, de las ventanas del resumen, y 12 de API) y 4 de Playwright (navegación y resumen, una cuenta que no es administradora, forzar el restablecimiento y reenviar la verificación). Además se revisaron capturas del resumen en escritorio y a 390 px de ancho, sin desplazamiento horizontal.

### Paso 6, entrega 3: qué quedó hecho

Construido el 2026-10-14 en la rama `fase-4-paso-6c-traslado-de-precio`. El detalle y las decisiones están en `PLATAFORMA_COMPLETA.md` §4.10. Cierra §10 n.º 5.

- **Trasladar el precio actual de un plan a sus suscripciones vigentes**, desde `/admin/planes`, con motivo y fila en la bitácora. Alcanza a las activas y en mora de los dos modos de pago; no a las canceladas.
- **Una subida** se cobra 30 días después de que a cada cliente le llegó el aviso por correo. Si el correo no sale, el plazo no corre.
- **Una bajada** aplica ya, desde el próximo cobro, con un aviso informativo.
- **Un cupón que todavía descuenta** sigue descontando sobre el precio nuevo.
- **Se puede cancelar** mientras no se haya aplicado; quien ya recibió el aviso recibe otro que dice que el precio no cambia.
- El job de renovaciones envía los avisos (hasta 40 por corrida) y aplica cada precio nuevo cuando llega su fecha, antes de cobrar.
- `/cuenta` muestra el precio nuevo ya avisado y desde cuándo corre.
- Una migración, solo DDL: `price_changes` y `subscription_price_changes`.

Comprobado: 25 tests nuevos de backend (5 sin base y 20 de API) y uno de Playwright; la migración subida, bajada con filas y vuelta a subir en una base desechable; y el script del job corrido en otra.

**Al desplegar** no hay que programar nada nuevo: los avisos los envía el mismo job de renovaciones que ya corre cada hora.

**Probado en el VPS el 2026-10-14** por el usuario, con un plan de prueba: una subida con su aviso, la cancelación del traslado y una bajada. Los avisos los envió el job programado, con correo real. Con esto el paso 6 quedó cerrado.

### Paso 7, entrega 1: qué quedó hecho

Construido el 2026-10-14 en la rama `fase-4-paso-7a-multijuego-backend`. El detalle y las decisiones están en `PLATAFORMA_COMPLETA.md` §7.7. **El paso 7 no está cerrado**: falta la entrega 2 (la mesa en la ruta nueva y el menú de juegos).

- **Metadatos del juego**: `slug` (la ruleta es `ruleta`), `module`, `description`, `icon` (set fijo), `sort_order` y `status` (`active`, `hidden`, `coming_soon`), que reemplaza a `active`. Las variantes suman `description` y `sort_order`.
- **Registro de módulos** (`api/game_modules.py`): `discrete_outcome` con los routers de la mesa y su validador; `sports` reservado sin implementación. Crear un juego con un módulo sin implementar se rechaza.
- **Acceso por juego**: `has_access` recibe el juego y aplica la regla n.º 7. `RequireGameAccess` la aplica en todas las rutas de una mesa, y abrir una mesa también la pide: `403 game_not_in_plan`.
- **`plan_games`**: un plan sin juegos incluye todos. En `/admin/planes` se eligen con motivo y fila en la bitácora. Quitarle un juego a un plan con suscripciones vigentes se rechaza.
- **`/admin/juegos`**: lista paginada con filtros, alta con los metadatos (el juego nace oculto), cambio de estado con motivo y fila en la bitácora, y la pista de presentación del teclado (`display`) en el formulario de variantes.
- **Fixture de dados** (un dado de seis caras) de punta a punta por la API, sin tocar `engine/`.
- Cinco migraciones: DDL, backfill, DDL de cierre (retira `games.active`), `plan_games` y el backfill de `display` en las variantes de ruleta.

Decisiones del usuario (2026-10-14): un juego activo pasa a `active` y uno inactivo a `hidden`; la ruleta lleva el slug `ruleta` y la URL en español, y el slug no se edita; `coming_soon` se ve sin abrir mesa; `hidden` solo lo ve y lo prueba un administrador; las mesas abiertas siguen funcionando aunque su juego se oculte; cambiar el estado pide motivo y deja fila; el ícono es de un set fijo, sin subida de archivos; las sesiones abiertas no se tocan y `/games/roulette/:id` redirige a `/juegos/ruleta/mesa/:id` (entrega 2); un plan sin juegos incluye todos, y el acceso manual y el administrador ven todos; quitar un juego a un plan con vigentes se rechaza; `/planes` nombra los juegos solo de un plan con lista (entrega 2); el dashboard sigue siendo el inicio y su sección de mesa nueva pasa a ser el menú (entrega 2).

Comprobado: 28 tests nuevos de backend en `tests/api/test_multijuego.py`, entre ellos el que recorre todas las rutas de una mesa con un juego fuera del plan; la suite completa del backend; dos tests nuevos de Playwright (`e2e/admin-games.spec.ts`) y el recorrido del admin con Juegos y Motor; las cinco migraciones subidas, bajadas con filas y vueltas a subir en una base desechable, con `alembic check` sin diferencias.

### Paso 7, entrega 2: qué quedó hecho

Construido el 2026-10-14 en la rama `fase-4-paso-7b-mesa-y-menu`. El detalle está en `PLATAFORMA_COMPLETA.md` §7.8. Con ella está construido todo el paso 7.

- **La mesa vive en `/juegos/<slug>/mesa/<id>`**: la ruleta en `/juegos/ruleta/mesa/<id>`. `/games/roulette/<id>` redirige ahí, así que los enlaces guardados siguen sirviendo. La pantalla la elige el registro de módulos del frontend (`lib/game-modules.ts`).
- **`components/mesa/*`** reemplaza a `components/roulette/*`. El teclado sale de `possible_outcomes`, con el tono y las columnas de la pista `display`: ya no se supone la categoría `color` de la ruleta.
- **El inicio tiene el menú de juegos** ("Elige un juego"). Muestra "Próximamente" y "Disponible en otro plan", y cada juego tiene su página (`/juegos/<slug>`) con sus variantes y el formulario de mesa nueva.
- **Pantalla de `game_not_in_plan`** en la mesa y en la página del juego, con "Ver planes".
- **`/planes`** dice qué juegos incluye un plan que tiene lista.
- Una migración de datos: la descripción de la ruleta y de sus variantes, y su orden, donde estaban vacíos (en el VPS el seed no vuelve a correr).

Comprobado: la suite completa del backend (con un test nuevo); cuatro tests nuevos de Playwright (`e2e/multijuego.spec.ts`), entre ellos el fixture de dados de punta a punta y la redirección de la ruta vieja; los Playwright de la mesa en la ruta nueva; la migración en una base desechable; y capturas en escritorio y a 390 px.

**Probado en el VPS el 2026-10-14** por el usuario, con el alta de juegos ya oculta (PR #23): el menú de juegos, una mesa nueva en la ruta `/juegos/ruleta/mesa/<id>`, la redirección de un enlace viejo, una mesa abierta antes del despliegue, `/admin/juegos` y los juegos incluidos de los planes. Con esto el paso 7 quedó cerrado. Lo que en el VPS no se puede probar porque solo existe la ruleta (un juego fuera del plan, "Próximamente", el dado) lo cubren los tests de backend y de Playwright.

Decisiones del usuario (2026-10-14): se quita el aviso fijo "La ruleta no tiene memoria…", que `CLAUDE.md` ya daba por retirado, del dashboard, del pie del login y del registro, y de la descripción de la página; y se corrige el ejemplo de dos dados de la skill `categories-json-validator` (las sumas no son equiprobables).


### Paso 8: qué quedó hecho

Documentado el 2026-10-15 en la rama `fase-4-paso-8-deportivas`, sin código. El detalle está en `PLATAFORMA_COMPLETA.md` §8.4.

- **Fuente de datos**: pendiente (§10 n.º 13). No se elige proveedor hasta que se vaya a construir; el requisito es la licencia de uso comercial confirmada por escrito.
- **Alcance inicial**: fútbol, resultado final (local, empate o visitante) y pocas ligas, que se eligen junto con el proveedor.
- **Ingreso**: calendario y resultados automáticos desde el proveedor; la cuota la escribe el usuario. Sin IA.
- **Recomendación y medición**: la probabilidad implícita en la cuota, sin margen, contra una estimación estadística propia; backtest fuera de muestra contra la cuota de cierre. **Deportes sale solo si el backtest supera al mercado.**
- **Lenguaje**: términos de deportes agregados a la tabla de §0 de `ARQUITECTURA_Y_ESTADISTICA.md`. **"Pronóstico" se permite en deportes**, con el alcance de §8.4: no en la ruleta, nunca con palabras de certeza, y los nombres en código no cambian.
- **Marco regulatorio**: pendiente del abogado (§10 n.º 14); deportes no sale sin concepto escrito.
- **Gestión de banca**: apuesta fija y proporcional; sin martingala, sin dos sectores y sin Kelly. (Desde el 2026-12-26 no se sugiere ningún monto.)

No se crearon `backend/app/engine/sports/`, `/sports` ni `/deportes` (decisión del usuario): el módulo ya está reservado en el enum de `games.module`, en los dos registros de módulos y en el admin.

Comprobado: solo cambiaron documentos y la skill de terminología, así que no hacía falta correr la suite.

---

## 7. Fuera de alcance

No se construye hasta que el usuario lo pida explícitamente:

- **Señales avanzadas del motor**: transición condicional, k-gramas, ciclo, señales de pleno, fusión multi-señal (`ARQUITECTURA_Y_ESTADISTICA.md` §2.9). Entran una por una.
- **Builder visual de categorías** en el admin. Se usa formulario estructurado.
- **Juego de dados como producto.** En la Fase 4 entra solo como fixture de test de genericidad.
- ~~**Apuestas deportivas.**~~ Entraron como **Fase 6** el 2026-11-24 (§5, "Fase 6"), por etapas: primero el backtest. La pantalla espera al backtest, al proveedor de datos y al concepto del abogado (`PLATAFORMA_COMPLETA.md` §10 n.º 13 y 14).
- **Cambio de plan en caliente** (mensual ↔ anual) y reembolsos por API.
- **Exportar CSV**, migración de datos locales, notificaciones.
- **Cualquier IA, OCR o lectura de imágenes.** Descartado, no pospuesto.
