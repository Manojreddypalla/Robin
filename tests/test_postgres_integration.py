"""Opt-in integration tests create and destroy their own dedicated PostgreSQL database."""

from __future__ import annotations
import concurrent.futures
import os
import subprocess
import sys
import unittest
import uuid
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError
from fastapi.testclient import TestClient
from tests.support import IsolatedRobinTestCase
from backend.app.core import db
from backend.app.main import app
from backend.app.persistence.postgres import use_database, get_engine
from backend.app.persistence.schema import application_metadata
from scripts.migrate_storage import migrate


@unittest.skipUnless(
    os.getenv("ROBIN_TEST_POSTGRES_URL"),
    "Set ROBIN_TEST_POSTGRES_URL for isolated live PostgreSQL tests",
)
class PostgresIntegrationTests(IsolatedRobinTestCase):
    @classmethod
    def setUpClass(cls):
        configured = create_engine(os.environ["ROBIN_TEST_POSTGRES_URL"]).url
        if configured.host not in {"127.0.0.1", "localhost"} or configured.port != 5544:
            raise RuntimeError(
                "Integration tests require the dedicated local 5544 PostgreSQL service."
            )
        cls.database_name = "robin_internal_test_" + uuid.uuid4().hex
        cls.admin = create_engine(
            configured.set(database="postgres"), isolation_level="AUTOCOMMIT"
        )
        with cls.admin.connect() as connection:
            connection.execute(text(f'CREATE DATABASE "{cls.database_name}"'))
        cls.url = configured.set(database=cls.database_name).render_as_string(
            hide_password=False
        )
        cls.environment = dict(os.environ, ROBIN_DATABASE_URL=cls.url)
        try:
            subprocess.run(
                [sys.executable, "-m", "alembic", "upgrade", "head"],
                env=cls.environment,
                check=True,
            )
        except BaseException:
            with cls.admin.connect() as connection:
                connection.execute(
                    text(f'DROP DATABASE "{cls.database_name}" WITH (FORCE)')
                )
            raise

    @classmethod
    def tearDownClass(cls):
        get_engine(cls.url).dispose()
        with cls.admin.connect() as connection:
            connection.execute(
                text(f'DROP DATABASE "{cls.database_name}" WITH (FORCE)')
            )
        cls.admin.dispose()

    def setUp(self):
        super().setUp()
        self.context = use_database(self.url)
        self.context.__enter__()
        self.addCleanup(self.context.__exit__, None, None, None)
        self.addCleanup(self.empty_database)

    def empty_database(self):
        self.assertTrue(
            get_engine(self.url).url.database.startswith("robin_internal_test_")
        )
        with get_engine(self.url).begin() as connection:
            connection.execute(text("UPDATE source_records SET active_version_id=NULL"))
            for name in (
                "source_embeddings_768",
                "embedding_models",
                "source_chunks",
                "source_versions",
                "source_records",
            ):
                connection.execute(text(f"DELETE FROM {name}"))
            for table in reversed(application_metadata().sorted_tables):
                connection.execute(table.delete())

    def test_existing_thread_and_message_api_contract_on_postgres(self):
        with TestClient(app) as client:
            result = client.post(
                "/api/threads", json={"title": "PG test", "model_choice": "1"}
            )
            self.assertEqual(result.status_code, 201)
            thread = result.json()
            db.add_message(
                thread["id"],
                "assistant",
                "preserved",
                citations=[
                    {
                        "type": "book",
                        "title": "Reference",
                        "source": "reference.pdf",
                        "pages": [1],
                        "book_id": "book",
                        "highlights": [{"x0": 0.1, "x1": 0.2, "y0": 0.1, "y1": 0.2}],
                    }
                ],
            )
            detail = client.get(f"/api/threads/{thread['id']}").json()
        self.assertEqual(detail["messages"][0]["content"], "preserved")
        self.assertEqual(detail["messages"][0]["citations"][0]["book_id"], "book")
        self.assertEqual(len(db.list_threads()), 1)

    def test_postgres_transaction_rollback_and_foreign_key(self):
        with self.assertRaises(IntegrityError):
            with db.get_conn() as connection:
                connection.execute(
                    "INSERT INTO messages(id,thread_id,role,content,created_at) VALUES(?,?,?,?,?)",
                    ("bad", "missing", "user", "test", "now"),
                )
        self.assertEqual(db.list_threads(), [])

    def test_concurrent_postgres_confirmation_claim(self):
        thread = db.create_thread()
        confirmation = db.create_confirmation(thread["id"], "write_file", {}, "review")

        def claim(_):
            with use_database(self.url):
                return db.claim_confirmation(confirmation["id"], True)

        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(claim, range(4)))
        self.assertEqual(sum(result is not None for result in results), 1)

    def test_sqlite_copy_is_dry_run_idempotent_and_checksum_verified(self):
        thread = db.create_thread("Legacy", db_path=self.test_db)
        db.add_message(
            thread["id"], "user", "real preserved text", db_path=self.test_db
        )
        dry = migrate(self.test_db, self.url)
        self.assertFalse(dry["verified"])
        self.assertEqual(db.list_threads(), [])
        self.assertTrue(migrate(self.test_db, self.url, True)["verified"])
        self.assertTrue(migrate(self.test_db, self.url, True)["verified"])
        db.update_thread(thread["id"], title="changed")
        with self.assertRaisesRegex(ValueError, "refuses to overwrite"):
            migrate(self.test_db, self.url, True)

    def test_fresh_downgrade_and_upgrade(self):
        for operation, revision in (("downgrade", "base"), ("upgrade", "head")):
            subprocess.run(
                [sys.executable, "-m", "alembic", operation, revision],
                env=self.environment,
                check=True,
            )
        with get_engine(self.url).connect() as connection:
            self.assertEqual(
                connection.scalar(text("SELECT version_num FROM robin_schema_version")),
                "app_0001",
            )

    def test_source_linked_vector_and_fts_index_is_idempotent_and_rejects_stale_sources(
        self,
    ):
        from langchain_core.documents import Document
        from unittest.mock import patch
        from backend.app.services import postgres_vector_store as vector_store

        class Embeddings:
            def embed_documents(self, texts):
                return [[1.0] + [0.0] * 767 for _ in texts]

            def embed_query(self, query):
                return [1.0] + [0.0] * 767

        path = self.books_dir / "notes.txt"
        path.write_text("attention mechanisms use queries and keys", encoding="utf-8")
        documents = [
            Document(
                page_content=path.read_text(), metadata={"source": str(path), "page": 0}
            )
        ]
        with patch.object(vector_store, "BOOKS_DIR", self.books_dir):
            store = vector_store.PostgresVectorStore("book", Embeddings())
            first = store.add_documents(documents)
            self.assertEqual(store.add_documents(documents), first)
            hits = store.similarity_search("attention")
            self.assertEqual(len(hits), 1)
            self.assertEqual(hits[0].metadata["source"], str(path))
            with get_engine(self.url).connect() as connection:
                self.assertEqual(
                    connection.scalar(text("SELECT count(*) FROM source_chunks")), 1
                )
                self.assertEqual(
                    connection.scalar(
                        text("SELECT count(*) FROM source_embeddings_768")
                    ),
                    1,
                )
            path.write_text("changed authoritative original", encoding="utf-8")
            self.assertEqual(store.similarity_search("attention"), [])

    def test_lexical_evidence_survives_embedding_service_failure(self):
        from langchain_core.documents import Document
        from unittest.mock import patch
        from backend.app.services import postgres_vector_store as vector_store

        class Unavailable:
            def embed_documents(self, texts):
                raise ConnectionError("offline")

            def embed_query(self, query):
                raise ConnectionError("offline")

        path = self.books_dir / "offline.txt"
        path.write_text("unique offline evidence", encoding="utf-8")
        with patch.object(vector_store, "BOOKS_DIR", self.books_dir):
            store = vector_store.PostgresVectorStore("book", Unavailable())
            with self.assertRaises(ConnectionError):
                store.add_documents(
                    [
                        Document(
                            page_content=path.read_text(),
                            metadata={"source": str(path)},
                        )
                    ]
                )
            self.assertEqual(len(store.similarity_search("unique")), 1)
