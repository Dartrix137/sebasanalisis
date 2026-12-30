# Módulo de deportes: cobertura, costos, licencias y backtest

**Para el cliente.** Estado al 26 de diciembre de 2026, para la entrega del 15 de enero de 2027. Antes de enviarlo, completa los dos datos marcados con **[completar]**.

Este documento responde a los apartados de los requerimientos que piden verificar cobertura, costos, licencias y validación histórica antes de comprometer el alcance. Los resultados del backtest se informan tal cual: ningún mercado de este informe superó al mercado, y ninguno se presenta como validado.

---

## 1. Cobertura: qué mercados hay

| Deporte | Mercado | Periodos | Estado | Medición |
|---|---|---|---|---|
| Fútbol | Goles totales | Partido y primer tiempo | Construido | Tramo A: no pasa (sección 3) |
| Fútbol | Goles totales | Segundo tiempo | Construido (pedido el 24 de diciembre) | Tramo A: no pasa |
| Fútbol | Goles por equipo | Partido, primer y segundo tiempo | Construido (pedido el 24 de diciembre) | Tramo A: pasan los dos del partido; los de cada tiempo, no |
| Fútbol | Córners por equipo | Partido, primer y segundo tiempo | Construido (pedido el 24 de diciembre). Los tiempos, solo en «Analizar mi apuesta» | Tramo A del partido: pasa el local; el visitante, no. Tiempos: sin medir |
| Fútbol | Tiros totales | Partido, primer y segundo tiempo | Construido (pedido el 24 de diciembre). Los tiempos, solo en «Analizar mi apuesta» | Tramo A del partido: no pasa. Tiempos: sin medir |
| Fútbol | Tiros a puerta | Partido, primer y segundo tiempo | Construido (pedido el 24 de diciembre). Los tiempos, solo en «Analizar mi apuesta» | Tramo A del partido: no pasa. Tiempos: sin medir |
| Fútbol | Tiros y tiros a puerta por equipo | Partido, primer y segundo tiempo | Construido (pedido el 24 de diciembre), solo en «Analizar mi apuesta» | Tramo A del partido: pasan los cuatro. Tiempos: sin medir |
| Fútbol | Faltas por equipo | Partido | Construido (pedido el 24 de diciembre), solo en «Analizar mi apuesta» | Tramo A: pasan las dos |
| Fútbol | Amarillas por equipo (sin las rojas) | Partido, primer y segundo tiempo | Construido (pedido el 24 de diciembre), solo en «Analizar mi apuesta» | Tramo A del partido: no pasa ninguno de los dos. Tiempos: sin medir |
| Fútbol | Faltas totales | Partido | Construido. El primer tiempo, solo con la cuota del usuario y sin medir (ver abajo) | Tramo A: pasa |
| Fútbol | Tarjetas amarillas (sin las rojas) | Partido, primer y segundo tiempo | Construido. Los tiempos y las líneas de cuarto (2,25 o 2,75), solo en «Analizar mi apuesta» | Tramo A del partido: no pasa. Tiempos y líneas de cuarto: sin medir |
| Fútbol | Córners totales | Partido, primer y segundo tiempo | Construido. Los tiempos, solo en «Analizar mi apuesta» | Tramo A del partido: no pasa. Tiempos: sin medir |
| Fútbol | Goles en vivo | Partido y primer tiempo, hasta el minuto 75 | Construido (los requerimientos lo dejaban para después) | Sin medir contra cuotas en vivo |
| Fútbol | Ganador (1X2) | Partido | Construido (pedido el 22 de diciembre) | Medido contra las cuotas: **no supera al mercado** (sección 3) |
| Fútbol | Doble oportunidad | Partido | Construido (pedido el 22 de diciembre) | Tramo A: pasa |
| Fútbol | Ambos marcan | Partido | Construido (pedido el 22 de diciembre) | Tramo A: no pasa |
| Fútbol | Empate no válido | Partido | Construido (pedido el 22 de diciembre) | Tramo A: pasa |
| Fútbol | Hándicap asiático, con líneas de cuarto | Partido | Construido (pedido el 22 de diciembre) | Medido contra las cuotas: **no supera al mercado** (sección 3) |
| Fútbol | Intervalos de gol | — | **No construido** (ver abajo) | — |
| Baloncesto | Ganador | Partido | Construido | Tramo A: pasa |
| Baloncesto | Puntos totales | Partido y primera mitad | Construido | Tramo A: pasa en los dos |
| Baloncesto | Puntos por equipo | Partido | Construido | Tramo A: pasa (local y visitante) |
| Baloncesto | Puntos totales | Segunda mitad y cada cuarto | Construido (pedido el 24 de diciembre) | Tramo A, solo con la NBA: pasan la segunda mitad y el tercer cuarto; los otros tres, no |
| Baloncesto | Puntos por equipo | Cada mitad y cada cuarto | Construido (pedido el 24 de diciembre) | Tramo A, solo con la NBA: pasan las dos mitades y el primer cuarto del visitante; los otros siete, no |
| Baloncesto | Hándicap de puntos | Partido | Construido | Tramo A: pasa |
| Baloncesto (NBA) | Rebotes por equipo y asistencias por equipo (2) | Partido | Construidos (pedidos el 24 de diciembre), solo en «Analizar mi apuesta» | Tramo A: pasan los cuatro (local y visitante) |
| Baloncesto (NBA) | Puntos, rebotes y asistencias del jugador, y sus cuatro combinaciones (7) | Partido | Construidos | Tramo A: pasan asistencias y rebotes + asistencias; los otros cinco, no |
| Tenis | Ganador del partido | Partido | Construido | Sin backtest (sección 3) |
| Tenis | Total de juegos | Partido | Construido | Sin backtest |
| Tenis | Total de juegos | Un set | Construido (pedido el 24 de diciembre), solo en «Analizar mi apuesta» | Sin backtest |
| Tenis | Juegos por jugador | Partido y un set | Construido (pedido el 24 de diciembre), solo en «Analizar mi apuesta» | Sin backtest |
| Tenis | Hándicap de juegos | Partido | Construido | Sin backtest |
| Tenis | Total de sets | Partido | Construido (pedido el 24 de diciembre) | Sin backtest |
| Tenis | Ganador de un set | Set | Construido (no estaba en los requerimientos) | Sin backtest |
| Tenis de mesa | Ganador, total de sets, hándicap de sets | — | **No construido** | — |
| Voleibol | Ganador, hándicap de sets, total de sets | — | **No construido** | — |

