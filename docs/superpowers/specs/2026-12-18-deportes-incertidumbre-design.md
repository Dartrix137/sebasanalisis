# Deportes: incertidumbre de la estimación (descartada)

**Estado: descartada por el usuario el 2026-12-18.** No se construye ninguna de las opciones: ni el rango en la tarjeta ni el filtro de «incertidumbre elevada». Queda como registro de lo que se evaluó. Si algún día se retoma, la opción elegida la revisa antes el agente `revisor-estadistico`, y si cambia qué se recomienda, se vuelve a medir con el backtest.

## Qué piden los requerimientos del cliente

- La tarjeta muestra la «probabilidad estimada **e incertidumbre**».
- «No apostar» también cuando «exista incertidumbre elevada».
- La validación «reporta intervalos de incertidumbre» (eso ya está: los informes de backtest traen su intervalo bootstrap).
- La publicación aplica filtros configurables «de cobertura, frescura, incertidumbre y validación». La frescura ya está (cuotas de más de 6 horas, 2026-12-18).

Hoy la tarjeta muestra una sola cifra de estimación, sin rango.

## Qué no hay que hacer

- **No inventar un rango que parezca riguroso sin serlo.** Un intervalo que no se calibró contra datos fuera de muestra sería maquillaje, y la regla del proyecto es informar las cosas tal cual.
- **No convertir el rango en un veredicto por opción** («esta opción se distingue del azar»): con cientos de opciones por día, alguna lo parecería siempre. Es la misma regla del intervalo de Wilson en la ruleta.
- No mezclarlo con el nivel: el nivel mide cuánto supera la cuota a la estimación, y la incertidumbre, cuánto podría moverse la estimación.

## Opciones

### A. Rango por remuestreo del historial (bootstrap de los parámetros)

Se reajusta el modelo de la liga con remuestreos del historial (por partido) y se calcula la estimación con cada ajuste; el rango es el percentil 5–95 de esas estimaciones.

- A favor: es la incertidumbre del propio modelo, por opción y por partido; vale para todos los modelos (Dixon-Coles, conteos, Elo, Markov, jugadores).
- En contra: **caro**. Un ajuste de la NBA tarda segundos; 200 remuestreos por liga son minutos. Habría que precalcularlo en la ingesta (por liga y día, con la caché de ajustes) y no al consultar. Tampoco mide el error de especificación del modelo (que el modelo sea el equivocado), que es justo lo que se vio en el tenis v1.

### B. Rango por tamaño de muestra (aproximación analítica)

Un intervalo tipo Wilson sobre la estimación, con un «tamaño de muestra efectivo» que sale del historial usado (partidos del equipo o del jugador, con su peso por recencia).

- A favor: barato, se calcula al consultar.
- En contra: es una aproximación. El tamaño efectivo no es igual en un Dixon-Coles que en un Markov, y habría que justificarlo modelo por modelo. Riesgo alto de un rango que parezca más preciso de lo que es.

### C. Rango por calibración fuera de muestra (recomendada)

Con las recomendaciones ya liquidadas (y con el tramo A donde lo hay), se mide, por mercado y por tramo de estimación (por ejemplo 50–60 %, 60–70 %…), cuánto se cumplió en realidad, con su intervalo bootstrap. La tarjeta muestra la estimación y, al lado, «en este mercado, las estimaciones de este tramo se cumplieron entre X % e Y %».

- A favor: es lo más honesto: mide el error real, incluido el de especificación. Barato al consultar (una tabla por mercado, recalculada cada día). Se entiende sin saber estadística.
- En contra: necesita datos liquidados. Al principio habrá mercados y tramos sin suficientes casos: la tarjeta diría «todavía sin datos suficientes para el rango», que es lo correcto. Es incertidumbre del mercado y del tramo, no de la opción puntual.

### Opción híbrida

C en la tarjeta (lo que se cumplió), y A solo en el informe del admin, precalculado, para comparar.

## El filtro de «incertidumbre elevada»

Cualquiera de las tres da un rango. El filtro sería: **No apostar si la parte baja del rango de la estimación ya no llega a la cuota mínima** (o, con C, si el tramo no tiene datos suficientes). Eso **cambia qué se recomienda**: habrá menos recomendaciones. Antes de encenderlo hay que medir con el backtest cuántas se pierden y qué pasa con el resultado, como pide la regla de `Z_MAX` en la ruleta. Se propone dejarlo **apagado por defecto y editable por mercado en el admin**, como el tope de cuota.

## Preguntas para el usuario

1. ¿Qué opción: A, B, C o la híbrida? La recomendada es **C**.
2. Con C: ¿cuántos casos liquidados mínimos por tramo antes de mostrar el rango? Propuesta: 50.
3. ¿El filtro de incertidumbre se construye ya (apagado por defecto) o solo el rango en la tarjeta?
4. ¿Entra para el 15 de enero o después? C con pocos datos liquidados mostrará «sin datos suficientes» en casi todo durante las primeras semanas.

## Tamaño

- Rango C en la tarjeta: mediano (cálculo puro con tests, una tabla diaria, API y pantalla).
- Filtro: chico encima de C, más la medición con el backtest.
- A: grande (precálculo en la ingesta y su costo de cómputo).
