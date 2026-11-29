"""Universal Model Provider CRUD, discovery, connection test, and unified catalog router."""

from __future__ import annotations

import asyncio
from contextlib import aclosing

from fastapi import APIRouter, HTTPException
from langchain_core.messages import HumanMessage
from pydantic import BaseModel, Field

from ..services.provider_service import (
    PROVIDER_PRESETS,
    astream_provider_chat,
    create_provider,
    delete_provider,
    discover_provider_models,
    get_provider,
    get_unified_model_catalog,
    list_providers,
    update_provider,
)

router = APIRouter(prefix="/api/providers", tags=["providers"])


class ProviderCreate(BaseModel):
    name: str = Field(..., min_length=1)
    provider_type: str = Field(..., min_length=1)
    base_url: str = ""
    api_key: str = ""
    default_model: str = ""
    models: list[str] = Field(default_factory=list)
    enabled: bool = True
    is_local: bool | None = None


class ProviderUpdate(BaseModel):
    name: str | None = None
    base_url: str | None = None
    api_key: str | None = None
    default_model: str | None = None
    models: list[str] | None = None
    enabled: bool | None = None


@router.get("/presets")
def api_provider_presets():
    return {"presets": PROVIDER_PRESETS}


@router.get("")
def api_list_providers():
    return {"providers": list_providers()}


@router.get("/catalog")
def api_unified_catalog():
    return {"models": get_unified_model_catalog()}


@router.post("", status_code=201)
def api_create_provider(body: ProviderCreate):
    payload = body.model_dump(exclude_none=True)
    try:
        return create_provider(payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.put("/{provider_id}")
def api_update_provider(provider_id: str, body: ProviderUpdate):
    try:
        res = update_provider(provider_id, body.model_dump(exclude_none=True))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if not res:
        raise HTTPException(status_code=404, detail="Provider not found")
    return res


@router.delete("/{provider_id}")
def api_delete_provider(provider_id: str):
    if not delete_provider(provider_id):
        raise HTTPException(status_code=404, detail="Provider not found")
    return {"deleted": True}


@router.post("/{provider_id}/discover")
async def api_discover_provider(provider_id: str):
    try:
        return await asyncio.to_thread(discover_provider_models, provider_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/{provider_id}/test")
async def api_test_provider(provider_id: str, model: str = ""):
    p = get_provider(provider_id)
    if not p:
        raise HTTPException(status_code=404, detail="Provider not found")
    disc = await asyncio.to_thread(discover_provider_models, provider_id)
    if not disc.get("ok"):
        return {"ok": False, "error": disc.get("error", "Discovery failed")}
    try:
        chosen = (
            model or p["default_model"] or (disc["models"][0] if disc["models"] else "")
        )
        out = []
        async with (
            asyncio.timeout(30),
            aclosing(
                astream_provider_chat(
                    provider_id, chosen, [HumanMessage(content="Reply with OK")]
                )
            ) as stream,
        ):
            async for tok in stream:
                out.append(tok)
                if len(out) >= 5:
                    break
        if not "".join(out).strip():
            raise RuntimeError("Provider returned no text for the selected model.")
        return {
            "ok": True,
            "sample": "".join(out),
            "model": chosen,
            "models": disc["models"],
        }
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
