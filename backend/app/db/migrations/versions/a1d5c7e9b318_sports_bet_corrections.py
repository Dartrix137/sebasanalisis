"""sports_bet_corrections: el historial de correcciones de una apuesta

Fase 6, tarea 12 (decidido por el usuario el 2026-12-11: correcciones
auditadas). Solo DDL.

Una fila por correccion, con lo que cambio (cuota, monto o resultado), de que
valor a cual, el motivo y la hora. Se borra con la apuesta (y la apuesta con la
cuenta). Las correcciones de antes de esta tabla no tienen sus valores
anteriores: siguen solo en `sports_bets.corrected_at` y `correction_reason`.

Revision ID: a1d5c7e9b318
Revises: f4b8a2c6d931
Create Date: 2026-12-11
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a1d5c7e9b318"
down_revision: str | None = "f4b8a2c6d931"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "sports_bet_corrections",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("seq", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("bet_id", sa.UUID(), nullable=False),
        sa.Column("odds_before", sa.Numeric(8, 3), nullable=True),
        sa.Column("odds_after", sa.Numeric(8, 3), nullable=True),
        sa.Column("stake_before_cents", sa.BigInteger(), nullable=True),
        sa.Column("stake_after_cents", sa.BigInteger(), nullable=True),
        sa.Column("status_before", sa.String(length=10), nullable=True),
        sa.Column("status_after", sa.String(length=10), nullable=True),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("corrected_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "(odds_before IS NULL) = (odds_after IS NULL)"
            " AND (stake_before_cents IS NULL) = (stake_after_cents IS NULL)"
            " AND (status_before IS NULL) = (status_after IS NULL)",
            name="ck_sports_bet_corrections_pairs",
        ),
        sa.CheckConstraint(
            "odds_before IS NOT NULL OR stake_before_cents IS NOT NULL OR status_before IS NOT NULL",
            name="ck_sports_bet_corrections_something",
        ),
        sa.ForeignKeyConstraint(["bet_id"], ["sports_bets.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("seq", name=op.f("uq_sports_bet_corrections_seq")),
    )
    op.create_index(
        op.f("ix_sports_bet_corrections_bet_id"), "sports_bet_corrections", ["bet_id"], unique=False
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_sports_bet_corrections_bet_id"), table_name="sports_bet_corrections")
    op.drop_table("sports_bet_corrections")