**Resumen:** de los 28 mercados de los requerimientos originales están construidos los 22 de fútbol, baloncesto y tenis. Faltan los 6 de tenis de mesa y voleibol: el proveedor de fútbol y baloncesto no tiene tenis de mesa, y del voleibol no se encontró un historial con cuotas para medirlo. Los requerimientos ya preveían habilitarlos solo cuando sus fuentes y modelos superen las pruebas. De los cinco mercados de fútbol que se pidieron después, el 22 de diciembre, están construidos los cinco; de los del 24 de diciembre faltan los aces del tenis y los triples de la NBA, que se apartaron por tiempo.

**Solo en «Analizar mi apuesta», con la cuota que escribe el usuario:** los rebotes y las asistencias de cada equipo de la NBA, los juegos de cada tenista y los juegos de un set; los tiros, los tiros a puerta, las faltas y las amarillas de cada equipo, y el primer y el segundo tiempo de los córners, las amarillas y los tiros. De los datos por equipo, por jugador y por set no hay cuotas que sirvan; los tiempos no se han podido medir, porque el historial de la prueba solo trae el partido completo.

**Fuera de la recomendación del día:** cinco series en las que el modelo describió los resultados peor que el promedio de la liga: ambos marcan, los goles del primer tiempo, los del segundo, los del visitante en el primero y los córners del partido. Tampoco entran los tiros ni los tiros a puerta: en la Premier solo una casa daba esas cuotas, y sin otra no se puede descubrir una línea equivocada. Todos sí se revisan en «Analizar un partido» y en «Analizar mi apuesta».

**Qué ligas los traen:** el 26 de diciembre se revisaron las cuotas de 29 partidos de la NBA, 15 de la Euroliga y 10 de la Premier, y los traían. Las ligas menores tienen menos casas y menos mercados: sin cuota, ese mercado no sale en «Analizar un partido» y se evalúa en «Analizar mi apuesta».

