"""Deep Research workspace & history router."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from ..services.research_service import (
    cancel_research_run,
    get_research_run,
    list_research_runs,
    run_deep_research,
    start_deep_research,
)

router = APIRouter(prefix="/api/research", tags=["research"])


class ResearchStartRequest(BaseModel):
    query: str = Field(..., min_length=1)
    mode: str = "standard"
    model_choice: str = "2"
    max_iterations: int = 2
    thread_id: str = ""
    provider_id: str | None = None
    model_id: str | None = None
    allow_private_cloud: bool = False


@router.get("")
def api_list_research():
    return {"runs": list_research_runs()}


@router.get("/{run_id}")
def api_get_research(run_id: str):
    run = get_research_run(run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Research run not found")
    return run


@router.post("/start")
async def api_start_research(body: ResearchStartRequest):
    try:
        return start_deep_research(
            query=body.query,
            mode=body.mode,
            model_choice=body.model_choice,
            max_iterations=min(max(body.max_iterations, 1), 4),
            thread_id=body.thread_id,
            provider_id=body.provider_id,
            model_id=body.model_id,
            allow_private_cloud=body.allow_private_cloud,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/run")
async def api_run_research(body: ResearchStartRequest):
    return await run_deep_research(
        query=body.query,
        mode=body.mode,
        model_choice=body.model_choice,
        max_iterations=min(max(body.max_iterations, 1), 4),
        thread_id=body.thread_id,
        provider_id=body.provider_id,
        model_id=body.model_id,
        allow_private_cloud=body.allow_private_cloud,
    )


@router.post("/cancel/{run_id}")
def api_cancel_research(run_id: str):
    return {"cancelled": cancel_research_run(run_id), "run_id": run_id}
