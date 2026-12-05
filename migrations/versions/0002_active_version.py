"""Explicit active document revision and immutable embedding space identity."""
from alembic import op
revision = '0002'
down_revision = '0001'

def upgrade():
    # 0001's current metadata may contain this column on a fresh checkout.
    op.execute('ALTER TABLE documents ADD COLUMN IF NOT EXISTS current_version_id uuid')
    op.execute("""UPDATE documents d SET current_version_id =
        (SELECT id FROM document_versions v WHERE v.document_id=d.id ORDER BY created_at DESC,id DESC LIMIT 1)
        WHERE current_version_id IS NULL""")
    op.execute("""DO $$ BEGIN
      IF NOT EXISTS(SELECT 1 FROM pg_constraint WHERE conname='fk_documents_current_version') THEN
        ALTER TABLE documents ADD CONSTRAINT fk_documents_current_version FOREIGN KEY(current_version_id) REFERENCES document_versions(id);
      END IF;
    END $$""")
    op.execute("""CREATE FUNCTION immutable_embedding_model() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      IF (NEW.identity IS DISTINCT FROM OLD.identity OR NEW.dimension IS DISTINCT FROM OLD.dimension)
        AND EXISTS(SELECT 1 FROM document_embeddings_768 WHERE model_id=OLD.id) THEN
        RAISE EXCEPTION 'Create a new embedding model identity instead of changing an indexed space';
      END IF;
      RETURN NEW;
    END $$""")
    op.execute('CREATE TRIGGER immutable_embedding_model BEFORE UPDATE ON embedding_models FOR EACH ROW EXECUTE FUNCTION immutable_embedding_model()')

def downgrade():
    op.execute('DROP TRIGGER immutable_embedding_model ON embedding_models')
    op.execute('DROP FUNCTION immutable_embedding_model()')
    op.drop_constraint('fk_documents_current_version','documents',type_='foreignkey')
    op.drop_column('documents','current_version_id')
