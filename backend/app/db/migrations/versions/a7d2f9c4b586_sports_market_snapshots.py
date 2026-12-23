"""sports_market_snapshots: la foto de cada partido antes de empezar

Revision ID: a7d2f9c4b586
Revises: f4c8e6a1b293
Create Date: 2026-12-23
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a7d2f9c4b586"
down_revision: str | None = "f4c8e6a1b293"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "sports_market_snapshots",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("event_id", sa.Uuid(), nullable=False),
        sa.Column("market_key", sa.String(length=60), nullable=False),
        sa.Column(
            "period",
            sa.Enum(
                "full", "first_half", "set", name="sports_period", native_enum=False, create_constraint=True, length=20
            ),
            nullable=False,
        ),
        sa.Column("set_number", sa.SmallInteger(), nullable=True),
        sa.Column("line", sa.Numeric(precision=6, scale=1), nullable=True),
        sa.Column("selection", sa.String(length=20), nullable=False),
        sa.Column("player_id", sa.Uuid(), nullable=True),
        sa.Column("model_probability", sa.Float(), nullable=False),
        sa.Column("void_probability", sa.Float(), nullable=False),
        sa.Column("market_probability", sa.Float(), nullable=False),
        sa.Column("odds", sa.Numeric(precision=8, scale=3), nullable=False),
        sa.Column("model_version", sa.Integer(), nullable=True),
        sa.Column("captured_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["event_id"], ["sports_events.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["player_id"], ["sports_participants.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_sports_market_snapshots_event_id", "sports_market_snapshots", ["event_id"])
    op.create_index("ix_sports_market_snapshots_player_id", "sports_market_snapshots", ["player_id"])


def downgrade() -> None:
    op.drop_table("sports_market_snapshots")
