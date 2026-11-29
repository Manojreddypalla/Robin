"""Settings & masked credential management router."""

from __future__ import annotations

from fastapi import APIRouter

from ..core.config import get_settings, update_env_settings
from ..models.schemas import SettingsUpdate
from ..services.llm_service import get_active_key_index, reset_client_caches
from ..services.rag_service import reset_rag_clients

router = APIRouter(prefix="/api/settings", tags=["settings"])


@router.get("")
def api_get_settings():
    s = get_settings()
    return s.to_masked_dict(active_key_index=get_active_key_index())


@router.put("")
def api_update_settings(body: SettingsUpdate):
    updates = body.model_dump(exclude_none=True)
    updated = update_env_settings(updates)
    reset_client_caches()
    reset_rag_clients()
    return updated.to_masked_dict(active_key_index=get_active_key_index())
