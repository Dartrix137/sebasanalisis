# Correcciones del cliente (22 de diciembre de 2026): plan general

**Estado: aprobado por el usuario el 2026-12-23**, con D1 = A y las propuestas D2 a D10. No se ha escrito código. Este documento ordena el trabajo en bloques. Cada bloque lleva su diseño corto y su plan de tareas con tests, y va en su propio PR.

**Origen:** `Sebasanalisis_Requerimientos_ingenieria.pdf` (19 páginas, 16 áreas).
**Fecha de entrega vigente:** 15 de enero de 2027.

---

## 1. Lo que se encontró al contrastar el documento con el código y la API

Comprobado el 23 de diciembre de 2026, a las 9:30 (hora de Colombia), con unas 40 consultas de solo lectura a api-sports.

1. **La NBA sin cuotas no es un error nuestro: a esa hora el proveedor no las tiene.** Orlando y Washington jugaban en 10 horas y API-Basketball respondió vacío; la Euroliga, a 2 y 4 horas, traía 9 casas. En la captura del cliente del 22 de diciembre, un partido de la NBA de las 22:30 ya tenía cuotas de las 10:30. Todo apunta a que salen a media mañana del mismo día. Es una inferencia de dos días: el bloque A lo mide. **Las 72 horas no se pueden cumplir en la NBA con este proveedor.**
2. **Hay un defecto relacionado.** La recomendación del día se congela con la primera consulta del día (`core/sports_analysis.daily`). Si alguien entra a las 8:00, el baloncesto queda fijado sin haber mirado la NBA.
3. **Las cuotas se pueden pedir en bloque.** Hoy se gasta una consulta por partido. `/odds?date=` del fútbol trae 10 partidos por consulta: el 26 de diciembre entero, con 320 partidos en el calendario mundial, son 18 consultas. En el baloncesto, `/odds?league=&season=` trae la liga en una sola. Sin este cambio, las ligas nuevas no caben en el plan contratado; con él, sí.
4. **Mercados nuevos del fútbol.** Ganador (1X2), doble oportunidad, ambos marcan, hándicap asiático y empate no válido ("Home/Away") tienen cuota en la mayoría de las casas en los 4 partidos revisados a fondo. **Los intervalos de gol no aparecieron en ninguno de los 24 partidos revisados**, aunque el proveedor los tiene en su catálogo (en los 4 revisados a fondo y en los 20 de la consulta por día).
5. **El 1X2 ya se midió y perdió contra el mercado**: retorno de −13,6 % (intervalo del 95 %: −19,1 % a −7,9 %). Doble oportunidad, ambos marcan, hándicap y empate no válido saldrían del mismo modelo de goles, así que no hay razón para esperar algo mejor.
6. **Ligas.** Las de fútbol pedidas existen todas en el proveedor. No traen estadísticas (quedarían solo con mercados de goles) Colombia Primera B, Argentina Primera Nacional, Suiza Challenge League, Japón J2 y Corea K League 2. En el baloncesto existen todas; hoy no traen cuotas WNBA, Colombia y México, que están fuera de temporada.
7. **En vivo.** API-Football tiene cuotas en vivo; API-Basketball, no. Cito dice que su plan Pro las trae para el tenis, sin comprobar.
8. **Lo que ya cumple:** registrar con nivel bajo en "Analizar mi apuesta" y en combinadas, combinadas solo con partidos distintos (no multiplica selecciones de un mismo partido), cuota justa, bloqueo de cuotas de más de 6 horas, umbrales con herencia, motivo y bitácora, y la casilla legal del registro.

### Fechas que no dependen de nosotros

- **10 de enero de 2027:** vencen los planes Pro de api-sports, sin renovación automática. **El usuario confirmó el 2026-12-23 que los va a renovar.** Si no se renuevan antes, deportes se queda sin datos cinco días antes de la entrega.
- **Historial de las ligas nuevas:** unas 38 ligas de fútbol × unos 600 partidos ≈ 23.000 consultas. Con el tope de 3.000 al día son unos 8 días. **Hay que encenderlas a más tardar el 4 de enero.** Las copas y los torneos internacionales suman más días. El baloncesto (salvo la NBA) cuesta muy poco: una consulta por liga y temporada.
- **12 de enero de 2027:** prueba limpia del tenis y de los puntos de la NBA. Los parámetros no se tocan antes.

