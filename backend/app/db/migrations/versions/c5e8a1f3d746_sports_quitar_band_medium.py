"""sports: quitar el corte propio del nivel medio

El nivel medio empieza siempre en el valor minimo del mercado (`min_edge`): con un corte
propio habia una zona que se recomendaba y en pantalla decia "Nivel bajo". Se quita la
columna `band_medium` y la restriccion que la usaba.

El upgrade pierde los valores que un administrador hubiera puesto en ella; quedan en la
bitacora (`admin_audit_log`, `sports.market.update`). El downgrade devuelve la columna
vacia, que es el valor del motor.

Revision ID: c5e8a1f3d746
Revises: b7d3f5a9c164
Create Date: 2026-12-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c5e8a1f3d746"
down_revision: str | None = "b7d3f5a9c164"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint("ck_sports_market_bands", "sports_market_settings", type_="check")
    op.drop_column("sports_market_settings", "band_medium")


def downgrade() -> None:
    op.add_column(
        "sports_market_settings", sa.Column("band_medium", sa.Numeric(precision=5, scale=3), nullable=True)
    )
    op.create_check_constraint(
        "ck_sports_market_bands",
        "sports_market_settings",
        "band_medium IS NULL OR band_strong IS NULL OR band_medium < band_strong",
    )
