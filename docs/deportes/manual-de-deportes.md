# Manual de deportes

Cómo usar el bot de apuestas deportivas de Sebasanálisis, paso a paso y desde cero. No hace falta saber de estadística ni haber apostado antes con números.

> Las capturas usan equipos, ligas y cifras inventados: son ejemplos, no recomendaciones. Todas las fechas y las horas son de Colombia (UTC-5).

## Antes de empezar

El bot revisa partidos de fútbol, baloncesto y tenis. Con los resultados anteriores calcula qué tan probable es cada opción, y la compara con lo que pagan las casas de apuestas. Si la cuota paga más de lo que justifica esa probabilidad, te sugiere la apuesta. Si no, te sugiere no apostar.

**Lo que hace**

- Revisa por ti muchos partidos y mercados, siempre con la misma regla.
- Te dice cuándo **no** apostar.
- Te deja evaluar la apuesta que ya tenías en mente, con la cuota de tu casa.
- Lleva la cuenta de lo que registras, con tus límites.

**Lo que no hace**

- **No sabe qué va a pasar.** Toda recomendación se puede perder, también las de valor estadístico alto.
- No asegura ganancias ni recupera pérdidas.
- No apuesta por ti ni se conecta a tu casa. Tú apuestas allá y, si quieres, lo anotas aquí.
- No te dice cuánto apostar.

### Las cuatro palabras que vas a ver siempre

| Palabra | Qué es | Ejemplo |
|---|---|---|
| **Mercado** | Lo que se apuesta | Goles, córners, ganador del partido |
| **Línea** | El número que divide la apuesta | En «más de 2,5 goles», la línea es 2,5: ganas con 3 o más |
| **Cuota** | Lo que paga la casa por cada peso, con tu peso incluido | A cuota 2,00, si apuestas 10.000 y ganas, recibes 20.000 |
| **Probabilidad estimada** | De cada 100 veces parecidas, en cuántas se cumpliría según el modelo | 50 %: más o menos una de cada dos |

### La idea que lo explica todo

**Que algo sea probable no significa que convenga apostarlo. Depende de lo que pague.**

Una opción con 50 % de probabilidad se cumple, en promedio, una de cada dos veces. Para no ganar ni perder a la larga, la casa tendría que pagarla a 2,00. Si la paga a 1,85, paga de menos. Si la paga a 2,26, paga de más, y esa diferencia es lo que busca el bot.

Ojo: ese 50 % es un cálculo hecho con partidos anteriores, y puede estar equivocado. Por eso una cuota que «paga de más» no es una ganancia asegurada.

## El menú de Deportes

![El menú de Deportes en el celular](capturas/menu.png)

Entra a **Deportes** desde el inicio. Arriba están las tres funciones del bot:

1. **Recomendaciones del día.** El bot elige por ti: te muestra una sola opción por deporte, la mejor de las que revisó.
2. **Analizar un partido.** Tú eliges el partido y el bot revisa sus mercados.
3. **Analizar mi apuesta.** Tú escribes la apuesta, sencilla o combinada, y el bot la evalúa con la cuota de tu casa.

Debajo, en **Tu cuenta**:

- **Gestión de capital**: tu saldo y tus límites. Es opcional.
- **Mis estadísticas**: tus apuestas registradas y tu efectividad.

### ¿Por cuál empiezo?

- *«No sé qué partido ver»*: **Recomendaciones del día**.
- *«Hoy juega mi equipo»*: **Analizar un partido**.
- *«Ya vi una apuesta en mi casa»*: **Analizar mi apuesta**.

## Cómo leer la tarjeta

![Una tarjeta de análisis](capturas/tarjeta.png)

Las tres funciones responden con la misma tarjeta. Léela de arriba abajo:

