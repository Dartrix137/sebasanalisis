# Apertura de Deportes

Lista para abrir el módulo a los clientes el **15 de enero de 2027**. La primera parte se hace antes; la segunda, ese día y en ese orden.

## Antes del 15 de enero

| Cuándo | Qué | Quién |
|---|---|---|
| Ya | Quitar `SPORTS_FIXTURE_DAYS` y `SPORTS_DAILY_HOUR` de las variables de la API en Dokploy, y volver a desplegar | Usuario |
| Ya | Confirmar en Siigo que la resolución `18764107841164` está asociada al comprobante. La anterior venció el 5 de diciembre: sin la nueva, las facturas se quedan en `pending` | Usuario |
| Ya | Confirmar que alguien lee el correo de soporte que ven los clientes | Usuario |
| Desde el 2 de enero | Mirar si salió una versión de Pillow que corrija `CVE-2026-137940` y actualizarla | Claude, cuando el usuario lo pida |
| Antes del 10 de enero | Renovar los tres planes de api-sports: fútbol, baloncesto y NBA. Si vencen, no hay partidos ni cuotas | Usuario |
| Antes del 12 de enero | Grabar los videos con `guiones-videos.md` y pasar los enlaces y las duraciones. Deportes puede abrir sin videos. El manual y la guía rápida en PDF salen solos en "Ayuda y tutoriales" y en la ayuda de Deportes al abrirlo (decidido el 2026-12-31; antes, no se publicaban) | Cliente y usuario |
| 12 de enero | Correr la prueba limpia del tenis y de los puntos de la NBA y anotar el resultado en `cobertura-costos-y-backtest.md`, tal cual. **No decide si salen** | Claude, cuando el usuario lo pida |
| ~~13 o 14 de enero~~ | ~~Publicar la Política de datos, versión 4~~. **Hecho el 28 de diciembre** | Usuario |

**Pillow tiene fecha fija.** La excepción vence el mismo 15 de enero. Desde ese día la revisión de dependencias falla en GitHub y ningún PR pasa el CI, tampoco un arreglo urgente. Si para el 13 de enero no hay versión corregida, hay que decidir si se extiende la excepción.

## Con tu cuenta de administrador, la víspera

- [ ] `/admin/deportes`, estado de las API: ningún paso en error ni atrasado.
- [ ] `/admin/deportes`: "Partidos por volver a pedir" en cero o bajando, y el historial de las ligas cargado.
- [ ] `/admin/deportes`: los mercados nuevos encendidos, y "Prepartido y en vivo" como lo quieres.
- [ ] `/admin/motor/deportes`: abre, filtra y descarga el Excel.
- [ ] `/deportes`, Recomendaciones del día: hay una recomendación o dice "Sin recomendaciones disponibles".
- [ ] `/deportes`, Analizar un partido: abre uno de fútbol, uno de baloncesto y uno de tenis.
- [ ] `/deportes`, En vivo: abre un partido de fútbol en juego.
- [ ] Mi cuenta: descarga tus datos y revisa que traigan tus apuestas de deportes.

## El día de la apertura

1. [ ] `/admin/planes`: revisa qué juegos incluye cada plan. Un plan sin lista incluye todos.
2. [ ] `/admin/juegos`: dale a Deportes un número de orden menor que el de la ruleta.
3. [ ] `/admin/juegos`: pasa Deportes a **activo**, con su motivo. Desde ese momento entran los clientes.
4. [ ] Entra con una **cuenta de cliente con acceso**, no con la de administrador:
   - [ ] Acepta la política nueva, si todavía no lo hizo.
   - [ ] El inicio muestra Deportes primero, sin "Próximamente".
   - [ ] Las tres funciones abren.
   - [ ] "Ayuda y tutoriales" muestra los dos manuales y se descargan.
   - [ ] Registra una apuesta **simulada** y aparece en "Mis estadísticas".
   - [ ] La ruleta sigue abriendo.
5. [ ] Entra con una cuenta **sin acceso**: la manda a los planes.
6. [ ] Avísale al cliente que ya está abierto.

## Si algo sale mal

| Qué pasa | Qué hacer |
|---|---|
| Deportes no funciona o muestra datos equivocados | `/admin/juegos`: devuélvelo a **Próximamente**. Los clientes dejan de entrar de inmediato, sin desplegar nada, y no se borra ninguna apuesta |
| Falla un solo deporte, o solo lo de en vivo | `/admin/deportes`, "Prepartido y en vivo": apágalo con su motivo. Lo demás sigue |
| Un mercado se comporta raro | `/admin/deportes`: apaga ese mercado |
| Las API no responden o los planes vencieron | El estado de las API lo dice. Las pantallas quedan en "Pendiente de cuotas": no recomiendan con datos viejos |

## La semana siguiente

- Mirar cada día el estado de las API y los errores en GlitchTip.
- Revisar que las apuestas de los partidos terminados se cierren solas.
- No sacar conclusiones del desempeño todavía: con menos de 30 recomendaciones cerradas el panel no da intervalos, y con unas pocas más siguen siendo muy anchos.

## Para decirle al cliente

- La recomendación del día incluye mercados **sin medir** contra cuotas y también el hándicap asiático, que **perdió 7,3 %** en su prueba.
- La recomendación del día y la mejor en vivo conservan un tope interno de cuota de **2,50**. Sin él, en la validación del 1X2 la pérdida pasaba de 5,9 % a 25,9 %. No se aplica en las otras dos funciones ni se le muestra a nadie.
- No entran en la recomendación del día: "Ambos marcan", los tiros, los tiros a puerta, los goles del primer y del segundo tiempo, los goles del visitante en el primer tiempo y los córners del partido. Siguen en las otras dos funciones.
- Las faltas del primer tiempo van solo en «Analizar mi apuesta», y si el proveedor no manda el dato final, la apuesta se devuelve. Las tarjetas son solo amarillas: el proveedor no da las rojas de forma confiable.
- Ya puede grabar los videos, con `guiones-videos.md`.
