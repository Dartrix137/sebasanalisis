# NBA: que el cálculo de puntos siga más rápido el nivel de anotación (diseño)

2026-12-15. Rama `deportes-tenis-fuerza-del-rival` (la misma entrega que el tenis). Lo pidió el usuario: esta temporada
el modelo de puntos (`points_normal`, versión 1) estima 3,6 puntos de más por partido, porque la anotación de la liga
bajó de unos 233 a unos 225 puntos y el modelo la sigue despacio (`xi` 0,004: un partido de hace 6 meses pesa la
mitad). Eso empuja las recomendaciones de puntos hacia "más de". Mercados: total del partido y de la primera mitad,
puntos por equipo y hándicap.

**Este archivo se escribió antes de medir.** Las secciones "Protocolo de elección" y "Prueba limpia" no se cambian
después de ver un resultado.

## Opciones

| | Qué hace | A favor | En contra |
|---|---|---|---|
| A. Olvidar más rápido todo | Subir `xi` (0,01 o 0,02) | Un cambio de un número | La fuerza de cada equipo sale de menos partidos: más ruido |
| **B. Nivel de la liga aparte (la recomendada)** | La fuerza de cada equipo sigue con `xi` 0,004, pero el nivel general de anotación se vuelve a centrar con los partidos recientes (`level_xi`, más rápido) | Corrige justo el sesgo sin volver ruidosos a los equipos | Un parámetro más |
| C. Quitar la pretemporada del historial | No contar los partidos de preparación | Datos más limpios | API-Basketball no marca la pretemporada en lo que guardamos; no ataca el sesgo de la temporada regular |

## Protocolo de elección (fijado antes de medir)

- **Datos**: la NBA de API-Basketball del diagnóstico (`backend/data/sports/diagnostico-2026-12-14/nba_12_*.json`),
  2023-24 y 2024-25. Historial como en producción: todos los partidos de la liga, también los de pretemporada.
- **Ventana de elección**: los partidos de temporada regular y playoffs de **2024-25** (equipos con 40 o más partidos
  en la temporada, desde el inicio de la temporada regular). El diagnóstico del 2026-12-14 midió el modelo en 2025-26
  y 2026-27: 2024-25 no se usó. Ajuste diario con los partidos anteriores al día.
- **Candidatos**: la versión 1 (`xi` 0,004); A con `xi` 0,01 y 0,02; B con `xi` 0,004 y `level_xi` 0,02, 0,05 y 0,1.
- **Medida**: error cuadrático medio de los puntos de cada equipo (local y visitante) en el partido completo. Se
  informan también el sesgo del total y su error cuadrático medio.
- **Se elige** el de menor error cuadrático medio por equipo. Queda fijo como la versión 2 de los tres mercados de
  puntos (y la primera mitad del total, con el mismo cambio).

## Prueba limpia (fijada antes de medir)

- **Partidos**: los de temporada regular de la NBA y la NBA Cup **desde el 14 de diciembre de 2026 hasta el 12 de
  enero de 2027**, con el historial anterior a cada día.
- **Se informa**: el sesgo del total (media de lo estimado menos lo real) con su intervalo del 95 %, y el error
  cuadrático medio por equipo y del total, de la versión 2 y de la versión 1; y, si hay líneas de cierre de las casas
  en la base, el sesgo de la línea del total para comparar.
- **Referencia propuesta** (la decisión es del usuario): el intervalo del sesgo del total de la versión 2 contiene el
  cero, y su error cuadrático medio no es peor que el de la versión 1.
- **No valida el mercado**: el informe de la versión 2 sigue diciendo "sin medir".

## Elección: resultados (2026-12-15)

Temporada 2024-25, 1.314 partidos, ajuste diario.

| Candidato | ECM por equipo | Sesgo del total | ECM del total |
|---|---|---|---|
| Versión 1 (`xi` 0,004) | 137,88 | −0,77 | 343,6 |
| **A, `xi` 0,01** | **134,93** | −1,02 | 335,1 |
| A, `xi` 0,02 | 135,36 | −0,79 | 334,9 |
| B, `level_xi` 0,02 | 137,92 | −0,50 | 343,7 |
| B, `level_xi` 0,05 | 137,36 | −0,06 | 341,5 |
| B, `level_xi` 0,1 | 137,07 | +0,04 | 340,3 |

**Se elige A con `xi` 0,01** por la regla fijada. B, la recomendada, deja el sesgo medio más cerca de cero, pero mejora
menos el error de cada partido: no gana. Lo que ninguno corrige: en los playoffs (mayo y junio) todos estiman de más
(de 4 a 15 puntos), porque se anota menos y el modelo no distingue playoffs.

## Prueba limpia: lecturas

| Fecha | Partidos | Sesgo del total, versión 1 | Sesgo del total, versión 2 | ECM por equipo (v1 / v2) |
|---|---|---|---|---|
| 2026-12-15 (lectura temprana) | 13 | −1,2 [−8,3, +5,9] | −2,8 [−10,7, +5,0] | 83,8 / 98,5 |

Con 13 partidos no se distingue nada. La medición que cuenta es la del 12 de enero de 2027
(`backend/data/sports/diagnostico-2026-12-15/nba_prueba.py`, fuera de git; los datos se bajan con
`nba_baja_prueba.py`, dos consultas).
