"""sports: el avance del historial de cada liga y el gasto de consultas del dia

Fase 6 (decidido por el usuario el 2026-12-14). Solo DDL.

La ingesta carga sola, por partes y con un tope diario, el historial de una liga
que se enciende (`core/sports_history.py`). `sports_history_loads` dice cuanto
va de cada liga; `sports_api_usage`, cuantas consultas gasto la carga en cada API
y dia. Una liga cargada a mano antes de esta migracion no tiene fila: la primera
corrida pide su lista, ve que no falta nada y la da por completa.

Revision ID: c7e1a9d3f582
Revises: d8f2b4a6c135
Create Date: 2026-12-14
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c7e1a9d3f582"
down_revision: str | None = "d8f2b4a6c135"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "sports_history_loads",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column(
            "sport",
            sa.Enum("football", "basketball", "tennis", name="sport", native_enum=False, create_constraint=True, length=20),
            nullable=False,
        ),
        sa.Column("provider", sa.String(length=40), nullable=False),
        sa.Column("provider_ref", sa.String(length=80), nullable=False),
        sa.Column("loaded", sa.Integer(), server_default="0", nullable=False),
        sa.Column("total", sa.Integer(), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("paused_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("retry_after", sa.DateTime(timezone=True), nullable=True),
        sa.Column("failed_passes", sa.SmallInteger(), server_default="0", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("sport", "provider", "provider_ref", name="uq_sports_history_load_ref"),
    )
    op.create_table(
        "sports_api_usage",
        sa.Column("api", sa.String(length=20), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("requests", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("api", "day"),
    )


def downgrade() -> None:
    op.drop_table("sports_api_usage")
    op.drop_table("sports_history_loads")