---

## 2. Decisiones del usuario

**Decididas el 2026-12-23: D1 = A, y D2 a D10 como se proponen.**

| # | El documento pide | Choca con | Propuesta |
|---|---|---|---|
| **D1** | "Sin medir" queda fuera de las recomendaciones automáticas (p. 12), y a la vez agregar 1X2 y sus derivados (p. 8) | Decisión del 3 de diciembre: los mercados salen aunque su backtest no pase; y "el tenis sale sí o sí" | **Ver abajo** |
| D2 | "Probabilidad calculada por nuestra IA" (p. 4) | El producto no usa IA: sería una afirmación falsa al consumidor | "Calculada por nuestro modelo estadístico" |
| D3 | Tres niveles, con "bajo" en rojo para lo insuficiente | Hoy hay cuatro estados; "débil" (de 5 % a 8 %) sí se recomienda | "Débil" pasa a llamarse **Nivel bajo**. El título dice "APOSTAR" solo si llega al mínimo; si no, "Opción evaluada". Los umbrales no cambian |
| D4 | Quitar los datos de factura del pago (p. 16) | Siigo exige dirección y ciudad del comprador | Se quitan el bloque aparte y su botón de guardar. Dirección y ciudad se piden una sola vez, dentro del mismo paso, solo si faltan. Quitarlas del todo pide el visto bueno de la contadora |
| D5 | Aviso de renovación dos días antes | Hoy sale 7 días antes del primer cobro | Dos días antes del primer intento de cobro |
| D6 | Exportar a Excel | CLAUDE.md decía "no exportar CSV" | Solo en el admin, para el informe del backtest |
| D7 | Escudos y fotos | Cargarlos desde el proveedor mete un tercero nuevo en el navegador | Los sirve nuestro servidor con copia guardada. Sin escudo, iniciales. Comprobado el 2026-12-23: api-sports trae el escudo de todos los equipos de fútbol (640 de 640) y de baloncesto (238 de 238) del 26 de diciembre, y el de las ligas; sus jugadores de la NBA no traen foto. En el tenis, Cito ofrece foto del jugador y país: falta ver cuántos la tienen. El derecho a usar escudos de clubes no está resuelto: es un riesgo que asumes tú. **Medido el 2026-12-24:** que venga la dirección no quiere decir que haya escudo. Del baloncesto del 26 de diciembre, 29 de 242 dan error, y otros traen un aviso genérico; ahí van las iniciales. En el tenis tienen foto 31 de 35 jugadores de la ATP y 35 de 35 de la WTA (muestra de la primera semana de noviembre) |
| D8 | Textos de "dos bots" en el acceso, los planes y el pago | Quien paga hoy no puede entrar a deportes: está en "Próximamente" | El texto sale del estado real del juego: mientras no esté activo, dice "Próximamente"; al activarlo cambia solo |
| D9 | Recomendación del día | Se congela con la primera consulta | Se publica a una hora fija, 11:00 de Colombia. Antes dice "Pendiente de análisis". Los partidos de esa mañana quedan fuera de la recomendación del día, no del análisis |
| D10 | Circuito ITF de tenis | Se excluyó el 10 de diciembre; muchos partidos, pocas cuotas y más gasto | Se mide la cobertura y se informa en la matriz; no se enciende para el 15 de enero |

### D1: qué entra en la recomendación del día

**Decidido por el usuario el 2026-12-23: opción A, todo como hoy.** Queda sin cumplir lo que pide el documento en la p. 12 (dejar fuera lo "sin medir"), y hay que decírselo al cliente. Al construir el bloque C, el 1X2 entra también, con su informe tal cual (−13,6 %). Ningún mercado se presenta como validado.

Tomado al pie de la letra, "sin medir" fuera **deja la recomendación del día vacía**: ningún mercado ha superado a las casas.

