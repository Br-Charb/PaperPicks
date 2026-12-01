"""Provider identities and import availability

Revision ID: 0002
Revises: 0001

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0002"
down_revision: Union[str, Sequence[str], None] = "0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    with op.batch_alter_table("games", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column("provider_event_id", sa.String(length=100), nullable=True)
        )
        batch_op.add_column(
            sa.Column("home_provider_id", sa.String(length=100), nullable=True)
        )
        batch_op.add_column(
            sa.Column("away_provider_id", sa.String(length=100), nullable=True)
        )
        batch_op.create_unique_constraint(
            "uq_games_provider_event", ["provider_event_id"]
        )

    with op.batch_alter_table("props", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column("provider_key", sa.String(length=200), nullable=True)
        )
        batch_op.add_column(
            sa.Column("provider_market_id", sa.String(length=200), nullable=True)
        )
        batch_op.add_column(
            sa.Column("provider_player_id", sa.String(length=100), nullable=True)
        )
        batch_op.add_column(
            sa.Column("provider_team_id", sa.String(length=100), nullable=True)
        )
        batch_op.add_column(
            sa.Column("source_updated_at", sa.DateTime(timezone=True), nullable=True)
        )
        batch_op.add_column(
            sa.Column("imported_at", sa.DateTime(timezone=True), nullable=True)
        )
        batch_op.add_column(
            sa.Column(
                "source_available",
                sa.Boolean(),
                server_default=sa.true(),
                nullable=False,
            )
        )
        batch_op.add_column(
            sa.Column(
                "import_selected",
                sa.Boolean(),
                server_default=sa.true(),
                nullable=False,
            )
        )
        batch_op.add_column(
            sa.Column(
                "manual_override",
                sa.Boolean(),
                server_default=sa.false(),
                nullable=False,
            )
        )
        batch_op.add_column(
            sa.Column(
                "import_disabled",
                sa.Boolean(),
                server_default=sa.false(),
                nullable=False,
            )
        )
        batch_op.create_unique_constraint(
            "uq_props_provider_market", ["game_id", "provider_key"]
        )
        batch_op.drop_constraint("ck_props_stat_category", type_="check")
        batch_op.create_check_constraint(
            "ck_props_stat_category",
            "stat_category IN ('Game Outcome', 'Passing Yards', 'Rushing Yards', 'Receiving Yards', 'TDs', 'Passing TDs')",
        )
        batch_op.drop_constraint("ck_props_line_half_increment", type_="check")
        batch_op.create_check_constraint(
            "ck_props_line_half_increment",
            "line >= 0 AND line <= 100000 AND line * 2 = CAST(line * 2 AS INTEGER) AND (stat_category = 'Game Outcome' OR (line > 0 AND CAST(line * 2 AS INTEGER) % 2 <> 0))",
        )

    with op.batch_alter_table("bet_legs") as batch_op:
        batch_op.drop_constraint("ck_bet_legs_positive_line", type_="check")
        batch_op.create_check_constraint(
            "ck_bet_legs_positive_line", "line_snapshot >= 0"
        )


def downgrade() -> None:
    raise RuntimeError(
        "Restore a backup to downgrade: passing TDs and integer spreads cannot be represented by the old schema."
    )
