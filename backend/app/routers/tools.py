"""MCP tools catalog and sandboxed execution router."""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, HTTPException

from ..models.schemas import ToolExecuteRequest
from ..services.mcp_service import TOOL_CATALOG, execute_tool

router = APIRouter(prefix="/api/tools", tags=["tools"])


@router.get("")
def api_list_tools():
    return {"tools": TOOL_CATALOG}


@router.post("/execute")
async def api_execute_tool(body: ToolExecuteRequest):
    try:
        return await asyncio.to_thread(
            execute_tool, body.tool, body.args, body.confirmed
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=500, detail=f"Tool execution failed: {exc}"
        ) from exc
