from alembic import context
from sqlalchemy import create_engine, pool

from backend.config import Config
from backend.schema import metadata


def run(conn):
    context.configure(connection=conn, target_metadata=metadata)
    with context.begin_transaction():
        context.run_migrations()


provided = context.config.attributes.get("connection")
if provided is not None:
    run(provided)
else:
    engine = create_engine(Config.env().url, poolclass=pool.NullPool)
    with engine.connect() as connection:
        run(connection)
