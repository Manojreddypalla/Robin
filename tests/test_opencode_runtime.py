"""Real upstream agent execution with an isolated deterministic OpenAI fixture.

The fixture replaces model generation only. OpenCode performs actual reads,
edits, permission requests, CLI execution and session persistence.
"""

import asyncio
import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

from tests.support import IsolatedRobinTestCase
from backend.app.core.db import create_thread
from backend.app.services import opencode_runtime as runtime
from backend.app.services.repo_engine import sync_repos_catalog


class ModelFixture(BaseHTTPRequestHandler):
    calls = 0

    def log_message(self, *args):
        pass

    def do_POST(self):
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if request.get("tools"):
            index = self.server.calls
            self.server.calls += 1
            calls = getattr(
                self.server,
                "actions",
                [
                    ("read", {"filePath": "sample.py"}),
                    (
                        "edit",
                        {
                            "filePath": "sample.py",
                            "oldString": "return 'python'",
                            "newString": "return 'verified'",
                        },
                    ),
                    (
                        "bash",
                        {
                            "command": "git status --short",
                            "description": "Inspect isolated fixture changes",
                        },
                    ),
                ],
            )
            if index < len(calls):
                name, args = calls[index]
                delta = {
                    "role": "assistant",
                    "tool_calls": [
                        {
                            "index": 0,
                            "id": f"call_fixture_{index}",
                            "type": "function",
                            "function": {"name": name, "arguments": json.dumps(args)},
                        }
                    ],
                }
                finish = "tool_calls"
            else:
                delta = {
                    "role": "assistant",
                    "content": "Inspected and updated sample.py:L1-L2 in the snapshot. Git status completed.",
                }
                finish = "stop"
        else:
            delta, finish = {"role": "assistant", "content": "Fixture session"}, "stop"
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        for chunk in [
            {"choices": [{"index": 0, "delta": delta, "finish_reason": None}]},
            {"choices": [{"index": 0, "delta": {}, "finish_reason": finish}]},
        ]:
            chunk.update(
                id="chatcmpl-fixture",
                object="chat.completion.chunk",
                created=1,
                model="fixture-model",
            )
            self.wfile.write(("data: " + json.dumps(chunk) + "\n\n").encode())
        self.wfile.write(b"data: [DONE]\n\n")
        self.wfile.flush()


def available():
    try:
        return runtime.executable().is_file()
    except RuntimeError:
        return False


