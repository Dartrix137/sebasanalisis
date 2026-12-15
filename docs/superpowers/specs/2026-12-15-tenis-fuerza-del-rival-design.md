# Tenis: que cuente la fuerza del rival (diseño)

2026-12-15. Rama `deportes-tenis-fuerza-del-rival`. Lo pidió el usuario: la versión 1 del tenis mide como una moneda
(log loss 0,6925; las casas, 0,6316; un Elo por superficie, 0,6717), por la comprobación del 2026-12-14
(`HOJA_DE_RUTA.md`, "Comprobación en producción de la NBA y del tenis").

**Este archivo se escribió antes de medir.** Las secciones "Protocolo de elección" y "Prueba limpia" no se cambian
después de ver un resultado; lo que salga se agrega abajo, con su fecha.

## Por qué la versión 1 queda en una moneda

Cuenta los puntos que cada jugador gana al saque y al resto, pero no contra quién. Un jugador que ganó el 70 % al
saque contra rivales flojos queda igual que uno que lo ganó contra el top 20. Además, con 90 días de historial (el
límite del plan de Cito), casi todos tienen pocos partidos, y el encogimiento hacia el promedio (300 puntos) los deja a
todos cerca del promedio: las estimaciones salen cerca del 50 %.

## Opciones

| | Qué hace | A favor | En contra |
|---|---|---|---|
| A. Saque y resto contra quién | Ajusta a la vez lo que cada jugador gana al saque y al resto, descontando la fuerza de cada rival (una regresión logística por punto) | Es justo lo que falta; sirve a los cuatro mercados con la misma cadena de Markov | Con 90 días de datos, muchos jugadores siguen con pocos partidos |
| B. Elo por superficie | El ganador sale de un Elo; los juegos y los sets, de la cadena con un saque que reproduzca ese Elo | Ya medido (0,6717) | Con 90 días tampoco alcanza; solo mide quién gana, no por cuánto |
| **C. A con el ranking como punto de partida (la recomendada)** | Como A, pero cada jugador parte de lo que dice su ranking ATP o WTA de esa semana, y sus partidos lo corrigen | El ranking resume 12 meses de resultados, lo que no tenemos por el límite de Cito; un jugador con pocos partidos ya no queda en el promedio | Hay que guardar el ranking de cada partido (migración e ingesta) |
| D. Promediar con la cuota | Mezclar la estimación con la probabilidad de la casa | Lo más cercano al mercado | Ya se le ofreció al usuario y no se eligió; deja de ser un modelo propio |

## Protocolo de elección (fijado antes de medir)

- **Datos**: los partidos de Cito del diagnóstico (`backend/data/sports/diagnostico-2026-12-14/tenis.json`, del 21 de
  septiembre al 13 de diciembre de 2026), con los mismos filtros de la ingesta (ATP y WTA, individuales, sin ITF).
  Historial: terminados y retirados, con sus puntos al saque.
- **Ventana de elección**: los partidos terminados **del 19 de octubre al 8 de noviembre de 2026** con cuota de cierre
  (promedio de las casas, sin la fuente de contratos entre usuarios). Ninguno se usó en la comprobación del
  2026-12-14, que empezó el 9 de noviembre. El historial de cada día son los partidos de los días anteriores.
- **Candidatos**: la versión 1; A con la penalización `ridge` en {5, 20, 50}; C con la misma rejilla; y el ranking
  solo (C sin efectos de jugador). Cada circuito (ATP, WTA) se ajusta aparte.
- **Medida**: log loss del ganador sobre los partidos que **todos** los candidatos estiman (el mismo conjunto). Se
  informa también cuántos partidos estima cada uno.
- **Se elige** el de menor log loss. Ese candidato y su penalización quedan fijos como la versión 2.

## Prueba limpia (fijada antes de medir)

