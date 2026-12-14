"""sports: la cuota maxima de cada mercado

Fase 6. Solo DDL. `max_odds` es la cuota hasta la que se recomienda, inclusiva;
null = la del ajuste general del mercado, y si tampoco, la del motor (2,50).

Revision ID: b3d8f1a6c472
Revises: a9c4e7b2d516
Create Date: 2026-12-14
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b3d8f1a6c472"
down_revision: str | None = "a9c4e7b2d516"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("sports_market_settings", sa.Column("max_odds", sa.Numeric(precision=8, scale=3), nullable=True))
    op.create_check_constraint(
        "ck_sports_market_max_odds", "sports_market_settings", "max_odds IS NULL OR max_odds > 1"
    )


def downgrade() -> None:
    op.drop_constraint("ck_sports_market_max_odds", "sports_market_settings", type_="check")
    op.drop_column("sports_market_settings", "max_odds")