**Segunda mitad y último cuarto del baloncesto:** se cuentan y se liquidan sin la prórroga. El proveedor no lo dice; se dedujo de las cuotas. Una casa puede contarla, y la tarjeta lo avisa.

**Intervalos de gol:** el proveedor no da cuotas de ese mercado, y el historial con el que se estima no guarda el minuto de cada gol. Sin esos dos datos no hay nada que comparar.

**Tarjetas:** solo se cuentan las amarillas. El mercado de las casas que suma amarillas y rojas no se usa, porque el proveedor suele mandar vacío el dato de las rojas y no se toma como cero, y porque cada casa puede sumar la roja de otra forma.

**Faltas del primer tiempo:** solo en «Analizar mi apuesta», desde el 30 de diciembre. El 26 de diciembre el proveedor mandaba vacías las faltas de cada tiempo en 154 de 164 equipos. El 30 de diciembre se volvió a medir:

- De 137 partidos de los últimos 11 días, 92 traían el dato. En los meses anteriores casi no está.
- Con el partido en juego, en el segundo tiempo, estaba en los 11 partidos revisados de la Premier y de Escocia. En las demás ligas no se ha comprobado en vivo.
- El proveedor puede retirarlo: uno de los dos partidos que lo traían el 26 ya no lo trae. Por eso se lee y se guarda durante el segundo tiempo.
- En 119 partidos de 18 ligas, el 45,1 % (±1,9) de las faltas cayó en el primer tiempo, sin diferencias entre ligas. La estimación es la del partido completo por esa parte.

No está medida contra resultados ni contra cuotas: el proveedor no publica cuotas de ese mercado. Las del segundo tiempo y las de un equipo por tiempo no se ofrecen.

**Ligas:** en producción hay 12 ligas de fútbol, la NBA y la NBA Cup, con su historial cargado (730 días), y los circuitos ATP y WTA de tenis (sin ITF, dobles ni exhibiciones). El administrador enciende o suspende cada liga y cada mercado.

**Los tres modos** están construidos y responden en los tres deportes: la recomendación del día (por deporte y la mejor entre todos), analizar un partido y analizar mi apuesta, sencilla o combinada. Los tres responden «No apostar» cuando ninguna opción llega a su umbral, cuando faltan datos o cuando la cuota pasa de la máxima.

---

## 2. Proveedores, costos y licencias

| Proveedor | Para qué | Plan y costo | Licencia |
|---|---|---|---|
| **api-sports** (API-Football, API-Basketball y API-NBA) | Calendario, resultados, estadísticas por partido y por jugador, y cuotas antes del partido y en vivo (fútbol) | Plan Pro de cada una de las tres APIs, comprado el 10 de diciembre de 2026: 7.500 consultas al día por API, sin renovación automática. Costo: **[completar con el de la compra]** | Sus términos no dicen si permiten el uso comercial en un producto de pago ni mostrar sus cuotas. Se pidió por escrito y no llegó; se decidió usarlo igual (3 de diciembre). Es un riesgo que asume la plataforma |
| **TennisAPI.dev** (Cito) | Tenis: calendario, resultados, estadísticas de saque, ranking y cuotas | Pro mensual, 59 USD al mes (472 USD al año en el plan anual, que no se compró) | La más explícita: permite el uso comercial, mostrar los datos en el producto propio y las herramientas para apostadores individuales; prohíbe la redistribución. **No es una fuente oficial**: compila fuentes públicas sin garantía. La plataforma nunca presenta sus datos como oficiales |
| football-data.co.uk | Historial de resultados y cuotas de cierre del fútbol, solo para el backtest | Gratis | Sus avisos no dicen nada sobre el uso de los datos. Se usa solo de forma interna, sin redistribuir ni mostrar nada al cliente |

**Casas de apuestas:** ningún proveedor cubre las casas colombianas. Por eso la tarjeta muestra, además de la cuota consultada (el promedio de las casas del proveedor, con su hora), la **cuota mínima** desde la que se recomienda y la **cuota justa estimada**, para que el usuario compare con la de su casa. En «Analizar mi apuesta» el usuario escribe la cuota real de su casa.

**Cuotas vencidas:** antes del partido no se evalúa una cuota que el proveedor no confirmó en las últimas 6 horas; la pantalla dice desde cuándo no se actualiza.

