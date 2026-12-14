# Historial automático de deportes: diseño

Aprobado por el usuario el 2026-12-14 (diseño y topes).

## Para qué

Al encender una liga de fútbol o de baloncesto, sus modelos necesitan el historial de 730 días. Hasta ahora se cargaba a mano, volvía a pedir todo y la primera carga gastó unas 7.200 de las 7.500 consultas diarias de API-Football. Agotarlas deja al fútbol sin calendario, resultados ni cuotas hasta las 00:00 UTC.

## Qué hace

- La ingesta de cada 15 minutos, después de su trabajo normal, carga por partes el historial de las ligas encendidas de fútbol y baloncesto que no lo tengan completo. En la NBA y la NBA Cup, también el detalle de jugadores. Las dos comparten historial: encender una carga las dos.
- **Topes, por API y por día UTC**: 3.000 consultas de la carga (`SPORTS_HISTORY_DAILY_REQUESTS`; 0 la apaga), y se detiene si quedan 2.500 o menos del plan (`x-ratelimit-requests-remaining`). Por corrida, 150 por API.
- Un partido con sus estadísticas, o cuyo resultado ya se pidió 48 horas o más después de jugado, no se vuelve a pedir. En la NBA, uno con su detalle, o cuyo detalle ya se pidió 7 días o más después.
- Volver a encender una liga revisa su historial otra vez: cuesta las listas (unas 4 consultas) y lo que falte.
- Un partido cuya consulta falla se deja para otra pasada (a las 6 horas); a la tercera se guarda sin estadísticas y no frena a la liga.
- El script manual usa el mismo código: salta lo guardado y respeta la reserva, pero no el tope diario.
- `/admin/deportes` muestra, por liga encendida: cargando (cuántos partidos van), completo, o en pausa por el tope del día.
- Los estados de api-sports se leen sin distinguir mayúsculas ("Canc").

## Formas consideradas

1. **En la ingesta, con una tabla por liga** (elegida): usa el candado y la tarea programada que ya existen.
2. Otra tarea en Dokploy: hay que crearla a mano y compite por el candado.
3. Guardar la lista de partidos pendientes: duplica lo que la base ya dice. Volver a pedir las listas cuesta unas 4 consultas por corrida y siempre está al día.

Descartado con una prueba real (2026-12-14): `/fixtures?ids=` trae 20 partidos por consulta, pero solo las estadísticas del partido completo; `half` no se admite ahí. Las del primer tiempo piden una consulta por partido.

## Fuera de alcance

El tenis (Cito cobra distinto; sigue con el script) y cambiar los modelos.
