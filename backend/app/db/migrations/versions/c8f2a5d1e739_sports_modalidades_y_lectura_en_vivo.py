"""sports: encender y apagar cada deporte antes del partido y en vivo, y la ultima lectura

Ajustes finales del cliente, bloque E. Solo DDL.

- `sports_modalities`: lo que el administrador apago. Sin fila, encendido, asi que no hace
  falta sembrar nada.
- `sports_live_fetches.succeeded_at`: la ultima consulta en vivo que respondio. Sin ella
  no se distingue "no hay partidos en juego" de "no hay datos".

Revision ID: c8f2a5d1e739
Revises: b1d6f8a3c925
Create Date: 2026-12-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c8f2a5d1e739"
down_revision: str | None = "b1d6f8a3c925"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "sports_modalities",
        sa.Column("sport", sa.String(length=20), nullable=False),
        sa.Column("modality", sa.String(length=10), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("sport", "modality"),
        sa.CheckConstraint("sport IN ('football', 'basketball', 'tennis')", name="sport"),
        sa.CheckConstraint("modality IN ('prematch', 'live')", name="sports_modality"),
    )
    op.add_column("sports_live_fetches", sa.Column("succeeded_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("sports_live_fetches", "succeeded_at")
    op.drop_table("sports_modalities")