1. **El título**, en dorado. «Mejor apuesta del partido» o «Mejor apuesta del día» solo sale si se recomienda.
2. **El partido**: la liga, la fecha y la hora.
3. **El valor estadístico**, en color: cuánto más paga la cuota de lo que justifica el cálculo.
4. **La sugerencia**: «Apostar: …», «Opción evaluada: …» o «Tu apuesta: …».
5. **La probabilidad estimada**, según el modelo estadístico.
6. **La cuota** con la que se comparó: la «Cuota promedio» de las casas, o «Tu cuota».
7. **Ver análisis detallado**: los últimos partidos y los datos técnicos. El mismo botón lo cierra.
8. **Consultar reglas de devolución**: cuándo se devuelve esa apuesta.

### El valor estadístico

| Valor | Qué significa | Qué sugiere |
|---|---|---|
| **Alto** (verde) | La cuota paga bastante más de lo que justifica el cálculo: 12 % o más | Apostar |
| **Medio** (amarillo) | Paga algo más: entre 5 % y 12 %. Pide precaución | Apostar |
| **Ajustado** (gris) | Paga cerca de lo justo: entre 5 % menos y 5 % más | No apostar |
| **Bajo** (rojo) | Paga claramente menos de lo que justifica el cálculo | No apostar |

**Una cuota baja no es, por sí sola, un valor bajo.** Una cuota de 1,22 con una probabilidad estimada de 80 % sale ajustada; con una de 70 %, baja. En una combinada, el margen de lo ajustado crece con cada selección, porque también se multiplica el de la casa.

**Mide el valor de la cuota, no la probabilidad de acertar.** Una opción de valor bajo puede tener 78 % de probabilidad: es fácil que se cumpla, pero la casa paga tan poco que no compensa. Y una de valor alto puede tener 45 %: se pierde más veces de las que se gana, aunque pague bien.

### «Apostar», «Opción evaluada» y «Tu apuesta»

- **Apostar: …** aparece con valor medio o alto: es una recomendación.
- **Opción evaluada: …** aparece con valor ajustado o bajo. **No es una recomendación**: es lo mejor que encontró, y la sugerencia es no apostar.
- **Tu apuesta: …** es la que tú escribiste en «Analizar mi apuesta». Lo que opina el bot está más abajo, en «¿Qué dice el bot?».

### Ver análisis detallado

![El análisis detallado, abierto](capturas/detalle.png)

- **¿Por qué se recomienda?**: los últimos partidos de los equipos, o del jugador, con sus promedios y en cuántos se cumplió la opción. Si no se recomienda, el título es **Estadísticas relevantes**. Son pocos partidos y ya pasaron: sirven de contexto, pero la probabilidad sale del modelo estadístico, no de esas cuentas. A veces apuntan en sentido contrario, y también se muestran.
- **Árbitro**: en las faltas y las amarillas, con su promedio si ya pitó suficientes partidos de la liga. El modelo lo tiene en cuenta en esos mercados. Si todavía no lo anuncian, dice «Árbitro sin confirmar» y se calcula sin ese dato.
- **Estimación estadística** y **La cuota implica, sin el margen de las casas**: la probabilidad que calcula el modelo y la que reflejan las cuotas. Van juntas para que las compares: en el ejemplo, 50,2 % contra 42,2 %.
- **Cuota mínima**: desde esa cuota se recomienda la opción. **Es el dato más útil para ti**: si tu casa paga menos, no apuestes.
- **Cuota justa estimada**: la cuota con la que, según el cálculo, no se gana ni se pierde a la larga.
- **Cómo se calcula**: el motivo, los datos que usa, cuántas casas se promediaron y a qué hora, y si ese mercado ya se comparó con las cuotas de las casas.

> **Compara siempre la cuota.** La tarjeta usa el promedio de varias casas. La tuya puede pagar otra cosa. Si es más baja, revísala en «Analizar mi apuesta».

### Cuando todavía no hay respuesta

![Un partido sin cuotas todavía](capturas/pendiente.png)

