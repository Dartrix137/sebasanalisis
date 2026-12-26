# Apuestas combinadas en deportes: registrarlas y analizarlas

Fecha: 2026-12-15. Decidido con el usuario en la conversación ese mismo día.
Tamaño: proyecto mediano (base de datos, API, liquidación, una pantalla y
estadísticas).

## Por qué

Es idea del usuario. Los clientes ya apuestan combinadas en su casa de
apuestas. Hoy no pueden anotarlas aquí, así que no cuentan en su capital ni
en sus estadísticas, y tampoco pueden revisar si la combinada paga más que la
estimación del sistema. El producto **no recomienda combinadas**: solo deja
analizar y registrar las que arma el usuario (niveles 1 y 2 de la conversación;
el nivel 3, recomendar, se descartó).

## Objetivos

1. **Analizar una combinada** en "Analizar mi apuesta": el usuario arma de 2 a
   6 selecciones, cada una de un partido distinto, con la cuota de su casa, y
   el sistema dice "Apostar" o "No apostar".
2. **Registrarla**, real o simulada, desde el resultado del análisis. Cuenta
   en el capital, se liquida sola y sale en "Mis estadísticas" y en el
   historial.

## No objetivos

- Recomendar combinadas, en cualquier modo.
- Armar la combinada desde "Analizar un partido" o desde "Recomendaciones del
  día" (un botón "Añadir a la combinada"): se pensó y quedó para después de la
  entrega del 15 de enero.
- Selecciones de un mismo partido ("bet builder"): sus resultados van
  ligados y la cuenta por multiplicación no vale.
- Selecciones de partidos ya empezados (en vivo): el sistema solo estima goles
  en vivo.
- Corregir una selección suelta: se corrige la combinada entera.
- Cambiar las apuestas sencillas: su tabla, su registro y su liquidación
  quedan como están.

## Antiobjetivos

- Presentar una combinada como más segura, más rentable o "validada". Está
  prohibido "combinada segura" y "parley seguro" (§0 del documento de
  arquitectura); la pantalla dice que **el margen de la casa también se
  multiplica**.
- Que una selección que no pasa sola quede escondida detrás de las demás: el
  veredicto nunca compensa una selección mala con otras buenas.
- Inventar un umbral o un tope de cuota para la combinada entera: no hay datos
  para medirlos.
- Que el monto de una combinada cuente dos veces en lo que está en juego, o que
  una combinada ya perdida siga ocupando capital.

## Reglas (decididas por el usuario)

### El veredicto: opción A

> **Reemplazado el 2026-12-24**: la combinada se evalúa como conjunto y la cuota máxima ya no aplica aquí
> (`backend/app/engine/sports/parlay.py`; §2.11 de `ARQUITECTURA_Y_ESTADISTICA.md`).

Cada selección se evalúa como una apuesta sencilla de "Analizar mi apuesta",
con su umbral y su cuota máxima (2,50 por defecto, la del mercado y la liga).
La combinada dice **"Apostar"** solo si **todas** pasan. Si una no pasa, dice
**"No apostar"** y nombra cuál y por qué ("la cuota pasa de la máxima",
"no llega a su umbral", "información insuficiente", etc., los mismos motivos de
la sencilla). La cuota total puede pasar de 2,50: el tope es por selección.

### Lo que muestra el análisis

- Cada selección con su estimación, la probabilidad de su cuota (la pareja
  viaja junta, como en la sencilla), su `edge`, su banda y su veredicto.
- La combinada: la cuota total (el producto de las cuotas), la estimación de
  la combinada, la probabilidad de la cuota total, y cuánto paga de más:

      edge_combinada = Π (1 + edge_i) − 1

  Es exacto con partidos distintos (resultados independientes) y con
  devolución por selección: el pago esperado de la selección i por unidad es
  `p_i · o_i + p_void_i = 1 + edge_i`, y el de la combinada es el producto.
  La estimación de la combinada (que gane, sin contar devoluciones) es
  `Π p_i`, y la probabilidad de la cuota total es `Π q_i`, con `q_i` la de
  cada selección en la misma base que la sencilla.
- Si alguna selección no tiene estimación ("información insuficiente"), la
  combinada no lleva números de conjunto: nunca un número inventado.
- Sin banda para la combinada: las bandas miden el `edge` de una sola apuesta
  y no están pensadas para un producto. Se muestra la banda de cada selección.
- Una línea fija: "Una combinada multiplica también el margen de la casa: la
  cuota total sube, y la probabilidad de acertarla baja." Y la línea fija de
  deportes que ya lleva la tarjeta de la sencilla.

### Selecciones

- De 2 a 6, cada una de un partido distinto (se rechaza un partido repetido).
- Solo partidos que no han empezado al analizar.
- Cualquier mercado que admite hoy "Analizar mi apuesta", incluidos los de
  jugador de la NBA, con las mismas validaciones.
