"""Phase II tests: DPAPI secrets, universal providers, PDF highlights, bookmarks, and lazy repo tree."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tests.support import IsolatedRobinTestCase
from backend.app.main import app
from backend.app.core.db import get_conn
from backend.app.core.secrets import mask_secret, protect_secret, unprotect_secret
from backend.app.services.literature_engine import (
    add_bookmark,
    delete_bookmark,
    find_page_highlight_boxes,
    list_bookmarks,
    sync_books_catalog,
)
from backend.app.services.provider_service import (
    create_provider,
    delete_provider,
    get_unified_model_catalog,
    list_providers,
)
from backend.app.services.repo_engine import list_repo_tree_children, sync_repos_catalog


class TestPhase2Features(IsolatedRobinTestCase):
    def test_original_pdf_supports_range_requests(self):
        book = sync_books_catalog()[0]
        with TestClient(app) as client:
            response = client.get(
                f"/api/books/{book['id']}/original", headers={"Range": "bytes=0-7"}
            )
        self.assertEqual(response.status_code, 206)
        self.assertTrue(response.content.startswith(b"%PDF"))
        self.assertEqual(len(response.content), 8)

    def test_original_pdf_rejects_stale_and_unauthorized_sources(self):
        book = sync_books_catalog()[0]
        original = self.books_dir / book["filename"]
        original.write_bytes(original.read_bytes() + b"\n% changed")
        with TestClient(app) as client:
            self.assertEqual(
                client.get(f"/api/books/{book['id']}/original").status_code, 409
            )
            outside = self.tmp_path / "outside.pdf"
            outside.write_bytes(original.read_bytes())
            with get_conn() as conn:
                conn.execute(
                    "UPDATE books_catalog SET file_path=? WHERE id=?",
                    (str(outside), book["id"]),
                )
            self.assertEqual(
                client.get(f"/api/books/{book['id']}/original").status_code, 403
            )

    def test_dpapi_secret_roundtrip_and_mask(self):
        secret = "nvapi-test-secret-123456"
        enc = protect_secret(secret)
        self.assertNotIn(secret, enc)
        self.assertEqual(unprotect_secret(enc), secret)
        self.assertEqual(mask_secret(secret), "••••3456")

    def test_universal_provider_crud_never_exposes_raw_key(self):
        created = create_provider(
            {
                "name": "Test NIM",
                "provider_type": "nvidia_nim",
                "api_key": "nvapi-unit-test-9999",
                "default_model": "meta/llama-3.1-8b-instruct",
                "enabled": True,
            }
        )
        try:
            self.assertNotIn("nvapi-unit-test-9999", str(created))
            self.assertEqual(created["api_key_masked"], "••••9999")
            provs = list_providers()
            self.assertTrue(any(p["id"] == created["id"] for p in provs))
            cat = get_unified_model_catalog()
            self.assertTrue(
                any(m["model"] == "meta/llama-3.1-8b-instruct" for m in cat)
            )
        finally:
            delete_provider(created["id"])

    def test_pdf_highlight_boxes_and_bookmarks(self):
        books = sync_books_catalog()
        if not self.books_dir.exists() or not books:
            self.skipTest("No books in books/")
        pdf_book = next(
            (b for b in books if b["filename"].lower().endswith(".pdf")), None
        )
        if not pdf_book:
            self.skipTest("No PDF in books/")
        boxes = find_page_highlight_boxes(pdf_book["id"], 1, pdf_book["title"])
        self.assertIsInstance(boxes, list)
        self.assertGreater(len(boxes), 0)
        bm = add_bookmark(pdf_book["id"], 2, "Test Bookmark")
        try:
            bms = list_bookmarks(pdf_book["id"])
            self.assertTrue(any(x["id"] == bm["id"] for x in bms))
        finally:
            delete_bookmark(bm["id"])

    def test_lazy_repo_tree(self):
        repos = sync_repos_catalog()
        if not self.repos_dir.exists() or not repos:
            self.skipTest("No repos in repos/")
        items = list_repo_tree_children(repos[0]["id"], "")
        self.assertIsInstance(items, list)
        self.assertGreater(len(items), 0)


if __name__ == "__main__":
    unittest.main()
