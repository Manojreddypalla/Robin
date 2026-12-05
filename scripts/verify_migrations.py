"""Exercise upgrade/downgrade on a new disposable database, never application tables."""
import os
import subprocess
import sys
import uuid
from sqlalchemy import create_engine, text
from robin.config import Settings

url = create_engine(Settings().database_url.get_secret_value()).url
assert url.host == '127.0.0.1' and url.port == 5544 and url.database == 'robin_rebuild'
name = 'robin_rebuild_migration_test_'+uuid.uuid4().hex
admin = create_engine(url.set(database='postgres'), isolation_level='AUTOCOMMIT')
with admin.connect() as connection:
    connection.execute(text(f'CREATE DATABASE "{name}"'))
try:
    env = dict(os.environ, ROBIN_DATABASE_URL=url.set(database=name).render_as_string(hide_password=False))
    for revision in ('head', 'base', 'head'):
        operation = 'downgrade' if revision=='base' else 'upgrade'
        subprocess.run([sys.executable,'-m','alembic',operation,revision],env=env,check=True)
    check = create_engine(url.set(database=name))
    with check.connect() as connection:
        assert connection.scalar(text('SELECT version_num FROM alembic_version')) == '0002'
        assert connection.scalar(text("SELECT extversion FROM pg_extension WHERE extname='vector'")) == '0.8.2'
    check.dispose()
    print('Fresh migration, downgrade and re-upgrade passed on disposable PostgreSQL database.')
finally:
    with admin.connect() as connection:
        connection.execute(text(f'DROP DATABASE "{name}" WITH (FORCE)'))
    admin.dispose()
