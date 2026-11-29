# Database transition

## Active and optional storage

The full application uses `data/robin.db` by default. Existing Qdrant, MongoDB and Neo4j data are retained. Setting the process environment variable `ROBIN_DATABASE_URL` explicitly selects the PostgreSQL adapter; this variable is read from the process environment, not automatically from `.env`.

No automatic database cutover occurs. A verified copy of application records does not prove parity for legacy vector, graph or checkpoint data.

## PostgreSQL schema

Install `requirements-postgres.txt`. The SQLAlchemy Core adapter preserves current API contracts, text timestamps, and serialized JSON fields while using explicit transactions, bound parameters, bounded pooling and foreign keys. This compatibility layer avoids rewriting the UI and every service at once. SQLite-sized integer fields use PostgreSQL BIGINT, including nanosecond timestamps.

Alembic revision `app_0001` creates the existing 13 application tables and source-index tables:

| Table | Role |
| --- | --- |
| `source_records` | Managed source identity and active version |
| `source_versions` | Content hash and indexing version |
| `source_chunks` | Source-linked text, location metadata and indexed full-text search |
| `embedding_models` | Immutable embedding model identity and dimension |
| `source_embeddings_768` | 768-dimensional pgvector embeddings linked to chunks and model |

Retrieval combines full-text ranking and exact vector similarity using reciprocal-rank fusion. No HNSW index is created in this revision. Source versions and hashes are verified before returning evidence. Lexical chunks are committed before embedding so an embedding outage does not remove text evidence.

## Rehearse a migration

Back up SQLite consistently with its backup API, and use a dedicated Robin destination. Keep application writes stopped for a final cutover snapshot. Configure the URL in the environment without adding credentials to Git or command history:

```powershell
# Set ROBIN_DATABASE_URL securely in this process first.
.\venv\Scripts\python.exe -m alembic upgrade head
.\venv\Scripts\python.exe scripts/migrate_storage.py --source data/robin.db --url-env ROBIN_DATABASE_URL --report data/migration-dry-run.json
.\venv\Scripts\python.exe scripts/migrate_storage.py --source data/robin.db --url-env ROBIN_DATABASE_URL --apply --report data/migration-applied.json
```

The first command creates the schema. The second is read-only reconciliation. `--apply` is required to copy rows. By default, the script reads `ROBIN_MIGRATION_DATABASE_URL`; the example explicitly selects `ROBIN_DATABASE_URL` instead.

The migration reads a consistent source snapshot, refuses differing destination rows, inserts within one transaction, and compares row counts and canonical SHA-256 checksums per table. An exact rerun is idempotent. A mismatch rolls back the copy. PostgreSQL administrative databases and database names containing `nexus` are rejected.

On 2026-11-29, a separate shadow database reconciled eight threads, 26 messages, 13 memories, five books, nine repositories, six MCP server registrations and five provider records. This is an application-record snapshot, not a migrated semantic corpus. Reports and backup copies stay in ignored local storage.

## Cutover and rollback requirements

Before choosing PostgreSQL for the running app, migrate or rebuild and reconcile the real source indexes, legacy memories and other required datasets. Verify credentials on the same Windows account, inspect duplicate sources and orphaned foreign keys, and run API/browser acceptance against the candidate database. Keep original stores and backups until explicit approval for removal.

Rollback before cutover means continuing to use the unchanged SQLite configuration. After accepting writes in PostgreSQL, simply removing the URL would hide those newer records; plan and verify reverse reconciliation before such a rollback. Alembic downgrade removes schema and is tested only on disposable databases. It is not a production data rollback command.