- La cuota la escribe el usuario por selección. La cuota total es su producto,
  redondeada a tres decimales.
- **Errores que rechazan el análisis entero**, con el número de la selección
  y el mismo código y mensaje de la sencilla: un partido repetido, un partido
  que ya empezó, un mercado apagado (`market_unavailable`), una opción que el
  motor no puede evaluar (`not_evaluable`), o un jugador que no es del partido.
  No se guarda nada, y la pantalla marca la selección. **Solo "información
  insuficiente" es un motivo de "No apostar"** para una selección, como en la
  sencilla, donde viene dentro de la evaluación. Así, toda selección analizada
  tiene su fila en `sports_recommendations`. *(Decisión del diseño, tras la
  revisión.)*

### Registro

- Solo desde el resultado de un análisis de combinada: se registra
  exactamente lo analizado (las mismas selecciones y cuotas). Un mismo
  análisis se puede registrar más de una vez, como pasa hoy con una sencilla y
  su `recommendation_id`. Para cambiar una
  cuota, se analiza de nuevo. No hay aviso de "la cuota cambió" como en la
  sencilla: las cuotas son las del usuario.
- Se puede registrar aunque el veredicto sea "No apostar": la decisión es del
  usuario, igual que en la sencilla.
- Real o simulada, nunca mezcladas, con las mismas reglas que la sencilla: una
  real se anota aunque algún partido ya haya empezado (se hizo antes en la
  casa); una simulada, solo si ninguno empezó.
- Con el capital configurado y dentro de sus límites. El monto cuenta **una
  vez** en lo que está en juego, y los límites de pérdida y de exposición se
  aplican igual que a una sencilla. El monto por defecto es el de la gestión de
  capital (fija o proporcional).

### Liquidación

- Cada selección se liquida con las mismas reglas que una sencilla de su
  mercado (`engine/sports/settlement.settle`), incluidas la devolución por
  partido aplazado, cancelado o sin terminar a los 7 días, y las de los
  mercados de jugador.
- **Una selección perdida pierde la combinada de inmediato**, aunque falten
  partidos: el monto deja de estar en juego. Las selecciones que faltan se
  siguen liquidando para mostrarlas en el historial, pero ya no cambian la
  combinada.
- **Una selección devuelta sale de la combinada**: la cuota se recalcula
  dividiendo la cuota total registrada entre las cuotas de las selecciones
  devueltas (sin corrección, es el producto de las no devueltas), y se
  redondea a tres decimales (`ROUND_HALF_UP`, la precisión de las cuotas en la
  base) **antes** de calcular la ganancia, como la cuota que muestra la casa.
  *(Decisión del diseño, tras la revisión.)*
- Todas ganadas o devueltas, con al menos una ganada: **ganada**, con la cuota
  recalculada. Todas devueltas: **devuelta**.
- Ganancia neta: ganada `stake · (cuota recalculada − 1)`, perdida `−stake`,
  devuelta `0`, en centavos, con el mismo redondeo de `profit_cents`.
- Lo ya liquidado no se vuelve a tocar, con el mismo candado y el mismo
  `FOR UPDATE SKIP LOCKED` de la liquidación de hoy.

### Corrección

- Se corrige la combinada entera, con motivo y una bitácora de correcciones
  con la misma forma que la de la sencilla (su propia tabla, porque la de hoy
  apunta a `sports_bets`): resultado, monto o cuota total.
- **Una corrección del resultado manda** sobre lo que digan las selecciones:
  desde ahí la liquidación automática ya no cambia esa combinada. La ganancia
  de un "ganada" corregido usa la cuota vigente, es decir, la total dividida
  entre las cuotas de las selecciones que ya estén devueltas.
- **Una corrección de la cuota total** reemplaza la cuota registrada. Si
  después se devuelve una selección, se divide esa cuota corregida entre la
  cuota de la selección devuelta, como hace la casa. *(Decisión del diseño,
  tras la revisión.)*

### Estadísticas e historial

- La combinada entra al cálculo del capital y de las estadísticas como una
  apuesta más (`engine/sports/bankroll.BetRecord`), con la cuota total (la
  recalculada, si se liquidó) y deporte y mercado propios: deporte
  `"parlay"` y mercado `"parlay"`, que la pantalla muestra como **"Combinadas"**
  en su propia fila de "Por deporte y mercado".
- Las ganadas van con las esperables por la cuota total (`1/cuota`), como
  toda apuesta.
- El historial muestra las sencillas y las combinadas juntas, de la más
  reciente a la más vieja. La combinada lleva su cuota total, su monto, su
  resultado y, desplegadas, sus selecciones, cada una con su resultado.
- El inicio, el menú de deportes y el filtro del historial cuentan las
  combinadas igual que las sencillas (pendientes, saldo, últimos 7 días).

## Enfoques considerados

