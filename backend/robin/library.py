"""Read-only originals, transactional catalog registration, authoritative evidence."""
import hashlib
from pathlib import Path
import uuid
import fitz
from sqlalchemy import select, text
from sqlalchemy.orm import Session
from .persistence import Document, DocumentVersion, DocumentPage


def source_path(root: Path, relative: str) -> Path:
    root = root.resolve()
    candidate = (root / relative).resolve()
    if candidate == root or root not in candidate.parents:
        raise PermissionError("Source is outside the managed library")
    if candidate.suffix.lower() not in {".pdf", ".md", ".txt"}:
        raise ValueError("Supported formats: PDF, Markdown, text")
    if not candidate.is_file():
        raise FileNotFoundError("Source file not found")
    return candidate


def register_document(session: Session, root: Path, relative: str) -> dict:
    path = source_path(root, relative)
    initial_stat = path.stat()
    with path.open("rb") as handle:
        digest = hashlib.file_digest(handle, "sha256").hexdigest()
    existing = session.scalar(select(Document).where(Document.path == str(path)))
    document = existing or Document(path=str(path), title=path.stem, format=path.suffix[1:].lower())
    if existing is None:
        session.add(document)
        session.flush()
    version = session.scalar(select(DocumentVersion).where(DocumentVersion.document_id == document.id, DocumentVersion.sha256 == digest))
    if version:
        document.current_version_id = version.id
        return {"id": str(document.id), "version_id": str(version.id), "status": "unchanged"}
    if path.suffix.lower() == ".pdf":
        with fitz.open(path) as pdf:
            if pdf.needs_pass:
                raise ValueError("Password-protected documents are not supported yet")
            pages = [page.get_text() for page in pdf]
    else:
        pages = [path.read_text(encoding="utf-8")]
    final_stat = path.stat()
    if (initial_stat.st_size, initial_stat.st_mtime_ns) != (final_stat.st_size, final_stat.st_mtime_ns):
        raise ValueError("File changed during extraction; retry after copying finishes")
    version = DocumentVersion(document_id=document.id, sha256=digest, parser_version=f"pymupdf-{fitz.VersionBind}" if path.suffix.lower() == ".pdf" else "utf8-v1")
    session.add(version)
    session.flush()
    document.current_version_id = version.id
    session.add_all(DocumentPage(version_id=version.id, page_number=i, text=content) for i, content in enumerate(pages, 1))
    session.flush()
    session.execute(text("UPDATE document_pages SET search_vector = to_tsvector('english', text) WHERE version_id = :version"), {"version": version.id})
    return {"id": str(document.id), "version_id": str(version.id), "status": "indexed", "pages": len(pages)}


def search_pages(session: Session, query: str, limit: int = 12) -> list[dict]:
    rows = session.execute(text("""
        SELECT p.id, p.page_number, p.text, v.id AS version_id, v.sha256,
               d.id AS document_id, d.title,
               ts_rank_cd(p.search_vector, websearch_to_tsquery('english', :query)) AS rank
        FROM document_pages p JOIN document_versions v ON v.id=p.version_id
        JOIN documents d ON d.id=v.document_id
        WHERE p.search_vector @@ websearch_to_tsquery('english', :query)
        AND v.id = d.current_version_id
        ORDER BY rank DESC, d.title, p.page_number LIMIT :limit
    """), {"query": query, "limit": min(max(limit, 1), 30)})
    return [{**dict(row._mapping), "id": str(row.id), "version_id": str(row.version_id), "document_id": str(row.document_id)} for row in rows]


def original_evidence(session: Session, root: Path, page_id: uuid.UUID, needle: str = "") -> dict:
    page = session.get(DocumentPage, page_id)
    if not page:
        raise FileNotFoundError("Evidence not found")
    version = session.get(DocumentVersion, page.version_id)
    document = session.get(Document, version.document_id)
    path = source_path(root, str(Path(document.path).relative_to(root.resolve())))
    with path.open("rb") as handle:
        digest = hashlib.file_digest(handle, "sha256").hexdigest()
    if digest != version.sha256:
        raise ValueError("Original source has changed; reindex before citing it")
    boxes = []
    geometry = None
    if document.format == "pdf":
        with fitz.open(path) as pdf:
            original = pdf[page.page_number - 1]
            content = original.get_text()
            boxes = [list(box) for box in original.search_for(needle)] if needle else []
            geometry = {"width": original.rect.width, "height": original.rect.height, "rotation": original.rotation}
    else:
        content = path.read_text(encoding="utf-8")
    return {"page_id": str(page.id), "title": document.title, "page": page.page_number, "sha256": digest, "text": content, "boxes": boxes, "geometry": geometry, "precise_highlight": bool(boxes)}
