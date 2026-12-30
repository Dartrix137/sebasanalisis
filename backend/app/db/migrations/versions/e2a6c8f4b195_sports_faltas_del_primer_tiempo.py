"""sports_model_versions: version 2 de las faltas, con el primer tiempo

Fase 6, pedido del cliente del 2026-12-30. Solo datos.

La version 2 de `football.fouls` es la 1 con un tramo mas: `first_half`, estimado como una
parte (0,45) de las faltas del partido completo (`engine/sports/models/counts.CountShare`).
El partido completo conserva sus parametros y su informe del tramo A. El primer tiempo esta
sin medir contra resultados y contra cuotas, y solo se ofrece con la cuota del usuario.

Al no estar fijada otra version, la API usa la mas alta: la 2. En `/admin/deportes` se puede
volver a la 1. No pisa una version 2 que ya exista. El downgrade borra solo la fila que dejo
esta migracion.

Revision ID: e2a6c8f4b195
Revises: c7a1f5e3d982
Create Date: 2026-12-30
"""

import json
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e2a6c8f4b195"
down_revision: str | None = "c7a1f5e3d982"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_KEY = "football.fouls"
_SHARE = 0.45
_REASON = (
    "sin medir: una parte fija de las faltas del partido completo, el 45,1 % (+-1,9) de 2.782 faltas "
    "en 119 partidos de 18 ligas leidos el 2026-12-30"
)


def _v2(bind: sa.Connection) -> tuple[dict[str, object], object] | None:
    row = bind.execute(
        sa.text("SELECT params_json, report_json FROM sports_model_versions WHERE market_key = :k AND version = 1"),
        {"k": _KEY},
    ).first()
    if row is None:
        return None
    params = dict(row[0])
    full = params["by_period"]["full"]
    params["by_period"] = {**params["by_period"], "first_half": {**full, "model": "count_share", "share": _SHARE}}
    params["not_measured"] = {**(params.get("not_measured") or {}), "first_half": _REASON}
    return params, row[1]


def upgrade() -> None:
    bind = op.get_bind()
    v2 = _v2(bind)
    if v2 is None:
        return
    bind.execute(
        sa.text(
            "INSERT INTO sports_model_versions (id, market_key, version, params_json, report_json, created_at)"
            " SELECT gen_random_uuid(), CAST(:k AS varchar), 2, CAST(:p AS jsonb), CAST(:r AS jsonb), now()"
            " WHERE NOT EXISTS (SELECT 1 FROM sports_model_versions WHERE market_key = CAST(:k AS varchar) AND version = 2)"
        ),
        {"k": _KEY, "p": json.dumps(v2[0]), "r": json.dumps(v2[1])},
    )


def downgrade() -> None:
    bind = op.get_bind()
    v2 = _v2(bind)
    if v2 is None:
        return
    bind.execute(
        sa.text(
            "DELETE FROM sports_model_versions"
            " WHERE market_key = :k AND version = 2 AND params_json = CAST(:p AS jsonb)"
        ),
        {"k": _KEY, "p": json.dumps(v2[0])},
    )
