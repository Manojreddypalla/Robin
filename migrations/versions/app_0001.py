"""Complete current-application schema and PostgreSQL source/vector foundation."""

from alembic import op
from backend.app.persistence.schema import application_metadata

revision = "app_0001"
down_revision = None


def upgrade():
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    application_metadata().create_all(op.get_bind())
    op.execute("""CREATE TABLE source_records (
        id TEXT PRIMARY KEY, kind TEXT NOT NULL CHECK(kind IN ('book','repo','document','memory')),
        source_path TEXT NOT NULL, book_id TEXT REFERENCES books_catalog(id),
        repo_id TEXT REFERENCES repos_catalog(id), active_version_id TEXT, UNIQUE(kind,source_path))""")
    op.execute("""CREATE TABLE source_versions (
        id TEXT PRIMARY KEY, source_id TEXT NOT NULL REFERENCES source_records(id) ON DELETE CASCADE,
        content_hash TEXT NOT NULL, index_version TEXT NOT NULL,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        UNIQUE(source_id,content_hash,index_version))""")
    op.execute(
        "ALTER TABLE source_records ADD CONSTRAINT fk_source_active_version FOREIGN KEY(active_version_id) REFERENCES source_versions(id)"
    )
    op.execute("""CREATE TABLE source_chunks (
        id TEXT PRIMARY KEY, version_id TEXT NOT NULL REFERENCES source_versions(id) ON DELETE CASCADE,
        ordinal INTEGER NOT NULL CHECK(ordinal>=0), content TEXT NOT NULL,
        page_num INTEGER, start_line INTEGER, end_line INTEGER, metadata_json TEXT NOT NULL DEFAULT '{}',
        search_vector TSVECTOR GENERATED ALWAYS AS (to_tsvector('english',content)) STORED,
        UNIQUE(version_id,ordinal))""")
    op.execute(
        "CREATE INDEX ix_source_chunks_fts ON source_chunks USING gin(search_vector)"
    )
    op.execute("CREATE INDEX ix_source_chunks_version ON source_chunks(version_id)")
    op.execute("""CREATE TABLE embedding_models (
        id TEXT PRIMARY KEY, identity TEXT NOT NULL UNIQUE, dimension INTEGER NOT NULL CHECK(dimension=768))""")
    op.execute("""CREATE TABLE source_embeddings_768 (
        chunk_id TEXT NOT NULL REFERENCES source_chunks(id) ON DELETE CASCADE,
        model_id TEXT NOT NULL REFERENCES embedding_models(id), vector vector(768) NOT NULL,
        PRIMARY KEY(chunk_id,model_id))""")
    op.execute(
        "CREATE INDEX ix_source_embeddings_model ON source_embeddings_768(model_id)"
    )
    op.execute("""CREATE FUNCTION robin_immutable_embedding_model() RETURNS trigger LANGUAGE plpgsql AS $$
      BEGIN
        IF NEW.identity IS DISTINCT FROM OLD.identity OR NEW.dimension IS DISTINCT FROM OLD.dimension THEN
          RAISE EXCEPTION 'Embedding identities are immutable; register another model';
        END IF;
        RETURN NEW;
      END $$""")
    op.execute(
        "CREATE TRIGGER immutable_embedding_model BEFORE UPDATE ON embedding_models FOR EACH ROW EXECUTE FUNCTION robin_immutable_embedding_model()"
    )


def downgrade():
    op.execute("ALTER TABLE source_records DROP CONSTRAINT fk_source_active_version")
    for table in (
        "source_embeddings_768",
        "embedding_models",
        "source_chunks",
        "source_versions",
        "source_records",
    ):
        op.drop_table(table)
    op.execute("DROP FUNCTION robin_immutable_embedding_model()")
    application_metadata().drop_all(op.get_bind())
