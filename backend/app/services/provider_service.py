"""Universal Model Provider registry, discovery, testing, and streaming adapters."""

from __future__ import annotations

import asyncio
import json
import time
import uuid
import threading
from datetime import datetime, timezone
from typing import Any, AsyncIterator

import httpx
from langchain_core.messages import BaseMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_ollama import ChatOllama

from ..core.config import get_settings
from ..core.runtime import iterate_cancellable, message_text
from ..core.security import redact
from urllib.parse import urlparse
from ..core.db import get_conn
from ..core.secrets import mask_secret, protect_secret, unprotect_secret
from .model_gateway import (
    get_local_gpu_semaphore,
    infer_capabilities,
    record_inference_metric,
)

PROVIDER_PRESETS: dict[str, dict[str, Any]] = {
    "ollama": {
        "label": "Ollama (Local)",
        "base_url": "http://127.0.0.1:11434",
        "is_local": True,
        "requires_key": False,
    },
    "llamacpp": {
        "label": "llama.cpp Server (Local)",
        "base_url": "http://127.0.0.1:8080/v1",
        "is_local": True,
        "requires_key": False,
    },
    "lmstudio": {
        "label": "LM Studio (Local)",
        "base_url": "http://127.0.0.1:1234/v1",
        "is_local": True,
        "requires_key": False,
    },
    "vllm": {
        "label": "vLLM (Local)",
        "base_url": "http://127.0.0.1:8001/v1",
        "is_local": True,
        "requires_key": False,
    },
    "gemini": {
        "label": "Google Gemini",
        "base_url": "https://generativelanguage.googleapis.com",
        "is_local": False,
        "requires_key": True,
    },
    "openai": {
        "label": "OpenAI",
        "base_url": "https://api.openai.com/v1",
        "is_local": False,
        "requires_key": True,
    },
    "anthropic": {
        "label": "Anthropic Claude",
        "base_url": "https://api.anthropic.com/v1",
        "is_local": False,
        "requires_key": True,
    },
    "nvidia_nim": {
        "label": "NVIDIA NIM / API Catalog",
        "base_url": "https://integrate.api.nvidia.com/v1",
        "is_local": False,
        "requires_key": True,
    },
    "openrouter": {
        "label": "OpenRouter",
        "base_url": "https://openrouter.ai/api/v1",
        "is_local": False,
        "requires_key": True,
    },
    "deepseek": {
        "label": "DeepSeek",
        "base_url": "https://api.deepseek.com/v1",
        "is_local": False,
        "requires_key": True,
    },
    "groq": {
        "label": "Groq",
        "base_url": "https://api.groq.com/openai/v1",
        "is_local": False,
        "requires_key": True,
    },
    "cerebras": {
        "label": "Cerebras",
        "base_url": "https://api.cerebras.ai/v1",
        "is_local": False,
        "requires_key": True,
    },
    "together": {
        "label": "Together AI",
        "base_url": "https://api.together.xyz/v1",
        "is_local": False,
        "requires_key": True,
    },
    "fireworks": {
        "label": "Fireworks AI",
        "base_url": "https://api.fireworks.ai/inference/v1",
        "is_local": False,
        "requires_key": True,
    },
    "mistral": {
        "label": "Mistral AI",
        "base_url": "https://api.mistral.ai/v1",
        "is_local": False,
        "requires_key": True,
    },
    "xai": {
        "label": "xAI (Grok)",
        "base_url": "https://api.x.ai/v1",
        "is_local": False,
        "requires_key": True,
    },
    "sambanova": {
        "label": "SambaNova",
        "base_url": "https://api.sambanova.ai/v1",
        "is_local": False,
        "requires_key": True,
    },
    "custom_openai": {
        "label": "Custom OpenAI-Compatible",
        "base_url": "",
        "is_local": False,
        "requires_key": False,
    },
}

_seed_lock = threading.Lock()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _row_to_provider(r: Any, include_secret: bool = False) -> dict[str, Any]:
    raw_key = unprotect_secret(r["api_key_enc"]) if r["api_key_enc"] else ""
    item = {
        "id": r["id"],
        "name": r["name"],
        "provider_type": r["provider_type"],
        "base_url": r["base_url"],
        "has_api_key": bool(raw_key),
        "api_key_masked": mask_secret(raw_key),
        "default_model": r["default_model"],
        "models": json.loads(r["models_json"] or "[]"),
        "enabled": bool(r["enabled"]),
        "is_local": bool(r["is_local"]),
        "last_status": r["last_status"],
        "last_error": r["last_error"],
        "created_at": r["created_at"],
        "updated_at": r["updated_at"],
    }
    if include_secret:
        item["_api_key"] = raw_key
    return item


