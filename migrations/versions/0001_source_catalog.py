"""First runnable source catalog, FTS, and dimension-specific vector storage."""
from alembic import op
from pathlib import Path

revision = "0001"
down_revision = None


def upgrade():
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    for statement in Path(__file__).with_name('0001_schema.sql').read_text(encoding='utf-8').split(';'):
        if statement.strip():
            op.execute(statement)
    op.execute("CREATE INDEX ix_document_pages_fts ON document_pages USING gin(search_vector)")
    op.execute("CREATE INDEX ix_document_titles_trgm ON documents USING gin(title gin_trgm_ops)")
    op.execute("ALTER TABLE embedding_models ADD CONSTRAINT dimension_positive CHECK (dimension > 0)")
    op.execute("ALTER TABLE document_pages ADD CONSTRAINT page_positive CHECK (page_number > 0)")
    op.execute("""CREATE FUNCTION check_embedding_dimension() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      IF NOT EXISTS (SELECT 1 FROM embedding_models WHERE id=NEW.model_id AND dimension=768) THEN
        RAISE EXCEPTION 'Embedding model must have dimension 768';
      END IF;
      RETURN NEW;
    END $$""")
    op.execute("CREATE TRIGGER embedding_dimension BEFORE INSERT OR UPDATE ON document_embeddings_768 FOR EACH ROW EXECUTE FUNCTION check_embedding_dimension()")


def downgrade():
    op.execute('ALTER TABLE documents DROP CONSTRAINT IF EXISTS fk_documents_current_version')
    for table in ('document_embeddings_768', 'document_pages', 'embedding_models', 'document_versions', 'documents'):
        op.drop_table(table)
    op.execute("DROP FUNCTION IF EXISTS check_embedding_dimension()")
