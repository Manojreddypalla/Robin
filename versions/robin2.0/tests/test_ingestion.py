import unittest
from unittest.mock import MagicMock, patch
from pathlib import Path
import tempfile

import book_search
import ingest_personal_files


class _FakeUpload:
    def __init__(self, name: str, data: bytes):
        self.name = name
        self._data = data

    def getvalue(self) -> bytes:
        return self._data


class TestIngestion(unittest.TestCase):
    def test_extract_pdf_pages_missing_file_returns_marker(self):
        result = book_search.extract_pdf_pages("__nonexistent_book_12345__.pdf", [0])
        self.assertEqual(result, "[PDF not found: __nonexistent_book_12345__.pdf]")

    def test_ingest_p_files_empty_returns_zero(self):
        self.assertEqual(ingest_personal_files.ingest_p_files([]), 0)

    def test_ingest_p_files_indexes_text_upload_with_mocked_mem0(self):
        fake_client = MagicMock()
        with tempfile.TemporaryDirectory() as tmpdir:
            with (
                patch.object(ingest_personal_files, "PERSONAL_DATA_DIR", Path(tmpdir)),
                patch.object(ingest_personal_files, "get_mem_client", return_value=fake_client),
            ):
                count = ingest_personal_files.ingest_p_files(
                    [_FakeUpload("note.txt", b"Manoj is building Robin 2.0 in Python.")]
                )
        self.assertEqual(count, 1)
        fake_client.add.assert_called_once()


if __name__ == "__main__":
    unittest.main()
