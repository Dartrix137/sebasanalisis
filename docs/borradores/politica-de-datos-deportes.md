# Borrador: política de datos, versión nueva para deportes

**Estado: borrador, sin publicar. No lo revisó un abogado.** Fase 6, tarea 12, paso 6 (2026-12-11).

El módulo de deportes guarda datos personales nuevos: el capital y las apuestas deportivas de cada cuenta. Por la regla de CLAUDE.md ("un cambio en los datos que se guardan pide una versión nueva de esa política"), la política de datos necesita una versión nueva **antes de pasar el juego `deportes` a `active`**.

Cómo usarlo: en `/admin/legal`, crea una versión nueva de la Política de Tratamiento de Datos Personales a partir de la vigente y aplica los cambios de abajo, apartado por apartado. Están escritos como cambios, y no como el texto completo, porque la versión vigente en producción puede tener ediciones que este repositorio no ve (por ejemplo, el país del centro de datos de Hostinger). Publicarla le pide a todas las cuentas aceptarla de nuevo, y el job de renovaciones avisa por correo a las que tienen suscripción vigente (§6.7 del documento de la Fase 4).

La política de cookies **no cambia**: deportes no guarda nada nuevo en el navegador.

---

## 2.2 Al usar la herramienta: agregar al final de la lista

- Si usas el módulo de deportes:
  - el capital que configuras: el monto inicial, la moneda, el tipo y el monto de cada apuesta, y tus límites de pérdida y de exposición;
  - las apuestas deportivas que registras, reales o simuladas: el partido, el mercado, la opción, la cuota, el monto y su resultado;
  - las correcciones que haces a esas apuestas: qué cambiaste, de qué valor a cuál, el motivo y la fecha;
  - las evaluaciones que pides en «Analizar mi apuesta», con la cuota que escribiste.

## 2.6 Lo que no tratamos: agregar

No nos conectamos a tu cuenta en ninguna casa de apuestas ni recibimos datos de ellas: las apuestas deportivas las registras tú, a mano. No compartimos tu capital ni tus apuestas con ninguna casa de apuestas.

## 3. Para qué los usamos: cambiar la finalidad 2

> 2. Prestarte el servicio: guardar tus mesas y calcular el análisis estadístico y las recomendaciones a partir de los números que registras; y, en deportes, analizar partidos, evaluar las apuestas que nos pides, calcular el monto que permiten los límites de tu capital y llevar tus estadísticas.

## 5. Con quién compartimos tus datos: agregar después de la tabla

**Proveedores de datos deportivos (api-sports y TennisAPI.dev).** Nos dan los calendarios, los resultados, las estadísticas y las cuotas de los partidos. Nuestro servidor les pide esos datos; **no reciben ningún dato tuyo**.

## 6. Cuánto tiempo conservamos tus datos: cambiar el punto «Al eliminar tu cuenta»

> - **Al eliminar tu cuenta** borramos tu perfil, tus mesas, los números registrados, las apuestas anotadas, las recomendaciones, tu capital y tus apuestas deportivas con sus correcciones, tus datos de facturación, tu suscripción y tus aceptaciones de documentos.

---

## Para revisar antes de publicar

- Los nombres de los proveedores deportivos: si prefieres no nombrarlos, basta con «proveedores de datos deportivos». Como no reciben datos personales, no hace falta indicar su país.
- Si el abogado o el cliente quieren revisar este texto, que sea antes de publicarlo: una versión publicada no se edita.
