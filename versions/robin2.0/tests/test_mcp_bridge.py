import unittest

from mcp_bridge import _hard_rule_match


class TestMCPBridge(unittest.TestCase):
    def test_hard_rule_list_directory(self):
        self.assertEqual(
            _hard_rule_match("ls"),
            [{"tool": "list_directory", "args": {"path": "."}}],
        )
        self.assertEqual(
            _hard_rule_match("list directory contents"),
            [{"tool": "list_directory", "args": {"path": "."}}],
        )

    def test_hard_rule_read_file(self):
        self.assertEqual(
            _hard_rule_match("read config.py"),
            [{"tool": "read_file", "args": {"path": "config.py"}}],
        )

    def test_hard_rule_run_command(self):
        self.assertEqual(
            _hard_rule_match("run echo hello"),
            [{"tool": "run_command", "args": {"command": "echo hello"}}],
        )

    def test_hard_rule_news_with_save(self):
        steps = _hard_rule_match("get latest AI news and save it as ai_news.md")
        self.assertEqual(
            steps,
            [
                {"tool": "get_latest_news", "args": {"source": "ai"}},
                {"tool": "write_file", "args": {"path": "ai_news.md", "content": "{step_1_output}"}},
            ],
        )

    def test_hard_rule_search_news_days_back(self):
        steps = _hard_rule_match("search news about LangGraph from last 5 days")
        self.assertEqual(len(steps), 1)
        self.assertEqual(steps[0]["tool"], "search_news")
        self.assertEqual(steps[0]["args"]["days_back"], 5)


if __name__ == "__main__":
    unittest.main()
