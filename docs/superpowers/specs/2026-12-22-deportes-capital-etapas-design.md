# Capital de deportes: movimientos y etapas

**Fecha:** 2026-12-22. **Estado:** aprobado por el usuario en la conversación (opción B). Los puntos marcados *(criterio propio)* los completó el diseño y el usuario puede corregirlos.

## Para qué

Hoy el saldo es el capital inicial más el resultado de todas las apuestas desde el primer día. El usuario puede cambiar el capital inicial, pero no lo ya ganado o perdido:

- No puede empezar de cero: con −200.000 acumulados, escribir 500.000 deja un saldo de 300.000.
- Un retiro o una recarga solo se puede simular cambiando el capital inicial, y eso reescribe toda la evolución del saldo.
- El límite de pérdida mira la pérdida de toda la vida. Cambiar el capital inicial no lo afecta.
- La cuenta real y la simulada comparten el capital inicial.

**Objetivo:** que el usuario gestione su saldo (retirar, recargar, empezar de nuevo) sin perder ni alterar su historial.

**No es objetivo:** un capital por deporte o por casa, límites por día o semana, metas de ganancia, cambios en la banca de la ruleta.

**Sería un fracaso:** que una pérdida pasada desaparezca, que un retiro parezca una pérdida o una recarga una ganancia, o que se mezclen reales y simuladas.

## Enfoques

| | Qué es | Por qué sí o no |
|---|---|---|
| A. Corregir el saldo | Escribir "hoy tengo X" | Simple, pero no distingue un retiro de una pérdida |
| **B. Movimientos y etapas** | Retiros y recargas anotados, y etapas que se cierran | **Elegido por el usuario**: las cuentas cuadran y el historial queda |
| C. Varios capitales | Uno por deporte o por casa | Complica cada registro de apuesta |

## Reglas

**Etapa.** Un tramo del capital, con su capital inicial, sus movimientos y sus apuestas. Cada cuenta (real y simulada) tiene las suyas, numeradas desde 1, y siempre una sola abierta.

- Saldo = capital inicial de la etapa + resultado de sus apuestas liquidadas + recargas − retiros.
- Pérdida para el límite = el resultado negativo de las apuestas **de la etapa**. Los movimientos no cuentan: ni acercan ni alejan el límite.
- La apuesta proporcional sigue siendo un porcentaje del saldo, que ya incluye los movimientos.
- Al configurar el capital por primera vez se abre la etapa 1 de las dos cuentas, con el mismo monto.
- La moneda, el tipo de apuesta y los límites siguen siendo comunes a las dos cuentas y no cambian al abrir una etapa.

**Etapa nueva.**

- **Se abre de inmediato, sin espera, también con el límite de pérdida alcanzado** (decidido por el usuario el 2026-12-22; se le propuso una espera de 24 horas y no la quiso).
- El usuario escribe con cuánto empieza. El resultado y la pérdida arrancan en cero.
- Las apuestas y combinadas pendientes pasan a la etapa nueva: su resultado y lo que tienen en juego cuentan ahí.
- El monto inicial no puede ser menor que lo que está en juego *(criterio propio: si no, la etapa nacería parada)*.
- Pide confirmación y no se deshace *(criterio propio)*. La anterior queda guardada y se puede consultar.

**Retiros y recargas.**

- Solo en la etapa abierta. Un retiro no puede pasar de lo disponible: saldo menos lo que está en juego.
- Un movimiento mal anotado se anula, no se edita ni se borra: queda tachado y deja de contar *(criterio propio, por la misma razón que las correcciones de apuestas quedan auditadas)*. No se puede anular una recarga si lo disponible quedaría negativo.
- Son anotaciones: la plataforma no mueve dinero, y la pantalla lo dice.

**Capital inicial.** Solo se puede corregir mientras la etapa no tenga apuestas ni movimientos (tampoco anulados) *(criterio propio)*. Es la misma acción de empezar una etapa: sobre una etapa sin usar cambia su monto en vez de cerrarla, así que nunca quedan etapas vacías en la lista y un doble clic no abre dos. Después, el camino es recargar, retirar o abrir otra etapa. Así ninguna edición reescribe el pasado.

**Corregir una apuesta de una etapa cerrada** cambia el resultado de esa etapa, no el saldo de la actual.

**Usuarios actuales.** Lo que tienen hoy pasa a ser la etapa 1 de cada cuenta, con el mismo capital inicial, saldo y pérdida.

## Pantallas

**Gestión de capital.** Un bloque por cuenta (Dinero real, Simulación):

