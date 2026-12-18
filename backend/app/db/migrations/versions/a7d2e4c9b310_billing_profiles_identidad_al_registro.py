"""billing_profiles: la direccion y la ciudad pasan a ser opcionales

Requerimientos del cliente (cambios de desarrollo, punto 1; pedido por el
usuario el 2026-12-18): el registro pide nombres, apellidos, documento y pais.
Se guardan en `billing_profiles`, que ya los tenia para la factura; la
direccion y la ciudad se siguen pidiendo al pagar. Una fila sin ellas es una
cuenta que dio sus datos al registrarse y todavia no pago. Solo DDL.

El downgrade borra las filas sin direccion o sin ciudad (no cabrian en las
columnas obligatorias): se pierden los datos que esas cuentas dieron al
registrarse.

Revision ID: a7d2e4c9b310
Revises: c5e1a9d7f382
Create Date: 2026-12-18
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a7d2e4c9b310"
down_revision: str | None = "c5e1a9d7f382"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_COLUMNS = (
    ("state_code", sa.String(length=10)),
    ("city_code", sa.String(length=10)),
    ("address", sa.String(length=256)),
)


def upgrade() -> None:
    for name, kind in _COLUMNS:
        op.alter_column("billing_profiles", name, existing_type=kind, nullable=True)


def downgrade() -> None:
    op.execute(
        "DELETE FROM billing_profiles"
        " WHERE state_code IS NULL OR city_code IS NULL OR address IS NULL"
    )
    for name, kind in _COLUMNS:
        op.alter_column("billing_profiles", name, existing_type=kind, nullable=False)
