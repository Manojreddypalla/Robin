"""Run pinned dzhng/deep-research code with bounded, local JSON-RPC ports."""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
from contextlib import suppress
from typing import Awaitable, Callable

import psutil

from ..core.config import ROOT_DIR
from ..core.runtime import RunCancelled, await_cancellable

ENGINE_NAME = "dzhng/deep-research"
ENGINE_COMMIT = "1f8f3e285bbc23e80b98a66a64effab9069f3ad4"
ENGINE_DIR = ROOT_DIR / "backend" / "research_engine"


async def run_upstream_research(
    request: dict,
    handle_request: Callable[[str, dict], Awaitable[object]],
    handle_event: Callable[[dict], Awaitable[None]],
    cancel: asyncio.Event,
    *,
    context_chars: int = 12000,
) -> dict:
    node = shutil.which("node")
    if not node or not (ENGINE_DIR / "node_modules" / "tsx").is_dir():
        raise RuntimeError(
            "Open-source research engine is unavailable. Install Node.js 22+ and run "
            "npm ci --ignore-scripts in backend/research_engine. No custom-loop fallback was used."
        )
    if cancel.is_set():
        raise RunCancelled()
    # Provider credentials stay in Python. Never forward NODE_OPTIONS or the
    # backend's API keys/database URLs into the research worker environment.
    environment = {
        key: value
        for key, value in os.environ.items()
        if key.upper()
        in {
            "PATH",
            "SYSTEMROOT",
            "WINDIR",
            "TEMP",
            "TMP",
            "HOME",
            "USERPROFILE",
            "APPDATA",
            "LOCALAPPDATA",
        }
    }
    environment.update(
        FIRECRAWL_CONCURRENCY="1", ROBIN_RESEARCH_CONTEXT_CHARS=str(context_chars)
    )
    process = await asyncio.create_subprocess_exec(
        node,
        "--max-old-space-size=192",
        "--import",
        "tsx",
        "src/worker.ts",
        cwd=ENGINE_DIR,
        env=environment,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        limit=512_000,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        start_new_session=os.name != "nt",
    )
    stderr = bytearray()

    async def drain_stderr():
        while chunk := await process.stderr.read(4096):
            stderr.extend(chunk[: max(0, 16000 - len(stderr))])

    draining = asyncio.create_task(drain_stderr())
    verified_engine = False
    try:
        process.stdin.write((json.dumps(request) + "\n").encode())
        await process.stdin.drain()
        async with asyncio.timeout(900):
            while True:
                line = await await_cancellable(process.stdout.readline(), cancel, 130)
                if not line:
                    raise RuntimeError(
                        "Open-source research worker exited without a result."
                    )
                if len(line) > 500_000:
                    raise ValueError("Research worker message exceeded its bound.")
                event = json.loads(line)
                kind = event.get("type")
                if kind == "engine":
                    if (
                        event.get("name") != ENGINE_NAME
                        or event.get("commit") != ENGINE_COMMIT
                    ):
                        raise ValueError("Unexpected research engine identity.")
                    verified_engine = True
                    await handle_event(event)
                elif not verified_engine:
                    raise ValueError(
                        "Research worker did not identify its pinned engine."
                    )
                elif kind == "request":
                    if event.get("method") not in {"model", "search"} or not isinstance(
                        event.get("params"), dict
                    ):
                        raise ValueError("Unknown research worker request.")
                    try:
                        value = await await_cancellable(
                            handle_request(event["method"], event["params"]), cancel, 120
                        )
                        response = {"id": event["id"], "result": value}
                    except RunCancelled:
                        raise
                    except Exception:
                        # Do not echo SDK bodies or source text into child logs.
                        response = {
                            "id": event["id"],
                            "error": "Robin adapter could not complete this operation; collected evidence was retained.",
                        }
                    process.stdin.write((json.dumps(response) + "\n").encode())
                    await process.stdin.drain()
                elif kind in {"progress", "learnings", "research_complete"}:
                    await handle_event(event)
                elif kind == "result":
                    return event
                elif kind == "error":
                    raise RuntimeError(
                        "Open-source research engine failed; inspect the retained run state."
                    )
                else:
                    raise ValueError("Unexpected research worker event.")
    finally:
        # The worker runs without a shell. Capture/kill descendants too, so
        # cancelling the host does not leave a TypeScript helper running.
        try:
            descendants = psutil.Process(process.pid).children(recursive=True)
        except psutil.Error:
            descendants = []
        for child in reversed(descendants):
            with suppress(psutil.Error):
                child.kill()
        if process.returncode is None:
            with suppress(ProcessLookupError):
                process.kill()
        with suppress(TimeoutError):
            await asyncio.wait_for(process.wait(), 5)
        with suppress(TimeoutError):
            await asyncio.wait_for(draining, 2)
        if not draining.done():
            draining.cancel()
        if process.stdin:
            process.stdin.close()