@unittest.skipUnless(available(), "Install pinned backend/code_engine dependencies")
class OpenCodeRuntimeTests(IsolatedRobinTestCase):
    def test_chat_api_persists_upstream_events_and_file_citations(self):
        from fastapi.testclient import TestClient
        from backend.app.main import app

        server = ThreadingHTTPServer(("127.0.0.1", 0), ModelFixture)
        server.calls = 0
        server.actions = [("read", {"filePath": "sample.py"})]
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        provider = {
            "npm": "@ai-sdk/openai-compatible",
            "options": {
                "baseURL": f"http://127.0.0.1:{server.server_port}/v1",
                "apiKey": "fixture",
            },
            "models": {
                "fixture": {
                    "name": "fixture",
                    "tool_call": True,
                    "limit": {"context": 8192, "output": 1024},
                }
            },
        }
        repo = sync_repos_catalog()[0]
        client = TestClient(app)
        self.addCleanup(client.close)
        thread = client.post(
            "/api/threads", json={"title": "API repo fixture", "model_choice": "1"}
        ).json()
        with (
            patch.object(runtime, "SESSION_ROOT", self.tmp_path / "sessions"),
            patch.object(
                runtime, "selected_model", return_value=("fixture", provider, True)
            ),
        ):
            response = client.post(
                "/api/chat/stream",
                json={
                    "thread_id": thread["id"],
                    "message": "Explain sample.py",
                    "model_choice": "1",
                    "model_id": "fixture",
                    "agent_mode": "repo_search",
                    "repo_id": repo["id"],
                    "repo_mode": "analyze",
                },
            )
        self.assertEqual(response.status_code, 200)
        self.assertIn("OpenCode: read", response.text)
        detail = client.get("/api/threads/" + thread["id"]).json()
        answer = detail["messages"][-1]
        self.assertEqual(answer["citations"][0]["source"], "sample.py:1-2")
        self.assertEqual(answer["citations"][0]["pages"], [])
        self.assertTrue(
            any(
                step["label"].startswith("OpenCode")
                for step in answer["pipeline_steps"]
            )
        )

    def test_cancel_pending_permission_cleans_worker(self):
        import psutil
        from backend.app.core.runtime import RunCancelled

        server = ThreadingHTTPServer(("127.0.0.1", 0), ModelFixture)
        server.calls = 0
        server.actions = [
            (
                "bash",
                {"command": "git status --short", "description": "Fixture inspection"},
            )
        ]
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        repo = sync_repos_catalog()[0]
        thread = create_thread("Cancel fixture", "1")
        provider = {
            "npm": "@ai-sdk/openai-compatible",
            "options": {
                "baseURL": f"http://127.0.0.1:{server.server_port}/v1",
                "apiKey": "fixture",
            },
            "models": {
                "fixture": {
                    "name": "fixture",
                    "tool_call": True,
                    "limit": {"context": 8192, "output": 1024},
                }
            },
        }
        captured = []

        async def collect():
            cancel = asyncio.Event()
            with self.assertRaises(RunCancelled):
                async for event in runtime.stream_opencode_agent(
                    thread["id"],
                    repo["id"],
                    "Inspect git status",
                    [],
                    "1",
                    None,
                    "fixture",
                    cancel,
                ):
                    if event["type"] == "confirmation_required":
                        captured.append(event["confirmation"]["id"])
                        cancel.set()

        with (
            patch.object(runtime, "SESSION_ROOT", self.tmp_path / "sessions"),
            patch.object(
                runtime, "selected_model", return_value=("fixture", provider, True)
            ),
        ):
            asyncio.run(collect())
        self.assertTrue(captured)
        self.assertFalse(runtime.respond_permission(captured[0], True))
        state = next((self.tmp_path / "sessions").glob("*/session.json"))
        data = json.loads(state.read_text())
        self.assertEqual(data["status"], "interrupted")
        self.assertFalse(psutil.pid_exists(data["worker_pid"]))
        self.assertFalse(runtime._active)

    def test_upstream_edit_cli_approval_and_resume_preserve_originals(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), ModelFixture)
        server.calls = 0
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        repo = sync_repos_catalog()[0]
        thread = create_thread("Upstream fixture", "1")
        provider = {
            "npm": "@ai-sdk/openai-compatible",
            "name": "Fixture model",
            "options": {
                "baseURL": f"http://127.0.0.1:{server.server_port}/v1",
                "apiKey": "fixture",
            },
            "models": {
                "fixture-model": {
                    "name": "fixture-model",
                    "tool_call": True,
                    "limit": {"context": 8192, "output": 1024},
                }
            },
        }

        async def collect(mode):
            events = []
            async for event in runtime.stream_opencode_agent(
                thread["id"],
                repo["id"],
                "Read sample.py, change python to verified, inspect git status, then explain.",
                [],
                "1",
                None,
                "fixture-model",
                asyncio.Event(),
                mode=mode,
            ):
                events.append(event)
                if (
                    event["type"] == "confirmation_required"
                    and event["confirmation"]["tool_name"] == "repo_runtime_permission"
                ):
                    self.assertTrue(
                        runtime.respond_permission(event["confirmation"]["id"], True)
                    )
                    self.assertFalse(
                        runtime.respond_permission(event["confirmation"]["id"], True)
                    )
            return events

        with (
            patch.object(runtime, "SESSION_ROOT", self.tmp_path / "sessions"),
            patch.object(
                runtime,
                "selected_model",
                return_value=("fixture-model", provider, True),
            ),
        ):
            events = asyncio.run(collect("code"))
            server.calls = 0
            server.actions = [("read", {"filePath": "sample.py"})]

            async def resume():
                await collect("analyze")
                state = next((self.tmp_path / "sessions").glob("*/session.json"))
                before = json.loads(state.read_text())["session_id"]
                second = await collect("analyze")
                after = json.loads(state.read_text())["session_id"]
                self.assertEqual(before, after)
                self.assertTrue(
                    any(e["type"] == "citations" and e["citations"] for e in second)
                )

            asyncio.run(resume())
        original = self.repos_dir / "sample-repo" / "sample.py"
        self.assertIn("return 'python'", original.read_text())
        edits = [
            e["confirmation"]
            for e in events
            if e["type"] == "confirmation_required"
            and e["confirmation"]["tool_name"] == "developer_write_file"
        ]
        self.assertEqual(len(edits), 1, events)
        self.assertIn("return 'verified'", edits[0]["args"]["content"])
        self.assertIn("diff", edits[0]["args"])
        self.assertTrue(
            any(
                e.get("label") == "OpenCode: bash" and e.get("status") == "done"
                for e in events
            ),
            events,
        )
        self.assertTrue(
            any(e["type"] == "citations" and e["citations"] for e in events)
        )
        self.assertFalse(runtime._permissions)
        self.assertFalse(runtime._active)


