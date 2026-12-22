"""sports_bankroll_stages: etapas y movimientos del capital de deportes

Revision ID: b8d4f1a6c273
Revises: a7d2e4c9b310
Create Date: 2026-12-22 10:00:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'b8d4f1a6c273'
down_revision: Union[str, None] = 'a7d2e4c9b310'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'sports_bankroll_stages',
        sa.Column('id', sa.UUID(), nullable=False),
        sa.Column('user_id', sa.UUID(), nullable=False),
        sa.Column('simulated', sa.Boolean(), nullable=False),
        sa.Column('number', sa.Integer(), nullable=False),
        sa.Column('initial_cents', sa.BigInteger(), nullable=False),
        sa.Column('started_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('closed_at', sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint('initial_cents > 0', name='ck_sports_bankroll_stages_initial'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('user_id', 'simulated', 'number', name='uq_sports_bankroll_stage_number'),
    )
    op.create_index(
        'uq_sports_bankroll_stage_open',
        'sports_bankroll_stages',
        ['user_id', 'simulated'],
        unique=True,
        postgresql_where=sa.text('closed_at IS NULL'),
    )
    op.create_table(
        'sports_bankroll_movements',
        sa.Column('id', sa.UUID(), nullable=False),
        sa.Column('stage_id', sa.UUID(), nullable=False),
        sa.Column(
            'kind',
            sa.Enum(
                'deposit', 'withdrawal',
                name='sports_movement_kind', native_enum=False, create_constraint=True, length=20,
            ),
            nullable=False,
        ),
        sa.Column('amount_cents', sa.BigInteger(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('voided_at', sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint('amount_cents > 0', name='ck_sports_bankroll_movements_amount'),
        sa.ForeignKeyConstraint(['stage_id'], ['sports_bankroll_stages.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(
        op.f('ix_sports_bankroll_movements_stage_id'), 'sports_bankroll_movements', ['stage_id'], unique=False
    )
    for table in ('sports_bets', 'sports_parlays'):
        op.add_column(table, sa.Column('stage_id', sa.UUID(), nullable=True))
        op.create_foreign_key(
            f'{table}_stage_id_fkey', table, 'sports_bankroll_stages', ['stage_id'], ['id'], ondelete='CASCADE'
        )
        op.create_index(op.f(f'ix_{table}_stage_id'), table, ['stage_id'], unique=False)


def downgrade() -> None:
    for table in ('sports_parlays', 'sports_bets'):
        op.drop_index(op.f(f'ix_{table}_stage_id'), table_name=table)
        op.drop_constraint(f'{table}_stage_id_fkey', table, type_='foreignkey')
        op.drop_column(table, 'stage_id')
    op.drop_index(op.f('ix_sports_bankroll_movements_stage_id'), table_name='sports_bankroll_movements')
    op.drop_table('sports_bankroll_movements')
    op.drop_index('uq_sports_bankroll_stage_open', table_name='sports_bankroll_stages')
    op.drop_table('sports_bankroll_stages')
