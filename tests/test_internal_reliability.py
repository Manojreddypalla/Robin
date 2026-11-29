"""Behavioral regressions for bounded execution and transactional action approval."""

from __future__ import annotations

import asyncio
import concurrent.futures
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from langchain_core.messages import HumanMessage

from tests.support import IsolatedRobinTestCase
from backend.app.core import db
from backend.app.core.runtime import (
    SizedCache,
    RunCancelled,
    await_cancellable,
    iterate_cancellable,
)
from backend.app.core.security import redact
from backend.app.services import (
    literature_engine,
    orchestrator,
    llm_service,
    provider_service,
)
from backend.app.services.context_engine import (
    ContextBudget,
    build_budgeted_messages,
    estimate_tokens,
    truncate_to_tokens,
)


class RuntimeTests(unittest.IsolatedAsyncioTestCase):
    async def test_cancellation_interrupts_stalled_first_token_and_closes_stream(self):
        event, closed = asyncio.Event(), asyncio.Event()

        async def stalled():
            try:
                await asyncio.sleep(60)
                yield "unreachable"
            finally:
                closed.set()

        async def consume():
            return [token async for token in iterate_cancellable(stalled(), event)]

        task = asyncio.create_task(consume())
        await asyncio.sleep(0.01)
        event.set()
        self.assertEqual(await asyncio.wait_for(task, 0.5), [])
        self.assertTrue(closed.is_set())

    async def test_timeout_cancels_underlying_operation(self):
        finished = asyncio.Event()

        async def operation():
            try:
                await asyncio.sleep(60)
            finally:
                finished.set()

        with self.assertRaises(TimeoutError):
            await await_cancellable(operation(), timeout=0.01)
        self.assertTrue(finished.is_set())

    async def test_pre_cancelled_operation_has_no_side_effects(self):
        event = asyncio.Event()
        event.set()
        called = []

        async def operation():
            called.append(True)

        with self.assertRaises(RunCancelled):
            await await_cancellable(operation(), event)
        self.assertEqual(called, [])


class ContextTests(unittest.TestCase):
    def test_whole_input_and_response_reserve_fit_budget(self):
        budget = ContextBudget(
            total_tokens=1200,
            system_tokens=200,
            evidence_tokens=400,
            memory_tokens=100,
            history_tokens=100,
            response_headroom=300,
        )
        messages, stats = build_budgeted_messages(
            "system " * 1000,
            "query " * 1000,
            [HumanMessage(content="old " * 1000)],
            ["proof " * 1000],
            ["memory " * 1000],
            budget,
        )
        actual = sum(estimate_tokens(str(message.content)) for message in messages)
        self.assertLessEqual(actual + budget.response_headroom, budget.total_tokens)
        self.assertEqual(actual, stats["input_tokens"])

    def test_truncation_marker_is_included_in_limit(self):
        for limit in range(0, 20):
            shortened, truncated = truncate_to_tokens("x" * 1000, limit)
            self.assertTrue(truncated)
            self.assertLessEqual(estimate_tokens(shortened), limit)

    def test_evidence_has_its_own_budget_and_survives_long_persona(self):
        messages, _ = build_budgeted_messages(
            "persona " * 500,
            "question",
            [],
            ["UNIQUE_EVIDENCE"],
            budget=ContextBudget(system_tokens=100),
        )
        self.assertIn("UNIQUE_EVIDENCE", messages[0].content)

    def test_invalid_budget_is_rejected(self):
        with self.assertRaises(ValueError):
            build_budgeted_messages("", "", [], budget=ContextBudget(total_tokens=10))

    def test_cache_enforces_byte_limit_and_lru(self):
        cache = SizedCache(10)
        cache.put("a", b"aaaa", 4)
        cache.put("b", b"bbbb", 4)
        self.assertEqual(cache.get("a"), b"aaaa")
        cache.put("c", b"cccc", 4)
        self.assertIsNone(cache.get("b"))
        self.assertLessEqual(cache.size_bytes, 10)
        cache.put("huge", b"x" * 20, 20)
        self.assertIsNone(cache.get("huge"))

    def test_secrets_are_removed_from_errors(self):
        value = redact(
            "Authorization: Bearer test-token api_key=private-value key-special",
            ["key-special"],
        )
        for secret in ("test-token", "private-value", "key-special"):
            self.assertNotIn(secret, value)


