from alembic import context
from sqlalchemy import create_engine, pool
from app.core.config import MIGRATION_DATABASE_URL
from app.db import Base
import app.models  # Register metadata.

config = context.config
target_metadata = Base.metadata
# Programmatic tests may supply an isolated connection; never log credentials.
connection = config.attributes.get("connection")


def run(connection):
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        render_as_batch=connection.dialect.name == "sqlite",
    )
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    context.configure(
        url=MIGRATION_DATABASE_URL,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()
elif connection is not None:
    run(connection)
else:
    engine = create_engine(MIGRATION_DATABASE_URL, poolclass=pool.NullPool)
    with engine.connect() as connection:
        run(connection)
