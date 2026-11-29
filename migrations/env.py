from alembic import context
from backend.app.persistence.postgres import database_url, get_engine
from backend.app.persistence.schema import application_metadata

url = database_url()
if not url:
    raise RuntimeError(
        "Set ROBIN_DATABASE_URL to the dedicated Robin PostgreSQL database before migrating."
    )
with get_engine(url).connect() as connection:
    context.configure(
        connection=connection,
        target_metadata=application_metadata(),
        version_table="robin_schema_version",
    )
    with context.begin_transaction():
        context.run_migrations()