class RuntimeSelectionTests(unittest.TestCase):
    def test_ollama_capability_check_rejects_a_text_only_model(self):
        import httpx

        async def run():
            client = httpx.AsyncClient(
                transport=httpx.MockTransport(
                    lambda request: httpx.Response(
                        200, json={"capabilities": ["completion"]}
                    )
                )
            )
            with patch.object(runtime.httpx, "AsyncClient", return_value=client):
                with self.assertRaisesRegex(ValueError, "tool-calling"):
                    await runtime.check_ollama_model(
                        "selected",
                        {"options": {"baseURL": "http://fixture/api"}},
                        asyncio.Event(),
                    )

        asyncio.run(run())

    def test_ollama_context_is_capped_by_reported_model_capacity(self):
        import httpx

        async def run():
            provider = {
                "options": {"baseURL": "http://fixture/api", "contextTokens": 16384},
                "models": {"selected": {"limit": {"context": 16384}}},
            }

            def response(request):
                self.assertEqual(json.loads(request.content)["model"], "selected")
                return httpx.Response(
                    200,
                    json={
                        "capabilities": ["tools"],
                        "model_info": {"fixture.context_length": 8192},
                    },
                )

            client = httpx.AsyncClient(transport=httpx.MockTransport(response))
            with patch.object(runtime.httpx, "AsyncClient", return_value=client):
                await runtime.check_ollama_model("selected", provider, asyncio.Event())
            self.assertEqual(provider["options"]["contextTokens"], 8192)
            self.assertEqual(provider["models"]["selected"]["limit"]["context"], 8192)

        asyncio.run(run())

    def test_cloud_native_provider_keeps_the_explicit_endpoint(self):
        provider = {
            "enabled": True,
            "provider_type": "gemini",
            "base_url": "https://selected.example/v1beta",
            "_api_key": "fixture-key",
            "is_local": False,
            "default_model": "configured-model",
        }
        with patch.object(runtime, "get_provider", return_value=provider):
            model, config, local = runtime.selected_model("cloud-fixture", None, "1")
        self.assertFalse(local)
        self.assertEqual(model, "configured-model")
        self.assertEqual(config["options"]["baseURL"], provider["base_url"])

    def test_local_provider_retains_endpoint_and_selected_model(self):
        provider = {
            "enabled": True,
            "provider_type": "ollama",
            "base_url": "http://127.0.0.1:11434",
            "_api_key": "",
            "is_local": True,
            "default_model": "default",
        }
        with patch.object(runtime, "get_provider", return_value=provider):
            model, config, local = runtime.selected_model(
                "local-fixture", "selected", "2"
            )
        self.assertTrue(local)
        self.assertEqual(model, "selected")
        self.assertEqual(config["options"]["baseURL"], "http://127.0.0.1:11434/api")
        self.assertEqual(config["options"]["contextTokens"], 8192)
        self.assertTrue(config["npm"].endswith("ollama-provider.mjs"))

    def test_disabled_provider_never_falls_back(self):
        with patch.object(runtime, "get_provider", return_value={"enabled": False}):
            with self.assertRaises(ValueError):
                runtime.selected_model("disabled", None, "1")
