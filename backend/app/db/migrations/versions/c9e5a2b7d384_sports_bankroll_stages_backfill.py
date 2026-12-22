"""sports_bankroll_stages: lo que ya hay pasa a ser la etapa 1

Revision ID: c9e5a2b7d384
Revises: b8d4f1a6c273
Create Date: 2026-12-22 10:05:00.000000
"""

from typing import Sequence, Union

from alembic import op


revision: str = 'c9e5a2b7d384'
down_revision: Union[str, None] = 'b8d4f1a6c273'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """El capital configurado pasa a ser la etapa 1 de la cuenta real y de la
    simulada, con el mismo monto; cada apuesta y combinada queda en la suya."""
    # La version anterior de la API puede seguir en pie durante el despliegue: un
    # capital configurado justo aqui se quedaria sin etapas.
    op.execute("LOCK TABLE sports_bankrolls IN SHARE ROW EXCLUSIVE MODE")
    op.execute(
        """
        INSERT INTO sports_bankroll_stages (id, user_id, simulated, number, initial_cents, started_at)
        SELECT gen_random_uuid(), b.user_id, s.simulated, 1, b.initial_cents, b.created_at
        FROM sports_bankrolls b CROSS JOIN (VALUES (false), (true)) AS s (simulated)
        """
    )
    for table in ('sports_bets', 'sports_parlays'):
        op.execute(
            f"""
            UPDATE {table} t SET stage_id = s.id
            FROM sports_bankroll_stages s
            WHERE s.user_id = t.user_id AND s.simulated = t.simulated
            """
        )


def downgrade() -> None:
    for table in ('sports_parlays', 'sports_bets'):
        op.execute(f"UPDATE {table} SET stage_id = NULL")
    op.execute("DELETE FROM sports_bankroll_stages")
