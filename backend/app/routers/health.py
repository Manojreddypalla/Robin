"""Health & integration availability router."""

from __future__ import annotations

import socket
from urllib.parse import urlparse

from fastapi import APIRouter

from ..core.config import get_settings
from ..services.llm_service import get_active_key_index, get_last_rotation_note
from ..services.memory_service import get_memory_status

router = APIRouter(prefix="/api/health", tags=["health"])


def _tcp_up(url_or_host: str, default_port: int) -> bool:
    try:
        parsed = urlparse(
            url_or_host if "://" in url_or_host else f"tcp://{url_or_host}"
        )
        host = parsed.hostname or "127.0.0.1"
        port = parsed.port or default_port
        with socket.create_connection((host, port), timeout=0.5):
            return True
    except Exception:
        return False


@router.get("")
def health_check():
    s = get_settings()
    qdrant_up = _tcp_up(s.qdrant_url, 6333)
    ollama_up = _tcp_up(s.ollama_base_url, 11434)
    mongo_up = _tcp_up(s.mongo_uri, 27017)
    neo4j_up = _tcp_up(s.neo4j_url, 7687)

    return {
        "status": "ok",
        "app_name": s.robin_name,
        "version": s.app_version,
        "services": {
            "gemini": {
                "configured": len(s.gemini_keys) > 0,
                "key_count": len(s.gemini_keys),
                "active_key_index": get_active_key_index() % max(len(s.gemini_keys), 1),
                "last_rotation": get_last_rotation_note(),
                "model": s.gemini_model,
            },
            "ollama": {
                "reachable": ollama_up,
                "url": s.ollama_base_url,
                "oracle_model": s.local_oracle_model,
            },
            "qdrant": {
                "reachable": qdrant_up,
                "url": s.qdrant_url,
            },
            "mongodb": {
                "reachable": mongo_up,
            },
            "neo4j": {
                "reachable": neo4j_up,
            },
            "newsapi": {
                "configured": bool(s.news_api_key),
                "rss_fallback": True,
            },
            "memory": get_memory_status(),
        },
    }
