# Manual de deportes

**Borrador para el usuario final** (18 de diciembre de 2026). Sirve de base para el PDF y los videos de la guía de deportes (§7.10 del documento de la Fase 4): todavía no está en el catálogo de guías (`core/guides.py`). Las capturas se agregan cuando el módulo esté listo para publicarse.

---

## Qué hace el módulo de deportes

Revisa los partidos de fútbol, baloncesto y tenis, estima con estadística qué tan probable es cada opción de un mercado y la compara con la cuota de las casas. Cuando la cuota paga más de lo que justifica la estimación, te recomienda la apuesta; cuando no, te dice **No apostar**.

Lo que **no** hace:

- No apuesta por ti ni se conecta a tu casa de apuestas. Tú apuestas en tu casa y, si quieres, lo registras aquí.
- No anticipa resultados. Cada recomendación sale de un análisis estadístico y puede perderse; las de nivel fuerte también.
- No asegura ganancias ni recupera pérdidas, y nunca te sugiere un monto.

Las fechas y las horas son de Colombia (UTC-5).

## El menú

Desde **Deportes** llegas a:

1. **Recomendaciones del día**: la mejor apuesta del día, de todos los deportes o de uno.
2. **Analizar un partido**: eliges un partido y ves sus mercados.
3. **Analizar mi apuesta**: comparas la cuota de tu casa con la estimación.
4. **Gestión de capital** y **Mis estadísticas**, en «Tu cuenta».

## 1. Recomendaciones del día

La pantalla **La mejor apuesta del día** muestra **una sola** recomendación por deporte, la vigente. En la pestaña **Todos** ves la mejor entre los tres deportes.

- Los partidos del día se revisan cada 15 minutos, desde las 00:00 de Colombia. La recomendación se mantiene hasta que empieza su partido, se vencen sus cuotas, deja de cumplir los criterios o aparece una de nivel superior. La pantalla se actualiza sola y dice la hora de la última revisión.
- **Analizando los partidos del día**: todavía no termina la primera revisión del día.
- **Sin recomendaciones disponibles**: ya se revisó y ahora no hay una opción que cumpla los criterios. Puede haberla más tarde. No hay una cantidad mínima de recomendaciones.

**En vivo.** Con el selector **Prepartido / En vivo** ves la **mejor recomendación en vivo**: una sola entre los partidos de fútbol que van en juego, solo de goles. Cambia sola con el partido: un gol o una suspensión la retiran. Si estabas registrando una apuesta, el formulario sigue abierto. Puede decir **Sin recomendación en vivo** (hay partidos y ninguna opción cumple), **No hay partidos en vivo** o **Sin datos en vivo recientes**. Baloncesto y tenis dicen **Sin cobertura en vivo**.

## 2. Analizar un partido

Eliges deporte, liga y partido. La lista abre en los partidos de hoy; cambia la fecha para ver los de los próximos 7 días, o escribe el nombre de un equipo para buscarlo en todos los días cargados. Al elegir un partido, la pantalla baja al resultado; con «Cambiar partido» vuelves a la lista con los mismos filtros. Si eliges una más lejana, la pantalla te dice hasta qué día hay calendario: esos partidos se cargan a medida que se acerca la fecha. Los partidos terminados, aplazados o cancelados no salen; los de fútbol que ya empezaron están en **En vivo**, con su minuto y su marcador, mientras se puedan analizar. Un partido puede aparecer todavía sin cuotas: se consultan desde 72 horas antes, y en la NBA las casas suelen publicarlas más tarde. Mientras no haya, sale **Pendiente de cuotas**: la pantalla se actualiza sola, y también puedes usar «Analizar mi apuesta».

La plataforma evalúa todos los mercados habilitados que tienen cuota y destaca el mejor. Si ninguno se recomienda, avisa **No hay una recomendación viable en este partido** y muestra el mejor evaluado como «Opción evaluada», con el motivo.

Si todavía no se puede evaluar, dice qué falta y se actualiza sola:

- **Pendiente de cuotas**: las casas todavía no las publican. Si ya hay estadísticas, puedes abrir el **Análisis preliminar**, que trae solo probabilidades: no es una recomendación.
- **Pendiente de análisis**: faltan estadísticas (por ejemplo, una liga con poco historial), o las cuotas están vencidas porque el proveedor no las actualiza hace más de 6 horas. Puedes usar «Analizar mi apuesta» con la cuota de tu casa.

