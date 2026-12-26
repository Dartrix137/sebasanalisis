# Deportes: datos y cuotas (bloque A de las correcciones del cliente)

**Fecha:** 2026-12-23. **Estado:** aprobado por el usuario el 2026-12-23. Las tres entregas están construidas. El plan general ya está aprobado (`docs/superpowers/plans/2026-12-23-correcciones-del-cliente.md`). Los puntos marcados *(criterio propio)* los completó el diseño y el usuario puede corregirlos.

## Para qué

El cliente ve partidos sin análisis y no sabe si falla la aplicación o si todavía no hay cuotas. Además pide unas 38 ligas de fútbol más, y con una consulta de cuotas por partido no caben en el plan contratado.

**Objetivo:** que cada partido diga en qué estado está y desde cuándo, que la recomendación del día salga con los datos completos, y que las ligas nuevas quepan.

**No es objetivo:** pantallas nuevas (bloque D), encender ligas (B), mercados nuevos (C), panel de administración (F). Este bloque deja listos los datos que esos usan.

**Sería un fracaso:** mostrar como vigente una cuota que no lo es, confundir "el proveedor falló" con "no hay cuotas", o dejar deportes sin consultas a mitad del día.

## Enfoques

| | Qué es | Por qué sí o no |
|---|---|---|
| **A. Cuotas en bloque dentro del job actual** | El mismo job de 15 minutos pide el día entero (fútbol) o la liga entera (baloncesto) | **Propuesto.** Un solo candado, sin tareas nuevas que programar, y el gasto casi no crece con las ligas |
| B. Seguir por partido, más espaciado | Una consulta por partido cada 6 o 12 horas | Las cuotas vencen a las 6 horas: medio calendario saldría vencido |
| C. Un job por tipo de dato | Calendario, cuotas y resultados por separado | Tres candados y tres tareas que coordinar, sin ahorrar consultas |

## Reglas

### Cuotas

- **Fútbol:** `/odds?date=` por cada día UTC de la ventana de 72 horas, todas las páginas. **Baloncesto:** `/odds?league=&season=`, solo de las ligas con partidos en la ventana. **Tenis:** sigue por partido; Cito cobra distinto y no se tocó.
- Cada 3 horas en el fútbol, como hoy. En el baloncesto, cada hora *(criterio propio: es una consulta por liga y las cuotas de la NBA aparecen el mismo día)*.
- **El bloque llega con retraso** *(encontrado al construir, 2026-12-23)*. El proveedor actualiza las cuotas más o menos cada 4 horas, y más de una hora después el bloque todavía traía las anteriores en partidos cuya consulta propia ya tenía las nuevas. Por eso **los partidos que empiezan en menos de 3 horas se piden uno por uno, cada hora**. Los demás, en bloque.
- **Un bloque a medias no cuenta.** Si falla una página, no se marca ningún partido como consultado y la corrida siguiente repite.
- Un partido que no viene en un bloque completo queda consultado y sin cuotas nuevas. Las que tenía siguen hasta vencer a las 6 horas, como hoy.
- Se guarda cuándo apareció la primera cuota de cada partido (`sports_events.first_odds_at`), para saber con cuánta anticipación publica cada liga.
- **Antes de reemplazar la forma actual**, se comparan las dos en los mismos partidos con la API real: mismas casas, mercados, líneas y valores.

### Calendario

- Siete días. De hoy a +3, cada 15 minutos; de +4 a +7, cada 6 horas.
- Las cuotas se siguen pidiendo solo a 72 horas. Más allá el partido dice "Pendiente de análisis".

### Registro de sincronización

- Una fila por deporte y tipo (calendario, resultados, cuotas): última correcta, último error y consultas del día (`sports_sync_status`). El mensaje de error nunca lleva la llave ni la URL.
- Si un tipo pasa de su plazo sin una corrida correcta, un error a GlitchTip: 1 hora el calendario, 6 horas las cuotas *(criterio propio)*.
- Si el job entero deja de correr, no puede avisar de sí mismo. Se ve en la hora de los datos, y el panel del bloque F la muestra.

### Estado de un partido

Se calcula al consultar, nunca se guarda.

| Estado | Cuándo |
|---|---|
| `ready` | Hay cuotas vigentes y al menos un mercado evaluado |
| `pending_odds` | La última consulta no trajo cuotas, o todavía no toca pedirlas |
| `pending_stats` | Hay cuotas, pero ningún mercado tiene historial suficiente |
| `stale_odds` | La última cuota tiene más de 6 horas |

