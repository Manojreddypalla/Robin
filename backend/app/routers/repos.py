"""Code Archaeologist repository explorer, symbol, search, and git history router."""

from __future__ import annotations

import asyncio
from pathlib import Path

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from ..core.security import managed_path

from ..services.repo_engine import (
    extract_python_symbols,
    get_repo,
    get_repo_git_log,
    list_repo_files,
    list_repo_tree_children,
    read_repo_file_lines,
    search_repo_identifiers,
    sync_repos_catalog,
)

router = APIRouter(prefix="/api/repos", tags=["repos"])


class RuntimePermissionDecision(BaseModel):
    approved: bool


@router.post("/agent/permissions/{request_id}")
async def api_runtime_permission(request_id: str, body: RuntimePermissionDecision):
    from ..services.opencode_runtime import respond_permission

    if not respond_permission(request_id, body.approved):
        raise HTTPException(
            status_code=409, detail="Permission expired or already answered."
        )
    return {"accepted": True}


@router.get("/agent/conversations/{thread_id}/pending")
async def api_pending_repository_actions(thread_id: str):
    from ..core.db import get_conn, get_confirmation

    def pending():
        with get_conn() as connection:
            rows = connection.execute(
                "SELECT id FROM pending_confirmations WHERE thread_id=? AND status='pending' AND tool_name IN ('developer_write_file','developer_run_command')",
                (thread_id,),
            ).fetchall()
        return [get_confirmation(row["id"]) for row in rows]

    return {"confirmations": await asyncio.to_thread(pending)}


@router.get("")
async def api_list_repos():
    repos = await asyncio.to_thread(sync_repos_catalog)
    return {"repos": repos}


@router.get("/{repo_id}/tree")
async def api_repo_tree(repo_id: str, dir: str = ""):
    try:
        items = await asyncio.to_thread(list_repo_tree_children, repo_id, dir)
        return {"repo": repo_id, "dir": dir, "items": items}
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/{repo_id}/files")
async def api_repo_files(repo_id: str, limit: int = 300):
    try:
        files = await asyncio.to_thread(list_repo_files, repo_id, limit)
        return {"repo": repo_id, "files": files}
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/{repo_id}/file")
async def api_read_repo_file(repo_id: str, path: str, start: int = 1, end: int = 160):
    try:
        return await asyncio.to_thread(read_repo_file_lines, repo_id, path, start, end)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/{repo_id}/search")
async def api_search_repo(repo_id: str, q: str, limit: int = 25):
    try:
        hits = await asyncio.to_thread(search_repo_identifiers, repo_id, q, limit)
        return {"repo": repo_id, "query": q, "hits": hits}
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/{repo_id}/symbols")
async def api_repo_symbols(repo_id: str, path: str):
    repo = await asyncio.to_thread(get_repo, repo_id)
    if not repo:
        raise HTTPException(status_code=404, detail="Repo not found")
    try:
        target = managed_path(Path(repo["local_path"]), path)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    if Path(repo["local_path"]).resolve() not in target.parents:
        raise HTTPException(status_code=403, detail="Invalid path")
    symbols = await asyncio.to_thread(extract_python_symbols, target)
    return {"path": path, "symbols": symbols}


@router.get("/{repo_id}/history")
async def api_repo_history(repo_id: str, limit: int = 12):
    try:
        commits = await asyncio.to_thread(get_repo_git_log, repo_id, limit)
        return {"repo": repo_id, "commits": commits}
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
