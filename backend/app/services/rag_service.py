"""RAG service wrapping Qdrant repo_vault and book_vault + PyMuPDF page citations."""

from __future__ import annotations

import logging
import hashlib
import os
from pathlib import Path
from typing import Any
from langchain_core.embeddings import Embeddings

from ..core.config import BOOKS_DIR, REPOS_DIR, get_settings
from ..core.inference import local_embedding
from ..core.runtime import SizedCache
from ..core.security import redact

logger = logging.getLogger("Robin.RAG")

_embeddings = None
_qdrant_client = None
_repo_vault = None
_book_vault = None
_initialized_collections: set[str] = set()
_search_cache = SizedCache(2 * 1024 * 1024, max_entries=50, ttl_seconds=30)


def invalidate_search_cache() -> None:
    _search_cache.clear()


def _source_stamps(citations):
    stamps = []
    for citation in citations:
        path = Path(citation["source"])
        stat = path.stat()
        stamps.append((str(path), stat.st_mtime_ns, stat.st_size))
    return tuple(stamps)


class SerializedEmbeddings(Embeddings):
    def __init__(self, client):
        self.client = client

    def embed_documents(self, texts):
        with local_embedding():
            return self.client.embed_documents(texts)

    def embed_query(self, query):
        with local_embedding():
            return self.client.embed_query(query)


def reset_rag_clients() -> None:
    global \
        _embeddings, \
        _qdrant_client, \
        _repo_vault, \
        _book_vault, \
        _initialized_collections
    _embeddings = None
    _qdrant_client = None
    _repo_vault = None
    _book_vault = None
    _initialized_collections.clear()
    _search_cache.clear()


def get_embeddings():
    global _embeddings
    if _embeddings is None:
        from langchain_ollama import OllamaEmbeddings

        s = get_settings()
        _embeddings = SerializedEmbeddings(
            OllamaEmbeddings(model=s.embed_model, base_url=s.ollama_base_url)
        )
    return _embeddings


def get_qdrant_client():
    global _qdrant_client
    if _qdrant_client is None:
        from qdrant_client import QdrantClient

        s = get_settings()
        _qdrant_client = QdrantClient(url=s.qdrant_url, timeout=5)
    return _qdrant_client


def ensure_collection_exists(collection_name: str, vector_size: int = 768) -> None:
    if collection_name in _initialized_collections:
        return
    from qdrant_client import models

    client = get_qdrant_client()
    if not client.collection_exists(collection_name):
        client.create_collection(
            collection_name=collection_name,
            vectors_config=models.VectorParams(
                size=vector_size, distance=models.Distance.COSINE
            ),
        )
    _initialized_collections.add(collection_name)


def get_repo_vault():
    from ..persistence.postgres import database_url

    if database_url():
        from .postgres_vector_store import PostgresVectorStore

        return PostgresVectorStore("repo", get_embeddings())
    global _repo_vault
    if _repo_vault is None:
        from langchain_qdrant import QdrantVectorStore

        s = get_settings()
        ensure_collection_exists(s.repo_collection)
        _repo_vault = QdrantVectorStore(
            client=get_qdrant_client(),
            collection_name=s.repo_collection,
            embedding=get_embeddings(),
        )
    return _repo_vault


def get_book_vault():
    from ..persistence.postgres import database_url

    if database_url():
        from .postgres_vector_store import PostgresVectorStore

        return PostgresVectorStore("book", get_embeddings())
    global _book_vault
    if _book_vault is None:
        from langchain_qdrant import QdrantVectorStore

        s = get_settings()
        ensure_collection_exists(s.book_collection)
        _book_vault = QdrantVectorStore(
            client=get_qdrant_client(),
            collection_name=s.book_collection,
            embedding=get_embeddings(),
        )
    return _book_vault


def extract_pdf_pages(book_name: str, page_numbers: list[int]) -> str:
    """Extract surrounding pages (p-1, p, p+1) from a PDF in BOOKS_DIR."""
    import fitz

    safe_name = os.path.basename(book_name)
    pdf_path = BOOKS_DIR / safe_name

    if not pdf_path.exists() and BOOKS_DIR.exists():
        for root, _, files in os.walk(BOOKS_DIR):
            for f in files:
                if f == safe_name:
                    pdf_path = Path(root) / f
                    break

    if not pdf_path.exists():
        return f"[PDF not found: {safe_name}]"

    try:
        doc = fitz.open(str(pdf_path))
        total_pages = len(doc)
        expanded = set()
        for p in page_numbers:
            expanded.update([p - 1, p, p + 1])

        target_pages = sorted(p for p in expanded if 0 <= p < total_pages)
        extracted = []
        for page_num in target_pages:
            text = doc[page_num].get_text("text").strip()
            if text:
                extracted.append(f"[Page {page_num + 1}]\n{text}")
        doc.close()
        return "\n\n".join(extracted) if extracted else "[No text extracted from pages]"
    except Exception as exc:
        return f"[PDF parse error: {exc}]"


