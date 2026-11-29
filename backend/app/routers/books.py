"""Literature catalog, direct PDF page reading, search, and page rendering router."""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, HTTPException, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel

from ..services.literature_engine import (
    add_bookmark,
    delete_bookmark,
    find_page_highlight_boxes,
    get_book,
    get_original_book_path,
    lexical_search_books,
    list_bookmarks,
    read_book_pages,
    render_book_page_png,
    sync_books_catalog,
)

router = APIRouter(prefix="/api/books", tags=["books"])


class BookmarkCreate(BaseModel):
    page_num: int
    label: str = ""


@router.get("")
async def api_list_books():
    books = await asyncio.to_thread(sync_books_catalog)
    return {"books": books}


@router.get("/{book_id}")
async def api_get_book(book_id: str):
    book = await asyncio.to_thread(get_book, book_id)
    if not book:
        raise HTTPException(status_code=404, detail="Book not found")
    return book


@router.get("/{book_id}/pages")
async def api_read_book_pages(book_id: str, start: int = 1, end: int | None = None):
    try:
        return await asyncio.to_thread(read_book_pages, book_id, start, end)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/{book_id}/original")
async def api_original_book(book_id: str):
    try:
        path = await asyncio.to_thread(get_original_book_path, book_id)
        return FileResponse(
            path, media_type="application/pdf", content_disposition_type="inline"
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/{book_id}/render/{page_num}")
async def api_render_book_page(book_id: str, page_num: int, zoom: float = 1.4):
    try:
        png = await asyncio.to_thread(
            render_book_page_png, book_id, page_num, min(max(zoom, 0.5), 3.0)
        )
        return Response(content=png, media_type="image/png")
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/search/lexical")
async def api_lexical_search(q: str, book: str | None = None):
    hits = await asyncio.to_thread(lexical_search_books, q, book)
    return {"query": q, "hits": hits}


@router.get("/{book_id}/highlights")
async def api_book_highlights(book_id: str, page: int, q: str):
    boxes = await asyncio.to_thread(find_page_highlight_boxes, book_id, page, q)
    return {"book_id": book_id, "page": page, "boxes": boxes}


@router.get("/{book_id}/bookmarks")
def api_list_bookmarks(book_id: str):
    return {"bookmarks": list_bookmarks(book_id)}


@router.post("/{book_id}/bookmarks", status_code=201)
def api_add_bookmark(book_id: str, body: BookmarkCreate):
    return add_bookmark(book_id, body.page_num, body.label)


@router.delete("/bookmarks/{bookmark_id}")
def api_delete_bookmark(bookmark_id: str):
    if not delete_bookmark(bookmark_id):
        raise HTTPException(status_code=404, detail="Bookmark not found")
    return {"deleted": True}
