"""sports: los fallos del historial se cuentan por partido

Fase 6. Solo DDL. `failed_passes` contaba las pasadas con fallos de la liga
entera, asi que un partido que fallaba por primera vez en la tercera se guardaba
sin estadisticas sin mas intentos. `failed_games` cuenta los de cada partido.
El conteo anterior no se traslada: no dice de que partido era.

Revision ID: a9c4e7b2d516
Revises: c7e1a9d3f582
Create Date: 2026-12-14
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "a9c4e7b2d516"
down_revision: str | None = "c7e1a9d3f582"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "sports_history_loads",
        sa.Column("failed_games", postgresql.JSONB(astext_type=sa.Text()), server_default="{}", nullable=False),
    )
    op.drop_column("sports_history_loads", "failed_passes")


def downgrade() -> None:
    op.add_column(
        "sports_history_loads", sa.Column("failed_passes", sa.SmallInteger(), server_default="0", nullable=False)
    )
    op.drop_column("sports_history_loads", "failed_games")
