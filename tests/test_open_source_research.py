"""Execute the real pinned upstream Node engine with isolated Robin ports."""

import asyncio
import json
from pathlib import Path
from unittest.mock import patch
import psutil

from tests.support import IsolatedRobinTestCase
from backend.app.core.runtime import RunCancelled
from backend.app.services import research_service as research
from backend.app.services.open_research_engine import (
    run_upstream_research,
    ENGINE_COMMIT,
    ENGINE_NAME,
)


class OpenSourceResearchTests(IsolatedRobinTestCase):
    def test_uninspected_snippets_do_not_generate_learnings(self):
        calls = []

        async def structured(messages, **kwargs):
            calls.append(messages[0].content)
            return json.dumps(
                {"queries": [{"query": "question", "researchGoal": "verify"}]}
            )

        with (
            patch.object(research, "invoke_utility_llm", structured),
            patch.object(
                research,
                "_search_wikipedia",
                return_value=[
                    {
                        "title": "Unavailable",
                        "url": "https://example.com/missing",
                        "snippet": "Unsupported claim",
                    }
                ],
            ),
            patch.object(research, "tool_web_search", return_value=("", [])),
            patch.object(
                research, "fetch_public_source", side_effect=ValueError("Unavailable")
            ),
        ):
            result = asyncio.run(research.run_deep_research("question"))
        self.assertEqual(result["status"], "partial")
        self.assertEqual(result["state"]["learnings"], [])
        self.assertEqual(len(calls), 1)
        self.assertEqual(result["sources"][0]["inspection_status"], "unavailable")

    def test_real_upstream_recurses_and_uses_inspected_sources(self):
        queries = []
        read_content = []

        async def structured(messages, **kwargs):
            if '"queries"' in messages[0].content:
                return json.dumps(
                    {
                        "queries": [
                            {
                                "query": f"query-{len(queries) + 1}",
                                "researchGoal": "verify evidence",
                            }
                        ]
                    }
                )
            read_content.append(messages[-1].content)
            return json.dumps(
                {
                    "learnings": [
                        f"Verified learning {len(queries)} from original content."
                    ],
                    "followUpQuestions": ["Investigate the next factual gap"],
                }
            )

        def discover(query):
            queries.append(query)
            return [
                {
                    "title": query,
                    "url": "https://example.com/" + query,
                    "snippet": "UNINSPECTED SNIPPET",
                }
            ]

        async def final(*args, **kwargs):
            yield json.dumps(
                {"reportMarkdown": "Verified findings from inspected evidence."}
            )

        with (
            patch.object(research, "invoke_utility_llm", structured),
            patch.object(research, "astream_chat_llm", final),
            patch.object(research, "_search_wikipedia", side_effect=discover),
            patch.object(research, "_search_arxiv", return_value=[]),
            patch.object(research, "tool_web_search", return_value=("", [])),
            patch.object(
                research,
                "fetch_public_source",
                return_value={
                    "content": "ACTUAL ORIGINAL PASSAGE",
                    "content_hash": "fixture-hash",
                    "inspection_status": "inspected",
                },
            ),
        ):
            result = asyncio.run(
                research.run_deep_research(
                    "Research a technical question", mode="deep", max_iterations=2
                )
            )
        self.assertEqual(result["status"], "completed", result)
        self.assertEqual(
            result["engine"], {"name": ENGINE_NAME, "commit": ENGINE_COMMIT}
        )
        self.assertEqual(len(queries), 2)
        self.assertEqual(result["state"]["search_count"], 2)
        self.assertTrue(
            all("ACTUAL ORIGINAL PASSAGE" in content for content in read_content)
        )
        self.assertTrue(
            all("UNINSPECTED SNIPPET" not in content for content in read_content)
        )
        self.assertEqual(len(result["state"]["learnings"]), 2)
        self.assertIsInstance(result["plan"], list)

    def test_real_worker_cancellation_stops_child(self):
        async def exercise():
            cancel = asyncio.Event()
            entered = asyncio.Event()
            before = {p.pid for p in psutil.Process().children(recursive=True)}

            async def request(method, params):
                entered.set()
                await asyncio.sleep(30)

            async def event(value):
                pass

            task = asyncio.create_task(
                run_upstream_research(
                    {"query": "test", "breadth": 1, "depth": 1}, request, event, cancel
                )
            )
            await asyncio.wait_for(entered.wait(), 10)
            cancel.set()
            with self.assertRaises(RunCancelled):
                await asyncio.wait_for(task, 3)
            after = {p.pid for p in psutil.Process().children(recursive=True)}
            self.assertFalse(after - before)

        asyncio.run(exercise())

    def test_missing_worker_is_explicit_failure_without_custom_fallback(self):
        async def unused(*args):
            self.fail("No fallback operation should execute.")

        with patch(
            "backend.app.services.open_research_engine.shutil.which", return_value=None
        ):
            with self.assertRaisesRegex(RuntimeError, "No custom-loop fallback"):
                asyncio.run(
                    run_upstream_research(
                        {"query": "test", "breadth": 1, "depth": 1},
                        unused,
                        unused,
                        asyncio.Event(),
                    )
                )

    def test_cloud_combined_requires_explicit_private_source_authorization(self):
        result = asyncio.run(
            research.run_deep_research(
                "private project research", mode="combined", model_choice="2"
            )
        )
        self.assertEqual(result["status"], "failed")
        self.assertIn("allow_private_cloud", result["report_md"])

    def test_bare_fabricated_citation_is_rejected(self):
        with self.assertRaises(ValueError):
            research._validated_report("Sources: https://fabricated.example/paper", [])

    def test_upstream_source_and_license_are_recorded(self):
        root = (
            Path(__file__).resolve().parents[1] / "backend/research_engine/vendor/dzhng"
        )
        manifest = json.loads((root / "UPSTREAM.json").read_text())
        self.assertEqual(manifest["commit"], ENGINE_COMMIT)
        self.assertIn("Copyright (c) 2025 David Zhang", (root / "LICENSE").read_text())
        source = (root / "deep-research.ts").read_text()
        self.assertIn("export async function deepResearch", source)
        self.assertIn("return deepResearch({", source)
