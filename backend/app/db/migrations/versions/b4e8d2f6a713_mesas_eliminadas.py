"""mesas: "Eliminar mesa" la quita de la lista, sin borrarla

Revision final del cliente. Las mesas que ya existen quedan a la vista (null).

Revision ID: b4e8d2f6a713
Revises: a9d3e7b1c524
Create Date: 2026-12-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b4e8d2f6a713"
down_revision: str | None = "a9d3e7b1c524"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("game_sessions", sa.Column("hidden_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("game_sessions", "hidden_at")
