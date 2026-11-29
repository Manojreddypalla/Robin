"""Conversation threads CRUD router."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from ..core.db import (
    create_thread,
    delete_thread,
    get_thread,
    list_threads,
    update_thread,
)
from ..models.schemas import ThreadCreate, ThreadDetail, ThreadSummary, ThreadUpdate

router = APIRouter(prefix="/api/threads", tags=["threads"])


@router.get("", response_model=list[ThreadSummary])
def api_list_threads():
    return list_threads()


@router.post("", response_model=ThreadSummary, status_code=201)
def api_create_thread(body: ThreadCreate):
    return create_thread(title=body.title, model_choice=body.model_choice)


@router.get("/{thread_id}", response_model=ThreadDetail)
def api_get_thread(thread_id: str):
    thread = get_thread(thread_id)
    if not thread:
        raise HTTPException(status_code=404, detail="Thread not found")
    return thread


@router.patch("/{thread_id}", response_model=ThreadDetail)
def api_update_thread(thread_id: str, body: ThreadUpdate):
    updated = update_thread(thread_id, title=body.title, model_choice=body.model_choice)
    if not updated:
        raise HTTPException(status_code=404, detail="Thread not found")
    return updated


@router.delete("/{thread_id}")
def api_delete_thread(thread_id: str):
    if not delete_thread(thread_id):
        raise HTTPException(status_code=404, detail="Thread not found")
    return {"deleted": True, "thread_id": thread_id}
