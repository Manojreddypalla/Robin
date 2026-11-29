"""Original-source Literature Intelligence Engine (PDF catalog, direct page access, hybrid search)."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..core.config import BOOKS_DIR
from ..core.db import get_conn
from ..core.runtime import SizedCache
from .rag_service import get_book_vault

logger = logging.getLogger("Robin.Literature")
_page_text_cache = SizedCache(16 * 1024 * 1024, max_entries=12)
_page_image_cache = SizedCache(32 * 1024 * 1024, max_entries=64)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def sync_books_catalog() -> list[dict[str, Any]]:
    """Rehash and parse only files whose size or modification time changed."""
    import fitz

    BOOKS_DIR.mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone.utc).isoformat()
    with get_conn() as conn:
        existing_rows = {
            row["file_path"]: dict(row)
            for row in conn.execute("SELECT * FROM books_catalog")
        }
    for path in sorted(BOOKS_DIR.iterdir()):
        if not path.is_file() or path.suffix.lower() not in {".pdf", ".epub", ".txt", ".md"}:
            continue
        if BOOKS_DIR.resolve() not in path.resolve().parents:
            continue
        stat = path.stat()
        resolved = str(path.resolve())
        previous = existing_rows.get(resolved)
        if (
            previous
            and previous["file_size"] == stat.st_size
            and previous["mtime_ns"] == stat.st_mtime_ns
        ):
            continue
        digest = _sha256_file(path)
        title, author, count, toc = path.stem, "", 1, []
        try:
            if path.suffix.lower() in {".pdf", ".epub"}:
                with fitz.open(path) as document:
                    if getattr(document, "needs_pass", False):
                        continue
                    metadata = document.metadata or {}
                    title = (metadata.get("title") or "").strip() or title
                    author = (metadata.get("author") or "").strip()
                    count = len(document)
                    toc = [
                        {"level": int(level), "title": text, "page": int(page)}
                        for level, text, page in document.get_toc()[:200]
                    ]
        except (OSError, RuntimeError, ValueError):
            logger.warning(
                "Unable to catalog a document; it may still be copying: %s", path.name
            )
            continue
        after = path.stat()
        if (stat.st_size, stat.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
            continue
        with get_conn() as conn:
            conn.execute(
                """INSERT INTO books_catalog
                    (id,title,author,filename,file_path,content_hash,page_count,toc_json,status,updated_at,file_size,mtime_ns)
                    VALUES (?,?,?,?,?,?,?,?, 'cataloged',?,?,?)
                    ON CONFLICT(file_path) DO UPDATE SET title=excluded.title,author=excluded.author,
                    filename=excluded.filename,content_hash=excluded.content_hash,page_count=excluded.page_count,
                    toc_json=excluded.toc_json,status=excluded.status,updated_at=excluded.updated_at,
                    file_size=excluded.file_size,mtime_ns=excluded.mtime_ns""",
                (
                    previous["id"] if previous else str(uuid.uuid4()),
                    title,
                    author,
                    path.name,
                    resolved,
                    digest,
                    count,
                    json.dumps(toc),
                    now,
                    stat.st_size,
                    stat.st_mtime_ns,
                ),
            )
    return list_books_catalog()


def _book_text_pages(path: Path) -> list[str]:
    import fitz

    stat = path.stat()
    key = (str(path.resolve()), stat.st_size, stat.st_mtime_ns)
    cached = _page_text_cache.get(key)
    if cached is not None:
        return cached
    if path.suffix.lower() in {".pdf", ".epub"}:
        with fitz.open(path) as document:
            pages = [page.get_text("text") for page in document]
    else:
        pages = [path.read_text(encoding="utf-8", errors="replace")]
    _page_text_cache.put(key, pages, sum(len(page.encode("utf-8")) for page in pages))
    return pages


def list_books_catalog() -> list[dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM books_catalog ORDER BY filename ASC"
        ).fetchall()
    return [
        {
            "id": r["id"],
            "title": r["title"],
            "author": r["author"],
            "filename": r["filename"],
            "file_path": r["file_path"],
            "content_hash": r["content_hash"],
            "page_count": r["page_count"],
            "toc": json.loads(r["toc_json"] or "[]"),
            "status": r["status"],
            "updated_at": r["updated_at"],
        }
        for r in rows
    ]


def get_book(book_id_or_name: str) -> dict[str, Any] | None:
    books = list_books_catalog() or sync_books_catalog()
    q = book_id_or_name.strip().lower()
    for b in books:
        if (
            b["id"] == book_id_or_name
            or b["filename"].lower() == q
            or b["title"].lower() == q
        ):
            return b
    for b in books:
        if q in b["filename"].lower() or q in b["title"].lower():
            return b
    return None


def get_original_book_path(book_id: str) -> Path:
    """Resolve only a catalogued original inside the managed library."""
    book = get_book(book_id)
    if not book or book["id"] != book_id:
        raise FileNotFoundError("Book not found in catalog.")
    root = BOOKS_DIR.resolve()
    path = Path(book["file_path"]).resolve()
    if root not in path.parents:
        raise PermissionError("Original is outside the managed library.")
    if not path.is_file():
        raise FileNotFoundError("Original book is missing.")
    if path.suffix.lower() != ".pdf":
        raise ValueError("The PDF reader requires a PDF original.")
    if _sha256_file(path) != book["content_hash"]:
        raise ValueError(
            "Original changed since cataloguing. Refresh the library before reading."
        )
    return path


def read_book_pages(
    book_id_or_name: str, start_page: int = 1, end_page: int | None = None
) -> dict[str, Any]:
    """Direct 1-indexed page extraction from the authoritative original PDF/TXT."""
    import fitz

    book = get_book(book_id_or_name)
    if not book:
        raise FileNotFoundError(f"Book '{book_id_or_name}' not found in catalog.")

    path = Path(book["file_path"])
    if not path.exists():
        raise FileNotFoundError(f"Original file missing at {path}")

    s_page = max(1, start_page)
    e_page = max(s_page, end_page or s_page)

    if BOOKS_DIR.resolve() not in path.resolve().parents:
        raise PermissionError("Original is outside the managed library.")
    if path.suffix.lower() not in {".pdf", ".epub"}:
        text = path.read_text(encoding="utf-8", errors="ignore")
        return {
            "book": book,
            "pages": [{"page": 1, "text": text[:12000], "chars": len(text)}],
        }

    if BOOKS_DIR.resolve() not in path.resolve().parents:
        raise PermissionError("Original is outside the managed library.")
    pages_out = []
    with fitz.open(path) as document:
        total = len(document)
        if s_page > total:
            raise ValueError(f"Page {s_page} is outside 1..{total}.")
        e_page = min(e_page, total, s_page + 49)
        for number in range(s_page, e_page + 1):
            content = document[number - 1].get_text("text").strip()
            pages_out.append(
                {
                    "page": number,
                    "text": content
                    or "[Page has no extractable text - may be scanned image]",
                    "chars": len(content),
                    "needs_ocr": len(content) < 20,
                }
            )
    return {"book": book, "pages": pages_out}


def render_book_page_png(
    book_id_or_name: str, page_num: int = 1, zoom: float = 1.5
) -> bytes:
    book = get_book(book_id_or_name)
    if not book:
        raise FileNotFoundError(f"Book '{book_id_or_name}' not found.")
    return _render_pdf_page_cached(
        book["file_path"], book["content_hash"], page_num, round(zoom, 2)
    )


def _render_pdf_page_cached(
    file_path: str, _content_hash: str, page_num: int, zoom: float
) -> bytes:
    import fitz

    path = Path(file_path)
    if path.suffix.lower() != ".pdf":
        raise ValueError("Page rendering is only supported for PDF files.")

    stat = path.stat()
    key = (
        str(path.resolve()),
        _content_hash,
        page_num,
        zoom,
        stat.st_mtime_ns,
        stat.st_size,
    )
    cached = _page_image_cache.get(key)
    if cached is not None:
        return cached
    with fitz.open(path) as document:
        if page_num < 1 or page_num > len(document):
            raise ValueError(f"Page {page_num} out of range (1..{len(document)}).")
        data = (
            document[page_num - 1]
            .get_pixmap(matrix=fitz.Matrix(zoom, zoom))
            .tobytes("png")
        )
    _page_image_cache.put(key, data, len(data))
    return data


def lexical_search_books(
    query: str, book_filter: str | None = None, max_hits: int = 6
) -> list[dict[str, Any]]:
    """Deterministic full-text lexical fallback across original PDFs (works without Qdrant)."""

    books = sync_books_catalog()
    if book_filter:
        matched = get_book(book_filter)
        books = [matched] if matched else []

    terms = [t.lower() for t in re.findall(r"[A-Za-z0-9_]{3,}", query)]
    if not terms:
        return []

    hits: list[dict[str, Any]] = []
    for b in books:
        p = Path(b["file_path"])
        if not p.exists() or p.suffix.lower() not in {".pdf", ".epub", ".txt", ".md"}:
            continue
        try:
            for idx, txt in enumerate(_book_text_pages(p)):
                low = txt.lower()
                score = sum(low.count(term) for term in terms)
                if score > 0:
                    hits.append(
                        {
                            "book": b["filename"],
                            "file_path": b["file_path"],
                            "page": idx + 1,
                            "score": score,
                            "snippet": txt.strip()[:400],
                        }
                    )
        except Exception:
            continue

    hits.sort(key=lambda x: x["score"], reverse=True)
    return hits[:max_hits]


def find_page_highlight_boxes(
    book_id_or_name: str, page_num: int, query_text: str
) -> list[dict[str, float]]:
    """Return normalized [0..1] bounding boxes for matching phrases on a PDF page."""
    import fitz

    book = get_book(book_id_or_name)
    if not book:
        return []
    path = Path(book["file_path"])
    if not path.exists() or path.suffix.lower() != ".pdf":
        return []

    doc = fitz.open(str(path))
    if page_num < 1 or page_num > len(doc):
        doc.close()
        return []

    page = doc[page_num - 1]
    rect = page.rect
    w, h = max(rect.width, 1.0), max(rect.height, 1.0)
    boxes: list[dict[str, float]] = []

    # Try full snippet sentences/phrases first, then key terms
    candidates = [
        s.strip() for s in re.split(r"[.\n!?]+", query_text) if len(s.strip()) >= 12
    ][:4]
    if not candidates:
        candidates = [t for t in re.findall(r"[A-Za-z0-9_]{4,}", query_text)][:6]

    for cand in candidates:
        for r in page.search_for(cand[:80])[:8]:
            boxes.append(
                {
                    "x0": round(r.x0 / w, 4),
                    "y0": round(r.y0 / h, 4),
                    "x1": round(r.x1 / w, 4),
                    "y1": round(r.y1 / h, 4),
                }
            )
        if len(boxes) >= 12:
            break

    doc.close()
    return boxes


def list_bookmarks(book_id: str) -> list[dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM book_bookmarks WHERE book_id = ? ORDER BY page_num ASC",
            (book_id,),
        ).fetchall()
    return [dict(r) for r in rows]


def add_bookmark(book_id: str, page_num: int, label: str = "") -> dict[str, Any]:
    bid = str(uuid.uuid4())
    now = datetime.now(timezone.utc).isoformat()
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO book_bookmarks (id, book_id, page_num, label, created_at) VALUES (?, ?, ?, ?, ?)",
            (bid, book_id, page_num, label or f"Page {page_num}", now),
        )
    return {
        "id": bid,
        "book_id": book_id,
        "page_num": page_num,
        "label": label or f"Page {page_num}",
        "created_at": now,
    }


def delete_bookmark(bookmark_id: str) -> bool:
    with get_conn() as conn:
        cur = conn.execute("DELETE FROM book_bookmarks WHERE id = ?", (bookmark_id,))
        return cur.rowcount > 0


def _extract_book_index_or_toc(
    book: dict[str, Any],
) -> tuple[str, list[dict[str, Any]]]:
    """Return top-level chapters from embedded PDF TOC + Brief Contents pages for index/TOC queries."""
    toc = book.get("toc") or []
    # Prioritize top-level chapters (level <= 2) so the full book outline fits cleanly in small-model context
    top_toc = [item for item in toc if item.get("level", 1) <= 2] or toc[:60]
    toc_lines = [
        f"{'  ' * max(0, item['level'] - 1)}- {item['title']} (p.{item['page']})"
        for item in top_toc[:60]
    ]

    # Scan opening pages (1..15) prioritizing Brief Contents / Contents
    max_scan = min(15, max(1, int(book.get("page_count") or 1)))
    opening = read_book_pages(book["id"], 1, max_scan)
    toc_pages: list[dict[str, Any]] = []
    for pg in opening["pages"]:
        txt = pg["text"]
        if re.search(
            r"(brief\s+contents|table\s+of\s+contents|\bcontents\b)", txt, re.IGNORECASE
        ):
            toc_pages.append(pg)
    if not toc_pages:
        toc_pages = opening["pages"][:3]

    blocks: list[str] = []
    if toc_lines:
        blocks.append(
            f"[{book['filename']} — Book Chapters & Table of Contents]\n"
            + "\n".join(toc_lines)
        )
    for pg in toc_pages[:3]:
        blocks.append(f"[{book['filename']} — Page {pg['page']}]\n{pg['text'][:1200]}")

    cited_pages = [pg["page"] for pg in toc_pages[:3]] or (
        [top_toc[0]["page"]] if top_toc else [1]
    )
    citations = [
        {
            "type": "book",
            "book_id": book["id"],
            "title": book["filename"],
            "source": book["file_path"],
            "pages": cited_pages,
            "url": None,
            "snippet": toc_lines[0]
            if toc_lines
            else (toc_pages[0]["text"][:220] if toc_pages else ""),
            "highlights": [],
        }
    ]
    return "\n\n".join(blocks), citations


def query_literature_hybrid(
    query: str, book_name: str | None = None
) -> tuple[str, list[dict[str, Any]]]:
    """Hybrid literature retrieval: TOC/index -> direct page refs -> Qdrant + lexical -> original PDF verification."""
    sync_books_catalog()

    # 1. Resolve target book
    target_book = get_book(book_name) if book_name else None
    if not target_book:
        for b in list_books_catalog():
            if (
                b["filename"].lower() in query.lower()
                or b["title"].lower() in query.lower()
            ):
                target_book = b
                break

    # 2. Book-wide Index / Table of Contents / Chapters / Overview intent
    is_toc_or_overview = bool(
        re.search(
            r"\b(index|table\s+of\s+contents|toc|chapters?|outline|structure|contents)\b",
            query,
            re.IGNORECASE,
        )
    )
    if (
        target_book
        and is_toc_or_overview
        and not re.search(r"\bpages?\s+\d+", query, re.IGNORECASE)
    ):
        return _extract_book_index_or_toc(target_book)

    # 3. Direct page / range intent (e.g. "page 12", "pages 10-14")
    page_match = re.search(
        r"\bpages?\s+(\d+)(?:\s*(?:-|to|through)\s*(\d+))?", query, re.IGNORECASE
    )

    if page_match and target_book:
        p1 = int(page_match.group(1))
        p2 = int(page_match.group(2)) if page_match.group(2) else p1
        res = read_book_pages(target_book["id"], p1, min(p2, p1 + 5))
        pages_list = [p["page"] for p in res["pages"]]
        text_blocks = [
            f"[{target_book['filename']} — Page {p['page']}]\n{p['text']}"
            for p in res["pages"]
        ]
        citations = [
            {
                "type": "book",
                "title": target_book["filename"],
                "source": target_book["file_path"],
                "pages": pages_list,
                "url": None,
                "snippet": res["pages"][0]["text"][:260] if res["pages"] else "",
            }
        ]
        return "\n\n".join(text_blocks), citations

    # 2. Try Qdrant semantic search, fallback/augment with deterministic lexical PDF search
    books_pages: dict[str, set[int]] = {}
    snippets: dict[str, str] = {}

    try:
        docs = get_book_vault().similarity_search(query, k=6)
        for d in docs:
            meta = d.metadata or {}
            fname = os.path.basename(str(meta.get("source", "")))
            if target_book and fname.lower() != target_book["filename"].lower():
                continue
            pg = meta.get("page")
            if fname and pg is not None:
                books_pages.setdefault(fname, set()).add(int(pg) + 1)
                snippets.setdefault(fname, d.page_content[:260])
    except Exception:
        pass

    if not books_pages:
        lex_hits = lexical_search_books(
            query, book_filter=target_book["filename"] if target_book else None
        )
        for h in lex_hits:
            books_pages.setdefault(h["book"], set()).add(h["page"])
            snippets.setdefault(h["book"], h["snippet"][:260])

    if not books_pages:
        return "LITERATURE CONTEXT:\n\n[No matching evidence found in local books.]", []

    evidence_blocks: list[str] = []
    citations: list[dict[str, Any]] = []
    total_chars = 0
    max_evidence_chars = 5500

    for fname, page_set in books_pages.items():
        book = get_book(fname)
        if not book:
            continue
        sorted_pages = sorted(page_set)[:3]
        book_blocks: list[str] = []
        for p in sorted_pages:
            if total_chars >= max_evidence_chars:
                break
            res = read_book_pages(book["id"], p, p)
            for pg in res["pages"]:
                block = f"[{fname} — Page {pg['page']}]\n{pg['text'][:1800]}"
                evidence_blocks.append(block)
                book_blocks.append(block)
                total_chars += len(block)
        citations.append(
            {
                "type": "book",
                "book_id": book["id"],
                "title": fname,
                "source": book["file_path"],
                "pages": sorted_pages,
                "url": None,
                "snippet": snippets.get(fname, ""),
                "content": "\n\n".join(book_blocks),
                "highlights": find_page_highlight_boxes(
                    book["id"], sorted_pages[0], snippets.get(fname, query)
                )
                if sorted_pages
                else [],
            }
        )

    return "\n\n".join(evidence_blocks), citations
