"""Bounded file and .zip folder attachment parsing router."""

from __future__ import annotations

from fastapi import APIRouter, File, HTTPException, UploadFile

from ..services.attachment_service import parse_single_file, parse_zip_folder

router = APIRouter(prefix="/api/attachments", tags=["attachments"])


@router.post("/parse")
async def api_parse_attachment(file: UploadFile = File(...)):
    filename = file.filename or "upload.txt"
    raw = await file.read()
    try:
        if filename.lower().endswith(".zip"):
            context, meta = parse_zip_folder(filename, raw)
        else:
            context, meta = parse_single_file(filename, raw)
        return {"context": context, "meta": meta}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=500, detail=f"Failed to parse '{filename}': {exc}"
        ) from exc
