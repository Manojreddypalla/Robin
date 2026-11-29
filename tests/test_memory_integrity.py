from unittest.mock import patch
from tests.support import IsolatedRobinTestCase
from backend.app.core import db
from backend.app.services import memory_service


class MemoryIntegrityTests(IsolatedRobinTestCase):
    def test_repeated_fact_is_deduplicated(self):
        first = memory_service.add_memory_entry("Prefer local models")
        second = memory_service.add_memory_entry(" prefer   LOCAL models ")
        self.assertEqual(first["id"], second["id"])
        self.assertTrue(second["deduplicated"])

    def test_deleted_fact_is_not_resurrected_by_remote_search(self):
        memory = memory_service.add_memory_entry("Prefer local models")
        self.assertTrue(memory_service.remove_memory(memory["id"]))

        class Remote:
            def search(self, **kwargs):
                return {"results": [{"id": "remote", "memory": "Prefer local models"}]}

        with patch.object(memory_service, "get_mem_client", return_value=Remote()):
            self.assertEqual(memory_service.search_memories("Prefer local models"), [])

    def test_credentials_are_not_saved(self):
        with self.assertRaisesRegex(ValueError, "Credentials"):
            memory_service.add_memory_entry("api_key=do-not-store-this-key")
        self.assertEqual(
            db.list_local_memories(memory_service.get_settings().user_id), []
        )

    def test_explicit_resave_restores_a_deleted_fact(self):
        first = memory_service.add_memory_entry("A project fact")
        memory_service.remove_memory(first["id"])
        second = memory_service.add_memory_entry("A project fact")
        self.assertNotEqual(first["id"], second["id"])
        self.assertEqual(db.deleted_memory_hashes(second["user_id"]), set())
