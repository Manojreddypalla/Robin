"""Bounded, idempotent ingestion that never overwrites an existing original."""

from __future__ import annotations
import hashlib
import json
import os
import tempfile
import uuid
from pathlib import Path
from urllib.parse import urlparse
from typing import Any
from ..core.config import (
    BOOKS_DIR,
    PERSONAL_DATA_DIR,
    REPOS_DIR,
    DATA_DIR,
    get_settings,
)
from ..core.processes import run_process
from ..core.runtime import RunCancelled
from ..core.security import protected_component, redact
from .memory_service import add_memory_entry
from .rag_service import get_book_vault, get_repo_vault, invalidate_search_cache

MAX_FILE_BYTES = 128 * 1024 * 1024
ALLOWED_REPO_EXTENSIONS = {
    ".py",
    ".js",
    ".ts",
    ".tsx",
    ".jsx",
    ".cpp",
    ".c",
    ".h",
    ".hpp",
    ".java",
    ".go",
    ".rs",
    ".html",
    ".css",
    ".json",
    ".yaml",
    ".yml",
    ".toml",
    ".md",
    ".txt",
}
IGNORE_DIRS = {".git", "node_modules", "__pycache__", "dist", "build", ".venv", "venv"}


def _validate_repo_url(url: str) -> str:
    parsed = urlparse(url.strip())
    hosts = set(
        os.getenv(
            "ROBIN_ALLOWED_GIT_HOSTS",
            "github.com,gitlab.com,codeberg.org,bitbucket.org",
        ).split(",")
    )
    if (
        parsed.scheme != "https"
        or parsed.hostname not in hosts
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError(
            "Use an HTTPS URL on an approved Git host without embedded credentials."
        )
    return url.strip()


def _save_original(root: Path, filename: str, raw: bytes) -> Path:
    if (
        not filename
        or Path(filename).name != filename
        or any(c in filename for c in ("/", "\\", ":", "\x00"))
        or protected_component(filename)
    ):
        raise ValueError("Invalid or protected upload filename.")
    if not raw or len(raw) > MAX_FILE_BYTES:
        raise ValueError("Files must contain between 1 byte and 128 MB.")
    root.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(raw).hexdigest()
    target = root / filename
    if root.resolve() not in target.resolve().parents:
        raise PermissionError("Upload destination escapes the managed directory.")
    if target.exists():
        with target.open("rb") as handle:
            existing = hashlib.file_digest(handle, "sha256").hexdigest()
        if existing == digest:
            return target
        target = root / f"{target.stem}-{digest[:12]}{target.suffix}"
        if root.resolve() not in target.resolve().parents:
            raise PermissionError("Upload destination escapes the managed directory.")
        if target.exists():
            with target.open("rb") as handle:
                existing = hashlib.file_digest(handle, "sha256").hexdigest()
            if existing == digest:
                return target
            raise FileExistsError("A conflicting destination already exists.")
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            dir=root, suffix=".upload.tmp", delete=False
        ) as handle:
            temporary = Path(handle.name)
            handle.write(raw)
            handle.flush()
            os.fsync(handle.fileno())
        # Atomic publication without replacing another writer's file.
        try:
            os.link(temporary, target)
        except FileExistsError:
            with target.open("rb") as handle:
                existing = hashlib.file_digest(handle, "sha256").hexdigest()
            if existing != digest:
                raise
    finally:
        if temporary and temporary.exists():
            temporary.unlink()
    return target


def _load_document(path: Path):
    from langchain_core.documents import Document

    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if path.suffix.lower() in {".pdf", ".epub"}:
        import fitz

        with fitz.open(path) as pdf:
            if getattr(pdf, "needs_pass", False):
                raise ValueError(
                    "Encrypted PDF requires a supported decryption workflow."
                )
            return [
                Document(
                    page_content=page.get_text("text"),
                    metadata={
                        "source": str(path),
                        "page": number,
                        "content_hash": digest,
                    },
                )
                for number, page in enumerate(pdf)
            ]
    return [
        Document(
            page_content=path.read_text(encoding="utf-8", errors="replace"),
            metadata={"source": str(path), "content_hash": digest},
        )
    ]


def _index(vault, chunks, cancel_event=None):
    from .postgres_vector_store import PostgresVectorStore

    invalidate_search_cache()

    if isinstance(vault, PostgresVectorStore):
        vault.add_documents(chunks, cancel_event=cancel_event)
        return
    for offset in range(0, len(chunks), 32):
        if cancel_event and cancel_event.is_set():
            raise RunCancelled()
        batch = chunks[offset : offset + 32]
        identities = [
            str(
                uuid.uuid5(
                    uuid.NAMESPACE_URL,
                    json.dumps(chunk.metadata, sort_keys=True, default=str)
                    + chunk.page_content,
                )
            )
            for chunk in batch
        ]
        vault.add_documents(batch, ids=identities)


