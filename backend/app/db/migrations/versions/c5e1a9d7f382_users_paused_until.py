"""users.paused_until: la pausa que pide la propia cuenta

Requerimientos del cliente para deportes (criterios de aceptacion: "mecanismos
de pausa"), pedida por el usuario el 2026-12-18. Solo DDL.

La cuenta pide una pausa de 1, 7, 30 o 90 dias desde "Mi cuenta": hasta esa
fecha no entra a ningun juego (`core/access.has_access`, motivo `paused`). Null
= sin pausa. No se crea por migracion para nadie.

Revision ID: c5e1a9d7f382
Revises: d3a8f5c1b742
Create Date: 2026-12-18
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c5e1a9d7f382"
down_revision: str | None = "d3a8f5c1b742"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("users", sa.Column("paused_until", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "paused_until")