- **A (elegido): tablas nuevas solo para combinadas.** Las sencillas no se
  tocan. *(La separación entre análisis y combinada registrada es decisión del
  diseño, tras la revisión.)*
  - `sports_parlay_analyses`: el análisis guardado (cuenta, fecha, veredicto y
    cifras de conjunto). Sus selecciones son las filas de
    `sports_recommendations` (`mode='user_bet'`) que guardó cada una, enlazadas
    en orden por una tabla `sports_parlay_analysis_legs` (análisis, posición,
    recomendación).
  - `sports_parlays`: la combinada registrada (cuenta, análisis del que sale,
    monto, cuota total, moneda, real o simulada, resultado, ganancia, fechas,
    corrección).
  - `sports_parlay_legs`: las selecciones de la combinada registrada, copiadas
    del análisis (partido, mercado, periodo, set, línea, opción, jugador,
    cuota, la recomendación de la que salen) y con su propio resultado.
  - `sports_parlay_corrections`: la bitácora de correcciones de la combinada.
  - Un análisis sin registrar no es una combinada: el capital, el historial y
    las estadísticas leen solo `sports_parlays`.
  - La cuota total admite el producto de seis cuotas: más precisión entera que
    la `Numeric(8,3)` de la sencilla. El capital y las
  estadísticas reciben la combinada como un `BetRecord` más.
- B: convertir toda apuesta en una apuesta con selecciones (la sencilla, una
  combinada de una). Es más ordenado a largo plazo, pero mueve todas las
  apuestas existentes y reescribe registro, liquidación, correcciones, el
  enlace con la recomendación y los mercados de jugador, a un mes de la
  entrega. Descartado.
- C: cada selección como una apuesta sencilla agrupada por un número de
  combinada. El monto es uno solo; repartirlo rompe capital y estadísticas.
  Descartado.

## El cómo que queda decidido

- **Motor puro** (`engine/sports/`, mypy estricto, con tests primero): la
  cuenta de la combinada (`edge`, estimación, probabilidad de la cuota total,
  veredicto a partir de las evaluaciones de las selecciones) y su liquidación
  (de los resultados de las selecciones al resultado, la cuota recalculada y la
  ganancia). Sin DB ni red.
- **Evaluación de cada selección**: se reutiliza la evaluación de "Analizar mi
  apuesta" de antes del partido (`_user_evaluation` en `api/v1/sports.py`),
  sin copiarla. Cada selección guarda su fila en `sports_recommendations` con
  `mode='user_bet'`, como hoy una sencilla analizada, así entra en el
  desempeño de lo analizado por los usuarios.
- **API**: un endpoint para analizar la combinada, que guarda el análisis y
  devuelve su id; uno para registrarla a partir de ese id, con monto y real o
  simulada; y la corrección. El historial y las estadísticas existentes
  (`GET /sports/bets`, `GET /sports/stats`) suman las combinadas. Cambian
  schemas y endpoints: `npm run gen:types` en el mismo commit, y cada ruta
  nueva con su caso de acceso cruzado en `tests/api/test_seguridad.py`.
- **Acceso**: las rutas nuevas siguen la regla de deportes "Próximamente":
  solo el administrador mientras el juego no esté activo, como el resto de
  `/sports`.
- **Liquidación**: la corre el mismo job, después de las sencillas, sobre las
  selecciones pendientes de los partidos cerrados, y cierra las combinadas que
  ya se pueden decidir.
- **Migraciones**: una de DDL para las tablas nuevas, probada en la base
  desechable (`upgrade`, `check`, `downgrade -1`, `upgrade`). Sin backfill.
- **Pantalla**: en `/deportes/mi-apuesta`, un interruptor "Sencilla /
  Combinada". En combinada, una lista de selecciones (agregar, quitar, de 2 a
  6), cada una con los mismos campos de hoy (deporte, fecha, partido, mercado,
  línea, opción, jugador si aplica, cuota), y el botón "Analizar la
  combinada". El resultado es una tarjeta con el veredicto, la cuota total y
  la cuenta de la combinada, y debajo una fila por selección. El formulario de
  registro va al pie, con el monto y la casilla de simulada.
- **Lenguaje**: revisado con la skill `terminologia-no-predictiva`. En
  pantalla: "Combinada", "selección", "Apostar", "No apostar", "paga más que
  la estimación". Nunca "parley", "segura" ni "fija". En código:
  `parlay`, `leg`, `recommendation`; nunca `prediction`.
- **Pruebas**: motor con pytest (casos con devolución, todas devueltas, una
  perdida con partidos pendientes, información insuficiente), API con el
  Postgres de Docker, y Playwright para analizar, registrar y ver la combinada
  en estadísticas.

## Lo que queda a quien lo construya

- Los nombres exactos de columnas, índices y restricciones, siguiendo los de
  `sports_bets`.
- La forma exacta de los schemas, dentro de lo decidido arriba.
- Cómo se ve la lista de selecciones en el celular.
