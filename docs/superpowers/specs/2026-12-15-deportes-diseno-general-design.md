# Diseño general de deportes: inicio, íconos, menú y estadísticas

Fecha: 2026-12-15. Aprobado por el usuario en la conversación ese mismo día.
Tamaño: cambio pequeño, solo frontend.

## Por qué

Deportes sale el 15 de enero de 2027, pero el inicio está pensado solo para la
ruleta: la mesa abierta, las mesas cerradas y un aviso que solo vale para la
ruleta. Deportes es una tarjeta más. Además, los íconos de la ruleta y de
deportes casi no se distinguen, el menú de `/deportes` es plano (cinco
tarjetas de texto iguales) y "Mis estadísticas" muestra demasiadas cifras a la
vez para un cliente.

## Objetivos

1. **Inicio**: arriba va lo último que usaste. Puede ser la mesa abierta, como
   hoy, o un resumen de tus apuestas deportivas si fueron lo más reciente.
   Debajo, "Elige un juego". Después van dos secciones: "Mesas de ruleta
   cerradas" y "Tus apuestas deportivas" (pendientes, saldo y resultado de los
   últimos 7 días). Cada sección sale solo si tiene algo. El aviso de que un
   resultado pasado no dice nada del siguiente giro va solo en la de la ruleta.
2. **Íconos**: la ruleta se queda como está. Deportes deja de ser un círculo y
   pasa a ser una cancha vista desde arriba (rectángulo, línea central y
   círculo central).
3. **Menú de `/deportes`**: las tres modalidades van arriba como tarjetas
   grandes con su ícono y una línea de texto. Debajo, más pequeñas, van Gestión
   de capital y Mis estadísticas, cada una con un dato a la vista (el saldo y
   el número de apuestas pendientes).
4. **Estadísticas**: arriba, solo tres cifras: resultado neto, rendimiento
   sobre lo apostado, y ganadas junto a las esperables por las cuotas. Debajo,
   un gráfico de línea del saldo. El detalle por mercado va en una tabla
   compacta y plegada. El historial lleva un filtro por estado y "ver más".

## No objetivos

- Ningún cambio de backend, de schema ni de endpoint: todo sale de
  `GET /sports/stats`, `GET /sports/bets` y `GET /sports/bankroll`, que ya
  existen. Si hiciera falta un endpoint nuevo, se para y se pregunta.
- Las apuestas combinadas: son un proyecto aparte, con su propio diseño.
- Ningún cambio en las pantallas de la ruleta fuera del inicio.

## Antiobjetivos

- Que un cliente vea datos de deportes mientras el juego está "Próximamente".
  El inicio solo pide datos de deportes si la tarjeta de deportes es jugable
  para esa cuenta (activo con acceso, o administrador). Si no, el servidor
  respondería 403 y la sección no debe salir ni romper la página.
- Separar las ganadas de las esperables por las cuotas: van siempre juntas,
  como los giros con ganancia de la ruleta.
- Un lenguaje que suene a predicción, o palabras como "picks" o "fijas"
  (skill `terminologia-no-predictiva`).
- Agregar una librería de gráficos: el gráfico del saldo es un SVG propio.

## Enfoques considerados

- **A (elegido): reorganizar con los datos que ya hay**, solo en el frontend.
  El resumen de deportes del inicio y los datos del menú salen de los
  endpoints actuales.
- B: un endpoint de "resumen del inicio" que junte mesa y apuestas. Así se
  piden menos datos, pero cambia la API (gen:types, tests de seguridad) para
  algo que el frontend ya puede armar.
- C: una librería de gráficos (Recharts). Da más funciones, pero es una
  dependencia nueva para un solo gráfico de línea, y la CSP también se
  revisaría.

## Decisiones del cómo

- "Lo último que usaste": se compara el último número registrado en la mesa
  abierta más reciente (`created_at` de su último giro, o `started_at` si no
  tiene números) con la apuesta deportiva más reciente (`created_at`). Gana la
  más reciente. Sin mesa abierta, arriba van las apuestas deportivas si las
  hay. (Antes se comparaba la hora de apertura de la mesa; el usuario pidió el
  cambio el 2026-12-15, después de la revisión final.)
- El resultado de los últimos 7 días suma `profit_cents` de las apuestas
  reales liquidadas en ese lapso. Las simuladas no entran en el inicio.
- El gráfico del saldo sigue la skill `dataviz`: línea con los puntos de
  `evolution`, eje del dinero y el capital inicial como referencia. Si hay
  menos de dos puntos, no hay gráfico.
- Los tests de Playwright y los `data-testid` que hoy leen estas pantallas
  (`total-apuestas`, `historial`, `juego-<slug>`) se conservan.

## Lo que queda a quien lo construya

- Los íconos de las cinco opciones del menú (mismo trazo que `GameIcon`).
- Los textos cortos de cada tarjeta, revisados con la skill de terminología.
- El orden exacto de las columnas de la tabla por mercado.
