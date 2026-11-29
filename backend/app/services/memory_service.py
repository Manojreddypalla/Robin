"""Memory service combining Mem0 (Qdrant+Ollama+Neo4j) with SQLite fallback."""

from __future__ import annotations

import logging
import time
import threading
from typing import Any

from ..core.config import get_settings
from ..core.db import (
    delete_local_memory,
    list_local_memories,
    save_local_memory,
    deleted_memory_hashes,
    memory_content_hash,
    get_conn,
)
from ..core.security import redact

logger = logging.getLogger("Robin.Memory")

_mem_client = None
_mem_init_error: str | None = None
_mem_retry_after = 0.0
_mem_lock = threading.RLock()


def _initialize_mem_client():
    global _mem_client, _mem_init_error, _mem_retry_after
    if _mem_client is not None:
        return _mem_client

    if _mem_init_error and time.monotonic() < _mem_retry_after:
        return None
    s = get_settings()
    try:
        from mem0 import Memory

        config = {
            "version": "v1.1",
            "vector_store": {
                "provider": "qdrant",
                "config": {
                    "url": s.qdrant_url,
                    "collection_name": s.mem_collection,
                    "embedding_model_dims": 768,
                },
            },
            "embedder": {
                "provider": "ollama",
                "config": {
                    "model": s.embed_model,
                    "ollama_base_url": s.ollama_base_url,
                },
            },
            "llm": {
                "provider": "ollama",
                "config": {
                    "model": s.memory_llm_model,
                    "ollama_base_url": s.ollama_base_url,
                    "temperature": 0,
                },
            },
            "graph_store": {
                "provider": "neo4j",
                "config": {
                    "url": s.neo4j_url,
                    "username": s.neo4j_username,
                    "password": s.neo4j_password,
                },
            },
        }
        _mem_client = Memory.from_config(config)
        _mem_init_error = None
        return _mem_client
    except Exception as exc:
        _mem_init_error = redact(exc, [s.neo4j_password, *s.gemini_keys])
        _mem_retry_after = time.monotonic() + 30
        logger.warning(
            "Mem0 unavailable (%s); using SQLite memory store.", _mem_init_error
        )
        _mem_client = None
        return None


def get_mem_client():
    with _mem_lock:
        return _initialize_mem_client()


def get_memory_status() -> dict[str, Any]:
    s = get_settings()
    from ..core.db import get_conn

    with get_conn() as connection:
        local_count = connection.execute(
            "SELECT COUNT(*) FROM memories WHERE user_id=?", (s.user_id,)
        ).fetchone()[0]
    return {
        "mem0_connected": _mem_client is not None,
        "mem0_error": _mem_init_error,
        "local_memory_count": local_count,
        "saves_disabled": s.disable_memory_saves,
    }


def search_memories(query: str, limit: int = 8) -> list[dict[str, Any]]:
    s = get_settings()
    results: list[dict[str, Any]] = []
    seen_text: set[str] = set()
    tombstones = deleted_memory_hashes(s.user_id)

    client = get_mem_client()
    if client:
        try:
            raw = client.search(query=query, user_id=s.user_id)
            items = raw.get("results", []) if isinstance(raw, dict) else (raw or [])
            for item in items:
                if isinstance(item, dict) and item.get("memory"):
                    txt = str(item["memory"]).strip()
                    if (
                        txt
                        and txt not in seen_text
                        and memory_content_hash(txt) not in tombstones
                    ):
                        seen_text.add(txt)
                        results.append(
                            {
                                "id": str(item.get("id", "")),
                                "content": txt,
                                "source": "mem0",
                                "synced_to_mem0": True,
                                "created_at": str(item.get("created_at", "")),
                            }
                        )
        except Exception as exc:
            logger.warning("Mem0 search failed: %s", exc)

    # Always include matching local SQLite memories
    for m in list_local_memories(s.user_id, query=query, limit=limit):
        if m["content"] not in seen_text:
            seen_text.add(m["content"])
            results.append(m)

    # If keyword query had no SQLite hit, return most recent local memories as context
    if not results and query.strip():
        for m in list_local_memories(s.user_id, query="", limit=min(5, limit)):
            results.append(m)

    return results[:limit]


def add_memory_entry(
    content: str,
    source: str = "manual",
    category: str = "episodic",
    project_scope: str = "global",
) -> dict[str, Any]:
    content = content.strip()
    if not content or len(content) > 20_000:
        raise ValueError("Memory must contain 1 to 20000 characters.")
    if redact(content) != content:
        raise ValueError("Credentials must not be stored as personal memories.")
    s = get_settings()
    saved = save_local_memory(
        s.user_id,
        content,
        source=source,
        category=category,
        project_scope=project_scope,
    )
    if saved.get("deduplicated"):
        return saved
    client = get_mem_client()
    if client:
        try:
            client.add(content, user_id=s.user_id)
            with get_conn() as conn:
                conn.execute(
                    "UPDATE memories SET synced_to_mem0=1 WHERE id=?", (saved["id"],)
                )
            saved["synced_to_mem0"] = True
        except Exception as exc:
            logger.warning(
                "Mem0 synchronization failed; local memory retained: %s", redact(exc)
            )
    return saved


def save_conversation_memory(user_input: str, ai_response: str) -> None:
    s = get_settings()
    if s.disable_memory_saves:
        return
    if not ai_response or any(
        err in ai_response for err in ("429", "RESOURCE_EXHAUSTED")
    ):
        return
    interaction = (
        f"User: {user_input.strip()[:500]} | Assistant: {ai_response.strip()[:800]}"
    )
    if redact(interaction) == interaction:
        add_memory_entry(interaction, source="conversation")


def list_all_memories(query: str = "", limit: int = 50) -> list[dict[str, Any]]:
    s = get_settings()
    return list_local_memories(s.user_id, query=query, limit=limit)


def remove_memory(memory_id: str) -> bool:
    return delete_local_memory(memory_id)


def queue_conversation_memory(user_input: str, ai_response: str) -> None:
    if get_settings().disable_memory_saves:
        return
    if redact(user_input + ai_response) != user_input + ai_response:
        return
    from .jobs import create_job

    create_job("memory", {"user": user_input[:500], "assistant": ai_response[:800]})
