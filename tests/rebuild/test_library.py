import uuid
import fitz
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text, select, func
from sqlalchemy.orm import Session
from sqlalchemy.exc import DBAPIError
from robin.config import Settings
from robin.api import create_app
from robin.library import register_document, search_pages, original_evidence, source_path
from robin.persistence import DocumentVersion, DocumentPage, EmbeddingModel, PageEmbedding


@pytest.fixture
def data(tmp_path):
    settings = Settings()
    # Tests refuse any unrelated database; every fixture writes in a rolled-back transaction.
    engine = create_engine(settings.database_url.get_secret_value())
    assert engine.url.host == '127.0.0.1' and engine.url.port == 5544 and engine.url.database == 'robin_rebuild'
    with engine.connect() as connection:
        transaction = connection.begin()
        with Session(bind=connection, join_transaction_mode='create_savepoint') as session:
            with fitz.open() as pdf:
                page = pdf.new_page()
                page.insert_text((72,72), 'Attention testfixtureuniqueattention uses queries, keys and values.')
                pdf.save(tmp_path/'sample.pdf')
            yield session, tmp_path
        transaction.rollback()
    engine.dispose()


def test_register_search_and_original_proof(data):
    session, root = data
    result = register_document(session, root, 'sample.pdf')
    assert result['pages'] == 1
    hits = search_pages(session, 'testfixtureuniqueattention')
    hit = next(h for h in hits if h['document_id'] == result['id'])
    proof = original_evidence(session, root, uuid.UUID(hit['id']), 'Attention')
    assert proof['precise_highlight'] and proof['boxes'] and proof['page'] == 1


def test_idempotent_import(data):
    session, root = data
    first = register_document(session, root, 'sample.pdf')
    second = register_document(session, root, 'sample.pdf')
    assert first['version_id'] == second['version_id'] and second['status'] == 'unchanged'


def test_stale_source_is_rejected(data):
    session, root = data
    result = register_document(session, root, 'sample.pdf')
    page = session.scalar(select(DocumentPage).where(DocumentPage.version_id == uuid.UUID(result['version_id'])))
    (root/'sample.pdf').write_bytes(b'changed source')
    with pytest.raises(ValueError, match='changed'):
        original_evidence(session, root, page.id)


def test_path_traversal(data):
    _, root = data
    with pytest.raises(PermissionError): source_path(root, '../outside.pdf')


def test_reverting_source_selects_matching_previous_revision(data):
    session, root = data
    path = root/'versioned.txt'
    path.write_text('zebrakey first revision', encoding='utf-8')
    first = register_document(session, root, path.name)
    path.write_text('secondrevision unrelated', encoding='utf-8')
    register_document(session, root, path.name)
    assert not any(h['document_id']==first['id'] for h in search_pages(session,'zebrakey'))
    path.write_text('zebrakey first revision', encoding='utf-8')
    reverted = register_document(session, root, path.name)
    session.flush()
    assert reverted['version_id']==first['version_id']
    assert any(h['document_id']==first['id'] for h in search_pages(session,'zebrakey'))


def test_failed_import_does_not_commit(data):
    session, root = data
    initial_count = session.scalar(select(func.count()).select_from(DocumentVersion))
    (root/'broken.pdf').write_bytes(b'not a PDF')
    with pytest.raises(Exception):
        with session.begin_nested(): register_document(session, root, 'broken.pdf')
    assert session.scalar(select(func.count()).select_from(DocumentVersion)) == initial_count


def test_incompatible_embedding_model_rejected(data):
    session, root = data
    result = register_document(session, root, 'sample.pdf')
    page = session.scalar(select(DocumentPage).where(DocumentPage.version_id == uuid.UUID(result['version_id'])))
    model = EmbeddingModel(identity='test-'+str(uuid.uuid4()), dimension=384)
    session.add(model); session.flush()
    with pytest.raises(DBAPIError):
        with session.begin_nested():
            session.add(PageEmbedding(page_id=page.id, model_id=model.id, vector=[0.0]*768)); session.flush()


def test_foreign_keys_reject_orphan(data):
    session, _ = data
    with pytest.raises(DBAPIError):
        with session.begin_nested():
            session.add(DocumentPage(version_id=uuid.uuid4(), page_number=1, text='orphan')); session.flush()


def test_api_blocks_cross_origin_and_validates_input():
    with TestClient(create_app()) as client:
        assert client.post('/api/library/import', json={'path':'sample.pdf'}, headers={'Origin':'https://hostile.example'}).status_code == 403
        assert client.post('/api/library/import', json={'path':''}).status_code == 422
        assert client.get('/api/health').json()['pgvector'] == '0.8.2'