```
SALDO ACTUAL              $1.150.000
Capital de la etapa       $1.000.000
Resultado de apuestas      +$350.000
Recargas y retiros         −$200.000
En juego                          $0

[Retirar] [Recargar] [Empezar una etapa nueva]

Movimientos de esta etapa          (con Anular)
Etapas anteriores
  1 oct – 30 nov  $800.000 → $1.000.000  +$200.000
```

El formulario de configuración queda aparte: moneda, tipo de apuesta y límites. El capital inicial sale ahí solo la primera vez; después se maneja en el bloque de cada cuenta.

**Mis estadísticas.** Un selector de etapa: la actual (por defecto), cada anterior o "Todas". Con una sola etapa no sale.

- En una etapa, la evolución del saldo incluye los movimientos, marcados como recarga o retiro.
- En "Todas" van los totales de las apuestas, sin saldo ni gráfica: sumar saldos de etapas distintas no significa nada.
- El rendimiento sale solo de las apuestas, nunca de los movimientos.

**Lenguaje.**

- El estado de parar sigue igual y no ofrece "Empezar una etapa nueva" dentro del aviso *(criterio propio: el aviso recomienda parar)*. La acción está en Gestión de capital.
- La confirmación de una etapa nueva dice que lo perdido en la anterior no se borra ni se recupera.
- La lista de etapas muestra siempre el resultado acumulado de todas.
- Nada de "recuperar", "racha" ni promesas de resultado.

## Construcción

**Datos.**

- `sports_bankroll_stages`: cuenta, `simulated`, `number`, `initial_cents`, `started_at`, `closed_at`. Único por (usuario, `simulated`, `number`) y una sola abierta por (usuario, `simulated`), con un índice único parcial.
- `sports_bankroll_movements`: etapa, `kind` (`deposit` o `withdrawal`), `amount_cents` positivo, `created_at`, `voided_at`.
- `sports_bets` y `sports_parlays` llevan `stage_id` obligatorio. La pertenencia es explícita, nunca deducida por fechas.
- `sports_bankrolls.initial_cents` sale: el dato vive en la etapa.
- Tres migraciones: tablas y columnas opcionales; backfill; columnas obligatorias y retiro de `initial_cents`. El downgrade devuelve el capital inicial de la primera etapa de la cuenta real.
- El saldo nunca se guarda: se deriva siempre.

**Motor.** `engine/sports/bankroll.py` sigue puro. La pérdida sale del resultado de la etapa y no de `inicial − saldo`; `summarize` recibe además los movimientos.

**API.**

- `GET /sports/bankroll`: además, las etapas y los movimientos de cada cuenta.
- `PUT /sports/bankroll`: la configuración. El capital inicial es obligatorio la primera vez; después, uno distinto responde 409 `initial_locked`. La moneda queda fija con apuestas o movimientos.
- `POST /sports/bankroll/movements`, `POST /sports/bankroll/movements/{id}/void`, `POST /sports/bankroll/stages` (dice qué etapa ve el usuario y si está sin usar: si algo cambió, 409; así un doble clic no abre dos, y una pantalla vieja no cierra una etapa sin mostrar el aviso). Con el mismo control de acceso que el resto de deportes, y 404 para lo ajeno.
- `GET /sports/stats` y `GET /sports/bets` aceptan `stage` (el número); sin él, todas. El inicio sigue leyendo todas.

**Concurrencia.** Abrir una etapa, mover dinero, y registrar o corregir una apuesta toman primero el candado del capital y después las filas de apuestas. Hoy las correcciones lo hacen al revés: se invierte, o abrir una etapa a la vez podría bloquearse con ellas. La liquidación programada solo toma la apuesta: si liquida justo antes, la apuesta queda en la etapa vieja; si no, pasa a la nueva.

**Pruebas.** Como mínimo:

- Un retiro o una recarga no cambia la pérdida, el rendimiento ni el margen que deja el límite.
- Con el límite alcanzado, la etapa nueva acepta apuestas de inmediato.
- Una pendiente pasa a la etapa nueva y su resultado cuenta allí.
- Corregir una apuesta de una etapa cerrada no mueve el saldo actual.
- La etapa simulada no toca la real.
- Retiro por encima de lo disponible, anulación que dejaría lo disponible negativo y recursos de otra cuenta: rechazados.
- El backfill conserva el saldo de una cuenta con apuestas y combinadas.

**Documentos que se actualizan:** `CLAUDE.md`, §8.5 de `PLATAFORMA_COMPLETA.md`, `HOJA_DE_RUTA.md`, el manual de deportes y el borrador de la política de datos (los movimientos y las etapas son datos nuevos; una versión nueva de la política la publica el usuario).
