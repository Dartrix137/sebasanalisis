# Deportes: revisión final del cliente

**Fecha:** 2026-12-30. **Estado:** aprobado por el usuario el 2026-12-30 y construido. Los puntos marcados *(criterio propio)* los completó el diseño y se pueden corregir.

**Origen:** `SebasAnalisis_Corpa_Revision_Final_Deportivas.pdf` (18 páginas, del 28 y 29 de diciembre). Prevalece sobre los documentos anteriores del cliente en lo que modifica.

## Para qué

Que el cliente apruebe el módulo y se abra el **15 de enero de 2027**. Casi todo es presentación sobre algo que ya funciona.

**No es objetivo:** cambiar modelos, umbrales, niveles, el orden de las opciones o la cuota máxima interna de 2,50.

**Sería un fracaso:** que una pantalla más simple oculte que un mercado no está validado, que se recomiende con cuotas vencidas, o llegar al 15 de enero con las pantallas a medias.

## Enfoques

| | Qué es | Por qué sí o no |
|---|---|---|
| **A. Por bloques, de lo que más ve el cliente a lo que menos** | Un PR por bloque, cada uno publicable | **Elegido por el usuario el 2026-12-30.** Si falta tiempo, lo que queda fuera es lo último |
| B. Un solo cambio con todo | Un PR grande | Difícil de revisar, y un problema frena todo |
| C. Solo textos y colores ahora | El resto, después de abrir | No cumple la "referencia visual obligatoria" de la p. 5 |

## Lo que no se construye

| Pide | Por qué |
|---|---|
| Faltas por tiempo (p. 2, 3 y 5) | El proveedor manda el dato vacío en 154 de 164 equipos revisados |
| Intervalo de goles (p. 2) | No hay cuotas, y el historial no guarda el minuto de cada gol |
| Baloncesto y tenis en vivo (p. 3, 5 y 9) | No hay cuotas en vivo de baloncesto; el tenis pide un modelo propio |
| En vivo, algo distinto de los goles de fútbol | Es lo único con modelo |
| ITF (p. 8) | Se dejó fuera el 2026-12-23 (D10) |
| Copas nacionales que faltan (p. 8) | Casi ningún equipo llega a los seis partidos que pide el modelo (`ligas-habilitadas.md`) |
| Resultado exacto por sets y hándicap de sets (p. 3) | No hay mercado construido. El catálogo del tenis se confirma con el cliente |
| Combinadas del mismo partido (p. 9) | Se siguen rechazando: es la forma de no multiplicar probabilidades que dependen entre sí |
| Tarjetas con rojas | El proveedor casi siempre las manda vacías |

**Textos.** Donde el cliente escribe "no garantiza", va "no asegura" (usuario, 2026-12-21). "Predicciones seguras" no se usa.

---

## Bloque 1. Estado de las cuotas (p. 16)

El error ya está corregido en la rama `deportes-cuotas-vencidas`. Falta:

| Situación | Texto |
|---|---|
| Todavía no toca pedirlas (más de 72 horas) | "Pendiente de cuotas" |
| Se pidieron y la fuente no trajo ninguna | "Cuotas no disponibles" |
| Vencidas, y la última consulta de cuotas de ese deporte salió bien | "Actualizando cuotas" |
| Vencidas, y la última consulta falló | "Cuotas no disponibles" |

- "Actualizando" nunca se dice si no es cierto: sale del registro de sincronización.
- En `/admin/deportes`, el estado de las API suma **cuántos partidos de hoy tienen cuotas vencidas** *(criterio propio)*. El error del 29 de diciembre no se vio ahí porque ningún paso fallaba.
- Se comprueba en producción a las 6:00 y a las 7:00 de Colombia. **La NBA puede no tener cuotas a esa hora**: el proveedor las publica a media mañana.

## Bloque 2. Una sola tarjeta (p. 1, 9, 11, 12, 15 y 17)

