"""Store checked results and allow pushed bet legs."""
from alembic import op
import sqlalchemy as sa

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("bet_legs") as batch:
        batch.drop_constraint("ck_bet_legs_status", type_="check")
        batch.create_check_constraint("ck_bet_legs_status", "status IN ('pending', 'won', 'lost', 'cancelled', 'push')")
        batch.add_column(sa.Column("actual_value", sa.Float(), nullable=True))
        batch.add_column(sa.Column("checked_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("result_reason", sa.String(100), nullable=True))


def downgrade():
    # A push cannot be represented by the old schema without losing its meaning.
    if op.get_bind().execute(sa.text("SELECT count(*) FROM bet_legs WHERE status = 'push'")).scalar():
        raise RuntimeError("Cannot downgrade while pushed legs exist.")
    with op.batch_alter_table("bet_legs") as batch:
        batch.drop_column("result_reason")
        batch.drop_column("checked_at")
        batch.drop_column("actual_value")
        batch.drop_constraint("ck_bet_legs_status", type_="check")
        batch.create_check_constraint("ck_bet_legs_status", "status IN ('pending', 'won', 'lost', 'cancelled')")
