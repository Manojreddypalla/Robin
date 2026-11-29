"""End-to-end API, persistence, security, citation, streaming, and key-rotation tests."""

from __future__ import annotations

import asyncio
import io
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.app.core import config as core_config
from backend.app.core import db as core_db
from backend.app.main import app
from backend.app.services import (
    attachment_service,
    llm_service,
    mcp_service,
    rag_service,
)


class TestRobinBackend(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmp.name)
        self.test_db = self.tmp_path / "test_robin.db"
        self.orig_db_path = core_db.DB_PATH

        # Patch DB_PATH in core.db default args by wrapping functions via patch
        self.db_patch = patch.object(core_db, "DB_PATH", self.test_db)
        self.db_patch.start()
        # Rebind default arg on init_db / get_conn / thread helpers
        core_db.init_db(self.test_db)
        self.client = TestClient(app)

    def tearDown(self):
        self.client.close()
        self.db_patch.stop()
        try:
            self.tmp.cleanup()
        except Exception:
            pass

    def test_thread_persistence_across_restart(self):
        with patch(
            "backend.app.core.db.get_conn",
            side_effect=lambda db_path=self.test_db: self._conn(),
        ):
            res = self.client.post(
                "/api/threads", json={"title": "Persistence Check", "model_choice": "2"}
            )
            self.assertEqual(res.status_code, 201)
            tid = res.json()["id"]

            core_db.add_message(
                thread_id=tid,
                role="user",
                content="Hello Robin",
                db_path=self.test_db,
            )
            core_db.add_message(
                thread_id=tid,
                role="assistant",
                content="Hi! Ready to help.",
                citations=[
                    {
                        "type": "book",
                        "title": "AI.pdf",
                        "source": "books/AI.pdf",
                        "pages": [3],
                        "url": None,
                        "snippet": "test",
                    }
                ],
                db_path=self.test_db,
            )

            # Simulate restart by creating a fresh TestClient reading same SQLite file
            fresh_client = TestClient(app)
            detail = fresh_client.get(f"/api/threads/{tid}")
            self.assertEqual(detail.status_code, 200)
            data = detail.json()
            self.assertEqual(data["title"], "Persistence Check")
            self.assertEqual(len(data["messages"]), 2)
            self.assertEqual(data["messages"][1]["citations"][0]["pages"], [3])

    def _conn(self):
        import sqlite3
        from contextlib import contextmanager

        @contextmanager
        def _ctx():
            conn = sqlite3.connect(self.test_db, check_same_thread=False)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys=ON;")
            try:
                yield conn
                conn.commit()
            finally:
                conn.close()

        return _ctx()

    def test_settings_never_expose_raw_secrets(self):
        fake_settings = core_config.RobinSettings(
            gemini_keys=["AIzaSecretKeyOne1234", "AIzaSecretKeyTwo5678"],
            news_api_key="news_secret_9999",
        )
        with patch(
            "backend.app.routers.settings.get_settings", return_value=fake_settings
        ):
            res = self.client.get("/api/settings")
            self.assertEqual(res.status_code, 200)
            text = res.text
            self.assertNotIn("AIzaSecretKeyOne1234", text)
            self.assertNotIn("AIzaSecretKeyTwo5678", text)
            self.assertNotIn("news_secret_9999", text)
            self.assertEqual(res.json()["credentials"]["gemini_key_count"], 2)

    def test_mcp_filesystem_sandboxing_and_confirmation_gate(self):
        # Traversal to .env or outside workspace must fail
        with self.assertRaises(PermissionError):
            mcp_service.execute_tool("read_file", {"path": "../.env"}, confirmed=True)
        with self.assertRaises(PermissionError):
            mcp_service.execute_tool(
                "write_file", {"path": "../outside.txt", "content": "x"}, confirmed=True
            )

        # Consequential tools require confirmation when confirmed=False
        unconfirmed = mcp_service.execute_tool(
            "write_file", {"path": "safe_test.txt", "content": "hello"}, confirmed=False
        )
        self.assertTrue(unconfirmed["requires_confirmation"])

        unconfirmed_cmd = mcp_service.execute_tool(
            "run_command", {"command": "echo hi"}, confirmed=False
        )
        self.assertTrue(unconfirmed_cmd["requires_confirmation"])

        # Confirmed write inside workspace succeeds
        with patch.object(mcp_service, "WORKSPACE_DIR", self.tmp_path / "workspace"):
            confirmed = mcp_service.execute_tool(
                "write_file",
                {"path": "safe_test.txt", "content": "hello"},
                confirmed=True,
            )
            self.assertFalse(confirmed["requires_confirmation"])
            self.assertTrue((self.tmp_path / "workspace" / "safe_test.txt").exists())

    def test_zip_attachment_blocks_zip_slip_and_reports_skipped(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr("../../evil.py", "print('bad')")
            zf.writestr("src/app.py", "print('ok')")
            zf.writestr("image.png", b"\x89PNG\r\n")
        context, meta = attachment_service.parse_zip_folder("demo.zip", buf.getvalue())
        self.assertIn("src/app.py", context)
        self.assertNotIn("evil.py", context)
        self.assertEqual(meta["file_count"], 1)
        self.assertTrue(any("evil.py" in s for s in meta["skipped_files"]))

    def test_book_search_returns_pdf_page_citations(self):
        import fitz

        books_dir = self.tmp_path / "books"
        books_dir.mkdir()
        pdf_path = books_dir / "sample_ml.pdf"
        doc = fitz.open()
        for i in range(3):
            page = doc.new_page()
            page.insert_text(
                (72, 72), f"Page {i + 1} content about attention mechanisms."
            )
        doc.save(str(pdf_path))
        doc.close()

        fake_doc = SimpleNamespace(
            page_content="attention mechanisms chunk",
            metadata={"source": str(pdf_path), "page": 1},  # 0-indexed page 1 => p.2
        )
        fake_vault = SimpleNamespace(similarity_search=lambda q, k=6: [fake_doc])

        with (
            patch.object(rag_service, "BOOKS_DIR", books_dir),
            patch.object(rag_service, "get_book_vault", return_value=fake_vault),
        ):
            ctx, citations = rag_service.search_books_with_citations("attention")
            self.assertIn("Page 2", ctx)
            self.assertEqual(len(citations), 1)
            self.assertEqual(citations[0]["title"], "sample_ml.pdf")
            self.assertEqual(citations[0]["pages"], [2])

    def test_gemini_key_rotation_on_error(self):
        llm_service.reset_client_caches()
        fake_settings = core_config.RobinSettings(
            gemini_keys=["key-a", "key-b"], gemini_model="gemini-2.5-flash"
        )

        class FakeClient:
            def __init__(self, idx: int):
                self.idx = idx

            async def astream(self, _msgs):
                if self.idx == 0:
                    raise RuntimeError("429 RESOURCE_EXHAUSTED")
                yield SimpleNamespace(content="Hello from key B")

        with (
            patch(
                "backend.app.services.llm_service.get_settings",
                return_value=fake_settings,
            ),
            patch(
                "backend.app.services.llm_service._get_gemini_client",
                side_effect=lambda idx, temperature=0.2: FakeClient(idx),
            ),
        ):

            async def _collect():
                chunks = []
                async for c in llm_service.astream_chat_llm([], model_choice="2"):
                    chunks.append(c)
                return "".join(chunks)

            out = asyncio.run(_collect())
            self.assertEqual(out, "Hello from key B")
            self.assertEqual(llm_service.get_active_key_index(), 1)

    def test_sse_stream_and_error_handling_without_keys(self):
        fake_settings = core_config.RobinSettings(
            gemini_keys=[], gemini_model="gemini-2.5-flash"
        )
        with (
            patch(
                "backend.app.core.db.get_conn",
                side_effect=lambda db_path=self.test_db: self._conn(),
            ),
            patch(
                "backend.app.services.llm_service.get_settings",
                return_value=fake_settings,
            ),
        ):
            t = self.client.post(
                "/api/threads", json={"title": "Err Test", "model_choice": "2"}
            ).json()
            res = self.client.post(
                "/api/chat/stream",
                json={"thread_id": t["id"], "message": "hi", "model_choice": "2"},
            )
            self.assertEqual(res.status_code, 200)
            self.assertIn('"type": "error"', res.text)
            self.assertIn("GEMINI_KEYS is empty", res.text)


if __name__ == "__main__":
    unittest.main()
