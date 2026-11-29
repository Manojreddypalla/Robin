"""Exercise the official SDK over actual local streamable HTTP with disposable fixtures."""

from __future__ import annotations
import asyncio
import os
import socket
import subprocess
import sys
import time
from tests.support import IsolatedRobinTestCase
from backend.app.services import mcp_client_service as mcp


class McpTransportTests(IsolatedRobinTestCase):
    def test_http_negotiation_discovers_tools_resources_prompts_and_calls_tool(self):
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            port = listener.getsockname()[1]
        script = self.tmp_path / "http_fixture.py"
        script.write_text(
            f"""from mcp.server.fastmcp import FastMCP
server=FastMCP("fixture",host="127.0.0.1",port={port})
@server.tool()
def add(a:int,b:int)->int:return a+b
@server.resource("fixture://readme")
def readme()->str:return "test resource"
@server.prompt()
def greeting(name:str)->str:return f"Hello {{name}}"
server.run(transport="streamable-http")
""",
            encoding="utf-8",
        )
        flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        process = subprocess.Popen(
            [sys.executable, str(script)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=flags,
        )
        self.addCleanup(lambda: process.poll() is None and process.kill())
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=0.1):
                    break
            except OSError:
                time.sleep(0.1)
        else:
            self.fail("MCP HTTP fixture did not start")
        server = mcp.register_mcp_server(
            "http-fixture", "http", f"http://127.0.0.1:{port}/mcp", timeout_sec=10
        )
        with self.assertRaises(PermissionError):
            asyncio.run(mcp.probe_mcp_server(server["id"]))
        mcp.approve_mcp_server(server["id"])
        result = asyncio.run(mcp.probe_mcp_server(server["id"]))
        self.assertEqual(result["status"], "connected")
        self.assertIn("add", {tool["name"] for tool in result["tools"]})
        self.assertTrue(result["resources"])
        self.assertTrue(result["prompts"])
        response = asyncio.run(mcp.call_mcp_tool(server["id"], "add", {"a": 2, "b": 3}))
        self.assertIn("5", str(response))
        mcp.approve_mcp_server(server["id"], False)
        with self.assertRaises(PermissionError):
            asyncio.run(mcp.call_mcp_tool(server["id"], "add", {"a": 2, "b": 3}))
        process.terminate()
        process.wait(timeout=5)
