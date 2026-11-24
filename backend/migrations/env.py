from alembic import context
from sqlalchemy import create_engine

from app.config import settings

# Migrations are hand-written SQL (row-level security needs it), so no autogenerate metadata.
engine = create_engine(settings.migration_database_url)
with engine.connect() as connection:
    context.configure(connection=connection, target_metadata=None)
    with context.begin_transaction():
        context.run_migrations()