- **Pendiente de cuotas**: todavía no toca pedirlas, porque se consultan desde 72 horas antes del partido. No quiere decir «no apostar»: falta el dato. Puedes abrir el **Análisis preliminar**, que trae solo las probabilidades y no es una recomendación.
- **Cuotas no disponibles**: se consultaron y no llegaron: casi siempre, porque las casas todavía no las publican. Se vuelven a consultar más cerca del partido.
- **Actualizando cuotas**: las que había están vencidas y se están pidiendo otra vez.
- **Pendiente de análisis**: hay cuotas, pero faltan estadísticas de esos equipos o de ese jugador.

En todos los casos la pantalla se actualiza sola. Si ya tienes la cuota de tu casa, usa «Analizar mi apuesta».

## Recomendaciones del día

![La mejor apuesta del día](capturas/dia-arriba.png)

Muestra **la mejor apuesta del día de cada deporte**: una sola por deporte, entre los partidos de hoy.

1. Elige **Todos**, para ver la de cada deporte que tenga una, o un solo deporte.
2. Lee la tarjeta.
3. Busca esa misma opción en tu casa: mismo partido, mismo mercado y misma línea.
4. Compara la cuota de tu casa con la **cuota mínima** de «Ver análisis detallado». Si paga menos, déjala pasar.

**Puede cambiar durante el día.** Los partidos se vuelven a revisar cada 15 minutos desde la medianoche. La recomendación se retira cuando empieza su partido, cuando sus cuotas se vencen o cuando deja de cumplir. También se cambia si aparece una de valor superior.

**Puede no haber ninguna.** Si dice **Sin recomendaciones disponibles**, ninguna opción cumple ahora. No es una falla: no apostar también es una respuesta. Vuelve más tarde.

Si dice **Analizando los partidos del día**, la primera revisión de hoy no ha terminado.

## Analizar un partido

![El buscador de partidos](capturas/buscar.png)

1. Elige el deporte.
2. Escribe el nombre de un equipo, o de un tenista. Las coincidencias salen justo debajo, de todos los días disponibles.
3. Si prefieres mirar la lista, elige una liga (un torneo, en el tenis) o una fecha. Debajo dice hasta qué día hay calendario.
4. Toca el partido. El bot revisa todos los mercados que tienen cuota y muestra el mejor arriba.

Las cuotas se consultan desde 72 horas antes del partido. En la NBA suelen llegar el mismo día.

Para ver otro partido, toca **Cambiar partido**: la lista conserva tus filtros.

### Cuando nada se recomienda

![Un partido sin recomendación](capturas/evaluada.png)

Sale el aviso **No hay una recomendación viable en este partido** y, debajo, la mejor opción evaluada. La sugerencia es **no apostar** en ese partido.

En el ejemplo, la opción tiene 78,3 % de probabilidad y aun así no se recomienda: a cuota 1,30, la casa paga cerca de lo justo. Por eso su valor es ajustado, no medio.

### Otras opciones y mercados

![Las otras opciones, un bloque por mercado](capturas/otras.png)

Debajo de la tarjeta está el resto de lo que se revisó, en bloques: uno por mercado, como «Goles totales» o «Córners primer tiempo». Toca un bloque para abrirlo; al abrir otro, el anterior se cierra.

- Cada bloque trae una o dos opciones, las de más valor primero. Si alguna se recomienda, salen solo las recomendadas. Si ninguna, salen las mejores como «Opción evaluada».
- Cada opción lleva el mismo análisis que la de arriba, y la puedes registrar aunque no se recomiende.
- En **Mercados no evaluados** está lo que faltó, separado en dos: **Sin cuotas disponibles** y **Datos estadísticos insuficientes**.
- Los botones de cuota («1,50 a 1,99», «Desde 2,00») solo filtran lo que ves. No cambian la recomendación.
- Las opciones de un mismo partido dependen entre sí: si una falla, es probable que fallen las otras. No las sumes como si fueran apuestas distintas.

**¿No encuentras el mercado que buscas?** Debajo está el botón **Analizar mi apuesta**: abre el formulario con ese partido ya elegido, y solo escribes la línea y la cuota de tu casa.

## Analizar mi apuesta

