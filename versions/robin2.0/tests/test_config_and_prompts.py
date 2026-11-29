import os
import unittest

import config
import prompts
import database
import memory_engine


class TestConfigAndPrompts(unittest.TestCase):
    def test_config_has_expected_collections_and_models(self):
        self.assertTrue(config.REPO_COLLECTION)
        self.assertTrue(config.BOOK_COLLECTION)
        self.assertTrue(config.MEM_COLLECTION)
        self.assertIn("vector_store", config.MEMORY_CONFIG)
        self.assertIn("embedder", config.MEMORY_CONFIG)
        self.assertIn("llm", config.MEMORY_CONFIG)

    def test_get_combined_prompt_with_and_without_context(self):
        empty_prompt = prompts.get_combined_prompt("")
        self.assertIn("No vault data.", empty_prompt)

        ctx_prompt = prompts.get_combined_prompt("Sample context block")
        self.assertIn("Sample context block", ctx_prompt)

    def test_lazy_imports_do_not_eagerly_connect(self):
        # Importing database & memory_engine should not eagerly instantiate clients
        self.assertIsNone(database._client)
        self.assertIsNone(database._repo_vault)
        self.assertIsNone(database._book_vault)
        self.assertIsNone(memory_engine.mem_client)

    def test_graph_builds_with_in_memory_checkpointer(self):
        os.environ["ROBIN_IN_MEMORY_CHECKPOINT"] = "true"
        try:
            import graph
            from langgraph.checkpoint.memory import MemorySaver

            cp = graph.get_checkpointer()
            self.assertIsInstance(cp, MemorySaver)
            compiled = graph.build_graph(checkpointer=cp)
            self.assertIsNotNone(compiled)
        finally:
            os.environ.pop("ROBIN_IN_MEMORY_CHECKPOINT", None)


if __name__ == "__main__":
    unittest.main()
