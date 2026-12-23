# Cuotas en bloque, calendario de 7 días y registro de sincronización

> **Para quien ejecute:** usar superpowers:executing-plans tarea por tarea. Aprobado por el usuario el 2026-12-23 para construirse en esta sesión, en la rama `deportes-cuotas-en-bloque`.

**Objetivo:** que las ligas nuevas quepan en el plan de api-sports y quede registrado qué trajo cada proveedor y cuándo.

**Arquitectura:** los adaptadores de fútbol y baloncesto ofrecen una consulta de cuotas en bloque, y la ingesta la usa si existe; el tenis sigue por partido. La ingesta anota cada paso en `sports_sync_status`. No cambia el job ni su candado.

**Stack:** Python, SQLAlchemy, Alembic, PostgreSQL, httpx.

**Spec:** `docs/superpowers/specs/2026-12-23-deportes-datos-y-cuotas-design.md` (entrega 1).

## Restricciones

- Fútbol: por día UTC, cada 3 horas. Baloncesto: por liga y temporada, cada hora. Tenis: por partido, cada 3 horas.
- Un bloque con una página fallida no marca ningún partido.
- Calendario: hoy a +3 en cada corrida; +4 a +7 cada 6 horas.
- Aviso: 1 hora el calendario, 6 horas las cuotas.
- Ningún mensaje guardado lleva la llave ni la URL.
- La migración se prueba solo en una base desechable.

## Atención en la revisión

- **Partidos que van entrando a la ventana:** no deben disparar el día entero cada 15 minutos. El bloque se repite según la última consulta del grupo, no según el partido más atrasado (tarea 2).
- **Partido ausente del bloque:** conserva sus cuotas y queda consultado (tarea 2).
- **Partido cerca de medianoche UTC:** se busca en su día UTC (tarea 2).
- **Partidos con cuotas de antes del cambio:** no reciben una hora de primera cuota falsa (tarea 2).
- **Un solo partido que falla siempre:** no cuenta como proveedor caído (tarea 3).

---

### Tarea 1: consulta en bloque en los adaptadores

**Archivos:** `backend/app/sports_data/{base,apisports_client,apisports_football,apisports_basketball}.py`; tests en `backend/tests/sports_data/`.

**Produce:**
- `DayOdds.odds_for_day(day: date, refs: Collection[str]) -> dict[str, list[OddsData]]`
- `LeagueOdds.odds_for_league(league: str, season: str, refs: Collection[str]) -> dict[str, list[OddsData]]`
- `ApiSportsClient._pages(path, params) -> Iterator[list[Any]]`; `_get_all` se apoya en ella.

Solo se traducen los partidos de `refs`, página por página, para no tener en memoria el calendario mundial.

- [x] Tests que fallan: dos páginas se juntan; un partido fuera de `refs` no sale; si falla la página 2, `SportsProviderError`; el mismo partido da lo mismo por `odds` y en bloque.
- [x] Implementar y pasar los tests.
- [x] Commit.

### Tarea 2: la ingesta usa el bloque y guarda la primera cuota

**Archivos:** `backend/app/core/sports_ingest.py`, `backend/app/models/sports.py`, migración nueva; tests en `backend/tests/api/test_sports_ingest_bloque.py`.

**Consume:** tarea 1. **Produce:** `sports_events.first_odds_at`; `_ingest_odds(db, event, odds, now) -> int`.

- [x] Tests que fallan: fútbol pide una vez por día y no por partido; a las 2 h no repite y a las 3 h sí; un partido nuevo no fuerza el bloque; ausente conserva cuotas y queda consultado; bloque fallido no marca nada y se repite; medianoche UTC; baloncesto repite a la hora; `first_odds_at` se pone una vez y no en partidos que ya tenían cuotas.
- [x] Implementar y pasar los tests nuevos y los de `test_sports_ingest.py`.
- [x] Commit.

### Tarea 3: registro de sincronización

**Archivos:** crear `backend/app/core/sports_sync.py`; modificar `models/sports.py`, `models/__init__.py`, la migración, `sports_ingest.py`, `scripts/run_sports_ingest.py`; tests en `backend/tests/api/test_sports_sync.py`.

**Produce:** tabla `sports_sync_status` con clave (`provider`, `sport`, `kind`), `last_success_at`, `last_error_at`, `last_error`, `failing_since`, `day`, `requests`; `record(...)` y `overdue(db, now) -> list[SportsSyncStatus]`.

Un paso falla si hubo errores y nada salió bien. Si no había nada que pedir, no se toca. `requests` es nulo si el proveedor no cuenta sus consultas (Cito).

- [x] Tests que fallan: acierto, fallo total, fallo parcial, recuperación, nada que pedir, suma del día y reinicio, plazos de aviso.
- [x] Implementar; el script registra un error por cada fila vencida.
- [x] Commit.

### Tarea 4: calendario de 7 días

**Archivos:** `sports_ingest.py`, `core/config.py`, `docs/DESPLIEGUE.md`, `backend/.env.example`.

**Consume:** `sports_sync_status`, tipo `fixtures_far`.

- [x] Tests que fallan: la primera corrida pide 8 días; a los 15 minutos, 4; a las 6 horas, 8; si un día lejano falla, se repite.
- [x] Implementar; `sports_fixture_days` pasa a 7 por defecto.
- [x] Commit.

### Tarea 5: comprobación

- [x] `ruff check .`, `mypy`, toda la suite de backend.
- [x] Migración: subir a la última, bajar una y volver a subir, en una base desechable.
- [x] Con la API real, solo lectura: comparar `odds` y el bloque en los mismos partidos de fútbol y baloncesto, y contar consultas.
- [x] Anotar el resultado en la hoja de ruta.
