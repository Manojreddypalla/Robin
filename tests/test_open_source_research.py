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

    def test_report_repair_prompt_preserves_numbered_sources_and_recovers(self):
        prompts = []

        async def fake_stream(messages, *args, **kwargs):
            prompts.append(messages[-1].content)
            if len(prompts) == 1:
                yield json.dumps({"reportMarkdown": "Summary citing [3]."})
            else:
                yield json.dumps({"reportMarkdown": "Summary citing [1] and [2]."})

        ports = research._ResearchPorts(
            run_id="repair-test",
            query="test",
            mode="deep",
            model_choice="1",
            provider_id=None,
            model_id="gemma4:e4b",
            cancel=asyncio.Event(),
            depth=1,
            allow_private_cloud=False,
        )
        ports.sources = [
            {"url": "https://example.com/one", "inspection_status": "inspected"},
            {"url": "https://example.com/two", "inspection_status": "inspected"},
        ]
        with patch.object(research, "astream_chat_llm", fake_stream):
            result = asyncio.run(
                ports.model(
                    {
                        "system": "sys",
                        "prompt": "Write report",
                        "schema": {"properties": {"reportMarkdown": {"type": "string"}}},
                    }
                )
            )
        self.assertEqual(len(prompts), 2)
        self.assertIn("[1] https://example.com/one", prompts[1])
        self.assertIn("[2] https://example.com/two", prompts[1])
        self.assertIn("[3]", prompts[1])
        self.assertIn("[1](https://example.com/one)", result["reportMarkdown"])
        self.assertIn("[2](https://example.com/two)", result["reportMarkdown"])

    def test_out_of_range_citation_still_raises_when_unrepaired(self):
        async def bad_stream(*args, **kwargs):
            yield json.dumps({"reportMarkdown": "Unsupported [5]."})

        ports = research._ResearchPorts(
            run_id="bad-cite-test",
            query="test",
            mode="deep",
            model_choice="1",
            provider_id=None,
            model_id="gemma4:e4b",
            cancel=asyncio.Event(),
            depth=1,
            allow_private_cloud=False,
        )
        ports.sources = [
            {"url": "https://example.com/one", "inspection_status": "inspected"}
        ]
        with patch.object(research, "astream_chat_llm", bad_stream):
            with self.assertRaises(ValueError):
                asyncio.run(
                    ports.model(
                        {
                            "system": "sys",
                            "prompt": "Write report",
                            "schema": {
                                "properties": {"reportMarkdown": {"type": "string"}}
                            },
                        }
                    )
                )

    def test_code_brackets_in_report_not_treated_as_citations(self):
        async def code_stream(*args, **kwargs):
            yield json.dumps({"reportMarkdown": "Indexing `arr[0]` works [1]."})

        ports = research._ResearchPorts(
            run_id="code-bracket-test",
            query="test",
            mode="deep",
            model_choice="1",
            provider_id=None,
            model_id="gemma4:e4b",
            cancel=asyncio.Event(),
            depth=1,
            allow_private_cloud=False,
        )
        ports.sources = [
            {"url": "https://example.com/one", "inspection_status": "inspected"}
        ]
        with patch.object(research, "astream_chat_llm", code_stream):
            result = asyncio.run(
                ports.model(
                    {
                        "system": "sys",
                        "prompt": "Write report",
                        "schema": {"properties": {"reportMarkdown": {"type": "string"}}},
                    }
                )
            )
        self.assertIn("`arr[0]`", result["reportMarkdown"])
        self.assertIn("[1](https://example.com/one)", result["reportMarkdown"])

    def test_epub_ingestion_and_local_research_uses_full_passage(self):
        import io
        import uuid
        import zipfile
        from backend.app.services import ingestion_service, literature_engine

        filename = f"paper_{uuid.uuid4().hex[:8]}.epub"
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr(
                "mimetype",
                "application/epub+zip",
                compress_type=zipfile.ZIP_STORED,
            )
            zf.writestr(
                "META-INF/container.xml",
                "<?xml version='1.0'?><container version='1.0' xmlns='urn:oasis:names:tc:opendocument:xmlns:container'><rootfiles><rootfile full-path='OEBPS/content.opf' media-type='application/oebps-package+xml'/></rootfiles></container>",
            )
            zf.writestr(
                "OEBPS/content.opf",
                "<?xml version='1.0'?><package xmlns='http://www.idpf.org/2007/opf' version='2.0'><metadata xmlns:dc='http://purl.org/dc/elements/1.1/'><dc:title>Lattice Paper</dc:title><dc:creator>Ada</dc:creator></metadata><manifest><item id='c1' href='ch1.xhtml' media-type='application/xhtml+xml'/></manifest><spine><itemref idref='c1'/></spine></package>",
            )
            zf.writestr(
                "OEBPS/ch1.xhtml",
                "<html><body><h1>Quantum Lattice</h1><p>"
                + ("Quantum lattice gauge theory preserves local symmetry. " * 12)
                + "</p></body></html>",
            )

        with (
            patch.object(ingestion_service, "BOOKS_DIR", literature_engine.BOOKS_DIR),
            patch.object(ingestion_service, "get_book_vault", return_value=object()),
            patch.object(ingestion_service, "_index") as mock_index,
        ):
            ingested = ingestion_service.ingest_literature_files(
                [(filename, buf.getvalue())]
            )
        self.assertEqual(ingested["files_saved"], [filename])
        self.assertGreater(ingested["chunks_indexed"], 0)
        mock_index.assert_called_once()

        seen_contents = []

        async def structured(messages, **kwargs):
            if '"queries"' in messages[0].content:
                return json.dumps(
                    {
                        "queries": [
                            {
                                "query": "quantum lattice symmetry",
                                "researchGoal": "verify local epub content",
                            }
                        ]
                    }
                )
            seen_contents.append(messages[-1].content)
            return json.dumps(
                {
                    "learnings": ["Quantum lattice gauge theory preserves local symmetry."],
                    "followUpQuestions": [],
                }
            )

        async def final(*args, **kwargs):
            yield json.dumps(
                {"reportMarkdown": "Local EPUB finding [1]."}
            )

        with (
            patch.object(research, "invoke_utility_llm", structured),
            patch.object(research, "astream_chat_llm", final),
            patch.object(research, "query_code_archaeologist", return_value=("", [])),
            patch.object(literature_engine, "get_book_vault", side_effect=RuntimeError("offline")),
        ):
            result = asyncio.run(
                research.run_deep_research(
                    "quantum lattice",
                    mode="local",
                    model_choice="1",
                    max_iterations=1,
                )
            )
        self.assertEqual(result["status"], "completed", result)
        self.assertTrue(
            any("Quantum lattice gauge theory preserves local symmetry." in c for c in seen_contents)
        )
        self.assertTrue(
            any(s["url"].endswith(filename) for s in result["sources"])
        )
        self.assertIn("Local EPUB finding [1](", result["report_md"])

    def test_start_deep_research_returns_running_and_persists_progress(self):
        async def exercise():
            entered = asyncio.Event()
            release = asyncio.Event()

            async def slow_upstream(payload, request, event, cancel, **kwargs):
                await event({"type": "progress", "progress": {"currentDepth": 1, "totalDepth": 1, "currentQuery": "live query", "totalQueries": 1, "completedQueries": 0}})
                await event({"type": "learnings", "learnings": ["Intermediate live learning."]})
                entered.set()
                await release.wait()
                return {
                    "type": "result",
                    "learnings": ["Intermediate live learning."],
                    "visitedUrls": [],
                    "report": "",
                    "partial": True,
                }

            with patch.object(research, "run_upstream_research", slow_upstream):
                started = research.start_deep_research("live progress test", mode="standard", model_choice="1")
                self.assertEqual(started["status"], "running")
                await asyncio.wait_for(entered.wait(), 5)
                mid = research.get_research_run(started["id"])
                self.assertEqual(mid["status"], "running")
                self.assertEqual(mid["state"]["learnings"], ["Intermediate live learning."])
                release.set()
                for _ in range(50):
                    done = research.get_research_run(started["id"])
                    if done["status"] != "running":
                        break
                    await asyncio.sleep(0.05)
                self.assertNotEqual(done["status"], "running")

        asyncio.run(exercise())

    def test_curated_domains_prioritized_in_discovered_sources(self):
        self.assertGreaterEqual(len(research.CURATED_DOMAINS), 50)
        ranked = research._rank_discovered_sources(
            [
                {"url": "https://random-blog.example.com/post", "title": "Random"},
                {"url": "https://docs.python.org/3/library/functools.html", "title": "Python Docs"},
                {"url": "https://arxiv.org/abs/2401.00001", "title": "arXiv"},
            ]
        )
        self.assertEqual(
            [r["title"] for r in ranked[:2]],
            ["Python Docs", "arXiv"],
        )
