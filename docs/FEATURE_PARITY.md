# Capability status

The existing full interface is retained. Availability depends on installed models, valid credentials, configured services and approved actions. Implemented features below are not a declaration that the complete production roadmap has passed acceptance.

| Capability | Current implementation | Remaining validation or work |
| --- | --- | --- |
| Web application | Existing ten React workspaces; browser navigation and PDF smoke checks pass | Full acceptance of every workspace; bundle-size optimization |
| CLI | Typer commands share backend services | Lifecycle and workflow parity with every browser feature |
| Chat/runtime | Bounded history/context estimates, cancellation, selected provider/model persistence, SSE | Exact model tokenization and comprehensive interrupted workflow resume |
| Local inference | Configured endpoint/model selection, one process-local generation/embedding permit | Independent capabilities/quality benchmarks and cross-process coordination |
| Books | Original PDF.js reader, direct pages, TOC, search, bookmarks and source citations | OCR, robust rotated-page highlights and corpus-scale evaluation |
| Repositories/developer | Catalog, tree, symbols/search, Git history, reviewed hash-checked edits and bounded commands | OS isolation, larger-corpus scaling and full autonomous workflow acceptance |
| Research | Bounded planning/search, original-source inspection and citation-link validation | Real upstream evaluation, broader search-provider acceptance and prompt-injection resilience |
| Memory | Local-first records, optional Mem0, deduplication, tombstones and queued conversation saves | Legacy graph/vector migration and richer categories/workflow acceptance |
| MCP/external agents | Approved official-SDK stdio/HTTP discovery and tool calls; optional external CLI adapters | Per-conversation extension selection and actual installed-agent acceptance |
| Jobs | Durable ingestion/memory work, cancellation, retry and dead-worker recovery | Incremental progress, distributed leases and stronger worker isolation |
| PostgreSQL | Optional app adapter, migrations, source-linked FTS/pgvector and verified application-row copy | Real semantic/graph/checkpoint migration and controlled cutover; SQLite remains active |