En fútbol se revisan goles y córners (de los dos equipos y de cada uno), faltas, amarillas, tiros, tiros a puerta, ganador (1X2), doble oportunidad, ambos marcan, empate no válido y hándicap asiático. Los tiros y los tiros a puerta no entran en la recomendación del día. En los cinco últimos cuenta el marcador de los 90 minutos más el tiempo agregado, sin prórroga ni penales. En **empate no válido**, si el partido termina empatado la apuesta se devuelve.

El **hándicap asiático** tiene líneas de cuarto, como −0,75. La mitad de la apuesta va a −0,5 y la otra mitad a −1. Si una mitad se decide y la otra queda justo en la línea, el resultado es **media ganada** (se gana la mitad) o **media perdida** (se devuelve la mitad del monto). Para esas líneas, la «Probabilidad de acertar» es la parte de la apuesta que se espera ganar. No se pueden usar en una combinada.

En baloncesto, los puntos se revisan en el partido, en cada mitad y en cada cuarto, de los dos equipos y de cada uno. **La segunda mitad y el último cuarto se cuentan sin la prórroga**; el partido completo, con ella. En tenis se revisa también el total de sets.

Debajo está **Otras opciones y mercados**, agrupada por tema y cerrada: abres el tema que te interesa. Trae hasta tres opciones por mercado contando la principal y ordenadas por nivel. Puedes verlas por rango de cuota y registrar cualquiera, también una de nivel bajo: el rango solo cambia lo que ves, no la recomendación.

Con un partido de fútbol en juego, la plataforma puede recomendar **solo goles**, hasta el minuto 75. Las cuotas en vivo cambian en segundos: si la lectura tiene más de 90 segundos o la casa suspendió las apuestas, no recomienda nada.

## 3. Analizar mi apuesta

Eliges el partido y escribes tu apuesta: mercado, ámbito (los dos equipos, el local o el visitante), período, jugador si aplica, opción, línea y **la cuota de tu casa**. El ámbito sale en los goles, los córners, las faltas, las amarillas, los tiros y los puntos. La respuesta es «Apostar», «Opción evaluada» (no llega al mínimo) o «Pendiente de análisis» (faltan datos), con la explicación en **¿Qué dice el bot?**. La línea que escribes no se cambia por otra. Solo se evalúan aquí las faltas, las amarillas y los tiros **de un equipo**, y el **primer y el segundo tiempo** de los córners, las amarillas y los tiros; en la NBA, los **rebotes y las asistencias de un equipo**; y en el tenis, los **juegos de un jugador** y los **juegos de un set**. Las faltas van solo del partido completo: el proveedor casi nunca las da por tiempo.

**Combinadas.** Con el selector **Sencilla / Combinada** armas de 2 a 6 selecciones de partidos distintos que no hayan empezado. La combinada se evalúa como conjunto: su nivel sale de la cuota total contra la probabilidad de acertar todas las selecciones, y nunca pasa del de su mejor selección. Si una selección es de nivel bajo por sí sola, la tarjeta lo dice. La puedes registrar con cualquier nivel. Las combinadas se analizan y se registran, pero la plataforma no las recomienda por iniciativa propia.

## La tarjeta de análisis

| Dato | Qué significa |
|---|---|
| **Nivel** (bajo, medio, fuerte) | Cuánto supera la cuota a la estimación. **No es la probabilidad de acertar** |
| **Apostar: …** u **Opción evaluada: …** | «Apostar», si llega a su cuota mínima; «Opción evaluada», si no: la sugerencia es no apostar |
| **Probabilidad de acertar** | La que calcula el modelo estadístico. No asegura el resultado |
| **La cuota implica, sin el margen de las casas** | La probabilidad que reflejan las cuotas. Va en el detalle, junto a la estimación, para compararlas |
| **Cuota promedio** | El promedio de la última cuota de cada casa del proveedor, con su hora. En «Analizar mi apuesta», **tu cuota** |
| **Cuota justa estimada** | La cuota con la que, según la estimación, la apuesta no gana ni pierde en promedio |
| **Cuota mínima** | Desde esa cuota se recomienda. Compárala con la de tu casa: si tu casa paga menos, no apuestes |
| **Factores del análisis** | De qué sale la estimación, la versión del modelo y lo que faltó |
| **Monto** | Lo que permiten tus límites de capital |

**¿Por qué recomendamos esta apuesta?** muestra los últimos partidos de los dos equipos (hasta 10 cada uno), o del jugador: cuánto promedian, también de local o de visitante, y en cuántos se cumplió esa opción. Describe lo que ya pasó y son pocos partidos: la estimación sale del modelo estadístico, no de esas cuentas, y a veces van en sentido contrario. Si no hay datos suficientes, no aparece.

