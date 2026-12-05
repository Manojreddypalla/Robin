"""Create a private rebuild-owned PostgreSQL dump and verify it in a new database."""
from pathlib import Path
import json
import subprocess
import uuid

container='robin3-rebuild-postgres-1'
folder=Path('data/backups');folder.mkdir(parents=True,exist_ok=True)
target=folder/f'robin-{uuid.uuid4().hex}.dump'
with target.open('wb') as output:
    subprocess.run(['docker','exec',container,'pg_dump','-U','robin','-Fc','robin_rebuild'],stdout=output,check=True)
restored='robin_restore_test_'+uuid.uuid4().hex
subprocess.run(['docker','exec',container,'createdb','-U','robin',restored],check=True)
try:
    with target.open('rb') as source:
        subprocess.run(['docker','exec','-i',container,'pg_restore','-U','robin','--no-owner','-d',restored],stdin=source,check=True)
    query='SELECT count(*) FROM documents; SELECT count(*) FROM document_pages; SELECT version_num FROM alembic_version;'
    def counts(database):
        return subprocess.check_output(['docker','exec',container,'psql','-U','robin','-d',database,'-At','-c',query],text=True).strip()
    original,copy=counts('robin_rebuild'),counts(restored)
    assert original==copy,(original,copy)
    print(json.dumps({'backup':str(target),'restore_verified':True,'documents_pages_schema':original.splitlines()}))
finally:
    subprocess.run(['docker','exec',container,'dropdb','-U','robin',restored],check=True)
