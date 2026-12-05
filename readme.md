# Robin 3.0 production rebuild

This branch contains an in-progress isolated rebuild. It is not a replacement for the preserved application yet. The accepted full scope is in [docs/REBUILD_DIRECTIVE.md](docs/REBUILD_DIRECTIVE.md); actual status and remaining work are in [docs/PROGRESS.md](docs/PROGRESS.md).

## Verified workflow

Discover a managed PDF/text file, register its content-hash version, extract pages into PostgreSQL, search with full-text search, inspect hash-verified original evidence, and read PDF pages using PDF.js with selectable text and basic query-term highlights. The actual 535-page AI Engineering book is registered locally. No AI answers, semantic embeddings, developer execution, complete reader, or production migration are claimed in this runtime.

## Local setup on Windows

Use Node >=22.13 and Python >=3.11. Copy configs/rebuild.env.example to .env.rebuild and set a random database password and matching URL. Set ROBIN_BOOKS_DIR to your original managed library. Do not point the database at Nexus. Docker is required for the supplied PostgreSQL/pgvector service.

```powershell
.\scripts\setup-rebuild.ps1
.\scripts\start-rebuild.ps1
.\scripts\stop-rebuild.ps1
```

Frontend: http://127.0.0.1:5174 · API: http://127.0.0.1:8001/docs · PostgreSQL: localhost:5544. Services bind to localhost. Stop retains the database volume. Do not use docker compose down -v unless explicitly deleting disposable rebuild data.

## Verification

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe scripts/verify_migrations.py
.\.venv\Scripts\python.exe scripts/backup_database.py
.\.venv\Scripts\python.exe -m playwright install chromium
.\.venv\Scripts\python.exe scripts/browser_check.py
cd apps/web
npm run build
```

The browser check expects the real AI Engineering document to be registered; it does not seed demo data. Pytest creates temporary originals and rolls back its database writes. Migration verification creates and removes only a uniquely named test database. Backup verification restores into a different disposable database. Full test details and limitations are in docs/PROGRESS.md.

## Architecture and preservation

New runtime: backend/robin and apps/web. Alembic: migrations. PostgreSQL/pgvector has its own compose project and persistent volume. Tracked root Python files inherited from the old commit were moved to versions/legacy-base inside this isolated worktree to prevent package shadowing. The original dirty application remains in D:/Projects/Robin; it was not replaced by this worktree.

No real-data migration has occurred. Old SQLite, Qdrant, MongoDB and Neo4j remain intact. Original source files remain authoritative. PostgreSQL stores extracted representations and provenance; no book content, credentials, user databases or private repositories should be committed. See docs/THIRD_PARTY_NOTICES.md for initial dependency notices and docs/REBUILD_AUDIT.md for open engineering risks.