- **A. Como hoy:** todos los mercados encendidos pueden salir. Es lo que menos cumple el documento, y con el 1X2 entraría un mercado que ya se midió y perdió.
- **B. Solo los que pasaron la primera prueba (recomendada):** en la del día entran faltas del fútbol; ganador, totales, por equipo y hándicap del baloncesto; y asistencias y rebotes + asistencias de la NBA. Lo demás, con el tenis y los mercados nuevos, se ofrece en "Analizar un partido" y "Analizar mi apuesta", con su nivel. Consecuencias: la pestaña Tenis del día muestra la mejor opción evaluada, sin "APOSTAR"; y la de Fútbol casi siempre también, porque las cuotas de faltas son escasas (no aparecieron en los 24 partidos revisados).
- **C. Al pie de la letra:** la del día no recomienda nada hasta que un mercado supere a las casas con cuotas reales.

Pasar esa primera prueba **no valida** un mercado: solo dice que describe mejor que el promedio de la liga. La pantalla no lo presenta como validado en ninguna opción.

---

## 3. Bloques de trabajo

Orden pensado por lo que espera a terceros o al tiempo: primero los datos, después las pantallas.

### Bloque A — Datos y cuotas (crítico; primero)

- [x] Ingesta de cuotas en bloque: fútbol por día, baloncesto por liga. Se compara con la actual en los mismos partidos antes de reemplazarla.
- [x] Calendario de 7 días: los días 0 a 3 cada 15 minutos; los días 4 a 7, cada 6 horas.
- [x] Registro de sincronización por deporte y por tipo (calendario, estadísticas, cuotas, resultados): última correcta, último error y consultas gastadas. Alerta a GlitchTip si pasa de su plazo.
- [x] Guardar cuándo aparece la primera cuota de cada partido, para saber con cuánta anticipación publica cada liga.
- [x] Estados del partido en la API: `ready`, `pending_odds`, `pending_stats`, `stale_odds`. "Pendiente de análisis" sale de ahí, con la hora real de la última consulta.
- [x] Análisis preliminar con estadísticas y sin cuotas: estimación y cuota mínima, sin nivel ni "APOSTAR".
- [x] Publicación de la recomendación del día a la hora fija (D9), desde el job que ya existe.
- [x] **Captura para medir:** una foto por partido antes del inicio, con la mejor línea de cada mercado, su estimación, su cuota y su cierre, también lo que no se recomendó. Es la única forma de resolver "sin medir", y solo cuenta desde el día en que se enciende.

**Archivos:** `core/sports_ingest.py`, `sports_data/apisports_*.py`, `core/sports_analysis.py`, `models/sports.py`, `scripts/run_sports_ingest.py`.
**Listo cuando:** un partido sin cuotas dice "Pendiente de análisis" con su hora, y el gasto diario medido queda por debajo de 4.500 consultas con todas las ligas encendidas.

### Bloque B — Ligas activas de fábrica

- [x] Catálogo en código de las competiciones pedidas, por número del proveedor, con una migración de datos que las enciende. Una que el administrador ya apagó no se vuelve a encender.
- [x] Encendido de una vez, con el historial en orden: primeras divisiones, segundas y, al final, las que vuelven en febrero o marzo. Los marcadores de todas van antes que las estadísticas (en lugar de las tandas, que pedían varios despliegues).
- [x] Las copas y selecciones tienen poco historial propio: sin los 100 partidos que pide el modelo dicen "Pendiente de análisis". No se mezclan historiales de ligas distintas sin medirlo.
- [x] Matriz para el cliente (`docs/deportes/ligas-habilitadas.md`): deporte, liga, mercados, estadísticas, cuotas, modalidad y, si no se habilita, el motivo.

**Depende de:** la ingesta en bloque de A. **Límite:** encendidas el 4 de enero.

### Bloque C — Mercados nuevos del fútbol

