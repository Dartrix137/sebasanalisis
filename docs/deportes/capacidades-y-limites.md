# Módulo de deportes: capacidades y límites reales

**Para el cliente.** Responde al punto 5 del documento «Cambios y mejoras de la plataforma». Estado al 21 de diciembre de 2026, para la entrega del 15 de enero de 2027. Los mercados de cada deporte y lo que mide el backtest están en `cobertura-costos-y-backtest.md`; aquí no se repiten.

Todo lo que sigue sale del código y de la configuración que hay hoy en producción. Lo que no se ha medido se dice tal cual.

---

## 1. Resumen en cinco líneas

1. **Hoy no hay un límite de consultas por usuario.** Ninguna consulta de un usuario llama al proveedor de datos: lee lo que la plataforma ya guardó. Por eso, que haya más usuarios no gasta el plan del proveedor.
2. **Los límites que existen son los de los proveedores**, y van **por proveedor, no por usuario**: cada API de api-sports tiene su cupo diario y el tenis tiene el suyo. Un deporte no le gasta el cupo a otro. La única excepción es el fútbol en vivo, que usa el mismo cupo que el resto del fútbol.
3. **La recomendación del día es una por deporte y por día**, igual para todos, más «la mejor del día» entre todos los deportes.
4. **Antes del partido** se cubren los partidos de los próximos 3 días, con cuotas desde 72 horas antes. **En vivo**, solo los goles del fútbol, hasta el minuto 75.
5. **No se ha medido cuántos usuarios aguanta a la vez.** La API corre en un solo proceso. Para dar una cifra hay que hacer una prueba de carga, en un servidor de pruebas y nunca en producción (sección 6).

---

## 2. Consultas por usuario y por deporte

| Qué | Límite hoy | Detalle |
|---|---|---|
| Analizar un partido | Sin límite | Cada consulta revisa todos los mercados encendidos del partido y devuelve la mejor opción, o «No apostar». |
| Analizar mi apuesta (sencilla) | Sin límite | El usuario escribe la cuota de su casa. Si la cuota escrita se aleja más de 0,05 de la analizada, se vuelve a evaluar antes de registrarla. |
| Analizar mi apuesta (combinada) | Sin límite de consultas; **de 2 a 6 selecciones** | Cada selección tiene que ser de un partido distinto. Se evalúa como conjunto, y su nivel nunca pasa del de su mejor selección. Las combinadas se analizan y se registran; la plataforma no las recomienda. |
| Recomendación del día | **Una vigente por deporte**, la misma para todos | Se revisa cada 15 minutos. Cambia si empieza su partido, se vencen sus cuotas, deja de cumplir o aparece una de valor superior. Las ya emitidas quedan guardadas para medirlas. Sin ninguna, dice «Sin recomendaciones disponibles» |
| Registro de apuestas | Sin límite de cantidad | Reales o simuladas, con cuentas separadas. Lo que frena una apuesta son los límites que pone el propio usuario (sección 4). |

**Si el cliente quiere un tope de consultas por usuario** (por ejemplo, tantas por día o por deporte), hoy no existe y habría que construirlo. Primero hay que decidir la cifra y qué se cuenta: un partido analizado, una apuesta evaluada o las dos.

---

## 3. Antes del partido y en vivo

### Antes del partido

| Qué | Valor |
|---|---|
| Partidos disponibles | Los de hoy y los próximos 3 días, de las ligas encendidas |
| Desde cuándo hay cuotas | Desde 72 horas antes del partido. En la NBA las casas suelen publicar más tarde |
| Mercado sin cuotas del proveedor | Las faltas, las amarillas y los tiros de un equipo, los tiempos de los córners, las amarillas y los tiros, los rebotes y las asistencias de un equipo de la NBA, las líneas de cuarto de las amarillas (2,25 o 2,75) y los juegos de un tenista o de un set: solo se evalúan en «Analizar mi apuesta», con la cuota del usuario. También las faltas del primer tiempo, estimadas como una parte (45 %) de las del partido: el dato final no llega en todos los partidos, y sin él la apuesta se devuelve. Las del segundo tiempo no se ofrecen |
| Cada cuánto se renuevan | La plataforma revisa el calendario y los resultados cada 15 minutos; las cuotas de cada partido, cada 3 horas |
| Cuota que se muestra | El promedio de la última cuota de cada casa del proveedor, con su hora. Nunca la mejor |
| Cuota vieja | Si el proveedor no la confirmó en las últimas 6 horas, no se evalúa. La pantalla dice desde cuándo no se actualiza, y «Actualizando cuotas» si se está volviendo a pedir o «Cuotas no disponibles» si se pidieron y no llegaron. El administrador ve cuántos partidos del día están así |
| Cuota máxima | La recomendación del día no incluye cuotas mayores que 2,50, salvo que el administrador la cambie para un mercado o una liga |
| Casas colombianas | Ningún proveedor las cubre. La tarjeta muestra la cuota mínima desde la que se recomienda, para que el usuario compare con la de su casa |

### En vivo

