"""Durable, bounded single-worker jobs with transactional claims and explicit retries."""

from __future__ import annotations
import asyncio
import json
import threading
import uuid
import os
import logging
import psutil
from typing import Callable
from ..core import db
from ..core.runtime import RunCancelled
from ..core.security import redact
from ..persistence.postgres import database_url, use_database

logger = logging.getLogger("Robin.Jobs")


def create_job(kind: str, payload: dict) -> dict:
    if kind not in {"books", "personal", "repo", "memory"}:
        raise ValueError("Unknown job kind.")
    serialized = json.dumps(payload)
    if len(serialized) > 50_000:
        raise ValueError("Job payload exceeds its bound.")
    identifier, now = str(uuid.uuid4()), db._utc_now()
    with db.get_conn() as connection:
        connection.execute(
            "INSERT INTO jobs(id,kind,target,status,created_at,updated_at) VALUES(?,?,?,'queued',?,?)",
            (identifier, kind, serialized, now, now),
        )
    return get_job(identifier)


def get_job(identifier: str) -> dict | None:
    with db.get_conn() as connection:
        row = connection.execute(
            "SELECT * FROM jobs WHERE id=?", (identifier,)
        ).fetchone()
    if not row:
        return None
    item = dict(row)
    item["result"] = json.loads(item.pop("result_json") or "{}")
    item.pop("target")
    return item


def list_jobs(limit: int = 50) -> list[dict]:
    with db.get_conn() as connection:
        rows = connection.execute(
            "SELECT id FROM jobs ORDER BY created_at DESC LIMIT ?",
            (min(max(limit, 1), 100),),
        ).fetchall()
    return [get_job(row["id"]) for row in rows]


def cancel_job(identifier: str) -> bool:
    with db.get_conn() as connection:
        result = connection.execute(
            "UPDATE jobs SET status=CASE WHEN status='queued' THEN 'cancelled' ELSE 'cancelling' END,updated_at=? WHERE id=? AND status IN ('queued','running')",
            (db._utc_now(), identifier),
        )
    return result.rowcount == 1


def retry_job(identifier: str) -> bool:
    with db.get_conn() as connection:
        result = connection.execute(
            "UPDATE jobs SET status='queued',progress=0,message='',updated_at=? WHERE id=? AND status IN ('failed','interrupted','cancelled')",
            (db._utc_now(), identifier),
        )
    return result.rowcount == 1


def _default_handler(kind: str, payload: dict, cancel: threading.Event):
    if kind not in {"books", "personal", "repo", "memory"}:
        raise ValueError("Unsupported legacy job kind; it was not executed.")
    from .ingestion_service import (
        ingest_github_repo,
        ingest_literature_files,
        ingest_personal_files,
    )

    if kind == "repo":
        return ingest_github_repo(payload["url"], cancel_event=cancel)
    if kind == "memory":
        from .memory_service import save_conversation_memory

        save_conversation_memory(payload["user"], payload["assistant"])
        return {}
    from ..core.config import BOOKS_DIR, PERSONAL_DATA_DIR
    from ..core.security import managed_path

    root = BOOKS_DIR if kind == "books" else PERSONAL_DATA_DIR
    files = []
    for name in payload["files"]:
        path = managed_path(root, name)
        files.append((path.name, path.read_bytes()))
    function = ingest_literature_files if kind == "books" else ingest_personal_files
    return function(files, cancel_event=cancel)