**Costo total mensual:** **[completar]** = api-sports (tres APIs) + 59 USD de Cito. No incluye el servidor ni el correo, que ya paga la plataforma.

---

## 3. Informe del backtest

### Cómo se midió

- Separación cronológica: el modelo se ajusta solo con partidos anteriores a cada uno que se evalúa; las temporadas de prueba no se usaron para elegir nada.
- Medida principal: el log loss (qué tan bien describe la estimación lo que pasó; menos es mejor), con su intervalo de confianza corregido por comparaciones múltiples.
- El criterio se fijó antes de correr nada y no se cambió después de ver los resultados.
- Hay dos criterios. **Con cuotas históricas**, el modelo tiene que describir los resultados mejor que el mercado sin margen y dar un retorno positivo. **Sin cuotas históricas** (la mayoría de los mercados), el tramo A compara contra una línea base simple, el promedio de la liga; pasarlo **no valida** el mercado: solo lo deja entrar al tramo B, un piloto con cuotas reales.

### Fútbol, resultado del partido (1X2): no supera al mercado

Cinco ligas (Inglaterra, España, Italia, Alemania y Francia), de 2015/16 a 2025/26; validación en 2022/23 y 2023/24. El mejor modelo (Dixon-Coles) describe los resultados **peor** que el mercado: log loss 0,989 contra 0,966 (diferencia +0,023, intervalo del 95 % [+0,017, +0,029]). El retorno de sus recomendaciones a la cuota de cierre fue −13,6 % (intervalo del 95 % [−19,1 %, −7,9 %]).

El 1X2 se ofrece desde el 24 de diciembre porque se pidió, con este mismo resultado: **no supera al mercado**, y no se presenta como validado. La doble oportunidad y el empate no válido salen de la misma estimación, así que este resultado también cuenta para leerlos. Con el umbral y la cuota máxima que usa la plataforma (0,05 y 2,50), el retorno en esa misma validación fue −4,8 % (intervalo del 95 % [−12,0 %, +2,5 %]); la cuota máxima se decidió después de ver esos datos, así que no cuenta como mejora.

### Tramo A, fútbol y baloncesto

Diferencia de log loss entre el modelo y la línea base, en las dos últimas temporadas (negativa = el modelo describe mejor que el promedio de la liga). Fútbol: football-data, prueba 2024/25 y 2025/26. Baloncesto: NBA, prueba 2023-24 y 2024-25.

| Mercado | Partidos | Diferencia | Intervalo | Tramo A |
|---|---|---|---|---|
| Fútbol, goles del partido | 3.431 | −0,0022 | [−0,0126, +0,0081] | No pasa |
| Fútbol, goles del primer tiempo | 3.430 | +0,0053 | [−0,0039, +0,0148] | No pasa |
| Fútbol, córners | 3.401 | +0,0019 | [−0,0081, +0,0117] | No pasa |
| Fútbol, faltas | 3.401 | −0,0369 | [−0,0538, −0,0199] | Pasa |
| Fútbol, amarillas | 3.401 | −0,0045 | [−0,0169, +0,0072] | No pasa |
| Fútbol, doble oportunidad | 3.431 | −0,0465 | [−0,0567, −0,0363] | Pasa |
| Fútbol, ambos marcan | 3.431 | +0,0039 | [−0,0049, +0,0125] | No pasa |
| Fútbol, empate no válido | 3.431 | −0,0860 | [−0,1045, −0,0674] | Pasa |
| Baloncesto, ganador | 2.626 | −0,0725 | [−0,0938, −0,0507] | Pasa |
| Baloncesto, total del partido | 2.626 | −0,0432 | [−0,0595, −0,0263] | Pasa |
| Baloncesto, total de la primera mitad | 2.626 | −0,0274 | [−0,0417, −0,0133] | Pasa |
| Baloncesto, puntos del local | 2.626 | −0,0486 | [−0,0648, −0,0319] | Pasa |
| Baloncesto, puntos del visitante | 2.626 | −0,0458 | [−0,0627, −0,0284] | Pasa |
| Baloncesto, hándicap | 2.626 | −0,0735 | [−0,0900, −0,0553] | Pasa |

