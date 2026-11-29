"""Regression checks at provider, execution and caching boundaries."""

import asyncio
import threading
from types import SimpleNamespace
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from backend.app.core import db
from backend.app.core.processes import run_process
from backend.app.core.runtime import RunCancelled
from backend.app.main import app
from backend.app.routers import providers
from backend.app.services import (
    developer_service,
    provider_service,
    rag_service,
    repo_engine,
)
from backend.app.services.jobs import JobRunner, create_job
from tests.support import IsolatedRobinTestCase


class ServiceBoundaryTests(IsolatedRobinTestCase):
    def test_deleted_provider_registry_does_not_reseed(self):
        for provider in provider_service.list_providers():
            provider_service.delete_provider(provider["id"])
        self.assertEqual(provider_service.list_providers(), [])

    def test_provider_update_rejects_invalid_endpoint_without_mutation(self):
        provider = provider_service.list_providers()[0]
        client = TestClient(app)
        for url in (
            "file:///private",
            "https://user:password@example.com",
            "http://localhost?key=secret",
        ):
            with self.subTest(url=url):
                self.assertEqual(
                    client.put(
                        "/api/providers/" + provider["id"], json={"base_url": url}
                    ).status_code,
                    422,
                )
        self.assertEqual(
            provider_service.get_provider(provider["id"])["base_url"],
            provider["base_url"],
        )

    def test_gemini_discovery_uses_native_api_and_pagination(self):
        provider = provider_service.create_provider(
            {"name": "Gemini test", "provider_type": "gemini", "api_key": "fixture-key"}
        )
        requests = []

        def get(url, **kwargs):
            requests.append((url, kwargs))
            body = (
                {
                    "models": [
                        {
                            "name": "models/chat-one",
                            "supportedGenerationMethods": ["generateContent"],
                        },
                        {
                            "name": "models/embed-only",
                            "supportedGenerationMethods": ["embedContent"],
                        },
                    ],
                    "nextPageToken": "next",
                }
                if len(requests) == 1
                else {
                    "models": [
                        {
                            "name": "models/chat-two",
                            "supportedGenerationMethods": ["generateContent"],
                        }
                    ]
                }
            )
            return httpx.Response(200, json=body, request=httpx.Request("GET", url))

        with patch.object(provider_service.httpx, "get", side_effect=get):
            result = provider_service.discover_provider_models(provider["id"])
        self.assertEqual(result["models"], ["chat-one", "chat-two"])
        self.assertTrue(requests[0][0].endswith("/v1beta/models"))
        self.assertEqual(requests[1][1]["params"]["pageToken"], "next")
        self.assertEqual(requests[0][1]["headers"]["x-goog-api-key"], "fixture-key")

    def test_discovery_auth_error_does_not_report_static_models_as_success(self):
        provider = provider_service.create_provider(
            {
                "name": "Anthropic test",
                "provider_type": "anthropic",
                "api_key": "fixture-secret",
                "models": ["old-model"],
            }
        )
        with patch.object(
            provider_service.httpx,
            "get",
            side_effect=RuntimeError("invalid fixture-secret"),
        ):
            result = provider_service.discover_provider_models(provider["id"])
        self.assertFalse(result["ok"])
        self.assertNotIn("fixture-secret", result["error"])
        self.assertEqual(
            provider_service.get_provider(provider["id"])["last_status"], "error"
        )

    def test_connection_test_generates_with_selected_local_model_and_closes(self):
        provider = provider_service.list_providers()[0]
        closed = []
        models = []

        async def stream(identifier, model, messages):
            models.append(model)
            try:
                for _ in range(10):
                    yield "OK"
            finally:
                closed.append(True)

        with (
            patch.object(
                providers,
                "discover_provider_models",
                return_value={"ok": True, "models": ["explicit"]},
            ),
            patch.object(providers, "astream_provider_chat", stream),
        ):
            result = asyncio.run(
                providers.api_test_provider(provider["id"], model="explicit")
            )
        self.assertTrue(result["ok"])
        self.assertEqual(models, ["explicit"])
        self.assertEqual(closed, [True])

    def test_command_policy_is_rechecked_at_execution(self):
        repo = repo_engine.sync_repos_catalog()[0]
        with patch.object(developer_service, "run_process") as execute:
            with self.assertRaises(PermissionError):
                developer_service.run_project_command(
                    {"repo_id": repo["id"], "command": "shutdown /s"}
                )
        execute.assert_not_called()

    def test_pre_cancelled_process_has_no_side_effects(self):
        event = threading.Event()
        event.set()
        with patch("backend.app.core.processes.subprocess.Popen") as launch:
            with self.assertRaises(RunCancelled):
                run_process(["unused"], self.tmp_path, cancel_event=event)
        launch.assert_not_called()

    def test_repository_cache_uses_whole_query_and_detects_source_changes(self):
        path = self.repos_dir / "sample-repo" / "sample.py"
        calls = []

        def search(query, k):
            calls.append(query)
            return [
                SimpleNamespace(
                    page_content=path.read_text(), metadata={"source": str(path)}
                )
            ]

        rag_service.invalidate_search_cache()
        with (
            patch.object(rag_service, "REPOS_DIR", self.repos_dir),
            patch.object(
                rag_service,
                "get_repo_vault",
                return_value=SimpleNamespace(similarity_search=search),
            ),
        ):
            one, two = "x" * 100 + "one", "x" * 100 + "two"
            rag_service.search_repo_with_citations(one)
            rag_service.search_repo_with_citations(one)
            rag_service.search_repo_with_citations(two)
            path.write_text("changed source")
            result = rag_service.search_repo_with_citations(one)
        self.assertEqual(calls, [one, two, one])
        self.assertIn("changed source", result[0])

    def test_unserializable_job_result_is_failed_without_killing_worker(self):
        first = create_job("memory", {})
        second = create_job("memory", {})
        completed = threading.Event()
        calls = []

        def handler(*args):
            calls.append(True)
            if len(calls) == 1:
                return {"invalid": object()}
            completed.set()
            return {"valid": True}

        runner = JobRunner(handler)
        runner.start()
        try:
            self.assertTrue(completed.wait(3))
        finally:
            runner.stop()
        with db.get_conn() as connection:
            statuses = [
                row[0]
                for row in connection.execute(
                    "SELECT status FROM jobs WHERE id IN (?,?)",
                    (first["id"], second["id"]),
                )
            ]
        self.assertEqual(sorted(statuses), ["completed", "failed"])
