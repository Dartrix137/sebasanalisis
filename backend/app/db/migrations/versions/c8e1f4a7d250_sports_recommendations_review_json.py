"""sports_recommendations.review_json: el alcance de la recomendacion del dia

Fase 6, tarea 8. La recomendacion del dia se congela al publicarse, y con ella
lo que se reviso para elegirla (el dia, los partidos y mercados revisados y la
hora de las cuotas): la segunda consulta del dia lee esta columna en vez de
volver a contar. Solo la llevan las filas `mode = 'daily'`.

Revision ID: c8e1f4a7d250
Revises: b5d7e2c8a419
Create Date: 2026-12-09
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "c8e1f4a7d250"
down_revision: str | None = "b5d7e2c8a419"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("sports_recommendations", sa.Column("review_json", postgresql.JSONB(), nullable=True))
    op.create_check_constraint(
        "ck_sports_rec_review_daily",
        "sports_recommendations",
        "(mode = 'daily') = (review_json IS NOT NULL)",
    )


def downgrade() -> None:
    op.drop_constraint("ck_sports_rec_review_daily", "sports_recommendations", type_="check")
    op.drop_column("sports_recommendations", "review_json")
