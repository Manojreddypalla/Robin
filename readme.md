# Robin

Robin is a local-first AI application with a FastAPI backend, a React/TypeScript interface, and a native Python CLI. Its existing workspaces cover chat, PDF/EPUB books, repository inspection, deep research, ingestion, memory, model providers, MCP clients, external CLI agents, tools, and settings.

## Deep Research & Local Literature

- **Recursive Research Engine:** Executes pinned `dzhng/deep-research` (`1f8f3e2`) through Robin's model and source adapters across `standard`, `deep`, `academic`, `local`, and `combined` modes.
- **Curated Web & Academic Discovery:** Queries Wikipedia, arXiv, and DuckDuckGo, prioritizes 55 categorized high-signal domains (reference, academic, engineering docs, analysis, data/standards), parses full page content in parallel, and enforces source-checked citations.
- **Local Research (PDF / EPUB / MD / TXT):** Upload research papers, books, and EPUBs directly from the Deep Research or Vault panels and run `local` or `combined` research over indexed and full-text lexical passages.
- **Live Progress Trace:** Starts runs asynchronously (`POST /api/research/start`), streams stage/query/source/learning progress into a collapsible trace panel, and supports cancellation.

Development continues in the full application on `codex/robin-integrated-rebuild`. The backend reliability changes preserve the existing interface. The separate experimental application is not the default launch target.

## Run locally on Windows

Use Python 3.11 and Node.js 22 or newer. From the repository root:

```powershell
python -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
Push-Location frontend
npm ci
Pop-Location
Push-Location backend/research_engine
npm ci --ignore-scripts
Pop-Location
.\venv\Scripts\python.exe -c "import gitingest"
npm ci --ignore-scripts --prefix backend/code_engine
.\start.ps1
```

Configure provider endpoints and models in Settings. Cloud providers require valid credentials. Local generation requires a running Ollama or another supported local endpoint and an installed model. Robin reports unavailable selected providers rather than silently substituting another model.

The repository workspace executes pinned OpenCode with the selected model, including local Ollama models through a native context-controlled adapter. GitIngest extraction, source inspection, expandable tool activity, reviewed snapshot diffs, CLI command approvals, cancellation and retained sessions are described in the [repository agent guide](docs/REPOSITORY_AGENT.md).

The app runs at [localhost:5173](http://127.0.0.1:5173); API documentation is at [localhost:8000/docs](http://127.0.0.1:8000/docs). Use `.\stop.ps1` to stop it. Launch services only once; the frontend uses a strict port to avoid opening a second application on an unexpected port.

SQLite stores application records by default. Optional Qdrant, MongoDB and Neo4j services retain compatibility with existing installations. The checked-in Docker Compose configuration describes legacy services; review its development credentials before using it outside a private local environment.

## Code layout

| Path | Purpose |
| --- | --- |
| `backend/app/routers/` | Existing REST and streaming API contracts |
| `backend/app/services/` | Chat, retrieval, ingestion, jobs, research, providers and developer workflows |
| `backend/app/core/` | Configuration, transactions, cancellation, execution bounds and credentials |
| `backend/app/persistence/`, `migrations/` | Optional PostgreSQL adapter and versioned schema |
| `frontend/` | Existing React interface and PDF.js reader |
| `cli/`, `robin.ps1` | Native CLI sharing backend services |
| `tests/` | Isolated API, cancellation, ingestion, MCP and PostgreSQL regression checks |
| `MCP_AGENT/` | Existing reference MCP server used by compatibility tests |
| `versions/robin2.0/` | Preserved legacy source; excluded runtime output stays local |

Books, cloned repositories, credentials, databases, logs, experiment files and local agent/progress notes are excluded from new commits. Local instructions and progress are maintained separately from published product documentation.

## Validate

```powershell
$env:OPENBLAS_NUM_THREADS = '1'
$env:OMP_NUM_THREADS = '1'
.\venv\Scripts\python.exe -B -m unittest discover -s tests -v
Push-Location frontend
npm run build
Pop-Location
```

Live PostgreSQL tests are opt-in: install `requirements-postgres.txt` and set `ROBIN_TEST_POSTGRES_URL` to a disposable local PostgreSQL/pgvector server on port 5544. They create and remove their own test databases. Do not point them at an application database.

Install `requirements-dev.txt` for `ruff check backend cli tests scripts migrations --select F,E9` and `ruff format --check backend cli tests scripts migrations`.

## Documentation and current limits

- [Architecture](docs/ARCHITECTURE.md): runtime boundaries and storage behavior.
- [Database migration](docs/DATABASE_DESIGN.md): optional PostgreSQL setup, reconciliation and rollback.
- [Provider architecture](docs/PROVIDER_ARCHITECTURE.md): selection, discovery and secret handling.
- [Open-source research engine](docs/research/DEEP_RESEARCH_ENGINE_EVALUATION.md): pinned dzhng/deep-research code, Robin adapters and evaluated alternatives.
- [User guide](docs/USER_GUIDE.md) and [CLI guide](docs/CLI_GUIDE.md).
- [Third-party notices](docs/THIRD_PARTY_NOTICES.md).

The PostgreSQL application adapter, source versions, full-text search and 768-dimensional vectors have integration tests. Existing Qdrant/MongoDB/Neo4j datasets have not been migrated into that backend, so the default installation has not been switched. Developer commands use reviewed actions and execution limits; they run with the current user's OS permissions. Model capability labels remain inferred, and the complete production directive still has outstanding acceptance work.

The dependency manifest retains historical packages and has not been verified by a fresh-environment installation. Keep obsolete third-party Python CLI environments separate: the old PyPI `gemini-cli` package pins a deprecated SDK/protobuf combination incompatible with the memory runtime. External CLI discovery is not proof of compatibility.
