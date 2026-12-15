"""sports_events: el ranking de cada jugador de tenis la semana del partido

Fase 6. Solo DDL. La version 2 del modelo del tenis (`tennis_ranked`) parte del
ranking ATP o WTA de cada jugador. Cito lo manda con el resultado y el
historial; los partidos ya guardados lo reciben al volver a correr
`scripts/load_sports_history.py tennis`.

Revision ID: f2c7a9e4b618
Revises: c5e9a2b7d381
Create Date: 2026-12-15
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f2c7a9e4b618"
down_revision: str | None = "c5e9a2b7d381"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("sports_events", sa.Column("home_rank", sa.Integer(), nullable=True))
    op.add_column("sports_events", sa.Column("away_rank", sa.Integer(), nullable=True))
    op.create_check_constraint(
        "ck_sports_events_rank",
        "sports_events",
        "(home_rank IS NULL OR home_rank > 0) AND (away_rank IS NULL OR away_rank > 0)",
    )


def downgrade() -> None:
    op.drop_constraint("ck_sports_events_rank", "sports_events", type_="check")
    op.drop_column("sports_events", "away_rank")
    op.drop_column("sports_events", "home_rank")
