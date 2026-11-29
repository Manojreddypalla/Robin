"""Bounded single-file and .zip archive parsing with zip-slip and size protections."""

from __future__ import annotations

import io
import os
import zipfile
from pathlib import PurePosixPath
from typing import Any

MAX_SINGLE_FILE_BYTES = 5 * 1024 * 1024  # 5 MB raw upload cap
MAX_SINGLE_FILE_CHARS = 15_000

MAX_ZIP_RAW_BYTES = 10 * 1024 * 1024  # 10 MB compressed zip cap
MAX_ZIP_FILES = 100
MAX_ZIP_MEMBER_BYTES = 200_000
MAX_ZIP_TOTAL_UNCOMPRESSED = 2 * 1024 * 1024  # 2 MB total uncompressed cap
MAX_FOLDER_CHARS = 30_000

TEXT_EXTENSIONS = {
    ".py",
    ".js",
    ".ts",
    ".tsx",
    ".jsx",
    ".cpp",
    ".c",
    ".h",
    ".java",
    ".go",
    ".rs",
    ".json",
    ".yaml",
    ".yml",
    ".toml",
    ".md",
    ".txt",
    ".html",
    ".css",
    ".xml",
    ".csv",
    ".sh",
    ".cfg",
    ".ini",
}
IGNORE_DIRS = {".git", "node_modules", "__pycache__", "dist", "build", ".venv", "venv"}


def parse_single_file(filename: str, raw: bytes) -> tuple[str, dict[str, Any]]:
    if len(raw) > MAX_SINGLE_FILE_BYTES:
        raise ValueError(
            f"File '{filename}' exceeds {MAX_SINGLE_FILE_BYTES // (1024 * 1024)} MB limit."
        )

    lower = filename.lower()
    truncated = False

    if lower.endswith(".pdf"):
        import fitz

        doc = fitz.open(stream=raw, filetype="pdf")
        pages: list[str] = []
        for i, page in enumerate(doc):
            text = page.get_text("text").strip()
            if text:
                pages.append(f"[Page {i + 1}]\n{text}")
        doc.close()
        result = "\n\n".join(pages) if pages else "[PDF contains no extractable text]"
    else:
        result = raw.decode("utf-8", errors="ignore")

    if len(result) > MAX_SINGLE_FILE_CHARS:
        result = result[:MAX_SINGLE_FILE_CHARS] + "\n\n[TRUNCATED]"
        truncated = True

    meta = {
        "name": os.path.basename(filename),
        "kind": "file",
        "file_count": 1,
        "chars": len(result),
        "truncated": truncated,
        "skipped_files": [],
    }
    return result, meta


def _is_safe_zip_member(member_name: str) -> bool:
    norm = member_name.replace("\\", "/")
    if norm.startswith("/") or ":" in norm:
        return False
    parts = PurePosixPath(norm).parts
    if ".." in parts:
        return False
    return True


def parse_zip_folder(filename: str, raw: bytes) -> tuple[str, dict[str, Any]]:
    if len(raw) > MAX_ZIP_RAW_BYTES:
        raise ValueError(
            f"Archive '{filename}' exceeds {MAX_ZIP_RAW_BYTES // (1024 * 1024)} MB limit."
        )

    parts: list[str] = []
    skipped: list[str] = []
    total_uncompressed = 0
    total_chars = 0
    included_count = 0
    truncated = False

    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as zf:
            for member in zf.infolist():
                if member.is_dir() or member.filename.endswith("/"):
                    continue

                if not _is_safe_zip_member(member.filename):
                    skipped.append(f"{member.filename} (unsafe path)")
                    continue

                path_parts = member.filename.replace("\\", "/").split("/")
                if any(p in IGNORE_DIRS for p in path_parts):
                    continue

                _, ext = os.path.splitext(member.filename.lower())
                if ext not in TEXT_EXTENSIONS:
                    skipped.append(f"{member.filename} (unsupported type)")
                    continue

                if member.file_size > MAX_ZIP_MEMBER_BYTES:
                    skipped.append(f"{member.filename} (>200 KB)")
                    continue

                if included_count >= MAX_ZIP_FILES:
                    skipped.append(
                        f"{member.filename} (max {MAX_ZIP_FILES} files reached)"
                    )
                    truncated = True
                    continue

                if total_uncompressed + member.file_size > MAX_ZIP_TOTAL_UNCOMPRESSED:
                    skipped.append(f"{member.filename} (total uncompressed >2 MB)")
                    truncated = True
                    continue

                with zf.open(member) as f:
                    raw_member = f.read(MAX_ZIP_MEMBER_BYTES + 1)
                    if len(raw_member) > MAX_ZIP_MEMBER_BYTES:
                        skipped.append(f"{member.filename} (actual size >200 KB)")
                        continue
                    total_uncompressed += len(raw_member)
                    content = raw_member.decode("utf-8", errors="ignore")

                block = f"### File: {member.filename}\n```\n{content}\n```"
                if total_chars + len(block) > MAX_FOLDER_CHARS:
                    remaining = max(0, MAX_FOLDER_CHARS - total_chars)
                    if remaining > 200:
                        parts.append(block[:remaining] + "\n\n[TRUNCATED]")
                        included_count += 1
                    else:
                        skipped.append(f"{member.filename} (context limit)")
                    truncated = True
                    break

                parts.append(block)
                total_chars += len(block)
                included_count += 1

    except zipfile.BadZipFile as exc:
        raise ValueError(f"'{filename}' is not a valid zip archive.") from exc

    if included_count == 0:
        raise ValueError("No readable text/code files found inside archive.")

    combined = "\n\n".join(parts)
    meta = {
        "name": os.path.basename(filename),
        "kind": "folder",
        "file_count": included_count,
        "chars": len(combined),
        "truncated": truncated,
        "skipped_files": skipped[:25],
    }
    return combined, meta