def seed_default_providers() -> None:
    with _seed_lock:
        _seed_default_providers()


def _seed_default_providers() -> None:
    s = get_settings()
    with get_conn() as conn:
        if conn.execute(
            "SELECT id FROM audit_logs WHERE event_type='providers.initialized' LIMIT 1"
        ).fetchone():
            return
        count = conn.execute("SELECT COUNT(*) FROM providers").fetchone()[0]
        conn.execute(
            "INSERT INTO audit_logs(id,event_type,target,detail,created_at) VALUES(?,'providers.initialized','providers','{}',?)",
            (str(uuid.uuid4()), _now()),
        )
        if count > 0:
            return
        now = _now()
        defaults = [
            (
                "ollama-local",
                "Ollama (Local)",
                "ollama",
                s.ollama_base_url,
                "",
                s.local_oracle_model,
                json.dumps([s.local_oracle_model]),
                1,
                1,
            ),
            (
                "gemini-cloud",
                "Google Gemini",
                "gemini",
                "https://generativelanguage.googleapis.com",
                protect_secret(",".join(s.gemini_keys)) if s.gemini_keys else "",
                s.gemini_model,
                json.dumps([s.gemini_model, "gemini-2.5-pro", "gemini-2.0-flash"]),
                1 if s.gemini_keys else 0,
                0,
            ),
            (
                "llamacpp-local",
                "llama.cpp Server",
                "llamacpp",
                "http://127.0.0.1:8080/v1",
                "",
                "",
                "[]",
                0,
                1,
            ),
        ]
        for (
            pid,
            name,
            ptype,
            url,
            key_enc,
            dmodel,
            mjson,
            enabled,
            is_local,
        ) in defaults:
            conn.execute(
                """
                INSERT INTO providers (id, name, provider_type, base_url, api_key_enc, default_model, models_json, enabled, is_local, last_status, last_error, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'untested', '', ?, ?) ON CONFLICT(id) DO NOTHING
                """,
                (
                    pid,
                    name,
                    ptype,
                    url,
                    key_enc,
                    dmodel,
                    mjson,
                    enabled,
                    is_local,
                    now,
                    now,
                ),
            )


def list_providers() -> list[dict[str, Any]]:
    seed_default_providers()
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM providers ORDER BY is_local DESC, name ASC"
        ).fetchall()
    return [_row_to_provider(r, include_secret=False) for r in rows]


def get_provider(
    provider_id: str, include_secret: bool = False
) -> dict[str, Any] | None:
    seed_default_providers()
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM providers WHERE id = ?", (provider_id,)
        ).fetchone()
    return _row_to_provider(row, include_secret=include_secret) if row else None


def _validate_provider(name: str, base_url: str) -> None:
    parsed = urlparse(base_url)
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError(
            "Provider base URL must be HTTP(S), without credentials, query or fragment."
        )
    if not name.strip() or len(name) > 200 or len(base_url) > 2000:
        raise ValueError(
            "A provider needs a name of 1-200 characters and a URL shorter than 2000 characters."
        )


