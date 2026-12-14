# Deportes en vivo: goles de fútbol (diseño)

2026-12-14. Rama `deportes-en-vivo`. Lo pidió el usuario: "¿se pueden dar recomendaciones de partidos en vivo?".
Eligió empezar ya, solo con fútbol, y la opción B: cualquier minuto desde el inicio.

## Opciones

| | A favor | En contra |
|---|---|---|
| A. Solo el descanso, luego cualquier minuto | La cuota se mueve menos | Dos entregas |
| **B. Cualquier minuto (la elegida)** | Todo junto | La cuota cambia en segundos |
| C. También córners y tarjetas | Más variedad | Lo más largo, y sin datos por minuto para medir |

## Qué hace

- **Dónde**: "Analizar un partido" y "Analizar mi apuesta", con un partido de fútbol que ya empezó. La recomendación
  del día sigue siendo de antes del partido.
- **Mercado**: más y menos goles, del partido y del primer tiempo. Los ajustes son los de `football.goals` (encendido,
  umbral, niveles y cuota máxima, 2,50).
- **Una recomendación o "No apostar"**, con las reglas de siempre (`best_of`) y un umbral más alto: `edge` de 0,10
  como mínimo (`LIVE_MIN_EDGE`), porque el cálculo se desvía hasta 4 puntos.
- **Hasta el minuto 75** (35 en el primer tiempo). En el descanso sí.
- **Se retira** si hay gol (cambia el marcador y se recalcula), si la casa suspende las cuotas o si el dato tiene más
  de 90 segundos.

## El cálculo

    goles que se esperan del partido (de las cuotas de antes del inicio)
      × parte de los goles que suele quedar a ese minuto (curva medida)
    = media de los goles que faltan (Poisson) + los goles ya marcados

**Por qué las cuotas previas y no el modelo de goles.** Se midió con los minutos de gol de 2.885 partidos (Premier, La
Liga, Serie A y Bundesliga, dos años). La curva se ajustó con los partidos hasta septiembre de 2025 y se probó con los
1.216 siguientes que tienen cuota histórica (football-data). Log-verosimilitud por minuto, menor es mejor:

| Punto de partida | Ajuste (491) | Prueba (1.216) |
|---|---|---|
| Promedio de la liga | 1,4250 | 1,4534 |
| Nuestro modelo de goles | 1,4345 | 1,4627 |
| **Cuotas de antes del partido** | **1,4161** | **1,4479** |

Cuotas previas contra nuestro modelo: −0,0148 (IC 95 %: −0,0228 a −0,0068). Contra el promedio de la liga: −0,0056
(−0,0122 a 0,0013), que no se distingue de cero. Con nuestro modelo, "más de" quedaba de 4 a 7 puntos corto en todos los
minutos, y habría recomendado "menos de" sin razón.

Calibración fuera de muestra con las cuotas previas (minutos 10 a 75): cada tramo de probabilidad queda a menos de 4
puntos de la frecuencia real, siempre del lado de "más de" algo corto. El primer tiempo queda a 2 puntos o menos.

Todo lo anterior se midió con la curva ajustada solo hasta septiembre de 2025. La que se usa (`_FIRST_HALF` y
`_SECOND_HALF`) se volvió a ajustar después con los 2.885 partidos.

**Lo que no se midió, y hay que decirlo**: contra las cuotas en vivo. El proveedor no las guarda, así que no hay
historial. El mercado en vivo ve cosas que el cálculo no ve (quién domina, lesiones, cambios). Por eso cada recomendación
emitida se guarda (`mode='live'`) y `/admin/deportes` muestra cómo les va. Nunca se presenta como validado.

**Una comprobación, no una medición** (2026-12-14, una sola lectura de la API con 22 partidos en juego): la estimación de
"más de" quedó en promedio a 3 puntos de la probabilidad de la cuota en vivo (primer tiempo −0,7; descanso +1,3; segundo
tiempo −3,2, con 13 líneas). Con la regla del producto se recomendaba en 1 de los 22: lo normal será "No apostar".

Se probó y se descartó: subir o bajar la estimación según los goles que van (no mejora) y tratar aparte los partidos con
expulsado (los goles que faltan no cambian de forma apreciable).

## Los datos

- `GET /odds/live` de API-Football: una consulta trae todos los partidos en juego, con minuto, marcador, si las apuestas
  están bloqueadas y las cuotas. Solo devuelve una casa.
- **Nadie la pide de más**: se consulta cuando alguien mira un partido en vivo y la última tiene 30 segundos o más
  (`SPORTS_LIVE_SECONDS`; 0 lo apaga), y lo que llega sirve a todos. Nunca baja de las 2.500 consultas reservadas para la
  ingesta (`DAY_RESERVE`). Un reclamo en `sports_live_fetches` impide dos consultas a la vez, y la llamada va sin una
  transacción abierta.
- Se guarda solo la última foto de cada partido (`sports_live_states`).
- Sin cuotas previas guardadas, "información insuficiente".

## Registro de apuestas

- La recomendación en vivo ya está guardada, así que la apuesta apunta a ella. Con otra cuota se vuelve a evaluar con el
  partido como va en ese momento.
- Una simulada en vivo solo se registra con la recomendación en vivo y el mismo marcador: anotarla después de un gol la
  inflaría.

## Fuera de alcance

Córners, tarjetas, ganador, baloncesto (su API no da cuotas en vivo) y tenis. Avisos automáticos.

## Piezas

1. `engine/sports/live.py` (puro) y sus tests.
2. `ApiSportsFootball.live()`, el simulado y `get_live_provider()`.
3. Migración: `sports_live_fetches`, `sports_live_states` y `mode='live'`.
4. `core/sports_live.py`: pedir, guardar, evaluar y emitir.
5. API: `live` y `recommendation_id` en el análisis, modo 3 en vivo, registro y desempeño.
6. Pantallas y Playwright.
