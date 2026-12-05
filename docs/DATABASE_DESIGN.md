# Database design — first vertical slice

PostgreSQL 17 and pgvector 0.8.2 in a separate Docker volume. SQLAlchemy 2 sessions, bounded connection pool, explicit transactions and Alembic revision 0001.

`documents` identifies a canonical managed original path. `document_versions` has a document FK, SHA-256, extraction version, timestamp and unique document/hash constraint. `document_pages` has a version FK, positive physical page number, authoritative extracted text, English tsvector and GIN index. Printed page labels are not yet modeled.

`embedding_models` has a unique model identity and dimension. `document_embeddings_768` links physical pages and models using foreign keys, a unique page/model pair and vector(768). An insertion/update trigger rejects models with another dimension. This is foundation storage, not a completed embedding pipeline. Split into document chunks and chunk embeddings before production semantic indexing. Model identity/dimension changes must be constrained once embeddings exist.

Future migrations add conversations, messages, provider secret references, repository revisions/files/symbols, verified evidence spans, durable jobs, agent actions, permissions, memories and research state as real workflows arrive. Do not create empty tables merely to match a requested list.

Database downgrade is a destructive operation on rebuild-owned tables and must only be tested against a disposable database. Extensions are retained on downgrade. Backup and restore of PostgreSQL and original files are separate required operations. Migration from existing SQLite and Qdrant has not occurred.
