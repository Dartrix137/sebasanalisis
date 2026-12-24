"""sports_images: la copia de los escudos y las fotos

Revision ID: c9f4b6e2d7a8
Revises: b8e3a5d1c697
Create Date: 2026-12-24
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c9f4b6e2d7a8"
down_revision: str | None = "b8e3a5d1c697"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "sports_images",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("source_url", sa.String(length=300), nullable=False),
        sa.Column("content", sa.LargeBinary(), nullable=True),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("source_url"),
    )
    op.add_column("sports_competitions", sa.Column("image_url", sa.String(length=300), nullable=True))
    op.add_column("sports_participants", sa.Column("image_url", sa.String(length=300), nullable=True))
    op.add_column("sports_participants", sa.Column("image_checked_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("sports_participants", "image_checked_at")
    op.drop_column("sports_participants", "image_url")
    op.drop_column("sports_competitions", "image_url")
    op.drop_table("sports_images")
