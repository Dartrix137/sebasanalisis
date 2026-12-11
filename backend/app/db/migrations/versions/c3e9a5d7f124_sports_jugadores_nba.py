"""sports: detalle de los jugadores de la NBA y el jugador de cada mercado de jugador

Pedido del usuario el 2026-12-11: los siete mercados de jugador de la NBA.

- `sports_player_stats`: un jugador en un partido (API-NBA), con minutos,
  puntos, rebotes y asistencias. Un jugador que no jugo no tiene fila.
- `sports_events.players_checked_at` / `players_loaded_at`: cuando se pidio el
  detalle de los jugadores y cuando llego.
- `player_id` en `sports_odds`, `sports_recommendations` y `sports_bets`, con un
  CHECK: un mercado de jugador (`basketball.player_...`) lleva el jugador, y
  ningun otro lo lleva. Las filas que ya hay no son de jugador y lo cumplen.

Revision ID: c3e9a5d7f124
Revises: a1d5c7e9b318
Create Date: 2026-12-11
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c3e9a5d7f124"
down_revision: str | None = "a1d5c7e9b318"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_PLAYER_CHECK = "(left(market_key, 18) = 'basketball.player_') = (player_id IS NOT NULL)"
_TABLES = (("sports_odds", "ck_sports_odds_player"), ("sports_recommendations", "ck_sports_rec_player"), ("sports_bets", "ck_sports_bets_player"))


def upgrade() -> None:
    op.create_table(
        "sports_player_stats",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("event_id", sa.UUID(), nullable=False),
        sa.Column("player_id", sa.UUID(), nullable=False),
        sa.Column("side", sa.String(length=4), nullable=False),
        sa.Column("minutes", sa.Numeric(5, 2), nullable=True),
        sa.Column("points", sa.SmallInteger(), nullable=True),
        sa.Column("rebounds", sa.SmallInteger(), nullable=True),
        sa.Column("assists", sa.SmallInteger(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("side IN ('home', 'away')", name="ck_sports_player_stats_side"),
        sa.CheckConstraint(
            "(minutes IS NULL OR minutes >= 0) AND (points IS NULL OR points >= 0)"
            " AND (rebounds IS NULL OR rebounds >= 0) AND (assists IS NULL OR assists >= 0)",
            name="ck_sports_player_stats_values",
        ),
        sa.ForeignKeyConstraint(["event_id"], ["sports_events.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["player_id"], ["sports_participants.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("event_id", "player_id", name="uq_sports_player_stat"),
    )
    op.create_index(op.f("ix_sports_player_stats_event_id"), "sports_player_stats", ["event_id"], unique=False)
    op.create_index(op.f("ix_sports_player_stats_player_id"), "sports_player_stats", ["player_id"], unique=False)

    op.add_column("sports_events", sa.Column("players_checked_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("sports_events", sa.Column("players_loaded_at", sa.DateTime(timezone=True), nullable=True))

    for table, check in _TABLES:
        op.add_column(table, sa.Column("player_id", sa.UUID(), nullable=True))
        op.create_foreign_key(op.f(f"fk_{table}_player_id_sports_participants"), table, "sports_participants", ["player_id"], ["id"])
        op.create_index(op.f(f"ix_{table}_player_id"), table, ["player_id"], unique=False)
        op.create_check_constraint(check, table, _PLAYER_CHECK)


def downgrade() -> None:
    for table, check in reversed(_TABLES):
        # Sin el jugador, una fila de un mercado de jugador no se entiende: se va.
        op.execute(sa.text(f"DELETE FROM {table} WHERE player_id IS NOT NULL"))
        op.drop_constraint(check, table, type_="check")
        op.drop_index(op.f(f"ix_{table}_player_id"), table_name=table)
        op.drop_constraint(op.f(f"fk_{table}_player_id_sports_participants"), table, type_="foreignkey")
        op.drop_column(table, "player_id")
    op.drop_column("sports_events", "players_loaded_at")
    op.drop_column("sports_events", "players_checked_at")
    op.drop_index(op.f("ix_sports_player_stats_player_id"), table_name="sports_player_stats")
    op.drop_index(op.f("ix_sports_player_stats_event_id"), table_name="sports_player_stats")
    op.drop_table("sports_player_stats")