def ingest_github_repo(repo_url: str, cancel_event=None) -> dict[str, Any]:
    clean = _validate_repo_url(repo_url)
    name = urlparse(clean).path.rstrip("/").split("/")[-1].removesuffix(".git")
    if not name or name in {".", ".."} or protected_component(name):
        raise ValueError("Invalid repository name.")
    REPOS_DIR.mkdir(parents=True, exist_ok=True)
    target = (REPOS_DIR / name).resolve()
    if REPOS_DIR.resolve() not in target.parents:
        raise PermissionError("Repository escapes the managed directory.")
    base = [
        "git",
        "-c",
        "protocol.file.allow=never",
        "-c",
        "protocol.ext.allow=never",
        "-c",
        f"safe.directory={target}",
    ]
    if target.exists():
        status = run_process(
            base + ["-C", str(target), "status", "--porcelain"],
            REPOS_DIR,
            15,
            cancel_event=cancel_event,
        )
        if status["exit_code"] != 0 or status["stdout"].strip():
            raise ValueError(
                "Repository has local changes or cannot be inspected; it was not updated."
            )
        origin = run_process(
            base + ["-C", str(target), "remote", "get-url", "origin"],
            REPOS_DIR,
            15,
            cancel_event=cancel_event,
        )
        if origin["stdout"].strip().removesuffix(".git") != clean.removesuffix(".git"):
            raise ValueError("Existing repository has a different origin.")
        operation = run_process(
            base + ["-C", str(target), "pull", "--ff-only"],
            REPOS_DIR,
            90,
            cancel_event=cancel_event,
        )
        action = "updated"
    else:
        operation = run_process(
            base + ["clone", "--depth", "1", clean, str(target)],
            REPOS_DIR,
            90,
            cancel_event=cancel_event,
        )
        action = "cloned"
    if operation["cancelled"]:
        raise RunCancelled()
    if operation["exit_code"] != 0:
        raise RuntimeError("Git operation failed or exceeded its execution bounds.")
    from .repo_sources import repository_documents

    extraction, chunks = repository_documents(target, cancel_event)
    files_loaded = len(extraction["manifest"])
    cache_dir = DATA_DIR / "repo_indexes"
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_file = cache_dir / (
        hashlib.sha256(str(target).encode()).hexdigest() + ".json"
    )
    prior = {}
    if cache_file.is_file():
        try:
            prior = json.loads(cache_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
    settings = get_settings()
    embedding_identity = f"{settings.ollama_base_url}:{settings.embed_model}"
    indexed = (
        prior.get("indexed_files", {})
        if prior.get("embedding_identity") == embedding_identity
        else {}
    )
    pending_chunks = [
        chunk
        for chunk in chunks
        if indexed.get(chunk.metadata["repo_path"]) != chunk.metadata["content_hash"]
    ]
    count, index_error = 0, ""
    if pending_chunks:
        try:
            _index(get_repo_vault(), pending_chunks, cancel_event)
            count = len(pending_chunks)
            indexed = {
                path: record["sha256"]
                for path, record in extraction["manifest"].items()
            }
        except RunCancelled:
            raise
        except Exception as exc:
            index_error = redact(exc)[:300]
    document = {
        **extraction,
        "indexed_files": indexed,
        "index_error": index_error,
        "embedding_identity": embedding_identity,
    }
    temporary = cache_file.with_suffix(".tmp")
    temporary.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")
    os.replace(temporary, cache_file)
    return {
        "repo_name": name,
        "action": action,
        "ingestion_engine": "gitingest",
        "extraction_truncated": extraction["truncated"],
        "index_error": index_error,
        "files_loaded": files_loaded,
        "chunks_indexed": count,
    }


def ingest_literature_files(
    files: list[tuple[str, bytes]], cancel_event=None
) -> dict[str, Any]:
    from langchain_text_splitters import RecursiveCharacterTextSplitter

    documents = []
    saved = []
    for filename, raw in files:
        if cancel_event and cancel_event.is_set():
            raise RunCancelled()
        if Path(filename).suffix.lower() not in {".pdf", ".epub", ".txt", ".md"}:
            raise ValueError("Unsupported literature format.")
        path = _save_original(BOOKS_DIR, filename, raw)
        saved.append(path.name)
        documents.extend(_load_document(path))
    chunks = RecursiveCharacterTextSplitter(
        chunk_size=1500, chunk_overlap=200, add_start_index=True
    ).split_documents(documents)
    if chunks:
        _index(get_book_vault(), chunks, cancel_event)
    return {"files_saved": saved, "chunks_indexed": len(chunks)}


def ingest_personal_files(
    files: list[tuple[str, bytes]], cancel_event=None
) -> dict[str, Any]:
    from langchain_text_splitters import RecursiveCharacterTextSplitter

    documents = []
    saved = []
    skipped = []
    count = 0
    for filename, raw in files:
        if cancel_event and cancel_event.is_set():
            raise RunCancelled()
        if Path(filename).suffix.lower() not in {".pdf", ".txt", ".md"}:
            raise ValueError("Unsupported personal document format.")
        path = _save_original(PERSONAL_DATA_DIR, filename, raw)
        saved.append(path.name)
        documents.extend(_load_document(path))
    chunks = RecursiveCharacterTextSplitter(
        chunk_size=1000, chunk_overlap=150
    ).split_documents(documents)
    for chunk in chunks:
        if cancel_event and cancel_event.is_set():
            raise RunCancelled()
        source = Path(chunk.metadata["source"]).name
        try:
            result = add_memory_entry(
                f"Information from {source}: {chunk.page_content}",
                source=f"file:{source}",
            )
            if not result.get("deduplicated"):
                count += 1
        except ValueError:
            skipped.append(
                {
                    "source": source,
                    "reason": "Credential-like content was not retained as memory.",
                }
            )
    return {"files_saved": saved, "memories_synced": count, "skipped": skipped}
