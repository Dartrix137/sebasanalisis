"""ruleta: su descripcion dice que los giros anteriores no anticipan el siguiente

Revision final del cliente, p. 18. Solo datos. Se agrega al final de la descripcion que
tenga la ruleta, tambien si la escribio un administrador, y no se repite si ya esta. El
texto es el de `app/db/seed.py`, copiado a proposito.

Revision ID: c7a1f5e3d982
Revises: b4e8d2f6a713
Create Date: 2026-12-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c7a1f5e3d982"
down_revision: str | None = "b4e8d2f6a713"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NOTE = "Los giros anteriores no permiten anticipar el siguiente giro de una ruleta justa."


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "UPDATE games SET description = btrim(description || ' ' || :n) "
            "WHERE type = 'roulette' AND strpos(description, :n) = 0"
        ),
        {"n": NOTE},
    )


def downgrade() -> None:
    op.get_bind().execute(
        sa.text("UPDATE games SET description = btrim(replace(description, :n, '')) WHERE type = 'roulette'"),
        {"n": NOTE},
    )
