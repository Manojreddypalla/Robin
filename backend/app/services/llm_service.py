"""Lazy LLM service supporting Gemini key rotation and Local Ollama."""

from __future__ import annotations

import asyncio
import logging
import time
from typing import AsyncIterator

from langchain_core.messages import BaseMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_ollama import ChatOllama

from ..core.config import get_settings
from ..core.security import redact
from ..core.runtime import iterate_cancellable, message_text
from .model_gateway import (
    get_local_gpu_semaphore,
    list_ollama_models,
    record_inference_metric,
)

logger = logging.getLogger("Robin.LLM")

_gemini_clients: dict[tuple[int, str, float], ChatGoogleGenerativeAI] = {}
_current_key_index = 0
_last_rotation_note = ""


def get_active_key_index() -> int:
    return _current_key_index


def get_last_rotation_note() -> str:
    return _last_rotation_note


def reset_client_caches() -> None:
    global _gemini_clients, _current_key_index, _last_rotation_note
    _gemini_clients.clear()
    _current_key_index = 0
    _last_rotation_note = ""


def _get_gemini_client(
    index: int, temperature: float = 0.2, model: str | None = None
) -> ChatGoogleGenerativeAI:
    settings = get_settings()
    if not settings.gemini_keys:
        raise RuntimeError("No GEMINI_KEYS configured on backend.")
    idx = index % len(settings.gemini_keys)
    chosen_model = model or settings.gemini_model
    cache_key = (idx, chosen_model, temperature)
    if cache_key not in _gemini_clients:
        _gemini_clients[cache_key] = ChatGoogleGenerativeAI(
            model=chosen_model,
            google_api_key=settings.gemini_keys[idx],
            temperature=temperature,
            timeout=45,
            max_retries=1,
        )
    return _gemini_clients[cache_key]


def _get_ollama_client(
    model_name: str, temperature: float = 0.2, num_predict: int = 1024
) -> ChatOllama:
    settings = get_settings()
    return ChatOllama(
        model=model_name,
        temperature=temperature,
        num_predict=num_predict,
        base_url=settings.ollama_base_url,
    )


def _resolve_ollama_model(preferred: str) -> str:
    """Use preferred model if installed in Ollama, else fall back to first installed chat model."""
    try:
        oll = list_ollama_models()
        chat_models = [
            m["model"] for m in oll.get("models", []) if not m.get("embeddings")
        ]
        if chat_models:
            if preferred in chat_models:
                return preferred
            return chat_models[0]
    except Exception:
        pass
    return preferred


async def invoke_utility_llm(
    messages: list[BaseMessage],
    model_choice: str = "2",
    role: str = "router",
    model_override: str | None = None,
    provider_id: str | None = None,
) -> str:
    """Invoke lightweight LLM for routing, query rewriting, or planning.

    Uses Gemini when model_choice == '2' (so no large local LLM is required),
    or Ollama when model_choice == '1'.
    """
    global _current_key_index, _last_rotation_note
    if provider_id:
        from .provider_service import astream_provider_chat

        chunks = [
            chunk
            async for chunk in astream_provider_chat(
                provider_id, model_override or "", messages
            )
        ]
        return "".join(chunks).strip()
    settings = get_settings()

    if model_choice == "2":
        if not settings.gemini_keys:
            raise RuntimeError(
                "Gemini Cloud selected, but GEMINI_KEYS is empty. Configure a key or explicitly select Local Ollama."
            )
        last_err: Exception | None = None
        start_idx = _current_key_index
        for attempt in range(len(settings.gemini_keys)):
            idx = (start_idx + attempt) % len(settings.gemini_keys)
            try:
                client = _get_gemini_client(
                    idx,
                    temperature=0.0,
                    **({"model": model_override} if model_override else {}),
                )
                resp = await client.ainvoke(messages)
                _current_key_index = idx
                return message_text(resp.content).strip()
            except Exception as exc:
                last_err = RuntimeError(redact(exc, settings.gemini_keys))
                _current_key_index = (idx + 1) % len(settings.gemini_keys)
                _last_rotation_note = f"Rotated Gemini key #{idx + 1} -> #{_current_key_index + 1}: {redact(exc, settings.gemini_keys)}"
                logger.warning(_last_rotation_note)
        raise RuntimeError(
            f"All {len(settings.gemini_keys)} Gemini keys failed: {last_err}"
        )

    # Local Ollama path
    raw_model = model_override or (
        settings.router_model
        if role in ("router", "planner")
        else settings.rewrite_model
    )
    model_name = (
        raw_model
        if model_override
        else await asyncio.to_thread(_resolve_ollama_model, raw_model)
    )
    num_predict = 128 if role == "router" else 512
    client = _get_ollama_client(model_name, temperature=0.0, num_predict=num_predict)
    async with get_local_gpu_semaphore():
        resp = await asyncio.wait_for(client.ainvoke(messages), timeout=60)
    return message_text(resp.content).strip()