def search_repo_with_citations(query: str) -> tuple[str, list[dict[str, Any]]]:
    from ..persistence.postgres import database_url

    cache_key = (
        database_url(),
        str(REPOS_DIR.resolve()),
        hashlib.sha256(query.encode()).digest(),
    )
    cached = _search_cache.get(cache_key)
    if cached:
        result, stamps = cached
        try:
            if _source_stamps(result[1]) == stamps:
                return result
        except OSError:
            pass

    try:
        docs = get_repo_vault().similarity_search(query, k=4)
        if not docs:
            return "CODEBASE CONTEXT:\n\n[No matching code chunks found]", []

        citations: list[dict[str, Any]] = []
        seen_sources: set[str] = set()
        for d in docs:
            meta = d.metadata or {}
            src = str(meta.get("source", "unknown"))
            fname = str(meta.get("file_name") or os.path.basename(src) or "code")
            if src not in seen_sources:
                seen_sources.add(src)
                citations.append(
                    {
                        "type": "repo",
                        "title": fname,
                        "source": src,
                        "pages": [],
                        "url": None,
                        "snippet": d.page_content[:280],
                    }
                )

        context = "CODEBASE CONTEXT:\n\n" + "\n\n".join(
            f"[File: {(d.metadata or {}).get('source', 'unknown')}]\n{d.page_content}"
            for d in docs
        )
        try:
            result = (context, citations)
            _search_cache.put(
                cache_key,
                (result, _source_stamps(citations)),
                len(str(result).encode("utf-8")),
            )
        except OSError:
            pass
        return context, citations
    except Exception as exc:
        logger.warning("Repo search failed: %s", redact(exc))
        return f"Repo search unavailable: {redact(exc)}", []


def search_books_with_citations(query: str) -> tuple[str, list[dict[str, Any]]]:
    try:
        docs = get_book_vault().similarity_search(query, k=6)
        if not docs:
            return "LITERATURE CONTEXT:\n\n[No matching book chunks found]", []

        books_hit: dict[str, list[int]] = {}
        snippets: dict[str, str] = {}
        chunks: list[str] = []

        for d in docs:
            chunks.append(d.page_content)
            meta = d.metadata or {}
            source = str(meta.get("source", ""))
            page_num = meta.get("page")
            book_file = os.path.basename(source) if source else "unknown"
            if book_file not in snippets:
                snippets[book_file] = d.page_content[:280]
            if page_num is not None:
                books_hit.setdefault(book_file, []).append(int(page_num))

        citations: list[dict[str, Any]] = []
        pdf_parts: list[str] = []

        for book_file, pages in books_hit.items():
            unique_pages = sorted(set(pages))
            one_indexed = [p + 1 for p in unique_pages]
            citations.append(
                {
                    "type": "book",
                    "title": book_file,
                    "source": str(BOOKS_DIR / book_file),
                    "pages": one_indexed,
                    "url": None,
                    "snippet": snippets.get(book_file, ""),
                }
            )
            extracted = extract_pdf_pages(book_file, unique_pages)
            pdf_parts.append(
                f"SOURCE: {book_file}\nPAGES: {one_indexed}\n\n{extracted}"
            )

        vector_context = "VECTOR SEARCH CHUNKS:\n\n" + "\n---\n".join(chunks)
        pdf_context = (
            "PDF PAGE EXTRACTS:\n\n" + "\n\n---\n\n".join(pdf_parts)
            if pdf_parts
            else "[No PDF pages extracted]"
        )
        context = f"LITERATURE CONTEXT\n\n## VECTOR SEARCH ({len(docs)} chunks)\n{vector_context}\n\n## PDF PAGE EXTRACTS\n{pdf_context}"
        return context, citations
    except Exception as exc:
        logger.warning("Book search failed: %s", redact(exc))
        return f"Book search unavailable: {redact(exc)}", []


def get_vault_stats() -> dict[str, Any]:
    s = get_settings()
    stats: dict[str, Any] = {
        "qdrant_connected": False,
        "collections": {},
        "books": [],
        "repos": [],
    }

    if BOOKS_DIR.exists():
        stats["books"] = sorted(
            f.name
            for f in BOOKS_DIR.iterdir()
            if f.is_file() and f.suffix.lower() in {".pdf", ".txt"}
        )
    if REPOS_DIR.exists():
        stats["repos"] = sorted(d.name for d in REPOS_DIR.iterdir() if d.is_dir())

    try:
        client = get_qdrant_client()
        for col in [s.repo_collection, s.book_collection, s.mem_collection]:
            if client.collection_exists(col):
                info = client.get_collection(col)
                stats["collections"][col] = {
                    "exists": True,
                    "points_count": info.points_count,
                }
            else:
                stats["collections"][col] = {"exists": False, "points_count": 0}
        stats["qdrant_connected"] = True
    except Exception as exc:
        stats["qdrant_error"] = str(exc)

    return stats