class JobRunner:
    def __init__(self, handler: Callable | None = None):
        self.handler = handler or _default_handler
        self.url = database_url()
        self.path = db.DB_PATH
        self.stop_event = threading.Event()
        self.thread: threading.Thread | None = None
        self.active_cancel: threading.Event | None = None
        self.active_id: str | None = None

    def start(self):
        if self.thread and self.thread.is_alive():
            return
        self.stop_event.clear()
        self.thread = threading.Thread(target=self._run, name="robin-jobs", daemon=True)
        self.thread.start()

    def stop(self):
        self.stop_event.set()
        if self.active_cancel:
            self.active_cancel.set()
        if self.thread:
            self.thread.join(timeout=5)

    def cancel(self, identifier: str) -> bool:
        changed = cancel_job(identifier)
        if self.active_id == identifier and self.active_cancel:
            self.active_cancel.set()
        return changed

    def _recover(self):
        with db.get_conn() as connection:
            rows = connection.execute(
                "SELECT id,target,status FROM jobs WHERE status IN ('running','cancelling')"
            ).fetchall()
            for row in rows:
                try:
                    lease = json.loads(row["target"]).get("_lease", {})
                except (ValueError, AttributeError):
                    lease = {}
                try:
                    alive = (
                        psutil.Process(lease["pid"]).create_time() == lease["created"]
                    )
                except (psutil.Error, KeyError):
                    alive = False
                if not alive:
                    status = (
                        "cancelled" if row["status"] == "cancelling" else "interrupted"
                    )
                    connection.execute(
                        "UPDATE jobs SET status=?,message='Previous worker stopped; explicit retry required',updated_at=? WHERE id=?",
                        (status, db._utc_now(), row["id"]),
                    )

    def _run(self):
        scope = use_database(self.url) if self.url else db.use_sqlite(self.path)
        with scope:
            failed_id = None
            while not self.stop_event.is_set():
                try:
                    if failed_id:
                        with db.get_conn() as connection:
                            connection.execute(
                                "UPDATE jobs SET status='interrupted',message='Worker lost storage access; explicit retry required',updated_at=? WHERE id=? AND status IN ('running','cancelling')",
                                (db._utc_now(), failed_id),
                            )
                        failed_id = None
                        self.active_id = self.active_cancel = None
                    self._recover()
                    self._work()
                except Exception as exc:
                    failed_id = self.active_id
                    logger.error(
                        "Job worker paused after storage failure: %s", redact(exc)
                    )
                    self.stop_event.wait(1)

    def _work(self):
        while not self.stop_event.is_set():
            with db.get_conn() as connection:
                row = connection.execute(
                    "SELECT * FROM jobs WHERE status='queued' ORDER BY created_at,id LIMIT 1"
                ).fetchone()
                if row:
                    try:
                        payload = json.loads(row["target"])
                        if not isinstance(payload, dict):
                            raise ValueError()
                    except ValueError:
                        connection.execute(
                            "UPDATE jobs SET status='failed',message='Invalid legacy payload; no execution attempted',updated_at=? WHERE id=?",
                            (db._utc_now(), row["id"]),
                        )
                        continue
                    payload["_lease"] = {
                        "pid": os.getpid(),
                        "created": psutil.Process().create_time(),
                    }
                    claimed = (
                        connection.execute(
                            "UPDATE jobs SET status='running',target=?,message='Running',updated_at=? WHERE id=? AND status='queued'",
                            (json.dumps(payload), db._utc_now(), row["id"]),
                        ).rowcount
                        == 1
                    )
                else:
                    claimed = False
            if not row or not claimed:
                self.stop_event.wait(0.1)
                continue
            cancel = threading.Event()
            self.active_cancel = cancel
            self.active_id = row["id"]
            result = {}
            status = "completed"
            message = "Completed"
            try:
                result = (
                    self.handler(row["kind"], json.loads(row["target"]), cancel) or {}
                )
                serialized_result = json.dumps(result)
                if len(serialized_result) > 2_000_000:
                    raise ValueError("Job result exceeds its persistence bound.")
                if cancel.is_set():
                    raise RunCancelled()
            except RunCancelled:
                status = "interrupted" if self.stop_event.is_set() else "cancelled"
                message = status.capitalize()
            except Exception as exc:
                status = "failed"
                message = redact(exc)[:1000]
                result = {}
            with db.get_conn() as connection:
                current = connection.execute(
                    "SELECT status FROM jobs WHERE id=?", (row["id"],)
                ).fetchone()
                if current and current["status"] == "cancelling":
                    status = "cancelled"
                    message = "Cancelled"
                connection.execute(
                    "UPDATE jobs SET status=?,progress=?,message=?,result_json=?,updated_at=? WHERE id=?",
                    (
                        status,
                        100 if status == "completed" else 0,
                        message,
                        json.dumps(result),
                        db._utc_now(),
                        row["id"],
                    ),
                )
            self.active_cancel = None
            self.active_id = None


async def wait_for_job(identifier: str) -> dict:
    while True:
        job = await asyncio.to_thread(get_job, identifier)
        if not job:
            raise ValueError("Job not found.")
        if job["status"] == "completed":
            return job["result"]
        if job["status"] in {"failed", "cancelled", "interrupted"}:
            raise RuntimeError(job["message"])
        await asyncio.sleep(0.1)
