"""sports: las tablas de deportes

Fase 6, tarea 1 (docs/PLATAFORMA_COMPLETA.md §8.4 y §8.5). Solo DDL: el juego
`deportes` lo crea la migracion siguiente.

Competiciones, participantes, partidos, sus estadisticas y cuotas capturadas
(todo del proveedor); los ajustes y las versiones del modelo de cada mercado;
lo que emitio el motor (`sports_recommendations`, nunca "predictions"); y el
capital y las apuestas de cada cuenta. Las cuotas van en `Numeric(8, 3)` y los
montos en centavos, `BigInteger`.

El downgrade borra las diez tablas con lo que tengan.

Revision ID: d63cef62d266
Revises: 0333f697b9f9
Create Date: 2026-12-07
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "d63cef62d266"
down_revision: str | None = "0333f697b9f9"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# El set va con el periodo `set` y solo con el (models/sports.py).
SET_NUMBER_CHECK = (
    "(period = 'set') = (set_number IS NOT NULL)"
    " AND (set_number IS NULL OR set_number BETWEEN 1 AND 5)"
)


def upgrade() -> None:
    op.create_table(
        "sports_competitions",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column(
            "sport",
            sa.Enum(
                "football",
                "basketball",
                "tennis",
                name="sport",
                native_enum=False,
                create_constraint=True,
                length=20,
            ),
            nullable=False,
        ),
        sa.Column("provider", sa.String(length=40), nullable=False),
        sa.Column("provider_ref", sa.String(length=80), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("country", sa.String(length=80), nullable=True),
        sa.Column("season", sa.String(length=20), nullable=False),
        sa.Column("enabled", sa.Boolean(), server_default="false", nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "sport", "provider", "provider_ref", "season", name="uq_sports_competition_ref"
        ),
    )
    op.create_table(
        "sports_model_versions",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("market_key", sa.String(length=60), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("params_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("report_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("market_key", "version", name="uq_sports_model_version"),
    )
    op.create_table(
        "sports_participants",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column(
            "sport",
            sa.Enum(
                "football",
                "basketball",
                "tennis",
                name="sport",
                native_enum=False,
                create_constraint=True,
                length=20,
            ),
            nullable=False,
        ),
        sa.Column("provider", sa.String(length=40), nullable=False),
        sa.Column("provider_ref", sa.String(length=80), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column(
            "kind",
            sa.Enum(
                "team",
                "player",
                name="sports_participant_kind",
                native_enum=False,
                create_constraint=True,
                length=10,
            ),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("sport", "provider", "provider_ref", name="uq_sports_participant_ref"),
    )
    op.create_table(
        "sports_bankrolls",
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column("initial_cents", sa.BigInteger(), nullable=False),
        sa.Column(
            "stake_mode",
            sa.Enum(
                "fixed",
                "proportional",
                name="sports_stake_mode",
                native_enum=False,
                create_constraint=True,
                length=20,
            ),
            nullable=False,
        ),
        sa.Column("stake_value", sa.Numeric(precision=14, scale=4), nullable=False),
        sa.Column("loss_limit_cents", sa.BigInteger(), nullable=True),
        sa.Column("max_exposure_cents", sa.BigInteger(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("initial_cents > 0", name="ck_sports_bankrolls_initial"),
        sa.CheckConstraint(
            "loss_limit_cents IS NULL OR loss_limit_cents > 0",
            name="ck_sports_bankrolls_loss_limit",
        ),
        sa.CheckConstraint(
            "max_exposure_cents IS NULL OR max_exposure_cents > 0",
            name="ck_sports_bankrolls_exposure",
        ),
        sa.CheckConstraint("stake_value > 0", name="ck_sports_bankrolls_stake"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("user_id"),
    )
    op.create_table(
        "sports_events",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("competition_id", sa.UUID(), nullable=False),
        sa.Column("provider_ref", sa.String(length=80), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "scheduled",
                "live",
                "finished",
                "postponed",
                "suspended",
                "cancelled",
                "abandoned",
                "retired",
                name="sports_event_status",
                native_enum=False,
                create_constraint=True,
                length=20,
            ),
            nullable=False,
        ),
        sa.Column("home_id", sa.UUID(), nullable=False),
        sa.Column("away_id", sa.UUID(), nullable=False),
        sa.Column("referee_name", sa.String(length=120), nullable=True),
        sa.Column("surface", sa.String(length=40), nullable=True),
        sa.Column("best_of", sa.Integer(), nullable=True),
        sa.Column("home_score", sa.Integer(), nullable=True),
        sa.Column("away_score", sa.Integer(), nullable=True),
        sa.Column("periods_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("best_of IS NULL OR best_of IN (3, 5)", name="ck_sports_events_best_of"),
        sa.CheckConstraint("home_id <> away_id", name="ck_sports_events_two_sides"),
        sa.ForeignKeyConstraint(
            ["away_id"],
            ["sports_participants.id"],
        ),
        sa.ForeignKeyConstraint(
            ["competition_id"],
            ["sports_competitions.id"],
        ),
        sa.ForeignKeyConstraint(
            ["home_id"],
            ["sports_participants.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("competition_id", "provider_ref", name="uq_sports_event_ref"),
    )
    op.create_index(op.f("ix_sports_events_away_id"), "sports_events", ["away_id"], unique=False)
    op.create_index(
        op.f("ix_sports_events_competition_id"), "sports_events", ["competition_id"], unique=False
    )
    op.create_index(op.f("ix_sports_events_home_id"), "sports_events", ["home_id"], unique=False)
    op.create_index(
        op.f("ix_sports_events_starts_at"), "sports_events", ["starts_at"], unique=False
    )
    op.create_table(
        "sports_market_settings",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("market_key", sa.String(length=60), nullable=False),
        sa.Column("competition_id", sa.UUID(), nullable=True),
        sa.Column("enabled", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("min_edge", sa.Numeric(precision=5, scale=3), nullable=True),
        sa.Column("band_medium", sa.Numeric(precision=5, scale=3), nullable=True),
        sa.Column("band_strong", sa.Numeric(precision=5, scale=3), nullable=True),
        sa.Column("active_model_version", sa.Integer(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "band_medium IS NULL OR band_strong IS NULL OR band_medium < band_strong",
            name="ck_sports_market_bands",
        ),
        sa.CheckConstraint("min_edge IS NULL OR min_edge > 0", name="ck_sports_market_min_edge"),
        sa.ForeignKeyConstraint(["competition_id"], ["sports_competitions.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "market_key",
            "competition_id",
            name="uq_sports_market_setting",
            postgresql_nulls_not_distinct=True,
        ),
    )
    op.create_table(
        "sports_event_stats",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("event_id", sa.UUID(), nullable=False),
        sa.Column("participant_id", sa.UUID(), nullable=False),
        sa.Column(
            "period",
            sa.Enum(
                "full",
                "first_half",
                "set",
                name="sports_period",
                native_enum=False,
                create_constraint=True,
                length=20,
            ),
            nullable=False,
        ),
        sa.Column("stat", sa.String(length=40), nullable=False),
        sa.Column("value", sa.Numeric(precision=10, scale=2), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("value >= 0", name="ck_sports_event_stats_value"),
        sa.ForeignKeyConstraint(["event_id"], ["sports_events.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["participant_id"],
            ["sports_participants.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "event_id", "participant_id", "period", "stat", name="uq_sports_event_stat"
        ),
    )
    op.create_index(
        op.f("ix_sports_event_stats_event_id"), "sports_event_stats", ["event_id"], unique=False
    )
    op.create_table(
        "sports_odds",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("event_id", sa.UUID(), nullable=False),
        sa.Column("market_key", sa.String(length=60), nullable=False),
        sa.Column(
            "period",
            sa.Enum(
                "full",
                "first_half",
                "set",
                name="sports_period",
                native_enum=False,
                create_constraint=True,
                length=20,
            ),
            nullable=False,
        ),
        sa.Column("set_number", sa.SmallInteger(), nullable=True),
        sa.Column("line", sa.Numeric(precision=6, scale=1), nullable=True),
        sa.Column("selection", sa.String(length=20), nullable=False),
        sa.Column("bookmaker", sa.String(length=80), nullable=False),
        sa.Column("odds", sa.Numeric(precision=8, scale=3), nullable=False),
        sa.Column("captured_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("odds > 1", name="ck_sports_odds_odds"),
        sa.CheckConstraint(SET_NUMBER_CHECK, name="ck_sports_odds_set_number"),
        sa.ForeignKeyConstraint(["event_id"], ["sports_events.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_sports_odds_event_market", "sports_odds", ["event_id", "market_key"], unique=False
    )
    op.create_table(
        "sports_recommendations",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column(
            "mode",
            sa.Enum(
                "daily",
                "match",
                "user_bet",
                name="sports_recommendation_mode",
                native_enum=False,
                create_constraint=True,
                length=10,
            ),
            nullable=False,
        ),
        sa.Column("user_id", sa.UUID(), nullable=True),
        sa.Column("event_id", sa.UUID(), nullable=False),
        sa.Column("market_key", sa.String(length=60), nullable=False),
        sa.Column(
            "period",
            sa.Enum(
                "full",
                "first_half",
                "set",
                name="sports_period",
                native_enum=False,
                create_constraint=True,
                length=20,
            ),
            nullable=False,
        ),
        sa.Column("set_number", sa.SmallInteger(), nullable=True),
        sa.Column("line", sa.Numeric(precision=6, scale=1), nullable=True),
        sa.Column("selection", sa.String(length=20), nullable=False),
        sa.Column("model_probability", sa.Float(), nullable=True),
        sa.Column("market_probability", sa.Float(), nullable=True),
        sa.Column("odds", sa.Numeric(precision=8, scale=3), nullable=True),
        sa.Column(
            "odds_source",
            sa.Enum(
                "provider",
                "user",
                name="sports_odds_source",
                native_enum=False,
                create_constraint=True,
                length=10,
            ),
            nullable=True,
        ),
        sa.Column("min_odds", sa.Numeric(precision=8, scale=3), nullable=True),
        sa.Column("edge", sa.Float(), nullable=True),
        sa.Column(
            "band",
            sa.Enum(
                "none",
                "weak",
                "medium",
                "strong",
                name="sports_signal_band",
                native_enum=False,
                create_constraint=True,
                length=10,
            ),
            nullable=False,
        ),
        sa.Column(
            "decision",
            sa.Enum(
                "RECOMMEND",
                "NO_BET",
                name="sports_recommendation_decision",
                native_enum=False,
                create_constraint=True,
                length=10,
            ),
            nullable=False,
        ),
        sa.Column("missing_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("model_version", sa.Integer(), nullable=True),
        sa.Column(
            "settlement",
            sa.Enum(
                "pending",
                "won",
                "lost",
                "void",
                name="sports_settlement",
                native_enum=False,
                create_constraint=True,
                length=10,
            ),
            server_default="pending",
            nullable=False,
        ),
        sa.Column(
            "published_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "(mode = 'user_bet') = (user_id IS NOT NULL)", name="ck_sports_rec_user_bet"
        ),
        sa.CheckConstraint("min_odds IS NULL OR min_odds > 1", name="ck_sports_rec_min_odds"),
        sa.CheckConstraint(SET_NUMBER_CHECK, name="ck_sports_rec_set_number"),
        sa.CheckConstraint("odds IS NULL OR odds > 1", name="ck_sports_rec_odds"),
        sa.ForeignKeyConstraint(
            ["event_id"],
            ["sports_events.id"],
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_sports_rec_mode_published",
        "sports_recommendations",
        ["mode", "published_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_sports_recommendations_event_id"),
        "sports_recommendations",
        ["event_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_sports_recommendations_user_id"),
        "sports_recommendations",
        ["user_id"],
        unique=False,
    )
    op.create_table(
        "sports_bets",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("recommendation_id", sa.UUID(), nullable=True),
        sa.Column("event_id", sa.UUID(), nullable=False),
        sa.Column("market_key", sa.String(length=60), nullable=False),
        sa.Column(
            "period",
            sa.Enum(
                "full",
                "first_half",
                "set",
                name="sports_period",
                native_enum=False,
                create_constraint=True,
                length=20,
            ),
            nullable=False,
        ),
        sa.Column("set_number", sa.SmallInteger(), nullable=True),
        sa.Column("line", sa.Numeric(precision=6, scale=1), nullable=True),
        sa.Column("selection", sa.String(length=20), nullable=False),
        sa.Column("odds", sa.Numeric(precision=8, scale=3), nullable=False),
        sa.Column("stake_cents", sa.BigInteger(), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column("simulated", sa.Boolean(), server_default="false", nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "pending",
                "won",
                "lost",
                "void",
                name="sports_settlement",
                native_enum=False,
                create_constraint=True,
                length=10,
            ),
            server_default="pending",
            nullable=False,
        ),
        sa.Column("profit_cents", sa.BigInteger(), nullable=True),
        sa.Column("settled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("corrected_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("correction_reason", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "(status = 'pending') = (settled_at IS NULL)", name="ck_sports_bets_settled"
        ),
        sa.CheckConstraint(
            "(corrected_at IS NULL) = (correction_reason IS NULL)", name="ck_sports_bets_correction"
        ),
        sa.CheckConstraint("odds > 1", name="ck_sports_bets_odds"),
        sa.CheckConstraint("stake_cents > 0", name="ck_sports_bets_stake"),
        sa.CheckConstraint(SET_NUMBER_CHECK, name="ck_sports_bets_set_number"),
        sa.ForeignKeyConstraint(
            ["event_id"],
            ["sports_events.id"],
        ),
        sa.ForeignKeyConstraint(
            ["recommendation_id"], ["sports_recommendations.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_sports_bets_event_id"), "sports_bets", ["event_id"], unique=False)
    op.create_index(
        op.f("ix_sports_bets_recommendation_id"), "sports_bets", ["recommendation_id"], unique=False
    )
    op.create_index(op.f("ix_sports_bets_user_id"), "sports_bets", ["user_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_sports_bets_user_id"), table_name="sports_bets")
    op.drop_index(op.f("ix_sports_bets_recommendation_id"), table_name="sports_bets")
    op.drop_index(op.f("ix_sports_bets_event_id"), table_name="sports_bets")
    op.drop_table("sports_bets")
    op.drop_index(op.f("ix_sports_recommendations_user_id"), table_name="sports_recommendations")
    op.drop_index(op.f("ix_sports_recommendations_event_id"), table_name="sports_recommendations")
    op.drop_index("ix_sports_rec_mode_published", table_name="sports_recommendations")
    op.drop_table("sports_recommendations")
    op.drop_index("ix_sports_odds_event_market", table_name="sports_odds")
    op.drop_table("sports_odds")
    op.drop_index(op.f("ix_sports_event_stats_event_id"), table_name="sports_event_stats")
    op.drop_table("sports_event_stats")
    op.drop_table("sports_market_settings")
    op.drop_index(op.f("ix_sports_events_starts_at"), table_name="sports_events")
    op.drop_index(op.f("ix_sports_events_home_id"), table_name="sports_events")
    op.drop_index(op.f("ix_sports_events_competition_id"), table_name="sports_events")
    op.drop_index(op.f("ix_sports_events_away_id"), table_name="sports_events")
    op.drop_table("sports_events")
    op.drop_table("sports_bankrolls")
    op.drop_table("sports_participants")
    op.drop_table("sports_model_versions")
    op.drop_table("sports_competitions")
