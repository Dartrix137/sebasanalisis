"""sports: registrar sin capital y sin monto

El capital y el monto de una apuesta de deportes pasan a ser opcionales
(requerimientos del cliente, p. 10):

- `sports_bets` y `sports_parlays`: `stake_cents`, `currency` y `stage_id` aceptan
  null. La moneda va siempre con el monto. Sin etapa: se registro sin capital.
- Una correccion puede agregar el monto: null en el de antes, no en el de despues.
- `sports_bankrolls`: salen `stake_mode` y `stake_value`, la apuesta fija o
  proporcional de la que salia el monto sugerido. El upgrade pierde esos valores.

El downgrade **borra** las apuestas y las combinadas sin monto o sin etapa, y las
correcciones que solo agregaron un monto: el esquema anterior no las puede guardar.
La apuesta de cada cuenta vuelve como el 1 % del saldo.

Revision ID: f3b7d9e2a864
Revises: c5e8a1f3d746
Create Date: 2026-12-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f3b7d9e2a864"
down_revision: str | None = "c5e8a1f3d746"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

BETS = ("sports_bets", "sports_parlays")
CORRECTIONS = ("sports_bet_corrections", "sports_parlay_corrections")
OPTIONAL = {"stake_cents": sa.BigInteger(), "currency": sa.String(length=3), "stage_id": sa.UUID()}


def _correction_checks(table: str, stake_pair: str, stake_set: str) -> None:
    for name in ("pairs", "something"):
        op.drop_constraint(f"ck_{table}_{name}", table, type_="check")
    op.create_check_constraint(
        f"ck_{table}_pairs",
        table,
        f"(odds_before IS NULL) = (odds_after IS NULL) AND ({stake_pair})"
        " AND (status_before IS NULL) = (status_after IS NULL)",
    )
    op.create_check_constraint(
        f"ck_{table}_something",
        table,
        f"odds_before IS NOT NULL OR {stake_set} IS NOT NULL OR status_before IS NOT NULL",
    )


def upgrade() -> None:
    for table in BETS:
        for column, kind in OPTIONAL.items():
            op.alter_column(table, column, existing_type=kind, nullable=True)
        op.create_check_constraint(f"ck_{table}_currency", table, "(stake_cents IS NULL) = (currency IS NULL)")
    for table in CORRECTIONS:
        _correction_checks(table, "stake_before_cents IS NULL OR stake_after_cents IS NOT NULL", "stake_after_cents")
    op.drop_constraint("ck_sports_bankrolls_stake", "sports_bankrolls", type_="check")
    op.drop_column("sports_bankrolls", "stake_value")
    op.drop_column("sports_bankrolls", "stake_mode")


def downgrade() -> None:
    op.add_column(
        "sports_bankrolls",
        sa.Column("stake_mode", sa.String(length=20), server_default="proportional", nullable=False),
    )
    op.add_column(
        "sports_bankrolls", sa.Column("stake_value", sa.Numeric(14, 4), server_default="1", nullable=False)
    )
    for column in ("stake_mode", "stake_value"):
        op.alter_column("sports_bankrolls", column, server_default=None)
    op.create_check_constraint("ck_sports_bankrolls_stake", "sports_bankrolls", "stake_value > 0")
    op.create_check_constraint(
        "sports_stake_mode", "sports_bankrolls", sa.column("stake_mode").in_(["fixed", "proportional"])
    )
    for table in BETS:
        op.execute(f"DELETE FROM {table} WHERE stake_cents IS NULL OR stage_id IS NULL")
    for table in CORRECTIONS:
        op.execute(
            f"DELETE FROM {table} WHERE stake_before_cents IS NULL AND stake_after_cents IS NOT NULL"
            " AND odds_before IS NULL AND status_before IS NULL"
        )
        op.execute(f"UPDATE {table} SET stake_after_cents = NULL WHERE stake_before_cents IS NULL")
        _correction_checks(table, "(stake_before_cents IS NULL) = (stake_after_cents IS NULL)", "stake_before_cents")
    for table in BETS:
        op.drop_constraint(f"ck_{table}_currency", table, type_="check")
        for column, kind in OPTIONAL.items():
            op.alter_column(table, column, existing_type=kind, nullable=False)
