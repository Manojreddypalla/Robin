"""Developer workspace requests prepare reviewable actions without executing them."""

from __future__ import annotations

import asyncio
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from ..services import developer_service as developer

router = APIRouter(prefix="/api/developer", tags=["developer"])


class OpenProjectRequest(BaseModel):
    path: str = Field(min_length=1)


class EditRequest(BaseModel):
    thread_id: str
    repo_id: str
    path: str = Field(min_length=1)
    content: str = Field(max_length=1_000_000)
    expected_hash: str = ""


class CommandRequest(BaseModel):
    thread_id: str
    repo_id: str
    command: str = Field(min_length=1, max_length=8000)
    cwd: str = "."
    timeout_sec: int = Field(default=60, ge=1, le=120)


async def _call(function, *args):
    try:
        return await asyncio.to_thread(function, *args)
    except developer.FileConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (ValueError, OSError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/projects")
async def open_project(body: OpenProjectRequest):
    return await _call(developer.register_local_repository, body.path)


@router.get("/{repo_id}/file")
async def read_file(repo_id: str, path: str):
    return await _call(developer.read_project_file, repo_id, path)


@router.post("/changes")
async def propose_change(body: EditRequest):
    return await _call(
        developer.propose_file_change,
        body.thread_id,
        body.repo_id,
        body.path,
        body.content,
        body.expected_hash,
    )


@router.post("/commands")
async def propose_command(body: CommandRequest):
    return await _call(
        developer.propose_project_command,
        body.thread_id,
        body.repo_id,
        body.command,
        body.cwd,
        body.timeout_sec,
    )


@router.post("/commands/{execution_id}/cancel")
async def cancel_project_command(execution_id: str):
    return {"cancelled": developer.cancel_command(execution_id)}
