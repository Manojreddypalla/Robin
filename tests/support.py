"""Temporary SQLite and source fixtures shared by the regression suite."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from backend.app.core import db
from backend.app.services import literature_engine, memory_service, repo_engine


class IsolatedRobinTestCase(unittest.TestCase):
    def setUp(self):
        super().setUp()
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.tmp_path = Path(temporary.name)
        self.test_db = self.tmp_path / "robin-test.db"
        self.books_dir = self.tmp_path / "books"
        self.repos_dir = self.tmp_path / "repos"
        self.books_dir.mkdir()
        repo = self.repos_dir / "sample-repo"
        repo.mkdir(parents=True)
        (repo / "sample.py").write_text(
            "def sample_function():\n    return 'python'\n", encoding="utf-8"
        )

        import fitz

        with fitz.open() as document:
            document.set_metadata({"title": "Python Reference"})
            for number in range(2):
                page = document.new_page()
                page.insert_text(
                    (72, 72),
                    f"Python Reference page {number + 1}: attention and evaluation.",
                )
            document.save(self.books_dir / "reference.pdf")

        for target, name, value in (
            (db, "DB_PATH", self.test_db),
            (literature_engine, "BOOKS_DIR", self.books_dir),
            (repo_engine, "REPOS_DIR", self.repos_dir),
            (memory_service, "get_mem_client", lambda: None),
        ):
            patcher = patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        db.init_db()
        self.addCleanup(db._db_initialized_paths.discard, str(self.test_db.resolve()))
