"""Approved repository commands can be cancelled through the application API."""

import concurrent.futures
import time

from fastapi.testclient import TestClient

from tests.support import IsolatedRobinTestCase
from backend.app.core.db import create_thread
from backend.app.main import app
from backend.app.services import developer_service
from backend.app.services.repo_engine import sync_repos_catalog


class RepositoryCommandTests(IsolatedRobinTestCase):
    def test_cancel_approved_command_and_reject_replayed_approval(self):
        repo = sync_repos_catalog()[0]
        thread = create_thread("Command cancellation fixture", "1")
        client = TestClient(app)
        self.addCleanup(client.close)
        proposal = client.post(
            "/api/developer/commands",
            json={
                "repo_id": repo["id"],
                "thread_id": thread["id"],
                "command": 'python -c "import time; time.sleep(20)"',
                "timeout_sec": 30,
            },
        )
        self.assertEqual(proposal.status_code, 200)
        confirmation_id = proposal.json()["id"]
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            pending = pool.submit(
                client.post,
                "/api/chat/confirm",
                json={"confirmation_id": confirmation_id, "approved": True},
            )
            cancelled = False
            for _ in range(100):
                cancelled = client.post(
                    f"/api/developer/commands/{confirmation_id}/cancel"
                ).json()["cancelled"]
                if cancelled:
                    break
                time.sleep(0.02)
            self.assertTrue(cancelled)
            result = pending.result(timeout=10)
        self.assertEqual(result.status_code, 200)
        self.assertIn('"cancelled": true', result.json()["message"]["content"])
        self.assertEqual(
            client.post(
                "/api/chat/confirm",
                json={"confirmation_id": confirmation_id, "approved": True},
            ).status_code,
            409,
        )
        self.assertFalse(developer_service.cancel_command(confirmation_id))
