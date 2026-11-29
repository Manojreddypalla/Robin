"""MCP Host/Client registry & capability discovery router."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from ..services.mcp_client_service import (
    approve_mcp_server,
    delete_mcp_server,
    ensure_default_reference_server,
    list_mcp_servers,
    probe_mcp_server,
    register_mcp_server,
)

router = APIRouter(prefix="/api/mcp", tags=["mcp"])


class McpServerCreate(BaseModel):
    name: str = Field(..., min_length=1)
    transport: str = "stdio"
    command_or_url: str = Field(..., min_length=1)
    args: list[str] = Field(default_factory=list)
    cwd: str = ""
    timeout_sec: int = 20


@router.get("/servers")
def api_list_mcp_servers():
    ensure_default_reference_server()
    return {"servers": list_mcp_servers()}


@router.post("/servers", status_code=201)
def api_register_mcp_server(body: McpServerCreate):
    try:
        return register_mcp_server(
            name=body.name,
            transport=body.transport,
            command_or_url=body.command_or_url,
            args=body.args,
            cwd=body.cwd,
            timeout_sec=body.timeout_sec,
            approved=False,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/servers/{server_id}/approve")
def api_approve_mcp_server(server_id: str, approved: bool = True):
    res = approve_mcp_server(server_id, approved=approved)
    if not res:
        raise HTTPException(status_code=404, detail="MCP server not found")
    return res


@router.post("/servers/{server_id}/test")
async def api_test_mcp_server(server_id: str):
    try:
        return await probe_mcp_server(server_id)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"MCP probe failed: {exc}") from exc


@router.delete("/servers/{server_id}")
def api_delete_mcp_server(server_id: str):
    if not delete_mcp_server(server_id):
        raise HTTPException(status_code=404, detail="MCP server not found")
    return {"deleted": True}