Los tres últimos de fútbol se midieron el 24 de diciembre, con un intervalo más exigente (99,55 %) porque ya son 11 los mercados de fútbol; la línea base no distingue a un equipo de otro, así que pasarla dice poco frente a una casa. En ambos marcan el modelo se inclina de más hacia el «no»: en los 506 partidos en que lo estimó en 58 % o más, su media fue 62 % y se cumplió el 51 %.

Cómo leerlo: en el baloncesto la línea base es débil (el promedio de la liga deja casi la mitad de los partidos a cada lado de la línea), así que pasar el tramo A ahí dice poco frente a una casa de apuestas, que es lo que mediría el tramo B. Las faltas, los córners y las amarillas del primer tiempo no se midieron: el historial usado no trae ese dato.

### Tramo A, mercados por equipo y por período

Medidos el 26 de diciembre, en una sola corrida y con el criterio fijado antes. El intervalo es más exigente (99,75 % en fútbol y 99,83 % en baloncesto) porque son más series. Fútbol, prueba 2024/25 y 2025/26; NBA, 2024-25 y 2025-26. **Pasan 10 de 26**, y ninguno está medido contra las cuotas de las casas.

| Mercado y período | Partidos | Diferencia | Intervalo | Tramo A |
|---|---|---|---|---|
| Fútbol, goles de los dos, segundo tiempo | 3.430 | +0,0045 | [−0,0051, +0,0146] | No pasa |
| Fútbol, goles del local, partido | 3.431 | −0,0387 | [−0,0547, −0,0217] | Pasa |
| Fútbol, goles del visitante, partido | 3.431 | −0,0200 | [−0,0357, −0,0038] | Pasa |
| Fútbol, goles del local, primer tiempo | 3.430 | −0,0168 | [−0,0322, +0,0018] | No pasa |
| Fútbol, goles del visitante, primer tiempo | 3.430 | +0,0016 | [−0,0116, +0,0149] | No pasa |
| Fútbol, goles del local, segundo tiempo | 3.430 | −0,0090 | [−0,0229, +0,0048] | No pasa |
| Fútbol, goles del visitante, segundo tiempo | 3.430 | −0,0086 | [−0,0213, +0,0053] | No pasa |
| Fútbol, córners del local, partido | 3.401 | −0,0298 | [−0,0483, −0,0115] | Pasa |
| Fútbol, córners del visitante, partido | 3.401 | −0,0127 | [−0,0300, +0,0064] | No pasa |
| Baloncesto, puntos de los dos, segunda mitad | 2.629 | −0,0290 | [−0,0444, −0,0135] | Pasa |
| Baloncesto, puntos de los dos, primer cuarto | 2.629 | −0,0044 | [−0,0183, +0,0086] | No pasa |
| Baloncesto, puntos de los dos, segundo cuarto | 2.629 | −0,0075 | [−0,0187, +0,0042] | No pasa |
| Baloncesto, puntos de los dos, tercer cuarto | 2.629 | −0,0180 | [−0,0317, −0,0042] | Pasa |
| Baloncesto, puntos de los dos, último cuarto | 2.629 | −0,0061 | [−0,0186, +0,0062] | No pasa |
| Baloncesto, puntos del local, primera mitad | 2.629 | −0,0204 | [−0,0354, −0,0046] | Pasa |
| Baloncesto, puntos del visitante, primera mitad | 2.629 | −0,0296 | [−0,0445, −0,0141] | Pasa |
| Baloncesto, puntos del local, segunda mitad | 2.629 | −0,0264 | [−0,0413, −0,0113] | Pasa |
| Baloncesto, puntos del visitante, segunda mitad | 2.629 | −0,0209 | [−0,0367, −0,0063] | Pasa |
| Baloncesto, puntos del local, primer cuarto | 2.629 | −0,0063 | [−0,0195, +0,0075] | No pasa |
| Baloncesto, puntos del visitante, primer cuarto | 2.629 | −0,0184 | [−0,0315, −0,0057] | Pasa |
| Baloncesto, puntos del local, segundo cuarto | 2.629 | −0,0077 | [−0,0192, +0,0040] | No pasa |
| Baloncesto, puntos del visitante, segundo cuarto | 2.629 | −0,0060 | [−0,0178, +0,0065] | No pasa |
| Baloncesto, puntos del local, tercer cuarto | 2.629 | −0,0115 | [−0,0250, +0,0026] | No pasa |
| Baloncesto, puntos del visitante, tercer cuarto | 2.629 | −0,0125 | [−0,0256, +0,0014] | No pasa |
| Baloncesto, puntos del local, último cuarto | 2.629 | −0,0023 | [−0,0138, +0,0099] | No pasa |
| Baloncesto, puntos del visitante, último cuarto | 2.629 | −0,0060 | [−0,0175, +0,0056] | No pasa |

