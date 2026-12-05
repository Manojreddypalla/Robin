# Architecture

## Decision 001: modular monolith and independent runtime

React/TypeScript in apps/web calls FastAPI in backend/robin. API construction owns its engine and session factory; imports open no database connections. Domain services receive explicit sessions and managed-source roots. PostgreSQL is the only mandatory datastore in the new runtime. Existing Qdrant/Mongo/Neo4j/SQLite are migration sources only.

Original sources remain on disk and are read without modification. Documents have immutable content-hash versions and physical page records. Search finds candidates; evidence endpoints re-read originals and reject stale hashes. Reader state and durable application state will live in PostgreSQL. Current synchronous parsing is a first-slice limitation and must move to bounded durable jobs before large-library import.

## Decision 002: retrieval lifecycle

Start with SQL filters, English FTS GIN, and exact vector scans in dimension-specific storage. Do not create HNSW until measured corpus size and latency justify it. Embedding models have explicit identity and dimensions; incompatible dimensions are rejected. Model changes must create new records, not mutate old embedding identities. Chunk-based retrieval, RRF and reranking remain upcoming work.

## Decision 003: execution security

No model-directed command execution is enabled in the first slice. Future tools require typed arguments, persisted approval bound to action digest, validated workspace policy, process time/output limits, audited results and cancellation. Working-directory checks are application controls, not OS isolation. Preserve existing modifications and reject stale file hashes.

## Decision 004: migration and cutover

Use dedicated localhost ports 8001/5174/5544. Preserve the old working directory and service ports. No automatic cutover or deletion. Migration must support inventory, dry run, stable legacy IDs, idempotent writes, reconciliation and tested restore before use with real data.
