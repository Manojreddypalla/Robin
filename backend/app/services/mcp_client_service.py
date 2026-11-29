"""Standards-compliant MCP Host/Client registry using the official mcp Python SDK."""

from __future__ import annotations

import json
import os
import sys
import uuid
import asyncio
from contextlib import asynccontextmanager
from datetime import timedelta
from urllib.parse import urlparse

import httpx
from mcp.client.streamable_http import streamable_http_client
from ..core.runtime import SizedCache
from ..core.security import redact
from datetime import datetime, timezone
from typing import Any

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from ..core.config import ROOT_DIR
from ..core.db import get_conn

_capabilities_cache = SizedCache(2 * 1024 * 1024, max_entries=32, ttl_seconds=30)


def list_mcp_servers() -> list[dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute("SELECT * FROM mcp_servers ORDER BY name ASC").fetchall()
    return [
        {
            "id": r["id"],
            "name": r["name"],
            "transport": r["transport"],
            "command_or_url": r["command_or_url"],
            "args": json.loads(r["args_json"] or "[]"),
            "cwd": r["cwd"],
            "enabled": bool(r["enabled"]),
            "approved": bool(r["approved"]),
            "timeout_sec": r["timeout_sec"],
            "created_at": r["created_at"],
        }
        for r in rows
    ]


def register_mcp_server(
    name: str,
    transport: str,
    command_or_url: str,
    args: list[str] | None = None,
    cwd: str = "",
    timeout_sec: int = 20,
    approved: bool = False,
) -> dict[str, Any]:
    if transport not in {"stdio", "http", "streamable_http"}:
        raise ValueError("MCP transport must be stdio or streamable HTTP.")
    if not name.strip() or not command_or_url.strip():
        raise ValueError("Server name and command/URL are required.")
    if transport != "stdio":
        parsed = urlparse(command_or_url)
        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.hostname
            or parsed.username
            or parsed.password
        ):
            raise ValueError(
                "MCP endpoint must be HTTP(S) without embedded credentials."
            )
    timeout_sec = max(1, min(int(timeout_sec), 120))
    _capabilities_cache.clear()
    sid = str(uuid.uuid4())
    now = datetime.now(timezone.utc).isoformat()
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO mcp_servers (id, name, transport, command_or_url, args_json, cwd, enabled, approved, timeout_sec, created_at)
            VALUES (?, ?, ?, ?, ?, ?, 1, ?, ?, ?)
            """,
            (
                sid,
                name.strip(),
                transport,
                command_or_url.strip(),
                json.dumps(args or []),
                cwd.strip(),
                int(approved),
                timeout_sec,
                now,
            ),
        )
    return next(s for s in list_mcp_servers() if s["id"] == sid)


def approve_mcp_server(server_id: str, approved: bool = True) -> dict[str, Any] | None:
    _capabilities_cache.clear()
    with get_conn() as conn:
        conn.execute(
            "UPDATE mcp_servers SET approved = ? WHERE id = ?",
            (int(approved), server_id),
        )
    return next((s for s in list_mcp_servers() if s["id"] == server_id), None)


def delete_mcp_server(server_id: str) -> bool:
    _capabilities_cache.clear()
    with get_conn() as conn:
        cur = conn.execute("DELETE FROM mcp_servers WHERE id = ?", (server_id,))
        return cur.rowcount > 0


def _approved_server(server_id: str) -> dict[str, Any]:
    server = next(
        (item for item in list_mcp_servers() if item["id"] == server_id), None
    )
    if not server:
        raise ValueError("MCP server not found.")
    if not server["enabled"] or not server["approved"]:
        raise PermissionError(
            "MCP server must be enabled and explicitly approved before connecting."
        )
    return server


@asynccontextmanager
async def _connected_session(server: dict[str, Any]):
    async with asyncio.timeout(server["timeout_sec"]):
        if server["transport"] == "stdio":
            # Child processes get runtime essentials, not every backend/cloud secret.
            environment = {
                key: value
                for key, value in os.environ.items()
                if key.upper()
                in {
                    "PATH",
                    "SYSTEMROOT",
                    "WINDIR",
                    "COMSPEC",
                    "PATHEXT",
                    "TEMP",
                    "TMP",
                    "TMPDIR",
                    "HOME",
                    "USERPROFILE",
                    "APPDATA",
                    "LOCALAPPDATA",
                    "PROGRAMFILES",
                    "PROGRAMFILES(X86)",
                }
            }
            params = StdioServerParameters(
                command=server["command_or_url"],
                args=server["args"],
                cwd=server["cwd"] or str(ROOT_DIR),
                env=environment,
            )
            async with stdio_client(params) as (read, write):
                async with ClientSession(
                    read,
                    write,
                    read_timeout_seconds=timedelta(seconds=server["timeout_sec"]),
                ) as session:
                    initialized = await session.initialize()
                    yield session, initialized
        else:
            async with httpx.AsyncClient(
                timeout=server["timeout_sec"], follow_redirects=False
            ) as client:
                async with streamable_http_client(
                    server["command_or_url"], http_client=client
                ) as (read, write, _):
                    async with ClientSession(
                        read,
                        write,
                        read_timeout_seconds=timedelta(seconds=server["timeout_sec"]),
                    ) as session:
                        initialized = await session.initialize()
                        yield session, initialized


async def _list_capability(method, field: str) -> list[dict[str, Any]]:
    items = []
    cursor = None
    for _ in range(4):
        result = await method(cursor=cursor)
        items.extend(
            item.model_dump(mode="json", by_alias=True, exclude_none=True)
            for item in getattr(result, field, [])
        )
        next_cursor = getattr(result, "nextCursor", None)
        if not next_cursor or next_cursor == cursor or len(items) >= 100:
            break
        cursor = next_cursor
    return items[:100]


async def probe_mcp_server(server_id: str, force: bool = False) -> dict[str, Any]:
    server = _approved_server(server_id)
    if not force:
        cached = _capabilities_cache.get(server_id)
        if cached is not None:
            return cached
    async with _connected_session(server) as (session, initialized):
        capabilities = initialized.capabilities
        tools = (
            await _list_capability(session.list_tools, "tools")
            if capabilities.tools
            else []
        )
        resources = (
            await _list_capability(session.list_resources, "resources")
            if capabilities.resources
            else []
        )
        prompts = (
            await _list_capability(session.list_prompts, "prompts")
            if capabilities.prompts
            else []
        )
        result = {
            "server": server["name"],
            "status": "connected",
            "server_info": initialized.serverInfo.model_dump(
                mode="json", exclude_none=True
            ),
            "tools": tools,
            "resources": resources,
            "prompts": prompts,
        }
    _capabilities_cache.put(server_id, result, len(json.dumps(result).encode("utf-8")))
    return result


async def call_mcp_tool(
    server_id: str, name: str, arguments: dict[str, Any]
) -> dict[str, Any]:
    import jsonschema

    server = _approved_server(server_id)
    async with _connected_session(server) as (session, initialized):
        if not initialized.capabilities.tools:
            raise ValueError("Server does not advertise tool support.")
        tools = await _list_capability(session.list_tools, "tools")
        tool = next((item for item in tools if item["name"] == name), None)
        if not tool:
            raise ValueError("Tool is not advertised by the server.")
        jsonschema.validate(arguments, tool.get("inputSchema", {}))
        result = await session.call_tool(name, arguments=arguments)
        payload = result.model_dump(mode="json", by_alias=True, exclude_none=True)
        if getattr(result, "isError", False):
            raise RuntimeError(redact(json.dumps(payload)[:2000]))
        return payload


def ensure_default_reference_server() -> None:
    """Register Robin's local stdio MCP reference server (unapproved until the user approves it)."""
    existing = list_mcp_servers()
    if any(s["name"] == "robin-local-mcp" for s in existing):
        return
    script = str(ROOT_DIR / "MCP_AGENT" / "mcp_server.py")
    if os.path.exists(script):
        register_mcp_server(
            name="robin-local-mcp",
            transport="stdio",
            command_or_url=sys.executable,
            args=[script],
            cwd=str(ROOT_DIR),
            approved=False,
        )
