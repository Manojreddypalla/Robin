"""Personal memory management router."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from ..models.schemas import MemoryCreate
from ..services.memory_service import (
    add_memory_entry,
    get_memory_status,
    list_all_memories,
    remove_memory,
    search_memories,
)

router = APIRouter(prefix="/api/memories", tags=["memories"])


@router.get("")
def api_list_memories(q: str = "", limit: int = 50):
    items = (
        search_memories(q, limit=limit) if q.strip() else list_all_memories(limit=limit)
    )
    return {"status": get_memory_status(), "memories": items}


@router.post("", status_code=201)
def api_add_memory(body: MemoryCreate):
    try:
        return add_memory_entry(body.content, source=body.source)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.delete("/{memory_id}")
def api_delete_memory(memory_id: str):
    if not remove_memory(memory_id):
        raise HTTPException(status_code=404, detail="Memory not found")
    return {"deleted": True, "id": memory_id}