- **Partidos**: los terminados de ATP y WTA (mismos filtros) **desde el 14 de diciembre de 2026 hasta el 12 de enero
  de 2027**, con cuota de cierre y con estimación de la versión 2. Cada día se ajusta con los partidos anteriores
  (lo que tendría producción).
- **Se informa**: log loss de la versión 2, de una moneda, de las casas y del Elo por superficie; las diferencias
  versión 2 − moneda y versión 2 − casas con su intervalo del 95 % (bootstrap de 10.000 remuestreos por partido); y lo
  que habría recomendado con la regla del producto (`edge` ≥ 0,05, cuota ≤ 2,50, mayor diferencia), con su ROI y los
  aciertos estimados contra los reales.
- **Referencia propuesta para "mejora lo suficiente"**: el intervalo de versión 2 − moneda entero bajo cero, y
  versión 2 − casas de 0,02 o menos. Una lectura antes del 12 de enero es solo una lectura: no cambia la versión 2.
- **El tenis sale sí o sí** (decidido por el usuario el 2026-12-15): la medición del 12 de enero ya no decide si sale.
  Se corre igual y se informa tal cual, pase o no la referencia.
- **No valida el mercado**: no es el criterio de §8.5. El informe de la versión 2 sigue diciendo "sin medir".

## Elección: resultados (2026-12-15)

Ventana del 19 de octubre al 8 de noviembre: 1.313 partidos con cuota; 521 los estiman todos los candidatos.

| Candidato | Log loss (521 comunes) | Partidos que estima |
|---|---|---|
| Moneda | 0,6931 | |
| Casas | 0,6207 | |
| Versión 1 | 0,6937 | 521 |
| A, `ridge` 5 / 20 / 50 | 0,7111 / 0,6997 / 0,6881 | 605 |
| C, `ridge` 5 / 20 / 50 | 0,7252 / 0,6933 / **0,6679** | 1.313 |
| Ranking solo | 0,6804 | 1.313 |
| (Elo por superficie, referencia) | 0,6841 | |

**Enmienda, anotada antes de ampliar** (2026-12-15): el mejor quedó en el borde de la rejilla (`ridge` 50), y el
ranking solo, que es el límite de C con una penalización infinita, queda peor. El óptimo está entre los dos. Se amplía
la rejilla de C a {100, 200, 400, 800} **en la misma ventana de elección**, con la misma regla (menor log loss sobre
los comunes). La prueba limpia no se ha tocado.

Rejilla ampliada de C, en la misma ventana: `ridge` 100 → 0,6543; **200 → 0,6502**; 400 → 0,6546; 800 → 0,6625. **Se
elige C con `ridge` 200** (versión 2, `tennis_ranked`). Sobre los 1.313 partidos de la ventana (no solo los comunes):
0,6333, contra 0,5860 de las casas. Se pasa de confiada entre el 60 y el 80 %: donde dice 65 %, pasó el 57 %; donde dice
75 %, el 66 %.

**Lo que cambia al pasar a producción** (no a la elección): el calendario de Cito no trae el ranking (comprobado el
2026-12-15; sí lo traen el resultado y el historial). El partido por jugar va con el último ranking de cada jugador en
el historial, y sin ninguno no se estima ("equipo"). El historial son los terminados, sin los retiros, como la
versión 1.

## Prueba limpia: lecturas

| Fecha | Partidos | Versión 2 | Moneda | Casas | Versión 2 − casas (IC 95 %) |
|---|---|---|---|---|---|
| 2026-12-15 (lectura temprana, 14 y 15 de diciembre) | 50 | 0,6763 | 0,6931 | 0,6839 | −0,0076 [−0,1112, +0,0847] |

Con 50 partidos no se distingue nada: el intervalo es diez veces la diferencia que se busca. La medición que cuenta es
la del 12 de enero de 2027 (`backend/data/sports/diagnostico-2026-12-15/tenis_prueba.py`, fuera de git); ya no decide si el tenis sale (decidido por el usuario el 2026-12-15).