Sirve para la apuesta que ya tienes en mente, con **la cuota exacta de tu casa**.

### Una apuesta sencilla

![El formulario de una apuesta](capturas/mia-formulario.png)

1. Elige el partido.
2. Llena el formulario como lo ves en tu casa:
   - **Mercado**: goles, córners, ganador…
   - **Equipo(s)**: los dos equipos o solo uno. Sale en los mercados que lo permiten.
   - **Tiempo de juego**: todo el partido o una parte.
   - **Jugador**: solo en los mercados de jugador de la NBA.
   - **Más o menos** y **Cantidad de goles** (o de córners, faltas, puntos…): por ejemplo, «Más» y «2,5».
   - **Cuota de tu casa**: en decimal, como 1,85.
3. Toca **Evaluar mi apuesta**.

El bot evalúa exactamente lo que escribiste: no cambia tu línea por otra.

**Faltas del primer tiempo.** Elige «Faltas» y, en «Tiempo de juego», «Primer tiempo». La estimación sale de las faltas del partido completo y de la parte que suele darse en el primer tiempo, cerca del 45 %. Es una aproximación, y no está medida contra las cuotas de las casas. El dato final no llega en todos los partidos ni ligas: si a los 7 días no está, la apuesta se devuelve.

### ¿Qué dice el bot?

![El resultado de la apuesta](capturas/mia.png)

La respuesta va en palabras, debajo de las cifras. El ejemplo es la misma opción de la tarjeta que ya vimos, «Más de 2,5 goles», pero con otra cuota:

- A **2,26**, el promedio de las casas: valor estadístico alto.
- A **1,85**, la de esta casa: valor estadístico bajo. El bot no recomienda esa apuesta.

La probabilidad es la misma, 50,2 %. **Lo que cambió fue lo que pagan.** Por eso conviene revisar la cuota de tu casa antes de apostar.

### Una combinada

![Una combinada de dos selecciones](capturas/combinada.png)

Una combinada junta varias selecciones en una sola apuesta. Las cuotas se multiplican, pero **tienes que acertar todas**: con una que falle, pierdes.

1. Toca **Combinada**.
2. Arma entre 2 y 6 selecciones, de partidos distintos que no hayan empezado. Cada una que completas queda resumida en una fila, con **Editar** y **Quitar**.
3. Toca **Analizar la combinada**.

El bot la evalúa como conjunto. En el ejemplo, la cuota total es 4,294 y la probabilidad de acertar las dos es 28,5 %: se perderían unas siete de cada diez.

- El valor del conjunto nunca pasa del de su mejor selección.
- Si una selección no se recomendaría por sí sola, la tarjeta te lo dice.
- Mientras más selecciones, menos probable es acertar todas, y más pesan los errores del cálculo.

El bot no arma combinadas ni las recomienda por su cuenta: solo analiza la tuya.

## Prepartido y en vivo

Arriba de cada función eliges entre **Prepartido** (partidos sin empezar) y **En vivo** (partidos en juego).

![La mejor apuesta en vivo](capturas/vivo.png)

En vivo:

- Solo hay **fútbol**, y solo el mercado de **goles**. Baloncesto y tenis dicen «Sin cobertura en vivo».
- El bot pide más que antes del partido: el valor medio empieza en 10 % y el alto en 17 %.
- Se analiza hasta el **minuto 75** (hasta el 35 en los goles del primer tiempo).
- Las cuotas cambian en segundos. Mira cuánto hace que se leyó el partido, y compara con tu casa **antes** de apostar.
- Un gol, una suspensión o un dato atrasado retiran la recomendación. Si estabas registrando una apuesta, el formulario sigue abierto.
- No hay combinadas en vivo.

Lo que puede decir la pantalla cuando no hay recomendación:

| Mensaje | Qué pasa |
|---|---|
| **Sin recomendación en vivo** | Hay partidos en juego, pero ninguna opción cumple |
| **No hay partidos en vivo** | Ahora no se juega ninguno que se pueda analizar |
| **Sin datos en vivo recientes** | Los datos no están llegando, así que no se sabe qué hay en juego |

