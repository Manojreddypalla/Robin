"""Knowledge vault status & ingestion router."""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, File, HTTPException, UploadFile, Request

from ..models.schemas import RepoIngestRequest
from ..services.jobs import create_job, wait_for_job
from ..core.config import BOOKS_DIR, PERSONAL_DATA_DIR
from ..services.ingestion_service import _save_original, _validate_repo_url
from ..services.ingestion_service import (
    ingest_github_repo,
    ingest_literature_files,
    ingest_personal_files,
)
from ..services.rag_service import get_vault_stats

router = APIRouter(prefix="/api/vault", tags=["vault"])


async def _bounded_uploads(files: list[UploadFile]) -> list[tuple[str, bytes]]:
    if len(files) > 20:
        raise HTTPException(
            status_code=413, detail="Upload at most 20 files per request."
        )
    payload = []
    total = 0
    for upload in files:
        chunks = []
        size = 0
        while chunk := await upload.read(64 * 1024):
            size += len(chunk)
            total += len(chunk)
            if size > 128 * 1024 * 1024 or total > 256 * 1024 * 1024:
                raise HTTPException(
                    status_code=413, detail="Upload exceeds file or request limits."
                )
            chunks.append(chunk)
        payload.append((upload.filename or "document.pdf", b"".join(chunks)))
    return payload


@router.get("/status")
async def api_vault_status():
    return await asyncio.to_thread(get_vault_stats)


@router.post("/ingest/repo")
async def api_ingest_repo(body: RepoIngestRequest, request: Request):
    try:
        if getattr(request.app.state, "jobs", None):
            _validate_repo_url(body.repo_url)
            job = create_job("repo", {"url": body.repo_url})
            return await wait_for_job(job["id"])
        return await asyncio.to_thread(ingest_github_repo, body.repo_url)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=500, detail=f"Repo ingestion failed: {exc}"
        ) from exc


@router.post("/ingest/books")
async def api_ingest_books(request: Request, files: list[UploadFile] = File(...)):
    payload = await _bounded_uploads(files)
    try:
        if getattr(request.app.state, "jobs", None):
            names = [
                (await asyncio.to_thread(_save_original, BOOKS_DIR, name, raw)).name
                for name, raw in payload
            ]
            job = create_job("books", {"files": names})
            return await wait_for_job(job["id"])
        return await asyncio.to_thread(ingest_literature_files, payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=500, detail=f"Book ingestion failed: {exc}"
        ) from exc


@router.post("/ingest/personal")
async def api_ingest_personal(request: Request, files: list[UploadFile] = File(...)):
    payload = await _bounded_uploads(files)
    try:
        if getattr(request.app.state, "jobs", None):
            names = [
                (
                    await asyncio.to_thread(
                        _save_original, PERSONAL_DATA_DIR, name, raw
                    )
                ).name
                for name, raw in payload
            ]
            job = create_job("personal", {"files": names})
            return await wait_for_job(job["id"])
        return await asyncio.to_thread(ingest_personal_files, payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=500, detail=f"Personal ingestion failed: {exc}"
        ) from exc
