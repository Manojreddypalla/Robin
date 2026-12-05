"""Actual GitIngest extraction over isolated source and exclusion fixtures."""

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import tempfile
import unittest

from backend.app.services.repo_sources import (
    extract_repository,
    repository_documents,
    vector_candidates,
)


class RepoSourceTests(unittest.TestCase):
    def test_semantic_hits_reject_other_repositories_and_stale_hashes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "source"
            root.mkdir()
            hits = [
                SimpleNamespace(
                    metadata={
                        "source": str(root / "current.py"),
                        "content_hash": "current",
                    }
                ),
                SimpleNamespace(
                    metadata={"source": str(root / "stale.py"), "content_hash": "old"}
                ),
                SimpleNamespace(
                    metadata={
                        "source": str(Path(tmp) / "elsewhere.py"),
                        "content_hash": "current",
                    }
                ),
            ]
            with (
                patch(
                    "backend.app.persistence.postgres.database_url",
                    return_value="fixture",
                ),
                patch("backend.app.services.rag_service.get_repo_vault") as vault,
            ):
                vault.return_value.similarity_search.return_value = hits
                paths, _ = vector_candidates(
                    root,
                    {
                        "current.py": {"sha256": "current"},
                        "stale.py": {"sha256": "new"},
                    },
                    "question",
                )
            self.assertEqual(paths, ["current.py"])

    def test_gitingest_filters_credentials_ignored_files_and_keeps_original_lines(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "source"
            root.mkdir()
            (root / ".gitignore").write_text("ignored.py\n", encoding="utf-8")
            (root / "ignored.py").write_text("not source evidence", encoding="utf-8")
            (root / ".env").write_text("secret=fixture-private", encoding="utf-8")
            (root / "opencode.json").write_text(
                '{"plugin":["unsafe-fixture"]}', encoding="utf-8"
            )
            (root / "sample.py").write_text(
                "def answer():\n    return 42\n", encoding="utf-8"
            )
            dest = Path(tmp) / "snapshot"
            data = extract_repository(root, dest)
            self.assertEqual(data["engine"], "gitingest")
            self.assertIn("sample.py", data["manifest"])
            for name in [".env", "ignored.py", "opencode.json"]:
                self.assertNotIn(name, data["manifest"])
                self.assertFalse((dest / name).exists())
            _, docs = repository_documents(root)
            doc = next(d for d in docs if d.metadata["repo_path"] == "sample.py")
            self.assertEqual(doc.metadata["start_line"], 1)
            self.assertEqual(doc.metadata["source"], str(root.resolve() / "sample.py"))
            self.assertEqual(doc.metadata["ingestion_engine"], "gitingest")
            old = data["fingerprint"]
            (root / "sample.py").write_text(
                "def answer():\n    return 43\n", encoding="utf-8"
            )
            self.assertNotEqual(
                old, extract_repository(root, Path(tmp) / "new")["fingerprint"]
            )