## Qué se puede apostar en cada deporte

La columna de la derecha son mercados que **solo** se evalúan en «Analizar mi apuesta», porque hace falta la cuota de tu casa.

### Fútbol

| Tema | Mercados | Solo en «Analizar mi apuesta» |
|---|---|---|
| Goles | Más o menos goles, de los dos equipos o de uno; del partido o de cada tiempo. Ambos marcan | |
| Resultado | Ganador (1X2), doble oportunidad, empate no válido, hándicap asiático | |
| Córners | De los dos equipos o de uno | Los de cada tiempo |
| Faltas | De los dos equipos, en el partido completo | Las de un equipo o del primer tiempo |
| Tarjetas | Amarillas de los dos equipos | Las de un equipo o de cada tiempo, y las líneas de cuarto (2,25 o 2,75) |
| Tiros | Tiros y tiros a puerta de los dos equipos | Los de un equipo o de cada tiempo |

Cuentan los **90 minutos más el tiempo agregado**, sin prórroga ni penales.

### Baloncesto

| Tema | Mercados | Solo en «Analizar mi apuesta» |
|---|---|---|
| Ganador y hándicap | Ganador, hándicap de puntos | |
| Puntos | De los dos equipos o de uno; del partido, de cada mitad o de cada cuarto | |
| Jugadores (NBA) | Puntos, rebotes, asistencias y sus sumas | |
| Rebotes y asistencias (NBA) | | Los de un equipo |

El partido completo incluye la prórroga. **La segunda mitad y el último cuarto, no.**

### Tenis

| Tema | Mercados | Solo en «Analizar mi apuesta» |
|---|---|---|
| Ganador | Del partido o de un set | |
| Sets | Total de sets | |
| Juegos | Total de juegos, hándicap de juegos | Los de un set o de un jugador |

### Tres mercados que suelen confundir

- **Doble oportunidad**: cubres dos de los tres resultados. «Local o empate» gana si el local gana o empata.
- **Empate no válido**: eliges un ganador. Si empatan, te devuelven lo apostado.
- **Hándicap**: al marcador del equipo se le suma o se le resta la línea. Con −1,5, tu equipo tiene que ganar por 2 o más. Con +1,5, puede perder por 1.

> **Las casas no cuentan todo igual.** Aquí las tarjetas son **solo las amarillas**, no las rojas. Los tiros suman los que van a puerta, los desviados y los bloqueados. Los rebotes y las asistencias de un equipo son la suma de sus jugadores. Revisa las reglas de tu casa antes de comparar.

## El hándicap asiático, con un ejemplo

![Un hándicap asiático de −0,75](capturas/handicap.png)

Es un hándicap que puede llevar líneas **de cuarto**, como −0,25 o −0,75. Con ellas, tu apuesta se parte en dos mitades, una en cada línea vecina.

Ejemplo: apuestas **20.000** a **Atlético Miravalle −0,75**, a cuota **2,40**. Es lo mismo que poner 10.000 a −0,5 y 10.000 a −1.

| Resultado | Mitad a −0,5 | Mitad a −1 | Te queda |
|---|---|---|---|
| Atlético gana por 2 o más | Gana | Gana | **Ganada**: +28.000 |
| Atlético gana por 1 | Gana | Se devuelve | **Media ganada**: +14.000 |
| Empate o derrota | Pierde | Pierde | **Perdida**: −20.000 |

También existe la **media perdida**. A −0,25, si el partido empata, la mitad a 0 se devuelve y la mitad a −0,5 se pierde: pierdes 10.000 de los 20.000.

Con estas líneas, la «Probabilidad estimada» es la parte de la apuesta que se espera ganar, contando las medias. La tarjeta dice también cuánto se espera de vuelta.

Algunas casas también ofrecen líneas de cuarto en las **amarillas**, como 3,75. Funcionan igual: la mitad a 3,5 y la mitad a 4. Escríbela en «Analizar mi apuesta» con la cuota de tu casa.

