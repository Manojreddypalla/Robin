"""Bounded process output, timeouts, and best-effort process-tree cleanup."""

from __future__ import annotations
import os
import signal
import subprocess
import threading
import time
from pathlib import Path
import psutil
from .runtime import RunCancelled
from .process_lifetime import WorkerLifetime


def _kill_tree(process: subprocess.Popen) -> None:
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/PID", str(process.pid), "/T", "/F"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW,
            timeout=5,
        )
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    if process.poll() is None:
        process.kill()


def run_process(
    argv: list[str],
    cwd: Path,
    timeout: float = 60,
    max_output_bytes: int = 128_000,
    cancel_event: threading.Event | None = None,
    owner_job: bool = False,
) -> dict:
    if timeout <= 0 or timeout > 300 or max_output_bytes <= 0:
        raise ValueError("Invalid execution bounds.")
    if cancel_event and cancel_event.is_set():
        raise RunCancelled()
    flags = (
        subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
        if os.name == "nt"
        else 0
    )
    started = time.monotonic()
    process = subprocess.Popen(
        argv,
        cwd=cwd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        stdin=subprocess.DEVNULL,
        creationflags=flags,
        start_new_session=os.name != "nt",
    )
    lifetime = None
    if owner_job:
        try:
            lifetime = WorkerLifetime(process.pid)
        except OSError:
            if process.poll() is None:
                _kill_tree(process)
                raise
    output_limit = threading.Event()
    buffers = [bytearray(), bytearray()]

    def read(pipe, buffer):
        try:
            while chunk := pipe.read(4096):
                available = max_output_bytes - len(buffer)
                buffer.extend(chunk[:available])
                if len(chunk) > available:
                    output_limit.set()
                    return
        finally:
            pipe.close()

    readers = [
        threading.Thread(target=read, args=(pipe, buffer), daemon=True)
        for pipe, buffer in zip((process.stdout, process.stderr), buffers)
    ]
    for reader in readers:
        reader.start()
    timed_out = cancelled = False
    descendants = {}
    try:
        try:
            parent = psutil.Process(process.pid)
        except psutil.NoSuchProcess:
            parent = None
        while process.poll() is None:
            try:
                for child in parent.children(recursive=True) if parent else []:
                    descendants[(child.pid, child.create_time())] = child
            except psutil.Error:
                pass
            timed_out = time.monotonic() - started >= timeout
            cancelled = bool(cancel_event and cancel_event.is_set())
            if timed_out or cancelled or output_limit.is_set():
                _kill_tree(process)
                break
            try:
                process.wait(timeout=0.05)
            except subprocess.TimeoutExpired:
                pass
        process.wait(timeout=5)
    finally:
        # Do not leave compiler/test subprocesses running after a bounded invocation.
        for (_, created), child in descendants.items():
            try:
                if child.is_running() and child.create_time() == created:
                    child.kill()
            except psutil.Error:
                pass
        if process.poll() is None:
            _kill_tree(process)
        for reader in readers:
            reader.join(timeout=2)
        if lifetime:
            lifetime.close()
    return {
        "exit_code": process.returncode,
        "stdout": buffers[0].decode("utf-8", errors="replace"),
        "stderr": buffers[1].decode("utf-8", errors="replace"),
        "timed_out": timed_out,
        "cancelled": cancelled,
        "truncated": output_limit.is_set(),
        "duration_sec": round(time.monotonic() - started, 3),
    }