En dos series, los goles del segundo tiempo y los del visitante en el primero, el modelo describió los resultados algo peor que el promedio de la liga. El modelo exagera en los extremos, en los cuartos del baloncesto y también en el fútbol, incluso en series que pasan: cuando se apartó 10 puntos o más del promedio de la liga, en los goles del visitante estimó 70 % de media y se cumplió el 65 %, y en el último cuarto, 65 % y 60 %. Los del baloncesto se midieron solo con la NBA, que juega cuartos de 12 minutos.

### Tramo A, tiros y datos por equipo del fútbol

Medidos el 26 de diciembre, en una sola corrida y con el criterio fijado antes; intervalo al 99,83 % (corregido por 30 series). Solo el partido completo: el historial usado no trae esos datos por tiempo. **Pasan 6 de 10**, y ninguno está medido contra las cuotas de las casas.

| Mercado | Partidos | Diferencia | Intervalo | Tramo A |
|---|---|---|---|---|
| Fútbol, tiros de los dos | 3.401 | −0,0096 | [−0,0241, +0,0055] | No pasa |
| Fútbol, tiros a puerta de los dos | 3.401 | −0,0031 | [−0,0176, +0,0122] | No pasa |
| Fútbol, tiros del local | 3.401 | −0,0730 | [−0,0968, −0,0500] | Pasa |
| Fútbol, tiros del visitante | 3.401 | −0,0561 | [−0,0791, −0,0328] | Pasa |
| Fútbol, tiros a puerta del local | 3.401 | −0,0488 | [−0,0698, −0,0274] | Pasa |
| Fútbol, tiros a puerta del visitante | 3.401 | −0,0412 | [−0,0598, −0,0219] | Pasa |
| Fútbol, faltas del local | 3.401 | −0,0421 | [−0,0605, −0,0223] | Pasa |
| Fútbol, faltas del visitante | 3.401 | −0,0405 | [−0,0595, −0,0210] | Pasa |
| Fútbol, amarillas del local | 3.401 | −0,0014 | [−0,0146, +0,0116] | No pasa |
| Fútbol, amarillas del visitante | 3.401 | −0,0062 | [−0,0190, +0,0071] | No pasa |

También aquí el modelo exagera en los extremos: cuando se apartó 10 puntos o más del promedio de la liga, en los tiros del partido estimó 68 % de media y se cumplió el 62 %, y en los tiros a puerta, 68 % y 60 %.

### Tramo A, rebotes y asistencias por equipo de la NBA

Medidos el 26 de diciembre, en una sola corrida y con el criterio fijado antes; intervalo al 99,85 % (corregido por 33 series). El dato es la suma de los jugadores de cada equipo. **Pasan los 4**, y ninguno está medido contra las cuotas de las casas.

| Mercado | Partidos | Diferencia | Intervalo | Tramo A |
|---|---|---|---|---|
| Rebotes del local | 2.643 | −0,0294 | [−0,0494, −0,0095] | Pasa |
| Rebotes del visitante | 2.643 | −0,0344 | [−0,0516, −0,0164] | Pasa |
| Asistencias del local | 2.643 | −0,0579 | [−0,0810, −0,0358] | Pasa |
| Asistencias del visitante | 2.643 | −0,0740 | [−0,0955, −0,0531] | Pasa |

A unos partidos (95 de 1.322 en 2025-26) les faltan jugadores en el detalle del proveedor. El sistema no los usa para estimar ni para liquidar: una apuesta en uno de ellos se devuelve. Sin ellos, los cuatro mercados siguen pasando.

### Hándicap asiático del fútbol, contra las cuotas de cierre