Las líneas de cuarto no se pueden usar en una combinada.

## Registrar una apuesta

![Registrar una apuesta](capturas/registrar.png)

Sebasanálisis no apuesta por ti. **Registrar** es anotar la apuesta que hiciste en tu casa, para llevar tus cuentas.

1. En la tarjeta, toca **Registrar apuesta**.
2. Revisa **tu cuota**: la real, la que te dio tu casa.
3. Escribe el **monto**, si quieres. Es opcional.
4. Toca **Guardar apuesta**.

**Practica sin dinero.** Marca **Apuesta simulada, sin dinero real**. Las simuladas van en una cuenta aparte, con su propio saldo, y nunca se mezclan con las reales. Es la mejor forma de empezar.

**Si la cuota cambió**, el bot vuelve a evaluar la apuesta antes de guardarla y te muestra el resultado nuevo.

**Sin monto**, la apuesta cuenta para tu efectividad, pero no para tu saldo ni tu rendimiento. Puedes agregarlo después con **Corregir**.

**El resultado se anota solo** cuando termina el partido. Si algo quedó mal, usa **Corregir** y escribe el motivo: el cambio queda anotado.

## Tu capital y tus límites

![La gestión de capital](capturas/capital.png)

Es **opcional**: puedes analizar y registrar apuestas sin configurarlo. Sirve para ver tu saldo y, sobre todo, para ponerte límites.

Escribes la moneda, el capital inicial y, si quieres, dos límites:

- **Límite de pérdida**: lo más que aceptas perder. Te avisa cuando llegas al 80 %.
- **Exposición máxima**: lo más que puedes tener en juego al mismo tiempo.

**Al llegar a un límite, no se aceptan más montos.** El análisis sigue disponible y puedes registrar una apuesta sin monto, pero lo recomendable es parar.

### Mover dinero

- **Retirar** o **Recargar**: anotas que sacaste o metiste dinero en tu casa. Cambia tu saldo, pero no cuenta como ganancia ni como pérdida. Aquí no se mueve dinero de verdad. Si te equivocas, toca **Anular**.
- **Empezar una etapa nueva**: arrancas con otro capital y el resultado en cero. La etapa anterior queda guardada, con sus pérdidas, y no se puede deshacer.

Todos tus montos van en una sola moneda.

## Mis estadísticas

![Mis estadísticas](capturas/estadisticas-resumen.png)

Muestra solo lo que registraste, con las reales y las simuladas por separado.

- **Registradas, ganadas, perdidas, pendientes y devueltas**: es lo primero que ves.
- **Efectividad**: cuántas ganaste, de las ganadas y las perdidas. Al lado va cuántas se esperaban según las cuotas. **Compara esos dos números**: ganar 7 de 13 no dice mucho si las cuotas ya hacían esperar unas 7.
- **Por deporte y mercado**: esos mismos números, separados. Está plegado.
- **Capital**: está plegado; tócalo para abrirlo. Ahí van los tres datos que siguen.
- **ROI**: cuánto ganaste o perdiste por cada 100 que apostaste. Un ROI de −5 % es haber perdido 5 de cada 100. Solo cuenta las apuestas con monto.
- **Resultado neto**: lo que has ganado menos lo que has perdido.
- **Evolución del saldo**: tu saldo después de cada apuesta, recarga o retiro.
- **Historial**: cada apuesta, con los escudos de los equipos y el botón **Corregir**. Se filtra por estado, por deporte y por mercado, y los filtros se combinan.

En **Período de registro** eliges si ves todo o solo una etapa de tu capital. El saldo y su evolución son de una sola etapa.

> **Con pocas apuestas, los números engañan.** En 10 o 20 apuestas pesa mucho la suerte, para bien y para mal. Una buena racha no es motivo para subir los montos.

## Cuándo se devuelve una apuesta

Una apuesta devuelta no se gana ni se pierde: aquí queda en 0.

