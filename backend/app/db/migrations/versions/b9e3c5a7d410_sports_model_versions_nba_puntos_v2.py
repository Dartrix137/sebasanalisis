"""sports_model_versions: version 2 de los puntos de la NBA, con `xi` 0,01

Fase 6. Solo datos.

La version 1 (`points_normal`, `xi` 0,004) estima 3,6 puntos de mas por partido
esta temporada: la anotacion de la liga bajo y el modelo la sigue despacio. La
version 2 es la misma con `xi` 0,01 (los partidos viejos pesan menos), elegida
con la temporada 2024-25 por el protocolo fijado antes de medir
(`docs/superpowers/specs/2026-12-15-nba-nivel-de-anotacion-design.md`). Eso es
una eleccion, no un backtest: el informe dice "sin medir", y la prueba limpia
(partidos desde el 14 de diciembre de 2026) se informa aparte.

Copia los parametros de la version 1 de cada mercado y solo cambia `xi` en cada
tramo (y `criterion`, que pasa a "ninguno"). Al no estar fijada otra version,
la API usa la mas alta: la 2. En `/admin/deportes` se puede volver a la 1.

No pisa nada: si ya hay una version 2 de un mercado, no la toca. El downgrade
borra solo las filas que dejo esta migracion (version 2 con este informe).

Revision ID: b9e3c5a7d410
Revises: a4d6e8f1c293
Create Date: 2026-12-15
"""

import json
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b9e3c5a7d410"
down_revision: str | None = "a4d6e8f1c293"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_MARKETS = ("basketball.handicap", "basketball.points", "basketball.team_points")
_XI = 0.01
_REPORT = {
    "criterion": "ninguno",
    "market_verdict": "sin medir",
    "reason": (
        "Elegida con la temporada 2024-25 entre seis candidatos (error cuadratico medio por equipo 134,9 "
        "contra 137,9 de la version 1): eso es una eleccion, no es un backtest. La prueba limpia son los "
        "partidos desde el 14 de diciembre de 2026, y se informa aparte. Ninguno de los candidatos corrige "
        "que en los playoffs estima de mas."
    ),
    "reports": [],
}


def upgrade() -> None:
    bind = op.get_bind()
    for key in _MARKETS:
        v1 = bind.execute(
            sa.text("SELECT params_json FROM sports_model_versions WHERE market_key = :k AND version = 1"),
            {"k": key},
        ).scalar_one_or_none()
        if v1 is None:
            continue
        params = dict(v1)
        params["by_period"] = {period: {**model, "xi": _XI} for period, model in v1["by_period"].items()}
        params["criterion"] = "ninguno"
        bind.execute(
            sa.text(
                "INSERT INTO sports_model_versions (id, market_key, version, params_json, report_json, created_at)"
                " SELECT gen_random_uuid(), CAST(:k AS varchar), 2, CAST(:p AS jsonb), CAST(:r AS jsonb), now()"
                " WHERE NOT EXISTS (SELECT 1 FROM sports_model_versions WHERE market_key = CAST(:k AS varchar) AND version = 2)"
            ),
            {"k": key, "p": json.dumps(params), "r": json.dumps(_REPORT)},
        )


def downgrade() -> None:
    bind = op.get_bind()
    for key in _MARKETS:
        bind.execute(
            sa.text(
                "DELETE FROM sports_model_versions"
                " WHERE market_key = :k AND version = 2 AND report_json = CAST(:r AS jsonb)"
            ),
            {"k": key, "r": json.dumps(_REPORT)},
        )
