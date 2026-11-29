import unittest
from langchain_core.messages import HumanMessage, AIMessage

from nodes import _force_route, _is_pure_followup, router


class TestRouter(unittest.TestCase):
    def test_force_route_short_greeting_returns_oracle(self):
        self.assertEqual(_force_route("hello"), "oracle")
        self.assertEqual(_force_route("hey robin"), "oracle")

    def test_force_route_specialist_keywords(self):
        self.assertEqual(_force_route("get latest AI news"), "specialist")
        self.assertEqual(_force_route("search web for LangGraph"), "specialist")

    def test_force_route_repo_keywords(self):
        self.assertEqual(_force_route("debug this python function"), "repo_search")
        self.assertEqual(_force_route("check my codebase for bug"), "repo_search")

    def test_force_route_book_keywords(self):
        self.assertEqual(_force_route("explain transformer attention architecture"), "book_search")

    def test_is_pure_followup(self):
        history = [HumanMessage(content="What is RAG?"), AIMessage(content="RAG is...")]
        self.assertTrue(_is_pure_followup("tell me more", history + [HumanMessage(content="tell me more")]))
        self.assertFalse(_is_pure_followup("tell me more", [HumanMessage(content="tell me more")]))
        self.assertFalse(_is_pure_followup("search AI news", history + [HumanMessage(content="search AI news")]))

    def test_router_routes_attachments_to_chat(self):
        state = {
            "messages": [HumanMessage(content="summarize this")],
            "file_context": "some file content",
            "folder_context": "",
        }
        self.assertEqual(router(state), {"choice": "chat"})


if __name__ == "__main__":
    unittest.main()