def create_provider(data: dict[str, Any]) -> dict[str, Any]:
    pid = str(uuid.uuid4())
    now = _now()
    ptype = data["provider_type"]
    preset = PROVIDER_PRESETS.get(ptype, {})
    base_url = (data.get("base_url") or preset.get("base_url", "")).strip()
    if ptype not in PROVIDER_PRESETS:
        raise ValueError("Unsupported provider type.")
    _validate_provider(str(data.get("name", "")), base_url)
    is_local = (
        bool(data["is_local"])
        if data.get("is_local") is not None
        else bool(preset.get("is_local", False))
    )
    api_key_enc = (
        protect_secret(data.get("api_key", "").strip()) if data.get("api_key") else ""
    )
    models = data.get("models") or (
        [data["default_model"]] if data.get("default_model") else []
    )

    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO providers (id, name, provider_type, base_url, api_key_enc, default_model, models_json, enabled, is_local, last_status, last_error, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'untested', '', ?, ?)
            """,
            (
                pid,
                data["name"].strip(),
                ptype,
                base_url,
                api_key_enc,
                (data.get("default_model") or "").strip(),
                json.dumps(models),
                int(data.get("enabled", True)),
                int(is_local),
                now,
                now,
            ),
        )
    return get_provider(pid)  # type: ignore[return-value]


def update_provider(provider_id: str, updates: dict[str, Any]) -> dict[str, Any] | None:
    existing = get_provider(provider_id, include_secret=True)
    if not existing:
        return None
    now = _now()
    name = updates.get("name", existing["name"])
    base_url = updates.get("base_url", existing["base_url"])
    name, base_url = name.strip(), base_url.strip()
    _validate_provider(name, base_url)
    default_model = updates.get("default_model", existing["default_model"])
    enabled = updates.get("enabled", existing["enabled"])
    models = updates.get("models", existing["models"])
    api_key_enc = (
        protect_secret(updates["api_key"].strip()) if "api_key" in updates else None
    )

    with get_conn() as conn:
        if api_key_enc is not None:
            conn.execute(
                """
                UPDATE providers SET name=?, base_url=?, api_key_enc=?, default_model=?, models_json=?, enabled=?, updated_at=?
                WHERE id=?
                """,
                (
                    name,
                    base_url,
                    api_key_enc,
                    default_model,
                    json.dumps(models),
                    int(enabled),
                    now,
                    provider_id,
                ),
            )
        else:
            conn.execute(
                """
                UPDATE providers SET name=?, base_url=?, default_model=?, models_json=?, enabled=?, updated_at=?
                WHERE id=?
                """,
                (
                    name,
                    base_url,
                    default_model,
                    json.dumps(models),
                    int(enabled),
                    now,
                    provider_id,
                ),
            )
    return get_provider(provider_id)


def delete_provider(provider_id: str) -> bool:
    with get_conn() as conn:
        cur = conn.execute("DELETE FROM providers WHERE id = ?", (provider_id,))
        return cur.rowcount > 0


def _set_provider_status(
    provider_id: str, status: str, error: str = "", models: list[str] | None = None
) -> None:
    now = _now()
    with get_conn() as conn:
        if models is not None:
            conn.execute(
                "UPDATE providers SET last_status=?, last_error=?, models_json=?, updated_at=? WHERE id=?",
                (status, error[:300], json.dumps(models), now, provider_id),
            )
        else:
            conn.execute(
                "UPDATE providers SET last_status=?, last_error=?, updated_at=? WHERE id=?",
                (status, error[:300], now, provider_id),
            )


def discover_provider_models(provider_id: str) -> dict[str, Any]:
    p = get_provider(provider_id, include_secret=True)
    if not p:
        raise ValueError("Provider not found")

    ptype = p["provider_type"]
    base_url = p["base_url"].rstrip("/")
    api_key = p.get("_api_key", "")
    keys = [key.strip() for key in api_key.split(",") if key.strip()]

    try:
        if ptype == "ollama":
            r = httpx.get(f"{base_url}/api/tags", timeout=3)
            r.raise_for_status()
            models = [m["name"] for m in r.json().get("models", []) if m.get("name")]
        elif ptype == "gemini":
            if not keys:
                raise ValueError("Gemini API key is missing.")
            endpoint = (
                base_url
                if base_url.endswith(("/v1beta", "/v1"))
                else base_url + "/v1beta"
            )
            models = []
            page_token = None
            for _ in range(4):
                response = httpx.get(
                    endpoint + "/models",
                    headers={"x-goog-api-key": keys[0]},
                    params={
                        "pageSize": 100,
                        **({"pageToken": page_token} if page_token else {}),
                    },
                    timeout=8,
                )
                response.raise_for_status()
                body = response.json()
                models.extend(
                    m["name"].removeprefix("models/")
                    for m in body.get("models", [])
                    if m.get("name")
                    and "generateContent" in m.get("supportedGenerationMethods", [])
                )
                page_token = body.get("nextPageToken")
                if not page_token:
                    break
        elif ptype == "anthropic":
            if not api_key:
                raise ValueError("Anthropic API key is missing.")
            response = httpx.get(
                base_url + "/models",
                headers={"x-api-key": api_key, "anthropic-version": "2023-06-01"},
                params={"limit": 100},
                timeout=8,
            )
            response.raise_for_status()
            models = [m["id"] for m in response.json().get("data", []) if m.get("id")]
        else:
            if not base_url:
                raise ValueError("Base URL is required for OpenAI-compatible discovery")
            headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
            r = httpx.get(f"{base_url}/models", headers=headers, timeout=6)
            r.raise_for_status()
            models = [m["id"] for m in r.json().get("data", []) if m.get("id")][:80]

        models = list(dict.fromkeys(models))[:400]
        if not models:
            raise ValueError("Provider returned no available generation models.")
        _set_provider_status(provider_id, "ok", "", models)
        return {"ok": True, "models": models}
    except Exception as exc:
        error = redact(exc, keys + [api_key])
        _set_provider_status(provider_id, "error", error)
        return {"ok": False, "error": error, "models": p["models"]}


def get_unified_model_catalog() -> list[dict[str, Any]]:
    from .model_gateway import list_ollama_models

    ollama_live = list_ollama_models()
    live_ollama_chat = [
        m["model"] for m in ollama_live.get("models", []) if not m.get("embeddings")
    ]

    catalog: list[dict[str, Any]] = []
    for p in list_providers():
        if not p["enabled"]:
            continue
        if (
            p["provider_type"] == "ollama"
            and p["base_url"].rstrip("/") == get_settings().ollama_base_url.rstrip("/")
            and live_ollama_chat
        ):
            models = live_ollama_chat
        else:
            models = p["models"] or ([p["default_model"]] if p["default_model"] else [])
        for m in models:
            caps = infer_capabilities(p["provider_type"], m)
            caps.update(
                {
                    "provider_id": p["id"],
                    "provider_name": p["name"],
                    "provider_type": p["provider_type"],
                    "is_local": p["is_local"],
                    "available": p["last_status"] != "error",
                }
            )
            catalog.append(caps)
    return catalog


def _to_openai_messages(messages: list[BaseMessage]) -> list[dict[str, str]]:
    out = []
    for m in messages:
        role = (
            "user"
            if m.type == "human"
            else ("system" if m.type == "system" else "assistant")
        )
        out.append({"role": role, "content": message_text(m.content)})
    return out


async def astream_provider_chat(
    provider_id: str,
    model: str,
    messages: list[BaseMessage],
    cancel_event: asyncio.Event | None = None,
) -> AsyncIterator[str]:
    p = get_provider(provider_id, include_secret=True)
    if not p:
        raise RuntimeError(f"Provider '{provider_id}' not found.")
    if not p["enabled"]:
        raise RuntimeError(
            f"Provider '{p['name']}' is disabled. Enable it in Settings or select another provider."
        )
    if cancel_event and cancel_event.is_set():
        return

    ptype = p["provider_type"]
    api_key = p.get("_api_key", "")
    base_url = p["base_url"].rstrip("/")
    chosen_model = model or p["default_model"]
    if not chosen_model:
        raise RuntimeError(f"No model selected for provider '{p['name']}'.")

    t0 = time.perf_counter()
    chars = 0

    if ptype in ("ollama", "gemini"):
        keys = (
            [key.strip() for key in api_key.split(",") if key.strip()]
            if ptype == "gemini"
            else [""]
        )
        if not keys:
            raise RuntimeError(f"API key is missing for {p['name']}.")
        last_error: Exception | None = None
        for key in keys:
            if cancel_event and cancel_event.is_set():
                return
            yielded_any = False
            try:
                if ptype == "ollama":
                    client = ChatOllama(
                        model=chosen_model,
                        base_url=base_url,
                        temperature=0.2,
                        num_predict=2048,
                    )
                else:
                    client = ChatGoogleGenerativeAI(
                        model=chosen_model,
                        google_api_key=key,
                        base_url=base_url,
                        temperature=0.2,
                        timeout=45,
                        max_retries=1,
                    )

                async def stream_native() -> AsyncIterator[str]:
                    async for chunk in iterate_cancellable(
                        client.astream(messages), cancel_event
                    ):
                        if cancel_event and cancel_event.is_set():
                            return
                        text = message_text(chunk.content)
                        if text:
                            yield text

                if ptype == "ollama":
                    async with get_local_gpu_semaphore():
                        async for text in stream_native():
                            yielded_any = True
                            chars += len(text)
                            yield text
                else:
                    async for text in stream_native():
                        yielded_any = True
                        chars += len(text)
                        yield text
                record_inference_metric(
                    ptype, chosen_model, (time.perf_counter() - t0) * 1000, chars, True
                )
                return
            except Exception as exc:
                last_error = RuntimeError(redact(exc, keys))
                if yielded_any or ptype == "ollama":
                    record_inference_metric(
                        ptype,
                        chosen_model,
                        (time.perf_counter() - t0) * 1000,
                        chars,
                        False,
                        redact(exc, [api_key]),
                    )
                    raise RuntimeError(
                        f"{p['name']} stream failed: {redact(exc, [api_key])}"
                    ) from exc
        record_inference_metric(
            ptype,
            chosen_model,
            (time.perf_counter() - t0) * 1000,
            chars,
            False,
            str(last_error),
        )
        raise RuntimeError(
            f"All {len(keys)} key(s) failed for {p['name']}: {last_error}"
        ) from last_error

    if ptype == "anthropic":
        if not api_key:
            raise RuntimeError("Anthropic API key is missing.")
        sys_parts = [str(m.content) for m in messages if m.type == "system"]
        chat_msgs = [m for m in _to_openai_messages(messages) if m["role"] != "system"]
        async with httpx.AsyncClient(timeout=45) as hc:
            async with hc.stream(
                "POST",
                f"{base_url}/messages",
                headers={
                    "x-api-key": api_key,
                    "anthropic-version": "2023-06-01",
                    "content-type": "application/json",
                },
                json={
                    "model": chosen_model,
                    "max_tokens": 2048,
                    "system": "\n\n".join(sys_parts),
                    "messages": chat_msgs,
                    "stream": True,
                },
            ) as resp:
                if resp.status_code >= 400:
                    body = await resp.aread()
                    raise RuntimeError(
                        f"Anthropic HTTP {resp.status_code}: {redact(body.decode('utf-8', 'ignore'), [api_key])[:200]}"
                    )
                async for line in iterate_cancellable(resp.aiter_lines(), cancel_event):
                    if cancel_event and cancel_event.is_set():
                        return
                    if line.startswith("data:"):
                        try:
                            ev = json.loads(line[5:].strip())
                            if ev.get("type") == "error":
                                raise RuntimeError(
                                    redact(
                                        ev.get("error", "Provider stream error"),
                                        [api_key],
                                    )
                                )
                            if ev.get("type") == "content_block_delta":
                                txt = ev.get("delta", {}).get("text", "")
                                if txt:
                                    chars += len(txt)
                                    yield txt
                        except (json.JSONDecodeError, KeyError, TypeError):
                            continue
        record_inference_metric(
            ptype, chosen_model, (time.perf_counter() - t0) * 1000, chars, True
        )
        return

    # OpenAI-compatible (OpenAI, NVIDIA NIM, OpenRouter, DeepSeek, Groq, Cerebras, Together, Fireworks, Mistral, xAI, llama.cpp, LM Studio, vLLM)
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    elif PROVIDER_PRESETS.get(ptype, {}).get("requires_key", False):
        raise RuntimeError(f"API key is missing for {p['name']}.")

    async with httpx.AsyncClient(timeout=60) as hc:
        async with hc.stream(
            "POST",
            f"{base_url}/chat/completions",
            headers=headers,
            json={
                "model": chosen_model,
                "messages": _to_openai_messages(messages),
                "stream": True,
            },
        ) as resp:
            if resp.status_code >= 400:
                body = await resp.aread()
                raise RuntimeError(
                    f"{p['name']} HTTP {resp.status_code}: {redact(body.decode('utf-8', 'ignore'), [api_key])[:250]}"
                )
            async for line in iterate_cancellable(resp.aiter_lines(), cancel_event):
                if cancel_event and cancel_event.is_set():
                    return
                if not line.startswith("data:"):
                    continue
                data_str = line[5:].strip()
                if data_str == "[DONE]":
                    break
                try:
                    chunk = json.loads(data_str)
                    if chunk.get("error"):
                        raise RuntimeError(redact(chunk["error"], [api_key]))
                    delta = chunk["choices"][0]["delta"].get("content") or ""
                    if delta:
                        chars += len(delta)
                        yield delta
                except (json.JSONDecodeError, KeyError, TypeError, IndexError):
                    continue
    record_inference_metric(
        ptype, chosen_model, (time.perf_counter() - t0) * 1000, chars, True
    )
