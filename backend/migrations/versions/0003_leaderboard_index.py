"""Leaderboard index on users

Revision ID: 0003
Revises: 0002

"""

from typing import Sequence, Union

from alembic import op

revision: str = "0003"
down_revision: Union[str, Sequence[str], None] = "0002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_index("ix_users_status_balance", "users", ["account_status", "balance"])


def downgrade() -> None:
    op.drop_index("ix_users_status_balance", table_name="users")
