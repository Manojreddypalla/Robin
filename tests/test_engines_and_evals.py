"""Unit, engine, security, and live local integration tests for Robin 3.0."""

from __future__ import annotations

import asyncio
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from langchain_core.messages import AIMessage, HumanMessage

from tests.support import IsolatedRobinTestCase
from backend.app.services.context_engine import ContextBudget, build_budgeted_messages
from backend.app.services.external_agents_service import (
    detect_external_agents,
    run_external_agent,
)
from backend.app.services.literature_engine import (
    lexical_search_books,
    read_book_pages,
    render_book_page_png,
    sync_books_catalog,
)
from backend.app.services.mcp_client_service import (
    ensure_default_reference_server,
    list_mcp_servers,
    probe_mcp_server,
    register_mcp_server,
    approve_mcp_server,
)
from backend.app.services.model_gateway import detect_hardware, get_model_inventory
from backend.app.services.repo_engine import (
    extract_python_symbols,
    read_repo_file_lines,
    search_repo_identifiers,
    sync_repos_catalog,
)


class TestRobinEnginesAndEvals(IsolatedRobinTestCase):
    def test_context_engine_respects_token_budget(self):
        history = [
            HumanMessage(content="x " * 400),
            AIMessage(content="y " * 400),
            HumanMessage(content="recent question"),
        ]
        msgs, stats = build_budgeted_messages(
            system_prompt="You are Robin.",
            user_query="Explain page 5",
            history=history,
            evidence_blocks=["[Book p.5] " + ("evidence " * 200)],
            budget=ContextBudget(
                total_tokens=4096, history_tokens=100, evidence_tokens=150
            ),
        )
        self.assertGreaterEqual(len(msgs), 2)
        self.assertLessEqual(stats["history_tokens"], 100)

    def test_hardware_and_model_inventory(self):
        hw = detect_hardware()
        self.assertGreater(hw["ram_total_gb"], 0)
        inv = get_model_inventory()
        self.assertIn("execution_modes", inv)
        self.assertIn("strict_offline", inv["execution_modes"])

    def test_books_catalog_direct_pages_and_render(self):
        books = sync_books_catalog()
        if not self.books_dir.exists() or not books:
            self.skipTest("No books present in books/ directory")
        pdf_book = next(
            (b for b in books if b["filename"].lower().endswith(".pdf")), None
        )
        if not pdf_book:
            self.skipTest("No PDF book present in books/")
        pages = read_book_pages(pdf_book["id"], 1, 1)
        self.assertEqual(pages["pages"][0]["page"], 1)
        png = render_book_page_png(pdf_book["id"], 1, zoom=1.0)
        self.assertTrue(png.startswith(b"\x89PNG"))
        hits = lexical_search_books("python", book_filter=pdf_book["filename"])
        self.assertIsInstance(hits, list)

    def test_repos_catalog_search_and_path_guard(self):
        repos = sync_repos_catalog()
        if not self.repos_dir.exists() or not repos:
            self.skipTest("No repositories present in repos/")
        target = repos[0]
        hits = search_repo_identifiers(target["id"], "def ", max_hits=5)
        self.assertIsInstance(hits, list)
        with self.assertRaises(PermissionError):
            read_repo_file_lines(target["id"], "../../.env")
        syms = extract_python_symbols(ROOT / "backend" / "app" / "main.py")
        self.assertIsInstance(syms, list)

    def test_external_agents_detection_and_confirmation_gate(self):
        agents = detect_external_agents()
        self.assertTrue(any(a["id"] == "codex" for a in agents))
        codex = next(a for a in agents if a["id"] == "codex")
        if codex["installed"]:
            res = run_external_agent("codex", "echo hello", confirmed=False)
            self.assertTrue(res["requires_confirmation"])

    def test_mcp_client_blocks_unapproved_and_probes_approved_reference(self):
        ensure_default_reference_server()
        servers = list_mcp_servers()
        ref = next((s for s in servers if s["name"] == "robin-local-mcp"), None)
        self.assertIsNotNone(ref)
        self.assertFalse(ref["approved"])
        approve_mcp_server(ref["id"], approved=True)
        res = asyncio.run(probe_mcp_server(ref["id"]))
        self.assertEqual(res["status"], "connected")
        tool_names = {t["name"] for t in res["tools"]}
        self.assertIn("web_search", tool_names)

        # Unapproved custom server must be rejected
        unapproved = register_mcp_server(
            name=f"unapproved-test-{len(servers)}",
            transport="stdio",
            command_or_url=sys.executable,
            args=["-c", "print(1)"],
            approved=False,
        )
        with self.assertRaises(PermissionError):
            asyncio.run(probe_mcp_server(unapproved["id"]))


if __name__ == "__main__":
    unittest.main()
