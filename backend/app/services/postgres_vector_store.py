"""Source-linked PostgreSQL FTS/vector retrieval using model-scoped reciprocal rank fusion."""

from __future__ import annotations
import hashlib
import json
import math
import uuid
import httpx
from ollama import ResponseError
from collections import defaultdict
from pathlib import Path
from sqlalchemy import text
from langchain_core.documents import Document
from ..core.config import BOOKS_DIR, REPOS_DIR, get_settings
from ..core.runtime import RunCancelled
from ..persistence.postgres import database_url, get_engine


def _identity(value: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, value))


def _digest(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def _vector(values: list[float]) -> str:
    if len(values) != 768 or not all(math.isfinite(float(value)) for value in values):
        raise ValueError(
            "This index requires finite 768-dimensional embeddings; configure a separate index for another space."
        )
    return json.dumps(values, allow_nan=False, separators=(",", ":"))


class PostgresVectorStore:
    def __init__(self, kind: str, embeddings):
        if kind not in {"book", "repo"}:
            raise ValueError("Unsupported source kind.")
        url = database_url()
        if not url:
            raise ValueError("Select the PostgreSQL application backend first.")
        self.engine = get_engine(url)
        self.kind = kind
        self.embeddings = embeddings
        self.model_identity = get_settings().embed_model
        self.model_id = _identity("embedding:" + self.model_identity + ":768")
        self._catalog = None

    def _source(self, raw: str) -> tuple[Path, str | None, str | None]:
        path = Path(raw)
        if not path.is_absolute():
            path = (BOOKS_DIR if self.kind == "book" else REPOS_DIR) / path
        path = path.resolve(strict=True)
        book_id = repo_id = None
        if self.kind == "book":
            from .literature_engine import sync_books_catalog

            if self._catalog is None:
                self._catalog = sync_books_catalog()
            books = self._catalog
            book_id = next(
                (
                    book["id"]
                    for book in books
                    if Path(book["file_path"]).resolve() == path
                ),
                None,
            )
            if not book_id:
                raise PermissionError("Book is not in the managed catalog.")
        else:
            from .repo_engine import sync_repos_catalog

            if self._catalog is None:
                self._catalog = sync_repos_catalog()
            repositories = self._catalog
            repo_id = next(
                (
                    repo["id"]
                    for repo in repositories
                    if Path(repo["local_path"]).resolve() in path.parents
                ),
                None,
            )
            if not repo_id:
                raise PermissionError("Source is not in a registered repository.")
        return path, book_id, repo_id

    def add_documents(self, documents: list[Document], cancel_event=None) -> list[str]:
        grouped: dict[str, list[Document]] = defaultdict(list)
        for document in documents:
            if not document.metadata.get("source"):
                raise ValueError("Every chunk must identify its original source.")
            grouped[str(document.metadata["source"])].append(document)
        ids = []
        with self.engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO embedding_models(id,identity,dimension) VALUES(:id,:identity,768) ON CONFLICT DO NOTHING"
                ),
                {"id": self.model_id, "identity": self.model_identity},
            )
        for raw, chunks in grouped.items():
            if cancel_event and cancel_event.is_set():
                raise RunCancelled()
            path, book_id, repo_id = self._source(raw)
            digest = _digest(path)
            source_id = _identity(self.kind + ":" + str(path))
            index_version = hashlib.sha256(
                json.dumps(
                    [(chunk.page_content, chunk.metadata) for chunk in chunks],
                    sort_keys=True,
                    default=str,
                ).encode()
            ).hexdigest()
            version_id = _identity(source_id + ":" + digest + ":" + index_version)
            entries = []
            for ordinal, chunk in enumerate(chunks):
                chunk_id = _identity(version_id + ":" + str(ordinal))
                metadata = {
                    **chunk.metadata,
                    "source": str(path),
                    "content_hash": digest,
                    "source_version": version_id,
                }
                entries.append(
                    {
                        "id": chunk_id,
                        "version": version_id,
                        "ordinal": ordinal,
                        "content": chunk.page_content,
                        "page": int(metadata["page"]) + 1
                        if metadata.get("page") is not None
                        else None,
                        "metadata": json.dumps(metadata, default=str),
                    }
                )
                ids.append(chunk_id)
            # Commit textual evidence before embedding work; an unavailable model cannot erase it.
            with self.engine.begin() as connection:
                connection.execute(
                    text(
                        "INSERT INTO source_records(id,kind,source_path,book_id,repo_id) VALUES(:id,:kind,:path,:book,:repo) ON CONFLICT DO NOTHING"
                    ),
                    {
                        "id": source_id,
                        "kind": self.kind,
                        "path": str(path),
                        "book": book_id,
                        "repo": repo_id,
                    },
                )
                connection.execute(
                    text(
                        "INSERT INTO source_versions(id,source_id,content_hash,index_version) VALUES(:id,:source,:hash,:index) ON CONFLICT DO NOTHING"
                    ),
                    {
                        "id": version_id,
                        "source": source_id,
                        "hash": digest,
                        "index": index_version,
                    },
                )
                for entry in entries:
                    connection.execute(
                        text(
                            "INSERT INTO source_chunks(id,version_id,ordinal,content,page_num,metadata_json) VALUES(:id,:version,:ordinal,:content,:page,:metadata) ON CONFLICT DO NOTHING"
                        ),
                        entry,
                    )
                connection.execute(
                    text(
                        "UPDATE source_records SET active_version_id=:version WHERE id=:source"
                    ),
                    {"version": version_id, "source": source_id},
                )
            for offset in range(0, len(entries), 32):
                if cancel_event and cancel_event.is_set():
                    raise RunCancelled()
                batch = entries[offset : offset + 32]
                with self.engine.connect() as connection:
                    existing = set(
                        connection.scalars(
                            text(
                                "SELECT chunk_id FROM source_embeddings_768 WHERE model_id=:model AND chunk_id = ANY(:ids)"
                            ),
                            {
                                "model": self.model_id,
                                "ids": [entry["id"] for entry in batch],
                            },
                        )
                    )
                pending = [entry for entry in batch if entry["id"] not in existing]
                if not pending:
                    continue
                embeddings = self.embeddings.embed_documents(
                    [entry["content"] for entry in pending]
                )
                if len(embeddings) != len(pending):
                    raise ValueError("Embedding count does not match source chunks.")
                with self.engine.begin() as connection:
                    for entry, embedding in zip(pending, embeddings):
                        connection.execute(
                            text(
                                "INSERT INTO source_embeddings_768(chunk_id,model_id,vector) VALUES(:chunk,:model,CAST(:vector AS vector)) ON CONFLICT DO NOTHING"
                            ),
                            {
                                "chunk": entry["id"],
                                "model": self.model_id,
                                "vector": _vector(embedding),
                            },
                        )
        return ids

    def similarity_search(
        self, query: str, k: int = 6, source_filter: dict[str, str] | None = None
    ) -> list[Document]:
        limit = max(1, min(k, 30))
        candidates = min(100, max(20, limit * 4))
        parameters = {
            "kind": self.kind,
            "query": query,
            "limit": candidates,
            "model": self.model_id,
        }
        condition = "s.kind=:kind AND s.active_version_id=v.id"
        for field in ("book_id", "repo_id"):
            if source_filter and source_filter.get(field):
                condition += f" AND s.{field}=:{field}"
                parameters[field] = source_filter[field]
        joined = "FROM source_chunks c JOIN source_versions v ON v.id=c.version_id JOIN source_records s ON s.id=v.source_id"
        with self.engine.connect() as connection:
            lexical = (
                connection.execute(
                    text(
                        f"SELECT c.id,c.content,c.metadata_json,s.source_path,v.content_hash {joined} WHERE {condition} AND c.search_vector @@ websearch_to_tsquery('english',:query) ORDER BY ts_rank_cd(c.search_vector,websearch_to_tsquery('english',:query)) DESC,c.id LIMIT :limit"
                    ),
                    parameters,
                )
                .mappings()
                .all()
            )
        semantic = []
        try:
            embedding = _vector(self.embeddings.embed_query(query))
            with self.engine.connect() as connection:
                semantic = (
                    connection.execute(
                        text(
                            f"SELECT c.id,c.content,c.metadata_json,s.source_path,v.content_hash {joined} JOIN source_embeddings_768 e ON e.chunk_id=c.id WHERE {condition} AND e.model_id=:model ORDER BY e.vector <=> CAST(:vector AS vector),c.id LIMIT :limit"
                        ),
                        {**parameters, "vector": embedding},
                    )
                    .mappings()
                    .all()
                )
        except (
            ConnectionError,
            TimeoutError,
            RuntimeError,
            OSError,
            httpx.HTTPError,
            ResponseError,
        ):
            # Lexical evidence remains usable when the explicitly configured local embedder is offline.
            pass
        scores: dict[str, float] = defaultdict(float)
        rows = {}
        for ranking in (lexical, semantic):
            for rank, row in enumerate(ranking, 1):
                scores[row["id"]] += 1 / (60 + rank)
                rows[row["id"]] = row
        result = []
        verified = {}
        for chunk_id in sorted(scores, key=lambda item: (-scores[item], item)):
            row = rows[chunk_id]
            path = Path(row["source_path"])
            if row["source_path"] not in verified:
                try:
                    verified[row["source_path"]] = _digest(path)
                except OSError:
                    verified[row["source_path"]] = None
            if verified[row["source_path"]] != row["content_hash"]:
                continue
            result.append(
                Document(
                    page_content=row["content"],
                    metadata=json.loads(row["metadata_json"]),
                )
            )
            if len(result) >= limit:
                break
        return result