Con el estado viaja la hora real de la última consulta. La **lista** de partidos solo distingue el estado de las cuotas: saber si alcanza el historial pide ajustar los modelos y la haría lenta.

### Análisis preliminar

> Desde el 2026-12-26 (bloque L) va plegado y sin la cuota mínima.

- Con historial y sin cuotas vigentes, el análisis de un partido trae la estimación y la cuota mínima de cada mercado, marcado como preliminar. Sin nivel, sin "Apostar" y sin guardarse como recomendación.
- En los mercados con línea se usa la media línea más pareja según el modelo. Los de jugador no tienen preliminar *(criterio propio: sin cuotas no se sabe a qué jugadores les abren línea)*.

### Recomendación del día

> **Reemplazado el 2026-12-26** (bloque K): una recomendación vigente que se revisa en cada corrida
> (`backend/app/core/sports_daily.py`).

- **Se publica a las 11:00 de Colombia**, por deporte, desde el job. Antes, la respuesta dice "pendiente" con la hora de publicación. Ninguna consulta de un usuario la adelanta.
- Justo antes de publicar se refrescan, uno por uno, los partidos de ese día, también los que no tengan cuotas todavía: el bloque puede venir con retraso.
- Si a las 11:30 el job no la ha publicado, la publica la primera consulta, como hoy. Así un job caído no deja el día vacío.
- Si no hay nada que evaluar, no se congela: se reintenta en cada corrida, como hoy.
- **Entran todos los mercados encendidos** (decisión D1 = A del usuario). Congelada, con su candado y su "No apostar", igual que ahora.
- **Riesgo que queda:** si a las 11:00 la NBA no tiene cuotas y otra liga sí, el baloncesto se publica sin la NBA. La hora es una sola para los tres deportes (`SPORTS_DAILY_HOUR`; al construirla no hizo falta una por deporte), y `first_odds_at` dirá en unos días si hay que mover la del baloncesto.

### Captura para medir

- Una foto por partido, en la última corrida antes del inicio: por cada mercado encendido, su línea principal con la estimación, la cuota, la probabilidad sin margen y la versión del modelo (`sports_market_snapshots`).
- **La línea principal es la de cuotas más parejas, nunca la que más le gusta al modelo**: elegirla por eso inflaría el resultado.
- Se guarda también lo que no se recomendó. No se muestra al cliente.
- **No cambia el criterio de §8.5.** La foto sirve para comparar el modelo con el mercado en todos los partidos; el retorno se sigue midiendo sobre las recomendaciones que vieron los clientes.
- Si el partido se adelanta y no hay corrida antes, no hay foto. No se reconstruye después.

## Gasto estimado al día, con todas las ligas

| Fútbol | Consultas |
|---|---|
| Calendario | ~400 |
| Cuotas (4 días × ~18 páginas × 8) | ~580 |
| Cuotas de los que empiezan pronto (hasta 3 por partido, día fuerte) | ~1.100 |
| Resultados y estadísticas, día fuerte | ~800 |
| **Subtotal, día fuerte** | **~2.900** |
| Historial, solo mientras carga | hasta 3.000 |

El plan da 7.500. Los partidos en vivo gastan aparte, hasta unas 2.900 si alguien los mira todo el día. El historial ya se detiene al quedar 2.500. Las 18 páginas salen de un solo día medido (26 de diciembre): es una estimación, y el registro de sincronización dará la cifra real. El baloncesto queda muy por debajo.

## Entregas

1. **Cuotas en bloque, calendario de 7 días, primera cuota y registro de sincronización.** Al desplegarla se pueden encender las ligas (bloque B, tope 4 de enero).
2. **Estados, análisis preliminar y publicación a las 11:00.** Lleva los tipos del cliente API y el texto mínimo de las pantallas actuales.
3. **Captura para medir.**

Cada una es un PR con sus tests y, si toca la base, una migración que sube y baja en una base desechable.

## Cómo se comprueba

- Tests: página que falla a mitad del bloque, partido ausente del bloque, partido cerca de medianoche UTC, corrida repetida sin duplicar cuotas.
- Tests: consulta a las 10:59, publicación a las 11:00, job caído a las 11:30, dos publicaciones a la vez.
- Los cuatro casos del cliente (p. 13): sin cuotas, cuotas vencidas, sin opción favorable y dato completo.
- Con la API real: la comparación de las dos formas y el gasto de un día completo.

## Lo que queda a quien lo construya

Nombres internos, forma de las consultas SQL y reparto en funciones. En producción, si `SPORTS_FIXTURE_DAYS` está puesta en Dokploy, hay que subirla a 7 o quitarla.