- [x] 1X2, doble oportunidad, ambos marcan y empate no válido, con la matriz de marcadores de Dixon-Coles que ya existe. (2026-12-24, entrega 1; resultados en §8.5 del documento de la Fase 4.)
- [ ] Hándicap asiático con cuartos de gol. Es lo más delicado: la línea pasa a dos decimales en la base, y aparecen "media ganada" y "media perdida" en la liquidación, en las combinadas, en el capital y en las estadísticas.
- [ ] Encendido por mercado en el admin, y backtest de cada uno con las cuotas históricas de football-data (1X2 y hándicap asiático). El de los demás, contra la línea base. El informe se publica tal cual.
- [x] Intervalos de gol: **no se construyen ahora**. No hay cuotas y nuestro historial no guarda el minuto de cada gol. Van a la matriz de excepciones con su motivo.

**Archivos:** `engine/sports/{markets,probabilities,evaluate,settlement,parlay}.py`, `apisports_football.BET_MAP`, migraciones, `lib/sports.ts`.
**Revisión obligatoria** con el agente `revisor-estadistico` antes de cerrarlo.

### Bloque D — Pantallas de deportes

- [x] Una sola tarjeta para los tres modos y las combinadas: nivel grande con color y texto, fecha, hora y liga, mercado, selección exacta, probabilidad, cuota promedio o "Tu cuota", y cuota mínima.
- [x] "Ver análisis detallado": margen, cuota justa, rentabilidad esperada, devoluciones y versión del modelo. La probabilidad que implica la cuota pasa ahí; la regla de mostrar siempre las dos juntas se cumple dentro del detalle, como en la ruleta, y se anota en CLAUDE.md.
- [x] Siguen a la vista la línea "No es una predicción" y un acceso a las reglas de devolución.
- [x] "¿Por qué recomendamos esta apuesta?" con datos reales calculados en el servidor: partidos usados, promedios de cada equipo, local y visitante, y cuántas veces se cumplió esa línea. Sin datos suficientes no se muestra.
- [x] Analizar un partido: buscar por equipo; filtros de deporte, fecha, liga y rango de cuota (bajas, medias, altas, personalizado); bajar solo al resultado; "Cambiar partido" conservando los filtros; mercados en desplegables; registrar cualquier opción, no solo la mejor.
- [x] Si nada llega al mínimo, "Opción evaluada" con la mejor, su nivel bajo y el motivo.
- [x] Combinadas: probabilidad conjunta, cuota total y nivel. El nivel de la combinada es el más bajo de sus selecciones, coherente con la regla vigente.
- [x] Escudos servidos por nuestro servidor (D7), y las fotos de los tenistas.

**Depende de:** los estados de A.

### Bloque E — Prepartido y en vivo

- [ ] Selector Prepartido / En vivo en las tres pantallas, con la hora de los datos y el estado de cobertura.
- [ ] "Mejor recomendación en vivo" del fútbol (goles), guardada y medida aparte de la del día.
- [ ] Interruptor por deporte y modalidad en el admin.
- [ ] Baloncesto y tenis en vivo dicen "Sin cobertura en vivo". El baloncesto no tiene cuotas. Para el tenis se comprueba qué entrega Cito y se presenta aparte: pide un modelo nuevo.

### Bloque F — Administración

- [ ] Umbrales en porcentaje (5 %, no 0,05), con la explicación de que es valor esperado, no probabilidad de ganar.
- [ ] Vista previa del cambio sobre los partidos de hoy, historial de cambios y revertir. Revertir también pide motivo.
- [ ] Motor > Deportes: filtros por deporte, liga, mercado, modalidad, período, rango de cuota y versión. Aciertos, fallos, devueltas, pendientes, cuota promedio, ROI, caída máxima y calibración, sobre lo emitido y la captura de A.
- [ ] "Ejecutar backtest": deja la corrida pedida en una tabla y la ejecuta un job, porque la API corre en un solo proceso y se bloquearía. Sin colas nuevas.
- [ ] Exportar a Excel (D6) y panel de estado de la API con el registro de A.

### Bloque G — Acceso, planes, pago e inicio

En dos entregas: **G1**, acceso, inicio y menú; **G2**, planes, confirmación, aviso de renovación y resultado del pago.

