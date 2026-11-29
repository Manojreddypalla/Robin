from __future__ import annotations
import sys
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from tests.support import IsolatedRobinTestCase
from backend.app.core.processes import run_process
from backend.app.services import ingestion_service, developer_service


class IngestionTests(IsolatedRobinTestCase):
    def test_upload_does_not_overwrite_existing_original(self):
        first = ingestion_service._save_original(
            self.books_dir, "book.txt", b"original"
        )
        second = ingestion_service._save_original(
            self.books_dir, "book.txt", b"new version"
        )
        self.assertEqual(first.read_bytes(), b"original")
        self.assertNotEqual(first, second)
        self.assertEqual(
            ingestion_service._save_original(
                self.books_dir, "book.txt", b"new version"
            ),
            second,
        )

    def test_upload_path_and_secret_names_are_rejected(self):
        for name in ("../outside.txt", "C:\\outside.txt", ".env.txt", "sub/file.txt"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                ingestion_service._save_original(self.books_dir, name, b"data")

    def test_repeated_ingestion_uses_stable_vector_ids(self):
        class Vault:
            ids = []

            def add_documents(self, documents, ids):
                self.ids.append(ids)

        vault = Vault()
        with (
            patch.object(ingestion_service, "BOOKS_DIR", self.books_dir),
            patch.object(ingestion_service, "get_book_vault", return_value=vault),
        ):
            ingestion_service.ingest_literature_files(
                [("note.txt", b"Attention mechanisms and evaluation.")]
            )
            ingestion_service.ingest_literature_files(
                [("note.txt", b"Attention mechanisms and evaluation.")]
            )
        self.assertEqual(vault.ids[0], vault.ids[1])

    def test_stale_developer_edit_is_rejected_at_apply_time(self):
        from backend.app.services.repo_engine import sync_repos_catalog

        repo = sync_repos_catalog()[0]
        original = developer_service.read_project_file(repo["id"], "sample.py")
        proposed = developer_service.preview_file_change(
            repo["id"], "sample.py", "new content", original["sha256"]
        )
        target = self.repos_dir / "sample-repo" / "sample.py"
        target.write_text("user concurrent change", encoding="utf-8")
        with self.assertRaises(developer_service.FileConflictError):
            developer_service.apply_file_change(proposed)
        self.assertEqual(target.read_text(), "user concurrent change")


class ProcessTests(unittest.TestCase):
    def test_fast_command_reports_stdout_and_exit_status(self):
        with tempfile.TemporaryDirectory() as directory:
            result = run_process(
                [sys.executable, "-c", "print('verified')"], Path(directory), 3
            )
        self.assertEqual(result["exit_code"], 0)
        self.assertEqual(result["stdout"].strip(), "verified")

    def test_output_is_bounded(self):
        with tempfile.TemporaryDirectory() as directory:
            result = run_process(
                [sys.executable, "-c", "print('x'*1000000)"],
                Path(directory),
                3,
                max_output_bytes=8000,
            )
        self.assertLessEqual(len(result["stdout"].encode()), 8000)
        self.assertTrue(result["truncated"])

    def test_timeout_terminates_command(self):
        with tempfile.TemporaryDirectory() as directory:
            result = run_process(
                [sys.executable, "-c", "import time;time.sleep(60)"],
                Path(directory),
                0.1,
            )
        self.assertTrue(result["timed_out"])

    def test_cancelled_command_is_terminated(self):
        event = threading.Event()
        original_launch = subprocess.Popen

        def launch(*args, **kwargs):
            process = original_launch(*args, **kwargs)
            event.set()
            return process

        with (
            tempfile.TemporaryDirectory() as directory,
            patch("backend.app.core.processes.subprocess.Popen", side_effect=launch),
        ):
            result = run_process(
                [sys.executable, "-c", "import time;time.sleep(60)"],
                Path(directory),
                3,
                cancel_event=event,
            )
        self.assertTrue(result["cancelled"])