```
Premier League · 29 dic. · 2:30 p. m. (hora de Colombia)
[escudo][escudo]  Hull City vs. Leeds
Mejor apuesta de este partido              <- dorado; solo en "Analizar un partido" y si se recomienda
[ VALOR ESTADÍSTICO ALTO ]
Mide el valor de la cuota, no la probabilidad de acertar.
Apostar: Hull City +0,5 (hándicap asiático)    <- "Apostar:" dorado, la opción en blanco
Recomendación basada en análisis estadístico. No es una predicción.
[ Probabilidad estimada ]  [ Cuota promedio ]
[ 75,9 %                ]  [ 2,026          ]
[ No asegura resultados.]  [ Promedio de las casas consultadas. Puede variar según la casa. ]
¿Por qué se recomienda?
 · Hull City cubrió esta línea en 8 de sus últimos 10 partidos.
 Datos de partidos anteriores; la estimación sale del modelo.
Ver análisis detallado  v
[        Registrar apuesta        ]            <- dorado, a todo el ancho
```

| Caso | Título | Debajo |
|---|---|---|
| Se recomienda | "Apostar: …" | "Recomendación basada en análisis estadístico. No es una predicción." |
| Nivel bajo, con cuota de las casas | "Opción evaluada: …" | "Evaluación basada en un análisis estadístico. No es una predicción." |
| "Analizar mi apuesta", cualquier nivel | "Tu apuesta: …" | La misma línea de evaluación |
| Capital en un límite | La opción, sin "Apostar" | El aviso de hoy |

- **Niveles:** alto (verde), medio (amarillo, distinto del dorado de la marca) y bajo (rojo). Solo cambia el nombre. El color nunca va sin su texto.
- **Datos a la vista:** dos o tres, de `GET /sports/events/{id}/facts`. Salen igual si van en contra. Si no se recomienda, el título es "Estadísticas relevantes". Con menos de cinco partidos no se muestran.
- **"¿Qué dice el bot?"**, en "Analizar mi apuesta":
  - medio: "Según el análisis, la cuota presenta un valor estadístico moderado. Esta opción requiere precaución.";
  - bajo: "Según el análisis, la cuota ofrecida no compensa suficientemente el riesgo estimado. La decisión es tuya.". El motivo concreto de hoy (cuota algo baja o muy baja) pasa al detalle.
- **"Ver análisis detallado"** suma: hora de las cuotas y casas consultadas, cómo se calcula el valor (estimación por cuota, menos 1), variables, partidos usados y **cómo se midió ese mercado**: "medido contra las cuotas: no supera al mercado" o "sin medir contra cuotas". Conserva la estimación junto a la probabilidad de la cuota.
- La combinada usa la misma tarjeta, con cada selección plegable.
- La línea fija del pie se retira: queda bajo el título. "Reglas de devolución" sigue en su desplegable, y en "Empate no válido" se dice además a la vista.

**Servidor:** la evaluación devuelve las casas consultadas, los partidos usados y el estado de medición del mercado. Este último vive en el código, junto al catálogo, y un test exige que todo mercado tenga uno.

## Bloque 3. Un bloque por mercado (p. 2, 3, 5 y 15)

- Una columna: ícono, nombre y flecha. Cerrados al entrar; **abrir uno cierra el anterior**.
- Un bloque por mercado, ámbito y tiempo: "Goles totales", "Goles por equipo", "Goles primer tiempo", "Ambos equipos marcan"… en el orden de la p. 5.
- **Dos opciones por bloque. La tercera, solo si también se recomienda** *(criterio propio para "excepcionalmente tres")*. Una por línea, sin repetir la principal.
- Dentro, cada opción usa la tarjeta del bloque 2, sin encabezado de partido.
- Al final, un bloque plegado: **"Mercados sin cuotas en este partido"**, con el motivo de cada uno y un enlace a "Analizar mi apuesta". Explica por qué algunos partidos solo muestran goles, resultado y córners (p. 4).
- El rango de cuota sigue igual.

## Bloque 4. Buscador y formulario (p. 6, 8 y 10)

