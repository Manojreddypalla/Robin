"""Models, hardware capabilities, Ollama pull/delete, and inference observability router."""

from __future__ import annotations

import json

import httpx
from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from ..core.config import get_settings
from ..services.model_gateway import (
    get_inference_metrics,
    get_model_inventory,
    list_ollama_models,
)
from ..services.model_gateway import invalidate_model_inventory
from ..services.provider_service import update_provider

router = APIRouter(prefix="/api/models", tags=["models"])


class OllamaPullRequest(BaseModel):
    model: str = Field(..., min_length=1)


@router.get("")
def api_models_inventory():
    return get_model_inventory()


@router.get("/metrics")
def api_models_metrics():
    return {"metrics": get_inference_metrics()}


@router.post("/ollama/pull")
async def api_ollama_pull(body: OllamaPullRequest):
    """Stream Ollama model pull progress when user explicitly requests a model download."""
    s = get_settings()
    model_name = body.model.strip()
    url = f"{s.ollama_base_url.rstrip('/')}/api/pull"

    async def event_stream():
        try:
            async with httpx.AsyncClient(timeout=None) as hc:
                async with hc.stream(
                    "POST", url, json={"name": model_name, "stream": True}
                ) as resp:
                    if resp.status_code >= 400:
                        txt = await resp.aread()
                        yield f"data: {json.dumps({'status': 'error', 'error': txt.decode('utf-8', 'ignore')})}\n\n"
                        return
                    async for line in resp.aiter_lines():
                        if line.strip():
                            yield f"data: {line}\n\n"
            # Sync newly pulled models into ollama-local provider
            invalidate_model_inventory()
            oll = list_ollama_models()
            names = [m["model"] for m in oll.get("models", [])]
            if names:
                update_provider("ollama-local", {"models": names, "enabled": True})
            yield f"data: {json.dumps({'status': 'done', 'models': names})}\n\n"
        except Exception as exc:
            yield f"data: {json.dumps({'status': 'error', 'error': f'Ollama unreachable at {s.ollama_base_url}: {exc}'})}\n\n"

    return StreamingResponse(event_stream(), media_type="text/event-stream")


@router.delete("/ollama/{model_name:path}")
async def api_ollama_delete(model_name: str):
    s = get_settings()
    try:
        async with httpx.AsyncClient(timeout=10) as hc:
            r = await hc.request(
                "DELETE",
                f"{s.ollama_base_url.rstrip('/')}/api/delete",
                json={"name": model_name},
            )
            if r.status_code >= 400:
                raise HTTPException(status_code=r.status_code, detail=r.text)
        invalidate_model_inventory()
        oll = list_ollama_models()
        names = [m["model"] for m in oll.get("models", [])]
        update_provider("ollama-local", {"models": names})
        return {"deleted": True, "models": names}
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=503, detail=f"Ollama unreachable: {exc}"
        ) from exc
