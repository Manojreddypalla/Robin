from __future__ import annotations
import asyncio
import json
from unittest.mock import AsyncMock, patch
from tests.support import IsolatedRobinTestCase
from backend.app.services import research_service as research
from backend.app.core.network import validate_public_url
from backend.app.main import app
from fastapi.testclient import TestClient


class ResearchTests(IsolatedRobinTestCase):
    def test_local_research_rejects_cloud_before_inference(self):
        with patch.object(
            research, "invoke_utility_llm", new_callable=AsyncMock
        ) as model:
            result = asyncio.run(
                research.run_deep_research(
                    "private research", mode="local", model_choice="2"
                )
            )
        self.assertEqual(result["status"], "failed")
        model.assert_not_called()

    def test_report_does_not_accept_fabricated_source_links(self):
        with self.assertRaises(ValueError):
            research._validated_report(
                "[invented](https://unknown.example/paper)",
                [
                    {
                        "url": "https://example.com/source",
                        "inspection_status": "inspected",
                    }
                ],
            )

    def test_original_content_is_inspected_and_persisted(self):
        source = {
            "type": "wikipedia",
            "title": "Source",
            "url": "https://example.com/source",
            "snippet": "search snippet",
        }
        extracted = {
            "content": "original inspected content",
            "inspection_status": "inspected",
            "content_hash": "hash",
        }

        async def stream(*args, **kwargs):
            yield json.dumps(
                {"reportMarkdown": "Verified [Source](https://example.com/source)"}
            )

        async def structured(messages, **kwargs):
            if '"queries"' in messages[0].content:
                return json.dumps(
                    {
                        "queries": [
                            {"query": "question", "researchGoal": "verify source"}
                        ]
                    }
                )
            return json.dumps(
                {
                    "learnings": ["Original source verified."],
                    "followUpQuestions": ["What remains?"],
                }
            )

        with (
            patch.object(
                research,
                "invoke_utility_llm",
                new=structured,
            ),
            patch.object(research, "_search_wikipedia", return_value=[source]),
            patch.object(research, "tool_web_search", return_value=("", [])),
            patch.object(research, "fetch_public_source", return_value=extracted),
            patch.object(research, "astream_chat_llm", stream),
        ):
            result = asyncio.run(
                research.run_deep_research("question", max_iterations=1)
            )
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["sources"][0]["content"], "original inspected content")
        self.assertEqual(
            research.get_research_run(result["id"])["sources"][0]["content_hash"],
            "hash",
        )

    def test_private_addresses_are_rejected(self):
        for url in (
            "http://127.0.0.1/path",
            "http://169.254.169.254/latest",
            "http://[::1]/path",
            "file:///private",
        ):
            with (
                self.subTest(url=url),
                self.assertRaises((PermissionError, ValueError)),
            ):
                validate_public_url(url)

    def test_foreign_browser_origin_and_host_are_rejected(self):
        with TestClient(app) as client:
            self.assertEqual(
                client.get(
                    "/api/threads", headers={"Origin": "https://hostile.example"}
                ).status_code,
                403,
            )
            self.assertEqual(
                client.get(
                    "/api/threads", headers={"Host": "hostile.example"}
                ).status_code,
                400,
            )
