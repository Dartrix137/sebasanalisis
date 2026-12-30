# Lista de aceptación de la entrega

Los puntos de la p. 11 de los ajustes finales del cliente y de la p. 19 de sus requerimientos, con la prueba que cubre cada uno. Las pruebas de pantalla están en `frontend/e2e/` y corren en cada cambio; las del servidor, en `backend/tests/`.

**Qué no dice esta lista.** Que una pantalla funcione no dice que sus recomendaciones acierten: eso está, mercado por mercado, en `cobertura-costos-y-backtest.md`. El 1X2 y el hándicap asiático se midieron contra las cuotas y no superaron al mercado; los demás están sin medir contra cuotas.

## Pruebas obligatorias

| Punto | Cómo se comprueba | Estado |
|---|---|---|
| Inicio: los dos bots visibles; las mesas, solo dentro de Ruleta | `inicio.spec.ts`, `movil.serial.spec.ts` | Cumple |
| Los partidos terminados no aparecen | `tests/api/test_sports_vigente.py` (terminados, aplazados y cancelados fuera de los listados); `deportes.spec.ts`, "un partido aplazado no se ofrece" | Cumple |
| Al empezar un partido se retiran sus mercados prepartido | `deportes.spec.ts`, "una recomendación de antes del partido se retira sola cuando empieza" | Cumple |
| Estados en vivo válidos | `deportes.spec.ts`, las seis pruebas en vivo | Cumple para los goles del fútbol. Baloncesto y tenis dicen «Sin cobertura en vivo» |
| Un bloque por mercado, con dos opciones y la tercera solo si se recomienda | `deportes.spec.ts`, las pruebas de "Otras opciones y mercados" | Cumple |
| Justificación con datos reales | `tests/api/test_sports_facts.py` | Cumple. Con menos de cinco partidos de un equipo no se muestra |
| Sencilla y combinada con cuota menor que la mínima y mayor que 2,50, sin bloqueo | `deportes.spec.ts`, "una cuota muy alta lleva su nivel" y "la combinada se evalúa como conjunto" | Cumple. El tope de 2,50 sigue como criterio interno de la mejor apuesta del día y de la mejor en vivo |
| Calibración y dependencias | Informes de cada mercado y `/admin/motor/deportes` | Medida y publicada. El modelo exagera en los extremos de varios mercados |
| Faltan cuotas, falta historial, cuotas vencidas y recuperación | `deportes.spec.ts`, "un partido sin cuotas", "con las cuotas vencidas", "un partido pendiente pasa solo" | Cumple |
| Registro voluntario, con y sin monto | `deportes.spec.ts`, "sin capital se registra sin monto" | Cumple |
| Estadísticas solo con lo que registró la persona | `tests/api/test_seguridad.py`: otra cuenta no ve ni toca esas apuestas | Cumple |
| Límites de seguridad respetados | `deportes.spec.ts`, "al llegar al límite de pérdida" | Cumple |
| Celular: texto corto, sin pantallas que se salgan a los lados | `movil.serial.spec.ts`, a 390 px | Cumple |

## Cobertura por deporte, periodo y modalidad

La matriz completa está en `cobertura-costos-y-backtest.md` (mercados) y en `ligas-habilitadas.md` (ligas).

## Cliente nuevo, de principio a fin

`movil.serial.spec.ts` recorre en un celular el registro, la confirmación del correo, el plan, el pago con la pasarela simulada, el comprobante, el inicio con los dos bots, los tutoriales, las tres funciones de deportes, el registro de una apuesta, el historial y la cuenta. No cobra nada.

## Pedido y no incluido

| Qué | Por qué |
|---|---|
| Aces del tenis y triples de la NBA | Apartados por tiempo |
| Intervalos de gol | No hay cuotas, y el historial no guarda el minuto de cada gol |
| Faltas del segundo tiempo, y las de un equipo por tiempo | Las del primer tiempo sí van, solo en «Analizar mi apuesta» (30 de diciembre) |
| Baloncesto y tenis en vivo | El proveedor de baloncesto no da cuotas en vivo; el tenis pide un modelo propio |
| Tenis de mesa y voleibol | Sin fuente que permita medirlos |
| Tarjetas con las rojas | El proveedor suele mandar vacío el dato de las rojas |
| Vista previa y revertir un cambio en el admin, y botón para correr el backtest | Apartados por tiempo. Cada cambio queda en la bitácora con su motivo |
| Videos de deportes | Los graba el cliente, con `guiones-videos.md`. La sección aparece sola al agregarlos |
