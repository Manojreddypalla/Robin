"""External CLI agents discovery & execution router."""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from ..services.external_agents_service import (
    detect_external_agents,
    run_external_agent,
)

router = APIRouter(prefix="/api/external-agents", tags=["external-agents"])


class ExternalAgentRunRequest(BaseModel):
    agent_id: str
    prompt: str = Field(..., min_length=1)
    workdir: str | None = None
    confirmed: bool = False


@router.get("")
def api_list_external_agents():
    return {"agents": detect_external_agents()}


@router.post("/run")
async def api_run_external_agent(body: ExternalAgentRunRequest):
    try:
        return await asyncio.to_thread(
            run_external_agent,
            body.agent_id,
            body.prompt,
            body.workdir,
            body.confirmed,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=500, detail=f"External agent failed: {exc}"
        ) from exc
