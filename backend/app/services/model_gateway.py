"""Hardware-aware Model Gateway, capability registry, execution modes, and observability."""

from __future__ import annotations

import logging
import os
import subprocess
import time
from pathlib import Path
from typing import Any

import httpx
import psutil

from ..core.config import get_settings
from ..core.inference import local_inference
from ..core.runtime import SizedCache
from ..core.security import redact

logger = logging.getLogger("Robin.ModelGateway")

EXECUTION_MODES = {
    "strict_offline": "Local LLM + local files/Qdrant only (zero network calls).",
    "local_with_tools": "Local LLM + network search tools (private docs never sent to cloud LLMs).",
    "hybrid": "Local-first with explicit cloud fallback when permitted.",
    "cloud": "Gemini Cloud with multi-key rotation.",
    "external_agent": "Delegate coding/agent tasks to configured external CLI agent.",
}

_inventory_cache = SizedCache(512 * 1024, ttl_seconds=3)
_metrics: list[dict[str, Any]] = []


def record_inference_metric(
    provider: str, model: str, latency_ms: float, chars: int, ok: bool, error: str = ""
) -> None:
    _metrics.append(
        {
            "provider": provider,
            "model": model,
            "latency_ms": round(latency_ms, 1),
            "approx_tokens": max(1, chars // 4) if chars else 0,
            "ok": ok,
            "error": redact(error, get_settings().gemini_keys)[:200],
            "ts": time.time(),
        }
    )
    if len(_metrics) > 100:
        del _metrics[:-100]


def get_inference_metrics() -> list[dict[str, Any]]:
    return list(reversed(_metrics[-25:]))


def detect_hardware() -> dict[str, Any]:
    vm = psutil.virtual_memory()
    hw: dict[str, Any] = {
        "cpu_count": os.cpu_count() or 1,
        "ram_total_gb": round(vm.total / (1024**3), 2),
        "ram_available_gb": round(vm.available / (1024**3), 2),
        "gpu_name": None,
        "vram_total_mb": 0,
        "vram_free_mb": 0,
        "recommended_context_tokens": 4096,
    }
    try:
        out = subprocess.check_output(
            [
                "nvidia-smi",
                "--query-gpu=name,memory.total,memory.free",
                "--format=csv,noheader,nounits",
            ],
            text=True,
            timeout=3,
        ).strip()
        if out:
            parts = [p.strip() for p in out.splitlines()[0].split(",")]
            if len(parts) >= 3:
                hw["gpu_name"] = parts[0]
                hw["vram_total_mb"] = int(float(parts[1]))
                hw["vram_free_mb"] = int(float(parts[2]))
    except Exception:
        pass
    return hw


def infer_capabilities(provider: str, model_name: str) -> dict[str, Any]:
    lower = model_name.lower()
    is_embed = "embed" in lower or "nomic" in lower
    supports_tools = (
        provider in ("gemini", "openai_compat")
        or any(
            tag in lower
            for tag in ("qwen3", "qwen2.5", "llama3.1", "llama3.2", "mistral")
        )
    ) and not is_embed
    return {
        "provider": provider,
        "model": model_name,
        "embeddings": is_embed,
        "streaming": not is_embed,
        "tool_calling": supports_tools,
        "structured_output": supports_tools,
        "reasoning": any(
            tag in lower for tag in ("qwen3", "deepseek-r1", "gemini-2.5")
        ),
        "vision": any(tag in lower for tag in ("gemini", "vl", "vision")),
        "default_context_tokens": 32768 if provider == "gemini" else 4096,
    }


def list_ollama_models() -> dict[str, Any]:
    s = get_settings()
    cached = _inventory_cache.get(s.ollama_base_url)
    if cached is not None:
        return cached
    installed: list[dict[str, Any]] = []
    reachable = False
    try:
        resp = httpx.get(f"{s.ollama_base_url.rstrip('/')}/api/tags", timeout=1.5)
        if resp.status_code == 200:
            reachable = True
            for m in resp.json().get("models", []):
                name = m.get("name", "")
                if name:
                    caps = infer_capabilities("ollama", name)
                    caps["size_mb"] = round((m.get("size", 0) or 0) / (1024**2), 1)
                    caps["source"] = "ollama_api"
                    installed.append(caps)
    except Exception:
        pass

    # If daemon is offline, inspect local Ollama manifests on disk without launching GUI
    if not installed:
        manifests_dir = Path.home() / ".ollama" / "models" / "manifests"
        if manifests_dir.exists():
            for mf in manifests_dir.rglob("*"):
                if mf.is_file():
                    rel = mf.relative_to(manifests_dir).parts
                    if len(rel) >= 4:
                        name = f"{rel[-2]}:{rel[-1]}"
                        caps = infer_capabilities("ollama", name)
                        caps["source"] = "disk_manifest"
                        installed.append(caps)

    result = {"reachable": reachable, "url": s.ollama_base_url, "models": installed}
    _inventory_cache.put(s.ollama_base_url, result, len(str(result).encode("utf-8")))
    return result


def list_llamacpp_models() -> dict[str, Any]:
    url = os.getenv("LLAMA_CPP_URL", "http://127.0.0.1:8080").rstrip("/")
    models: list[dict[str, Any]] = []
    reachable = False
    try:
        resp = httpx.get(f"{url}/v1/models", timeout=1.2)
        if resp.status_code == 200:
            reachable = True
            for m in resp.json().get("data", []):
                mid = m.get("id", "")
                if mid:
                    models.append(infer_capabilities("openai_compat", mid))
    except Exception:
        pass
    return {"reachable": reachable, "url": url, "models": models}


def get_model_inventory() -> dict[str, Any]:
    s = get_settings()
    hw = detect_hardware()
    ollama = list_ollama_models()
    llamacpp = list_llamacpp_models()
    gemini_models = (
        [infer_capabilities("gemini", s.gemini_model)] if s.gemini_keys else []
    )

    generation_candidates = [m for m in ollama["models"] if not m["embeddings"]]
    return {
        "hardware": hw,
        "execution_modes": EXECUTION_MODES,
        "providers": {
            "ollama": ollama,
            "llamacpp": llamacpp,
            "gemini": {
                "configured": len(s.gemini_keys) > 0,
                "key_count": len(s.gemini_keys),
                "models": gemini_models,
            },
        },
        "recommended_local_candidates": [
            {
                "name": "gemma4:e4b",
                "vram_approx_gb": 5.0,
                "note": "Google Gemma 4 — strong reasoning & tool calling on 8GB VRAM",
            },
            {
                "name": "gemma3:4b",
                "vram_approx_gb": 3.3,
                "note": "Google Gemma 3 4B — fast compact local model",
            },
            {
                "name": "qwen3:4b",
                "vram_approx_gb": 3.2,
                "note": "Fast tool calling + reasoning on 8GB RTX 4060",
            },
            {
                "name": "qwen3:8b",
                "vram_approx_gb": 5.5,
                "note": "Higher quality 4-bit quantized fit for 8GB VRAM",
            },
            {"name": "llama3:latest", "vram_approx_gb": 4.7, "note": "Llama 3 8B Q4_0"},
        ],
        "local_generation_ready": ollama["reachable"]
        and len(generation_candidates) > 0
        or llamacpp["reachable"],
    }


def get_local_gpu_semaphore():
    return local_inference()


def invalidate_model_inventory() -> None:
    _inventory_cache.clear()
