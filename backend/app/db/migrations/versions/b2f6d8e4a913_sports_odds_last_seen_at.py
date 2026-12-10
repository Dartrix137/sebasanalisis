"""sports_odds: la ultima vez que la cuota llego del proveedor

Fase 6 (revision de la rama del baloncesto, 2026-12-10). Solo DDL.

La ingesta ya no guarda una cuota igual a la ultima de esa casa (el baloncesto
no trae la hora de la casa y cada consulta repetiria todo). Sin esta columna,
una linea que la casa retiro y una que sigue igual se ven iguales. La llena la
ingesta con la hora de cada consulta, en la fila nueva o en la ultima que no
cambio; el analisis solo usa las cuotas de la ultima consulta del partido. Null
= fila de antes de esta columna (el analisis las trata como antes).

Revision ID: b2f6d8e4a913
Revises: e7a3c9d1f254
Create Date: 2026-12-10
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b2f6d8e4a913"
down_revision: str | None = "e7a3c9d1f254"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("sports_odds", sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("sports_odds", "last_seen_at")