| Situación | Qué pasa |
|---|---|
| El partido se aplaza o se cancela | Se devuelve |
| A los 7 días sigue sin terminar, o falta el dato para saber el resultado | Se devuelve |
| El resultado cae justo en una línea entera (más de 3 goles, y hubo 3) | Se devuelve |
| La mitad de una línea de cuarto cae justo | Se devuelve esa mitad; la otra se gana o se pierde |
| Empate, en «Empate no válido» | Se devuelve |
| Un tenista se retira | Se devuelve, salvo que el mercado ya estuviera decidido |
| El set que apostaste no se juega | Se devuelve |
| El jugador de la NBA no juega | Se devuelve |

En una **combinada**, la selección devuelta sale de la cuenta y la cuota total baja. Si se devuelven todas, se devuelve la combinada.

> Tu casa puede tener otras reglas. Lo que vale para tu dinero es lo que diga tu casa: si no coincide, corrige el resultado aquí.

## Preguntas frecuentes

**¿Está comprobado que con esto se gana?**\
No. Dos mercados del fútbol, el ganador del partido (1X2) y el hándicap asiático, se compararon con cuotas anteriores de las casas y no las superaron. Los demás no se han medido todavía contra las cuotas. Úsalo como una ayuda para decidir con más información.

**Salió valor alto y perdí. ¿Falló el bot?**\
No necesariamente. Una opción con 50 % de probabilidad se pierde la mitad de las veces. El valor habla de lo que paga la cuota, no de que se vaya a cumplir.

**¿Por qué no recomienda algo que tiene 80 % de probabilidad?**\
Porque la casa paga muy poco. A cuota 1,15, con cada pérdida se va lo que ganaste en más de seis aciertos.

**¿Cuánto debo apostar?**\
El bot no lo dice. Decide antes de empezar cuánto puedes perder sin que te afecte, y no pases de ahí.

**La cuota de mi casa no es la misma. ¿Qué hago?**\
Es normal. Escríbela en «Analizar mi apuesta» o compárala con la cuota mínima.

**No encuentro un partido.**\
Búscalo por el nombre del equipo, sin elegir fecha ni liga. No están todas las ligas, y el calendario cubre solo los próximos días: la pantalla dice hasta cuál. Los que ya empezaron están en «En vivo», si son de fútbol y se pueden analizar.

**¿Por qué cambió la recomendación del día?**\
Porque empezó el partido, cambiaron las cuotas o apareció una de valor superior. La que ya apostaste sigue siendo tuya.

**¿El bot usa inteligencia artificial?**\
No. Usa un modelo estadístico: cuentas hechas con resultados anteriores.

**¿Alguien ve mis apuestas?**\
No se comparten con ninguna casa. En «Mi cuenta» puedes descargar una copia de tus datos o eliminar tu cuenta.

## Juega con responsabilidad

Apostar es entretenimiento con riesgo de perder dinero, solo para mayores de edad. Ningún análisis elimina ese riesgo.

- Apuesta solo lo que puedes perder. Nunca el dinero del arriendo, la comida o las deudas.
- Pon tus límites **antes** de empezar, no en medio de una mala racha.
- **No subas el monto para recuperar lo perdido.** Es la forma más rápida de perder más.
- Si hoy no hay recomendación, no busques una apuesta por apostar.
- Descansa si apuestas con rabia, con afán o a escondidas.

**Puedes pausar tu cuenta.** En **Mi cuenta → Pausar la cuenta** eliges 24 horas, 7, 30 o 90 días. Durante ese tiempo no podrás entrar a ningún juego, y la pausa no se puede acortar. Tu suscripción sigue corriendo.

Si sientes que el juego se te sale de las manos, habla con alguien de confianza o con un profesional de la salud.

**¿Necesitas ayuda con la plataforma?** Entra a **Ayuda y tutoriales**, desde el menú de tu cuenta.

*Recomendación generada a partir del análisis estadístico de los resultados registrados. No es una predicción.*
