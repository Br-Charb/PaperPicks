"""Existing PaperPicks schema

Revision ID: 0001
Revises:

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0001"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "games",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("away_team", sa.String(length=3), nullable=False),
        sa.Column("home_team", sa.String(length=3), nullable=False),
        sa.Column("kickoff_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "status", sa.String(length=20), server_default="scheduled", nullable=False
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('scheduled', 'in_progress', 'final', 'postponed', 'cancelled')",
            name="ck_games_status",
        ),
        sa.CheckConstraint("away_team <> home_team", name="ck_games_distinct_teams"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "away_team", "home_team", "kickoff_at", name="uq_games_matchup_kickoff"
        ),
    )
    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("username", sa.String(length=50), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("hashed_password", sa.String(length=255), nullable=False),
        sa.Column(
            "role", sa.String(length=20), server_default="member", nullable=False
        ),
        sa.Column(
            "balance", sa.Integer(), server_default=sa.text("(10000)"), nullable=False
        ),
        sa.Column(
            "account_status",
            sa.String(length=20),
            server_default="active",
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "account_status IN ('active', 'suspended')", name="ck_users_account_status"
        ),
        sa.CheckConstraint("role IN ('member', 'admin')", name="ck_users_role"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("email", name="uq_users_email"),
        sa.UniqueConstraint("username", name="uq_users_username"),
    )
    op.create_table(
        "bets",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("wager", sa.Integer(), nullable=False),
        sa.Column("multiplier", sa.Float(), nullable=False),
        sa.Column("potential_payout", sa.Integer(), nullable=False),
        sa.Column("actual_payout", sa.Integer(), server_default="0", nullable=False),
        sa.Column(
            "status", sa.String(length=20), server_default="pending", nullable=False
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column("settled_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('pending', 'won', 'lost', 'cancelled')", name="ck_bets_status"
        ),
        sa.CheckConstraint(
            "actual_payout >= 0", name="ck_bets_non_negative_actual_payout"
        ),
        sa.CheckConstraint("multiplier > 0", name="ck_bets_positive_multiplier"),
        sa.CheckConstraint(
            "potential_payout > 0", name="ck_bets_positive_potential_payout"
        ),
        sa.CheckConstraint("wager > 0", name="ck_bets_positive_wager"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_bets_user_id"),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("bets", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_bets_user_id"), ["user_id"], unique=False)

    op.create_table(
        "props",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("game_id", sa.Integer(), nullable=False),
        sa.Column("player_name", sa.String(length=100), nullable=False),
        sa.Column("stat_category", sa.String(length=30), nullable=False),
        sa.Column("line", sa.Float(), nullable=False),
        sa.Column(
            "status", sa.String(length=20), server_default="draft", nullable=False
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "stat_category IN ('Game Outcome', 'Passing Yards', 'Rushing Yards', 'Receiving Yards', 'TDs')",
            name="ck_props_stat_category",
        ),
        sa.CheckConstraint(
            "status IN ('draft', 'published', 'locked', 'settled', 'cancelled')",
            name="ck_props_status",
        ),
        sa.CheckConstraint(
            "line > 0 AND line * 2 = CAST(line * 2 AS INTEGER) AND CAST(line * 2 AS INTEGER) % 2 <> 0",
            name="ck_props_line_half_increment",
        ),
        sa.ForeignKeyConstraint(["game_id"], ["games.id"], name="fk_props_game_id"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "game_id",
            "player_name",
            "stat_category",
            name="uq_props_game_player_category",
        ),
    )
    with op.batch_alter_table("props", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_props_game_id"), ["game_id"], unique=False)

    op.create_table(
        "bet_legs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("bet_id", sa.Integer(), nullable=False),
        sa.Column("prop_id", sa.Integer(), nullable=False),
        sa.Column("pick", sa.String(length=10), nullable=False),
        sa.Column("line_snapshot", sa.Float(), nullable=False),
        sa.Column(
            "status", sa.String(length=20), server_default="pending", nullable=False
        ),
        sa.CheckConstraint("pick IN ('over', 'under')", name="ck_bet_legs_pick"),
        sa.CheckConstraint(
            "status IN ('pending', 'won', 'lost', 'cancelled')",
            name="ck_bet_legs_status",
        ),
        sa.CheckConstraint("line_snapshot > 0", name="ck_bet_legs_positive_line"),
        sa.ForeignKeyConstraint(
            ["bet_id"], ["bets.id"], name="fk_bet_legs_bet_id", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["prop_id"], ["props.id"], name="fk_bet_legs_prop_id"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("bet_id", "prop_id", name="uq_bet_legs_bet_prop"),
    )
    with op.batch_alter_table("bet_legs", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_bet_legs_bet_id"), ["bet_id"], unique=False
        )
        batch_op.create_index(
            batch_op.f("ix_bet_legs_prop_id"), ["prop_id"], unique=False
        )


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table("bet_legs", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_bet_legs_prop_id"))
        batch_op.drop_index(batch_op.f("ix_bet_legs_bet_id"))

    op.drop_table("bet_legs")
    with op.batch_alter_table("props", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_props_game_id"))

    op.drop_table("props")
    with op.batch_alter_table("bets", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_bets_user_id"))

    op.drop_table("bets")
    op.drop_table("users")
    op.drop_table("games")
