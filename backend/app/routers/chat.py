"""SSE chat streaming, cancellation, and tool confirmation router."""

from __future__ import annotations

import asyncio
import json

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from ..core.db import (
    add_message,
    get_confirmation,
    resolve_confirmation,
    claim_confirmation,
)
from ..models.schemas import ChatRequest, ConfirmationDecision
from ..services.mcp_service import execute_tool
from ..services.orchestrator import cancel_run, stream_chat_turn

router = APIRouter(prefix="/api/chat", tags=["chat"])


@router.post("/stream")
async def api_chat_stream(req: ChatRequest):
    async def event_generator():
        async for event in stream_chat_turn(
            thread_id=req.thread_id,
            user_message=req.message,
            model_choice=req.model_choice,
            provider_id=req.provider_id,
            model_id=req.model_id,
            agent_mode=req.agent_mode,
            source_only=req.source_only,
            temporary=req.temporary,
            book_id=req.book_id,
            repo_id=req.repo_id,
            repo_mode=req.repo_mode,
            file_context=req.file_context,
            folder_context=req.folder_context,
            attachments=[a.model_dump() for a in req.attachments],
        ):
            yield f"data: {json.dumps(event)}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/cancel/{run_id}")
def api_cancel_run(run_id: str):
    cancelled = cancel_run(run_id)
    return {"cancelled": cancelled, "run_id": run_id}


@router.post("/confirm")
async def api_confirm_tool(body: ConfirmationDecision):
    conf = get_confirmation(body.confirmation_id)
    if not conf:
        raise HTTPException(status_code=404, detail="Confirmation request not found")
    if conf["status"] != "pending":
        raise HTTPException(
            status_code=409, detail=f"Confirmation already {conf['status']}"
        )
    claimed = await asyncio.to_thread(
        claim_confirmation, body.confirmation_id, body.approved
    )
    if claimed is None:
        raise HTTPException(
            status_code=409, detail="Confirmation has already been handled"
        )

    if not body.approved:
        updated = resolve_confirmation(
            body.confirmation_id, "rejected", "User declined operation."
        )
        msg = add_message(
            conf["thread_id"],
            "assistant",
            f"Cancelled `{conf['tool_name']}` per user decision.",
        )
        return {"confirmation": updated, "message": msg}

    execution_id = None
    if conf["tool_name"] == "developer_run_command":
        from ..services.developer_service import begin_command

        execution_id = body.confirmation_id
        begin_command(execution_id)
    try:
        res = await asyncio.to_thread(
            execute_tool,
            conf["tool_name"],
            {**conf["args"], "_execution_id": execution_id}
            if execution_id
            else conf["args"],
            True,
        )
        output = res.get("output", "")
        verb = (
            "Cancelled"
            if conf["tool_name"] == "developer_run_command"
            and json.loads(output).get("cancelled")
            else "Executed"
        )
        updated = resolve_confirmation(body.confirmation_id, "approved", output)
        msg = add_message(
            conf["thread_id"],
            "assistant",
            f"{verb} `{conf['tool_name']}`:\n\n```\n{output}\n```",
            citations=res.get("citations", []),
        )
        return {"confirmation": updated, "message": msg}
    except Exception as exc:
        updated = resolve_confirmation(body.confirmation_id, "error", str(exc))
        msg = add_message(
            conf["thread_id"],
            "assistant",
            f"Tool `{conf['tool_name']}` failed: {exc}",
        )
        return {"confirmation": updated, "message": msg}
    finally:
        if execution_id:
            from ..services.developer_service import end_command

            end_command(execution_id)