async def astream_chat_llm(
    messages: list[BaseMessage],
    model_choice: str = "2",
    cancel_event: asyncio.Event | None = None,
    model_override: str | None = None,
) -> AsyncIterator[str]:
    """Stream tokens from Gemini (with key rotation) or Ollama, honoring cancel_event."""
    global _current_key_index, _last_rotation_note
    settings = get_settings()

    if model_choice == "2":
        if not settings.gemini_keys:
            raise RuntimeError(
                "Gemini Cloud selected, but GEMINI_KEYS is empty. Add a key in Settings or switch to Local Ollama."
            )

        last_err: Exception | None = None
        start_idx = _current_key_index
        for attempt in range(len(settings.gemini_keys)):
            if cancel_event and cancel_event.is_set():
                return
            idx = (start_idx + attempt) % len(settings.gemini_keys)
            yielded_any = False
            try:
                client = _get_gemini_client(
                    idx,
                    temperature=0.2,
                    **({"model": model_override} if model_override else {}),
                )
                async for chunk in iterate_cancellable(
                    client.astream(messages), cancel_event
                ):
                    if cancel_event and cancel_event.is_set():
                        return
                    text = message_text(getattr(chunk, "content", ""))
                    if text:
                        yielded_any = True
                        yield text
                _current_key_index = idx
                return
            except Exception as exc:
                last_err = RuntimeError(redact(exc, settings.gemini_keys))
                if yielded_any:
                    # Mid-stream failure: surface partial + error rather than duplicating text
                    raise RuntimeError(
                        f"Gemini stream interrupted on key #{idx + 1}: {redact(exc, settings.gemini_keys)}"
                    ) from exc
                _current_key_index = (idx + 1) % len(settings.gemini_keys)
                _last_rotation_note = f"Rotated Gemini key #{idx + 1} -> #{_current_key_index + 1}: {redact(exc, settings.gemini_keys)}"
                logger.warning(_last_rotation_note)

        raise RuntimeError(
            f"All {len(settings.gemini_keys)} Gemini key(s) failed: {last_err}"
        )

    # Local Ollama (serialized by GPU semaphore to avoid VRAM contention)
    ollama_model = model_override or await asyncio.to_thread(
        _resolve_ollama_model, settings.local_oracle_model
    )
    client = _get_ollama_client(ollama_model, temperature=0.3, num_predict=1024)
    t0 = time.perf_counter()
    total_chars = 0
    try:
        async with get_local_gpu_semaphore():
            async for chunk in iterate_cancellable(
                client.astream(messages), cancel_event
            ):
                if cancel_event and cancel_event.is_set():
                    record_inference_metric(
                        "ollama",
                        ollama_model,
                        (time.perf_counter() - t0) * 1000,
                        total_chars,
                        True,
                        "cancelled",
                    )
                    return
                text = message_text(getattr(chunk, "content", ""))
                if text:
                    total_chars += len(text)
                    yield text
        record_inference_metric(
            "ollama", ollama_model, (time.perf_counter() - t0) * 1000, total_chars, True
        )
    except Exception as exc:
        record_inference_metric(
            "ollama",
            ollama_model,
            (time.perf_counter() - t0) * 1000,
            total_chars,
            False,
            str(exc),
        )
        raise RuntimeError(
            f"Local Ollama ({settings.local_oracle_model} at {settings.ollama_base_url}) failed: {redact(exc, settings.gemini_keys)}"
        ) from exc