- [x] Acceso y registro (G1): logo más pequeño, cuatro modos con ícono, el pie nuevo, y quitar el texto de mesas y sesiones.
- [x] Planes: qué incluye, síntesis del cobro y "Ver detalle de monedas". El aviso de cobro en USD de Stripe **sigue visible en el paso de elegir el medio de pago**, antes de confirmar.
- [x] Confirmación: datos de factura integrados (D4), textos cortos de las dos modalidades y ninguna preseleccionada.
- [x] Aviso de renovación dos días antes (D5).
- [x] Resultado del pago: "Acceder a la plataforma" al inicio general, y "Hemos enviado el comprobante" solo si el envío quedó registrado (`payments.receipt_sent_at`).
- [x] Inicio (G1): saludo, estado de la membresía y dos accesos. Las mesas, giros y capital de la ruleta pasan a la página de la ruleta; el resumen deportivo, a deportes.
- [x] Menú Inicio, Historial, Mi cuenta y Soporte (G1). El contacto es el de los términos publicados (Telegram); falta que el usuario lo confirme.

Este bloque no depende de los demás. Toca pagos en producción: se prueba en el sandbox, nunca con cobros reales.

### Bloque H — Videotutoriales y entrega

- [ ] Sección de videos en el inicio y ayuda dentro de deportes, con miniatura, título y duración, sobre el catálogo que ya existe (`core/guides.py`). Sin reproducción automática.
- [ ] Los videos los graba el cliente **cuando D esté terminado**. Mientras no existan, la tarjeta no aparece.
- [ ] Prueba integral en Playwright, en móvil: registro, plan, pago, inicio, las tres funciones e historial.
- [ ] Los cuatro casos de la p. 13: sin cuotas, cuotas vencidas, sin opción favorable y dato completo.
- [ ] Capturas de las 16 áreas, matriz de ligas y versión nueva de la política de datos.

---

## 4. Orden y corte para el 15 de enero

1. **A**, y en cuanto la ingesta en bloque esté probada, **B** (tope: 4 de enero).
2. **D** y **G**, que son lo que el cliente ve. G puede ir en paralelo.
3. **C** sin hándicap asiático; después el hándicap asiático.
4. **F** y **E**.
5. **H**, al cierre.

**Propongo dejar para después del 15 de enero**, avisándole al cliente: tenis y baloncesto en vivo, intervalos de gol, ITF, y las lesiones y alineaciones (nuestros modelos no las usan; mostrarlas sería solo informativo, y las lesiones cubren unas 16 de las ligas pedidas). Si el tiempo aprieta, lo primero que se aparta es el hándicap asiático con cuartos y la vista previa del admin.

---

## 5. Dónde queda cada área del documento

| Área | Páginas | Bloque |
|---|---|---|
| 1. Analizar mi apuesta y combinadas | 2 | D |
| 2. Mejor recomendación del día | 3-4 | D, A (hora fija) |
| 3 y 5. Calendario, 72 horas y API | 6 | A |
| 4. Analizar un partido | 5 | D |
| 6. Preferencias y reglas del admin | 11 | F; filtros del usuario, D |
| 7. Motor y backtest deportivo | 12 | F, con la captura de A |
| 8. Mercados de fútbol | 8 | C |
| 9. Prepartido y en vivo | 7 | E |
| 10. Ligas | 9-10 | B |
| 11 y 12. Sistema visual y textos | 4, 13 | D |
| 13. Acceso y registro | 14 | G |
| 14. Planes y compra | 15-16 | G |
| 15. Pago aprobado e inicio | 17-18 | G |
| 16. Videotutoriales y entrega | 19 | H |

## 6. Lo que se necesita del usuario o del cliente

- ~~La decisión D1 y cualquier cambio a D2-D10~~ (2026-12-23).
- Renovar api-sports antes del 10 de enero (confirmado que se hará).
- El canal de soporte (correo o WhatsApp).
- Los videos de deportes, después del bloque D.
- La respuesta de la contadora, si se quiere quitar la dirección del pago.

Diseño del bloque A: `docs/superpowers/specs/2026-12-23-deportes-datos-y-cuotas-design.md`. Las decisiones que cambian una regla vigente quedaron anotadas el 2026-12-23 en `CLAUDE.md`, `docs/HOJA_DE_RUTA.md` y `docs/PLATAFORMA_COMPLETA.md` §8.5.