| Qué | Valor |
|---|---|
| Qué se cubre | **Solo los goles del fútbol**: los del partido y los del primer tiempo |
| Hasta cuándo | Hasta el minuto 75 en los goles del partido, y hasta el 35 en los del primer tiempo |
| Baloncesto y tenis en vivo | **No hay.** La pantalla dice «Sin cobertura en vivo». El proveedor de baloncesto no da cuotas en vivo, y el tenis en vivo pide un modelo propio que no se ha construido |
| Dónde se ve | En «En vivo», dentro de las tres pantallas: la mejor recomendación entre los partidos en juego, el análisis de un partido y el de una apuesta sencilla. Las combinadas son solo de partidos sin empezar |
| Exigencia más alta | En vivo se pide más diferencia entre la estimación y la cuota que antes del partido (0,10 de `edge`) |
| Datos frescos | Nunca se recomienda con una lectura de más de 90 segundos ni con las apuestas suspendidas |
| Medición | **Sin medir contra las cuotas en vivo**, porque no existe un historial de ellas. Cada recomendación en vivo se guarda y el administrador ve aparte cómo le va |

---

## 4. Apuestas propias del usuario

- **Gestión de capital**, opcional: capital inicial y moneda; límite de pérdida y exposición máxima. No sugiere ningún monto. Se puede registrar una apuesta sin capital y sin monto: cuenta para la efectividad y no para el ROI. El límite de pérdida se calcula en el peor caso, como si se perdiera todo lo que está abierto, y la plataforma avisa al llegar al 80 %.
- **Estado de parar**: si el capital real llega a un límite, el análisis sigue a la vista sin decir "Apostar", con un aviso, y no se aceptan más montos.
- **Reales y simuladas**: llevan cuentas separadas, cada una con su saldo y sus etapas.
- **Etapas y movimientos**: se pueden anotar retiros y recargas, y cerrar una etapa para empezar otra con el resultado en cero. Lo anterior queda guardado. Un retiro o una recarga no cuenta como pérdida ni como ganancia.
- **Correcciones**: toda corrección pide un motivo y queda registrada: qué cambió, de qué valor a cuál y a qué hora. El usuario la ve en «Mis estadísticas».
- **Liquidación automática** con el resultado del proveedor. Un jugador que no juega, o un dato que a los 7 días del partido sigue sin poder liquidarse, se devuelve.
- **Pausa de la cuenta**: el usuario puede pedir no entrar a ningún juego durante 24 horas, 7, 30 o 90 días.

---

## 5. Límites de los proveedores: por deporte, no compartidos

| Proveedor | Lo usa | Cupo | Qué lo gasta |
|---|---|---|---|
| API-Football (api-sports, Pro) | Fútbol, antes del partido y en vivo | 7.500 consultas al día y 300 por minuto; el día se reinicia a las 00:00 UTC | La revisión de cada 15 minutos, el historial de una liga recién encendida (3.000 al día como mucho, y nunca por debajo de 2.500 restantes) y **el vivo**: una consulta cada 30 segundos, solo mientras alguien tiene abierto «En vivo» o un partido en juego. Son unas 120 por hora, las mire una persona o cien |
| API-Basketball (api-sports, Pro) | Baloncesto | 7.500 al día y 300 por minuto | La revisión de cada 15 minutos y el historial |
| API-NBA (api-sports, Pro) | Jugadores de la NBA | 7.500 al día y 300 por minuto | El detalle de jugadores de cada partido terminado |
| Cito (TennisAPI.dev, Pro mensual) | Tenis | 250.000 créditos al mes; de ellos, solo 2.500 para datos de hace más de 90 días | Del orden de 3.000 al día con unos 150 partidos diarios del circuito |

**Qué pasa si un cupo se acaba**: se queda sin datos nuevos solo el deporte de ese proveedor, hasta que el cupo se reinicie. En el fútbol en vivo, si se llega a la reserva de 2.500, la pantalla dice «Sin datos recientes» hasta el día siguiente. Antes del partido, la tarjeta deja de evaluar las cuotas que pasen de 6 horas.

Los planes de api-sports se compraron sin renovación automática: **hay que renovarlos a mano** para que la ingesta no se quede sin datos.

---

## 6. Usuarios simultáneos

**No se ha medido.** Lo que se sabe:

- La API corre en **un solo proceso**. Las consultas de varios usuarios a la vez se atienden en paralelo mientras esperan a la base de datos, pero el cálculo de los modelos se hace por turnos.
- **Lo que más pesa es la primera consulta** de un partido o de un deporte, porque ajusta los modelos con el historial de la liga. Medido en local con una base del tamaño de producción: un partido de la NBA tardó 3,1 segundos la primera vez y 0,5 las siguientes. Los ajustes se guardan en memoria mientras el historial no cambie.
- **La primera consulta del día de cada deporte** publica la recomendación del día. Mientras se prepara, a los demás usuarios se les pide intentar de nuevo en unos segundos.
- Con varios procesos habría que mover a la base de datos los contadores que hoy viven en memoria, como los intentos de inicio de sesión. Está previsto, pero no se ha hecho.

**Para dar una cifra**: hace falta una prueba de carga con usuarios simulados contra una copia del servidor (nunca en producción). Mediría cuántas consultas por segundo responde antes de pasar de, por ejemplo, 3 segundos. Se hace solo si el cliente la pide.

---

## 7. Lo que no está

- Tenis de mesa y voleibol (ver `cobertura-costos-y-backtest.md`).
- Baloncesto y tenis en vivo.
- Un tope de consultas por usuario.
- Cuotas de casas colombianas.
- Una cifra medida de usuarios simultáneos.
