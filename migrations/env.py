"""Alembic entry point. The database comes from DATABASE_URL, like the app's."""
from alembic import context

from api import models  # noqa: F401  (registers the tables)
from api.db import Base, get_engine

with get_engine().connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()