Medido el 26 de diciembre, en una sola corrida y con el criterio fijado antes: cinco ligas, temporadas 2024/25 y 2025/26, 3.431 partidos. **No supera al mercado.** El modelo describió los resultados peor que las cuotas (+0,0190 [+0,0129, +0,0252]), y las 1.735 apuestas que habría recomendado perdieron en promedio el 7,3 % de lo apostado (entre el 3,2 y el 11,4 %). Describió mejor que el promedio de la liga, así que por la regla fijada entra en la recomendación del día, como los demás mercados encendidos. No se presenta como validado. Se midió solo la línea principal de cada partido; las otras líneas que publican las casas no están medidas.

### Tramo A, jugadores de la NBA

API-NBA, temporadas 2022-23 a 2025-26, prueba en las dos últimas (2.352 partidos, 27.281 filas de jugador); línea base: el promedio del jugador en la temporada hasta la fecha; el intervalo se calcula remuestreando partidos, porque los jugadores de un mismo partido no son independientes.

| Mercado | Diferencia | Intervalo | Tramo A |
|---|---|---|---|
| Puntos | +0,0009 | [−0,0053, +0,0076] | No pasa |
| Rebotes | −0,0011 | [−0,0067, +0,0042] | No pasa |
| Asistencias | −0,0103 | [−0,0158, −0,0050] | Pasa |
| Puntos + rebotes | −0,0001 | [−0,0068, +0,0070] | No pasa |
| Puntos + asistencias | +0,0003 | [−0,0067, +0,0074] | No pasa |
| Rebotes + asistencias | −0,0063 | [−0,0122, −0,0001] | Pasa |
| Puntos + rebotes + asistencias | −0,0013 | [−0,0090, +0,0065] | No pasa |

En cinco de los siete, el modelo no se distingue del promedio del jugador en la temporada. Ninguno tiene una medición contra las cuotas de las casas.

### Tenis: sin backtest

El plan Pro mensual de Cito da solo 2.500 créditos al mes para partidos de hace más de 90 días, y el criterio fijado pide dos temporadas de prueba con el historial de las dos anteriores. Por eso sus cinco mercados salen **sin medir**. Lo que sí se observó, como diagnóstico y no como backtest:

- **Versión 1** (sin la fuerza del rival), 570 partidos del 9 de noviembre al 13 de diciembre con cuota de cierre: log loss 0,6925, prácticamente el de una moneda (0,6931); las casas, 0,6316. En las 206 recomendaciones que habría dado, la estimación media era del 69 % y se cumplió el 45 %, con un retorno de −19 % (± 13).
- **Versión 2** (corregida por el ranking de los dos jugadores, la que está en uso): elegida con partidos del 19 de octubre al 8 de noviembre (0,6502, frente a 0,6931 de una moneda y 0,6207 de las casas). Su prueba limpia corre con los partidos del 14 de diciembre al 12 de enero de 2027 y se informa tal cual ese día.

### NBA, puntos del partido: versión 2

Esta temporada la versión 1 estimaba de más (3,6 puntos por partido de media). La versión 2 sigue más rápido los cambios de anotación; su prueba limpia corre del 14 de diciembre al 12 de enero de 2027.

### Qué significa todo esto

- **Ningún mercado superó al mercado.** El único medido contra cuotas, el 1X2 del fútbol, quedó por debajo.
- Los demás salen con la decisión del 3 de diciembre: se encienden aunque su medición no pase, y la plataforma nunca los presenta como validados ni con ventaja sobre las casas.
- La recomendación se mide sola desde que se publica (desempeño de la recomendación del día y de la de en vivo, por separado, en el panel de administración). Esa medición, con cuotas reales, es el tramo B.

---

## 4. Lo que está pendiente

- Las pruebas limpias del tenis y de los puntos de la NBA, el 12 de enero de 2027.
- Tenis de mesa y voleibol, si aparece un proveedor con historial y cuotas.

**Lo que no se incluye:** la tarjeta no muestra un rango de incertidumbre de la estimación, ni hay un filtro de «incertidumbre elevada». Los requerimientos lo pedían; se evaluó y se decidió no incluirlo. La incertidumbre sí está en la validación: cada medición del backtest va con su intervalo. Los demás motivos de «No apostar» (falta de datos, cuota insuficiente, cuota por encima de la máxima, cuotas vencidas) sí están.
