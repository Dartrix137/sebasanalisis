"""sports: partidos de futbol en vivo

Fase 6. Solo DDL. `sports_live_fetches` es el reclamo de la consulta al proveedor
(y las que quedan del dia); `sports_live_states`, la ultima foto de cada partido en
juego. Las recomendaciones en vivo van con `mode = 'live'`.

El downgrade borra las recomendaciones en vivo (la regla de antes no las admite);
las apuestas que apuntan a ellas quedan, sin recomendacion.

Revision ID: c5e9a2b7d381
Revises: b3d8f1a6c472
Create Date: 2026-12-14
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "c5e9a2b7d381"
down_revision: str | None = "b3d8f1a6c472"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "sports_recommendations"


def upgrade() -> None:
    op.create_table(
        "sports_live_fetches",
        sa.Column("provider", sa.String(length=40), nullable=False),
        sa.Column("requested_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("day_remaining", sa.Integer(), nullable=True),
        sa.PrimaryKeyConstraint("provider"),
    )
    op.create_table(
        "sports_live_states",
        sa.Column("event_id", sa.UUID(), nullable=False),
        sa.Column("phase", sa.String(length=20), nullable=True),
        sa.Column("minute", sa.SmallInteger(), nullable=False),
        sa.Column("home_goals", sa.SmallInteger(), nullable=False),
        sa.Column("away_goals", sa.SmallInteger(), nullable=False),
        sa.Column("suspended", sa.Boolean(), nullable=False),
        sa.Column("odds_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["event_id"], ["sports_events.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("event_id"),
        sa.CheckConstraint(
            "phase IS NULL OR phase IN ('first_half', 'halftime', 'second_half')", name="ck_sports_live_phase"
        ),
    )
    op.drop_constraint("sports_recommendation_mode", _TABLE, type_="check")
    op.create_check_constraint("sports_recommendation_mode", _TABLE, "mode IN ('daily', 'match', 'user_bet', 'live')")
    op.drop_constraint("ck_sports_rec_review_daily", _TABLE, type_="check")
    op.create_check_constraint(
        "ck_sports_rec_review_daily", _TABLE, "(mode IN ('daily', 'live')) = (review_json IS NOT NULL)"
    )


def downgrade() -> None:
    op.execute(
        "UPDATE sports_bets SET recommendation_id = NULL"
        f" WHERE recommendation_id IN (SELECT id FROM {_TABLE} WHERE mode = 'live')"
    )
    op.execute(f"DELETE FROM {_TABLE} WHERE mode = 'live'")
    op.drop_constraint("ck_sports_rec_review_daily", _TABLE, type_="check")
    op.create_check_constraint("ck_sports_rec_review_daily", _TABLE, "(mode = 'daily') = (review_json IS NOT NULL)")
    op.drop_constraint("sports_recommendation_mode", _TABLE, type_="check")
    op.create_check_constraint("sports_recommendation_mode", _TABLE, "mode IN ('daily', 'match', 'user_bet')")
    op.drop_table("sports_live_states")
    op.drop_table("sports_live_fetches")
