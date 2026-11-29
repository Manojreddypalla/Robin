"""Bounded async operations and byte-limited caches shared by application services."""

from __future__ import annotations

import asyncio
import threading
import time
from collections import OrderedDict
from contextlib import suppress
from typing import Any, AsyncIterator, Awaitable, TypeVar

T = TypeVar("T")


class RunCancelled(Exception):
    """An explicit application cancellation, distinct from an integration failure."""


async def await_cancellable(
    operation: Awaitable[T],
    cancel_event: asyncio.Event | None = None,
    timeout: float = 60,
) -> T:
    task = asyncio.ensure_future(operation)
    cancellation = asyncio.create_task(cancel_event.wait()) if cancel_event else None
    try:
        if cancel_event and cancel_event.is_set():
            raise RunCancelled()
        waiting = {task, cancellation} if cancellation else {task}
        done, _ = await asyncio.wait(
            waiting, timeout=timeout, return_when=asyncio.FIRST_COMPLETED
        )
        if cancellation and cancellation in done:
            raise RunCancelled()
        if task not in done:
            raise TimeoutError(f"Operation exceeded its {timeout:g} second limit.")
        return task.result()
    finally:
        for pending in (task, cancellation):
            if pending is not None and not pending.done():
                pending.cancel()
                with suppress(asyncio.CancelledError, Exception):
                    await pending


async def iterate_cancellable(
    stream: AsyncIterator[T],
    cancel_event: asyncio.Event | None = None,
    timeout: float = 60,
) -> AsyncIterator[T]:
    iterator = stream.__aiter__()
    try:
        while True:
            try:
                yield await await_cancellable(anext(iterator), cancel_event, timeout)
            except (StopAsyncIteration, RunCancelled):
                return
    finally:
        close = getattr(iterator, "aclose", None)
        if close:
            with suppress(asyncio.CancelledError, Exception):
                await close()


def message_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(
            block if isinstance(block, str) else str(block.get("text", ""))
            for block in content
            if isinstance(block, (str, dict))
        )
    return ""


class SizedCache:
    def __init__(
        self, max_bytes: int, max_entries: int = 256, ttl_seconds: float | None = None
    ):
        self.max_bytes, self.max_entries, self.ttl_seconds = (
            max_bytes,
            max_entries,
            ttl_seconds,
        )
        self._entries: OrderedDict[Any, tuple[Any, int, float]] = OrderedDict()
        self._bytes = 0
        self._lock = threading.RLock()

    def get(self, key: Any) -> Any:
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                return None
            value, size, created = entry
            if (
                self.ttl_seconds is not None
                and time.monotonic() - created >= self.ttl_seconds
            ):
                del self._entries[key]
                self._bytes -= size
                return None
            self._entries.move_to_end(key)
            return value

    def put(self, key: Any, value: Any, size: int) -> None:
        with self._lock:
            old = self._entries.pop(key, None)
            if old:
                self._bytes -= old[1]
            if size > self.max_bytes:
                return
            while self._entries and (
                self._bytes + size > self.max_bytes
                or len(self._entries) >= self.max_entries
            ):
                _, (_, removed, _) = self._entries.popitem(last=False)
                self._bytes -= removed
            self._entries[key] = value, size, time.monotonic()
            self._bytes += size

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()
            self._bytes = 0

    @property
    def size_bytes(self) -> int:
        with self._lock:
            return self._bytes
