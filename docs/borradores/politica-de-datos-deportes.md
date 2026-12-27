# Borrador: política de datos, versión nueva para deportes

**Estado: borrador, sin publicar. No lo revisó un abogado.** Fase 6, tarea 12, paso 6 (2026-12-11). Actualizado el 2026-12-18 con las combinadas y la pausa de la cuenta, el 2026-12-22 con las etapas del capital, las recargas y los retiros, y el 2026-12-26 con el capital y el monto opcionales.

El módulo de deportes guarda datos personales nuevos: el capital y las apuestas deportivas de cada cuenta, sencillas y combinadas, y las combinadas que la cuenta pide analizar. La pausa de la cuenta (2026-12-18) guarda además hasta cuándo pidió no usar los juegos. Por la regla de CLAUDE.md ("un cambio en los datos que se guardan pide una versión nueva de esa política"), la política de datos necesita una versión nueva **antes de pasar el juego `deportes` a `active`**.

Cómo usarlo: en `/admin/legal`, crea una versión nueva de la Política de Tratamiento de Datos Personales a partir de la vigente y aplica los cambios de abajo, apartado por apartado. Están escritos como cambios, y no como el texto completo, porque la versión vigente en producción puede tener ediciones que este repositorio no ve (por ejemplo, el país del centro de datos de Hostinger). Publicarla le pide a todas las cuentas aceptarla de nuevo, y el job de renovaciones avisa por correo a las que tienen suscripción vigente (§6.7 del documento de la Fase 4).

La política de cookies **no cambia**: deportes no guarda nada nuevo en el navegador.

---

## 2.2 Al usar la herramienta: agregar al final de la lista

- Si usas el módulo de deportes:
  - si configuras un capital, que es opcional: el monto inicial, la moneda y tus límites de pérdida y de exposición;
  - las etapas de ese capital, con cuánto empezó cada una y sus fechas, y las recargas y los retiros que anotas, también los que anulas;
  - las apuestas deportivas que registras, reales o simuladas: el partido, el mercado, la opción, la cuota, el monto si lo indicas y su resultado;
  - las correcciones que haces a esas apuestas: qué cambiaste, de qué valor a cuál, el motivo y la fecha;
  - las evaluaciones que pides en «Analizar mi apuesta», con la cuota que escribiste;
  - las combinadas que analizas o registras: cada selección (partido, mercado, opción, línea y cuota), la cuota total, el monto si lo indicas y su resultado.
- Si pides una pausa de tu cuenta: hasta cuándo va. Si un administrador la levanta antes, queda anotado quién lo hizo, cuándo y por qué.

## 2.6 Lo que no tratamos: agregar

No nos conectamos a tu cuenta en ninguna casa de apuestas ni recibimos datos de ellas: las apuestas deportivas las registras tú, a mano. No compartimos tu capital ni tus apuestas con ninguna casa de apuestas.

## 3. Para qué los usamos: cambiar la finalidad 2

> 2. Prestarte el servicio: guardar tus mesas y calcular el análisis estadístico y las recomendaciones a partir de los números que registras; y, en deportes, analizar partidos, evaluar las apuestas que nos pides, avisarte cuando llegas a los límites de tu capital y llevar tus estadísticas.

## 5. Con quién compartimos tus datos: agregar después de la tabla

**Proveedores de datos deportivos (api-sports y TennisAPI.dev).** Nos dan los calendarios, los resultados, las estadísticas y las cuotas de los partidos. Nuestro servidor les pide esos datos; **no reciben ningún dato tuyo**.

## 6. Cuánto tiempo conservamos tus datos: cambiar el punto «Al eliminar tu cuenta»

> - **Al eliminar tu cuenta** borramos tu perfil, tus mesas, los números registrados, las apuestas anotadas, las recomendaciones, tu capital con sus etapas, recargas y retiros, y tus apuestas deportivas, sencillas y combinadas, con sus correcciones, las combinadas que analizaste, la fecha de tu pausa, tus datos de facturación, tu suscripción y tus aceptaciones de documentos.

---

## Para revisar antes de publicar

- La fila de la bitácora cuando un administrador levanta una pausa se conserva como el resto de la bitácora de administración: revisa que el apartado de la bitácora en la versión vigente la cubra.
- Los nombres de los proveedores deportivos: si prefieres no nombrarlos, basta con «proveedores de datos deportivos». Como no reciben datos personales, no hace falta indicar su país.
- Si el abogado o el cliente quieren revisar este texto, que sea antes de publicarlo: una versión publicada no se edita.
