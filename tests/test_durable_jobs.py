import threading
import time
from tests.support import IsolatedRobinTestCase
from backend.app.core import db
from backend.app.core.runtime import RunCancelled
from backend.app.services.jobs import (
    JobRunner,
    create_job,
    get_job,
    cancel_job,
    retry_job,
)
from unittest.mock import patch
from fastapi.testclient import TestClient
from backend.app.main import app
from backend.app.routers import vault


class DurableJobTests(IsolatedRobinTestCase):
    def test_existing_upload_response_contract_uses_durable_job(self):
        def handler(kind, payload, cancel):
            self.assertEqual(
                (self.books_dir / payload["files"][0]).read_bytes(), b"uploaded content"
            )
            return {"files_saved": payload["files"], "chunks_indexed": 1}

        with (
            patch.object(vault, "BOOKS_DIR", self.books_dir),
            patch("backend.app.services.jobs._default_handler", handler),
            TestClient(app) as client,
        ):
            response = client.post(
                "/api/vault/ingest/books",
                files={"files": ("uploaded.txt", b"uploaded content", "text/plain")},
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["chunks_indexed"], 1)
        with db.get_conn() as connection:
            self.assertEqual(
                connection.execute("SELECT status FROM jobs").fetchone()["status"],
                "completed",
            )

    def wait_state(self, identifier, states, timeout=3):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            job = get_job(identifier)
            if job["status"] in states:
                return job
            time.sleep(0.02)
        self.fail(f"Job did not reach {states}: {get_job(identifier)}")

    def test_queued_job_survives_runner_recreation(self):
        job = create_job("memory", {"user": "hello", "assistant": "answer"})
        runner = JobRunner(lambda kind, payload, cancel: {"persisted": payload["user"]})
        runner.start()
        try:
            result = self.wait_state(job["id"], {"completed"})
        finally:
            runner.stop()
        self.assertEqual(result["result"], {"persisted": "hello"})
        self.assertEqual(get_job(job["id"])["progress"], 100)

    def test_cancel_running_job_and_explicit_retry(self):
        entered = threading.Event()

        def handler(kind, payload, cancel):
            entered.set()
            if cancel.wait(2):
                raise RunCancelled()
            return {"done": True}

        job = create_job("memory", {})
        runner = JobRunner(handler)
        runner.start()
        try:
            self.assertTrue(entered.wait(2))
            self.assertTrue(runner.cancel(job["id"]))
            self.wait_state(job["id"], {"cancelled"})
            runner.handler = lambda *args: {"retried": True}
            self.assertTrue(retry_job(job["id"]))
            self.assertTrue(
                self.wait_state(job["id"], {"completed"})["result"]["retried"]
            )
        finally:
            runner.stop()

    def test_dead_worker_job_is_interrupted_without_automatic_replay(self):
        job = create_job("memory", {})
        with db.get_conn() as connection:
            connection.execute(
                "UPDATE jobs SET status='running' WHERE id=?", (job["id"],)
            )
        calls = []
        runner = JobRunner(lambda *args: calls.append(True))
        runner.start()
        try:
            self.wait_state(job["id"], {"interrupted"})
        finally:
            runner.stop()
        self.assertEqual(calls, [])

    def test_cancel_queued_job_never_executes_it(self):
        job = create_job("memory", {})
        self.assertTrue(cancel_job(job["id"]))
        calls = []
        runner = JobRunner(lambda *args: calls.append(True))
        runner.start()
        try:
            self.assertEqual(get_job(job["id"])["status"], "cancelled")
        finally:
            runner.stop()
        self.assertEqual(calls, [])
