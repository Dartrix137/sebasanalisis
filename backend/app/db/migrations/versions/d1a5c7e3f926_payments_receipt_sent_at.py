"""payments.receipt_sent_at: cuando salio el recibo por correo

Null en los pagos anteriores: no quedo constancia de su envio y no se inventa.

Revision ID: d1a5c7e3f926
Revises: c9f4b6e2d7a8
Create Date: 2026-12-24
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d1a5c7e3f926"
down_revision: str | None = "c9f4b6e2d7a8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("payments", sa.Column("receipt_sent_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("payments", "receipt_sent_at")
