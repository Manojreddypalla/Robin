"""A process-wide local inference gate shared by async generation and sync embeddings."""

import asyncio
import threading
from contextlib import asynccontextmanager, contextmanager

_local = threading.BoundedSemaphore(1)


@asynccontextmanager
async def local_inference():
    async with asyncio.timeout(120):
        while not _local.acquire(blocking=False):
            await asyncio.sleep(0.01)
    try:
        yield
    finally:
        _local.release()


@contextmanager
def local_embedding():
    if not _local.acquire(timeout=120):
        raise TimeoutError("Local inference queue is busy.")
    try:
        yield
    finally:
        _local.release()