class PersistenceTests(IsolatedRobinTestCase):
    def test_confirmation_can_be_claimed_by_only_one_concurrent_request(self):
        thread = db.create_thread()
        confirmation = db.create_confirmation(
            thread["id"], "write_file", {"path": "sample.py"}, "test"
        )
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            results = list(
                pool.map(
                    lambda _: db.claim_confirmation(confirmation["id"], True), range(4)
                )
            )
        self.assertEqual(sum(result is not None for result in results), 1)
        self.assertEqual(db.get_confirmation(confirmation["id"])["status"], "executing")

    def test_exception_rolls_back_transaction(self):
        with self.assertRaises(RuntimeError):
            with db.get_conn() as connection:
                connection.execute(
                    "INSERT INTO threads(id,title,created_at,updated_at) VALUES('rollback','test','now','now')"
                )
                raise RuntimeError("stop")
        self.assertIsNone(db.get_thread("rollback"))

    def test_recent_history_is_bounded_and_chronological(self):
        thread = db.create_thread()
        for number in range(20):
            db.add_message(thread["id"], "user", str(number))
        self.assertEqual(
            [m["content"] for m in db.recent_messages(thread["id"], 3)],
            ["17", "18", "19"],
        )

    def test_unchanged_catalog_does_not_rehash_originals(self):
        first = literature_engine.sync_books_catalog()
        with patch.object(
            literature_engine,
            "_sha256_file",
            side_effect=AssertionError("unchanged PDF was rehashed"),
        ):
            second = literature_engine.sync_books_catalog()
        self.assertEqual(first[0]["content_hash"], second[0]["content_hash"])

    def test_changed_file_invalidates_catalog_and_text_cache(self):
        path = self.books_dir / "note.txt"
        path.write_text("first uniquephrase", encoding="utf-8")
        literature_engine.sync_books_catalog()
        self.assertIn("first", literature_engine._book_text_pages(path)[0])
        path.write_text("second replacement text", encoding="utf-8")
        literature_engine.sync_books_catalog()
        self.assertIn("second", literature_engine._book_text_pages(path)[0])

    def test_normal_stream_close_does_not_duplicate_assistant_message(self):
        thread = db.create_thread()

        async def tokens(*args, **kwargs):
            yield "answer"

        async def consume():
            stream = orchestrator.stream_chat_turn(
                thread["id"], "hello", agent_mode="oracle", temporary=True
            )
            async for event in stream:
                if event["type"] == "done":
                    break
            await stream.aclose()

        with patch.object(orchestrator, "astream_chat_llm", tokens):
            asyncio.run(consume())
        messages = db.get_thread(thread["id"])["messages"]
        self.assertEqual([m["role"] for m in messages], ["user", "assistant"])

    def test_cancel_stalled_generation_persists_partial_once(self):
        thread = db.create_thread()

        async def tokens(*args, **kwargs):
            yield "partial"
            await asyncio.sleep(60)
            yield "unreachable"

        async def consume():
            events = []
            run_id = None
            async for event in orchestrator.stream_chat_turn(
                thread["id"], "hello", agent_mode="oracle", temporary=True
            ):
                events.append(event)
                if event["type"] == "run_started":
                    run_id = event["run_id"]
                if event["type"] == "token":
                    orchestrator.cancel_run(run_id)
            return events

        with patch.object(orchestrator, "astream_chat_llm", tokens):
            events = asyncio.run(asyncio.wait_for(consume(), 1))
        self.assertTrue(events[-1]["stopped"])
        saved = db.get_thread(thread["id"])["messages"][-1]
        self.assertEqual(saved["content"], "partial")
        self.assertTrue(saved["stopped"])


class ProviderTests(IsolatedRobinTestCase):
    def test_cloud_utility_without_keys_does_not_call_local_provider(self):
        settings = SimpleNamespace(gemini_keys=[])
        with (
            patch.object(llm_service, "get_settings", return_value=settings),
            patch.object(llm_service, "_get_ollama_client") as local,
        ):
            with self.assertRaisesRegex(RuntimeError, "GEMINI_KEYS is empty"):
                asyncio.run(
                    llm_service.invoke_utility_llm([HumanMessage(content="test")])
                )
        local.assert_not_called()

    def test_registry_ollama_uses_selected_endpoint_and_model(self):
        provider = provider_service.create_provider(
            {
                "name": "Other local",
                "provider_type": "ollama",
                "base_url": "http://127.0.0.1:19999",
                "default_model": "chosen-model",
            }
        )

        class Client:
            async def astream(self, messages):
                yield SimpleNamespace(content=[{"type": "text", "text": "selected"}])

        async def consume():
            return "".join(
                [
                    token
                    async for token in provider_service.astream_provider_chat(
                        provider["id"], "explicit-model", [HumanMessage(content="test")]
                    )
                ]
            )

        with patch.object(
            provider_service, "ChatOllama", return_value=Client()
        ) as constructor:
            self.assertEqual(asyncio.run(consume()), "selected")
        self.assertEqual(
            constructor.call_args.kwargs["base_url"], "http://127.0.0.1:19999"
        )
        self.assertEqual(constructor.call_args.kwargs["model"], "explicit-model")

    def test_disabled_provider_cannot_generate(self):
        provider = provider_service.create_provider(
            {
                "name": "Disabled",
                "provider_type": "ollama",
                "enabled": False,
                "default_model": "test",
            }
        )

        async def consume():
            return [
                token
                async for token in provider_service.astream_provider_chat(
                    provider["id"], "test", []
                )
            ]

        with self.assertRaisesRegex(RuntimeError, "disabled"):
            asyncio.run(consume())