La probabilidad que implica la cuota, la cuota mínima, la justa y los factores están en «Ver análisis detallado». Al pie van las reglas de devolución, en su desplegable, y la línea fija: «Recomendación generada a partir del análisis estadístico de los resultados registrados. No es una predicción.»

**Las casas no cuentan todo igual.** El mercado de tarjetas cuenta **solo las amarillas**, no las rojas: no lo compares con uno de tu casa que sume las dos. Las amarillas se cuentan como las publica el proveedor de datos: la segunda amarilla a un jugador cuenta como una amarilla más. Los tiros suman los que van a puerta, los desviados y los bloqueados. Los rebotes y las asistencias de un equipo son la suma de sus jugadores: los rebotes que la estadística oficial da al equipo y a ningún jugador no entran. Revisa siempre las reglas de tu casa.

## Registrar una apuesta

En la tarjeta, **Registrar apuesta** anota la que hiciste en tu casa, con **tu cuota real**. El **monto es opcional**: sin él, la apuesta cuenta para tu efectividad y no para tu ROI, y lo puedes agregar después con «Corregir». No hace falta configurar un capital. Puedes registrarla como **real** o como **simulada** (sin dinero, para practicar); las dos llevan cuentas separadas.

- Si la cuota que escribes se aleja de la analizada, la plataforma vuelve a evaluar antes de registrar.
- Las apuestas se liquidan solas cuando termina el partido: ganada, perdida o devuelta; con una línea de cuarto, también media ganada o media perdida. En la efectividad, una media cuenta como media apuesta: una ganada y una media ganada son 1,5 ganadas. El dinero usa lo que se ganó o se perdió de verdad.
- Si algo quedó mal, puedes corregir una apuesta con un motivo; la corrección queda anotada.

**Devoluciones.** Si el partido se aplaza, se cancela o a los 7 días de su inicio sigue sin terminar, o sin el dato que hace falta para liquidarla (por ejemplo, las faltas de un partido de fútbol que fue a prórroga), la apuesta se devuelve. Con una línea entera, si el resultado queda justo en la línea, se devuelve. En el tenis, si un jugador se retira, se devuelve (salvo un mercado ya decidido). Un set que no llega a jugarse también se devuelve. En la NBA, si el jugador no juega, se devuelve.

## Gestión de capital

Es **opcional**: puedes analizar y registrar apuestas sin configurarla. Escribes la moneda y el capital inicial y, si quieres, dos límites:

- **Límite de pérdida**: lo más que puedes perder en una etapa. Al llegar, no se aceptan más montos. Te avisa al 80 %.
- **Exposición máxima**: lo más que puedes tener en juego a la vez.

Al llegar a un límite, el análisis sigue disponible y puedes registrar una apuesta sin monto; lo recomendable es parar. La plataforma nunca te sugiere un monto. Todos tus montos van en una sola moneda, y lo que registraste antes de configurar el capital no cuenta en él.

### Retirar, recargar y empezar de nuevo

El dinero real y la simulación llevan cada uno su saldo. En cada uno puedes:

- **Retirar** o **Recargar**: anotas que sacaste o metiste dinero en tu casa de apuestas. Cambia tu saldo, pero no cuenta como pérdida ni como ganancia, ni mueve tu límite de pérdida. Sebasanálisis no mueve dinero. Si te equivocas, lo anulas.
- **Empezar una etapa nueva**: escribes con cuánto empiezas y el resultado arranca en cero. La etapa anterior queda guardada con su resultado, y tus apuestas pendientes pasan a la nueva. No se puede deshacer, y no borra lo que perdiste antes.

El capital inicial se puede corregir mientras la etapa no tenga apuestas con monto ni movimientos.

## Mis estadísticas

Tus apuestas reales y simuladas por separado: la **efectividad** (cuántas ganaste de las ganadas y perdidas, sin las pendientes ni las devueltas, junto con las que serían esperables por las cuotas), el **ROI** y el resultado neto (solo de las que tienen monto), la evolución del saldo, el detalle por deporte y mercado, y el historial con filtros. En cada apuesta del historial ves la liga, cuándo empieza o se jugó el partido, cómo terminó (en fútbol, el marcador de los 90 minutos; en tenis, los sets) y cuándo la registraste. Si tienes varias etapas de capital, eliges cuál ver, o todas.

## Pausar tu cuenta

Si quieres tomar distancia, en **Mi cuenta → Pausar la cuenta** puedes pedir no entrar a ningún juego durante 24 horas, 7, 30 o 90 días. La pausa no se puede acortar, y tu suscripción sigue corriendo.

## Juego responsable

Apostar implica riesgo de perder dinero. Apuesta solo lo que puedes perder, define tus límites antes de empezar y no intentes recuperar pérdidas subiendo el monto.