- **Coincidencias debajo del texto**, antes de fecha y liga, con escudos, fecha, hora, liga y estado. Al elegir, la búsqueda se cierra y el partido queda arriba. Igual en cada selección de una combinada.
- **Catálogo completo**: `GET /sports/competitions?sport=` devuelve las competiciones encendidas, con su país, cuántos partidos próximos tienen y el siguiente. Es el mismo en las dos funciones.
- Elegir una liga busca en todo el calendario cargado; la fecha acepta "Todos los días". Sin partidos: "No hay partidos de … ese día. El próximo es el …".
- **Tenis: "Torneo".** Se guarda el nombre que ya manda el proveedor (`tournament_name`) en una columna nueva del partido. Los anteriores a la migración quedan con ATP o WTA.
- **Etiquetas:** "Equipo(s)", "Tiempo de juego", "Más o menos" cuando corresponda, "Cantidad de goles" (o de córners, puntos…) y "Cuota de tu casa".
- **Combinadas:** la selección completa se resume en una fila, con "Editar" y "Quitar".
- Al evaluar, la pantalla baja sola a la tarjeta.
- Los textos de entrada, los de la p. 6.

## Bloque 5. Mis estadísticas (p. 13)

- **Primero los conteos:** registradas, ganadas, perdidas, pendientes y devueltas, con la efectividad y las ganadas esperables por las cuotas.
- **Todas las etapas por defecto.** El filtro se llama "Período de registro".
- **"Capital", plegado:** resultado neto, rendimiento de lo apostado y evolución del saldo, y sobre cuántas apuestas con monto. **La evolución pide elegir un período**: sumar saldos de etapas distintas no significa nada.
- **Historial:** escudos y color con texto (ganada verde, perdida roja, pendiente amarilla, devuelta gris). Se agregan filtros por deporte y mercado, que hoy no existen.
- Los jugadores ya se unen por su último partido con uno de los dos equipos: no cambia.

## Bloque 6. Ajustes cortos (p. 7, 14, 17 y 18)

- **Aviso en Inicio**, bajo el saludo: "Herramientas de análisis estadístico · +18. No son predicciones ni aseguran aciertos o ganancias. Apostar implica riesgo de perder dinero. Juega con responsabilidad.". No se repite dentro de los bots. Cambia la regla que retiró el banner de todas las pantallas.
- **Ruleta:** su descripción suma "Los giros anteriores no permiten anticipar el siguiente giro de una ruleta justa.".
- **Títulos en dorado:** los tres accesos, "Analizar un partido", "Analizar mi apuesta" y "La mejor apuesta del día", con el dorado que ya usa la marca (`#dda520`; el del documento es `#D9A022`).
- **Soporte:** solo `@analista_spg`. Los términos y la política de datos siguen nombrando a `@emi_1997`, y cambiarlos pide versión nueva.
- **"Eliminar mesa":** la quita de la lista de Ruleta y la deja en "Mi historial". Si está abierta, primero se cierra, como hoy. Pide confirmación y lo explica. No borra giros ni apuestas. Migración: una fecha de ocultamiento en `game_sessions`.
- **"Próximamente"** desaparece solo al activar el juego.

## Bloque 7. Si alcanza el tiempo

- **Árbitro** (p. 4): en faltas y amarillas, su nombre y su promedio en los últimos partidos, con cinco o más. Si falta, "Árbitro sin confirmar". El modelo ya lo usa.
- **Amarillas con líneas de cuarto** (2,25 / 2,75), solo en "Analizar mi apuesta". Cambia el motor y la liquidación: va con pruebas primero y revisión estadística.

## Espera a terceros

**Formulario de facturación (p. 4).** Siigo pide la dirección y la ciudad para crear el cliente, y una resolución de la DIAN de 2025 limita los datos que se le pueden exigir al comprador. **Resuelto por el usuario el 2026-12-30**: mientras la emisión automática esté apagada no se piden, y la factura lleva la primera ciudad de la lista del país y "Dirección no suministrada" (rama `facturacion-sin-direccion`). Al encender la emisión se vuelven a pedir.

## Cómo se comprueba

- Cada bloque, con pruebas del servidor y de Playwright en celular (390 px) y escritorio.
- Los casos del documento con sus cifras: 65,7 % × 1,44 y 45,0 % × 1,702 son bajos; 73,1 % × 1,44 es medio.
- Al final, recorrido con una cuenta normal, no de administrador (p. 4).
- `CLAUDE.md`, `PLATAFORMA_COMPLETA.md` §8.5 y `docs/deportes/` se actualizan en el PR de cada bloque. Los guiones de los videos, al cerrar el bloque 5: **el cliente no debe grabar antes**.

## Lo que queda a quien lo construya

Nombres internos, reparto en componentes, los íconos y la forma de las consultas.
