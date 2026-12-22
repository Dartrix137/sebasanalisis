"""sports_bankroll_stages: stage_id obligatorio y fuera initial_cents

Revision ID: d1f6b3c8e495
Revises: c9e5a2b7d384
Create Date: 2026-12-22 10:10:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'd1f6b3c8e495'
down_revision: Union[str, None] = 'c9e5a2b7d384'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    for table in ('sports_bets', 'sports_parlays'):
        op.alter_column(table, 'stage_id', nullable=False)
    op.drop_constraint('ck_sports_bankrolls_initial', 'sports_bankrolls', type_='check')
    op.drop_column('sports_bankrolls', 'initial_cents')


def downgrade() -> None:
    """El capital inicial vuelve con el de la primera etapa real: los movimientos
    y las etapas siguientes no tienen donde quedar en el esquema anterior."""
    op.add_column('sports_bankrolls', sa.Column('initial_cents', sa.BigInteger(), nullable=True))
    op.execute(
        """
        UPDATE sports_bankrolls b SET initial_cents = s.initial_cents
        FROM sports_bankroll_stages s
        WHERE s.user_id = b.user_id AND NOT s.simulated AND s.number = 1
        """
    )
    op.alter_column('sports_bankrolls', 'initial_cents', nullable=False)
    op.create_check_constraint('ck_sports_bankrolls_initial', 'sports_bankrolls', 'initial_cents > 0')
    for table in ('sports_parlays', 'sports_bets'):
        op.alter_column(table, 'stage_id', nullable=True)
