"""Sandboxed MCP & specialist tool service with explicit confirmation gates."""

from __future__ import annotations

import json
import logging
import os
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import requests
from langchain_core.messages import HumanMessage, SystemMessage

from ..core.config import BOOKS_DIR, REPOS_DIR, WORKSPACE_DIR, get_settings
from ..core.processes import run_process
from ..core.security import protected_component
import shutil
from .llm_service import invoke_utility_llm

logger = logging.getLogger("Robin.MCP")

CONSEQUENTIAL_TOOLS = {
    "write_file",
    "run_command",
    "developer_write_file",
    "developer_run_command",
    "mcp_call",
}

TOOL_CATALOG = [
    {
        "name": "web_search",
        "description": "Search the web via DuckDuckGo and return snippets + source URLs.",
        "args": {"query": "string"},
        "requires_confirmation": False,
        "category": "web",
    },
    {
        "name": "get_latest_news",
        "description": "Fetch latest headlines via NewsAPI with RSS fallback.",
        "args": {
            "source": "ai | tech | general | hackernews | security | agritech | science | business"
        },
        "requires_confirmation": False,
        "category": "news",
    },
    {
        "name": "search_news",
        "description": "Search news articles by keyword and days_back.",
        "args": {"query": "string", "days_back": "integer (default 3)"},
        "requires_confirmation": False,
        "category": "news",
    },
    {
        "name": "list_directory",
        "description": "List files inside workspace/, repos/, or books/ (sandboxed).",
        "args": {"path": "relative path (default '.')"},
        "requires_confirmation": False,
        "category": "filesystem",
    },
    {
        "name": "read_file",
        "description": "Read a text file inside workspace/ or repos/ (secrets like .env blocked).",
        "args": {"path": "relative path"},
        "requires_confirmation": False,
        "category": "filesystem",
    },
    {
        "name": "write_file",
        "description": "Create or overwrite a file inside workspace/ (requires confirmation).",
        "args": {"path": "relative path inside workspace/", "content": "string"},
        "requires_confirmation": True,
        "category": "filesystem",
    },
    {
        "name": "run_command",
        "description": "Execute a shell command inside workspace/ (requires confirmation, 20s timeout).",
        "args": {"command": "string"},
        "requires_confirmation": True,
        "category": "shell",
    },
]

NEWSAPI_CATEGORIES = {
    "general": {"category": "general"},
    "tech": {"category": "technology"},
    "science": {"category": "science"},
    "business": {"category": "business"},
    "health": {"category": "health"},
    "sports": {"category": "sports"},
    "ai": {
        "q": "artificial intelligence OR LLM OR machine learning",
        "sortBy": "publishedAt",
    },
    "security": {
        "q": "cybersecurity OR hacking OR vulnerability",
        "sortBy": "publishedAt",
    },
    "hackernews": {
        "q": "startup OR programming OR open source",
        "sortBy": "popularity",
    },
    "agritech": {
        "q": "agritech OR precision farming OR agricultural AI",
        "sortBy": "publishedAt",
    },
}

RSS_FALLBACK = {
    "general": "http://feeds.bbci.co.uk/news/rss.xml",
    "tech": "https://techcrunch.com/feed/",
    "ai": "https://www.marktechpost.com/feed/",
    "hackernews": "https://hnrss.org/frontpage",
    "security": "https://feeds.feedburner.com/TheHackersNews",
    "agritech": "https://agfundernews.com/feed",
}

_BLOCKED_NAMES = {".env", ".git", "id_rsa", "id_ed25519"}


def _resolve_read_path(raw_path: str) -> Path:
    WORKSPACE_DIR.mkdir(parents=True, exist_ok=True)
    rel = (raw_path or ".").strip()
    if rel in ("", "."):
        return WORKSPACE_DIR

    candidate = Path(rel)
    if candidate.is_absolute():
        resolved = candidate.resolve()
    else:
        # Check workspace first, then repos, then books
        ws_candidate = (WORKSPACE_DIR / candidate).resolve()
        repo_candidate = (REPOS_DIR / candidate).resolve()
        book_candidate = (BOOKS_DIR / candidate).resolve()
        if ws_candidate.exists():
            resolved = ws_candidate
        elif repo_candidate.exists():
            resolved = repo_candidate
        elif book_candidate.exists():
            resolved = book_candidate
        else:
            resolved = ws_candidate

    allowed_roots = [WORKSPACE_DIR.resolve(), REPOS_DIR.resolve(), BOOKS_DIR.resolve()]
    if not any(resolved == r or r in resolved.parents for r in allowed_roots):
        raise PermissionError(
            f"Access denied: '{raw_path}' is outside allowed roots (workspace, repos, books)."
        )

    if any(protected_component(part) for part in resolved.parts):
        raise PermissionError(
            f"Access denied: '{raw_path}' is a protected file or directory."
        )

    return resolved


def _resolve_write_path(raw_path: str) -> Path:
    WORKSPACE_DIR.mkdir(parents=True, exist_ok=True)
    rel = (raw_path or "").strip()
    if not rel:
        raise ValueError("Path cannot be empty.")
    candidate = Path(rel)
    if candidate.is_absolute():
        resolved = candidate.resolve()
    else:
        resolved = (WORKSPACE_DIR / candidate).resolve()

    ws_root = WORKSPACE_DIR.resolve()
    if resolved != ws_root and ws_root not in resolved.parents:
        raise PermissionError(f"Write denied: '{raw_path}' must be inside workspace/.")

    if any(protected_component(part) for part in resolved.parts):
        raise PermissionError(f"Write denied: protected filename '{raw_path}'.")

    return resolved


def tool_list_directory(path: str = ".") -> tuple[str, list[dict[str, Any]]]:
    p = _resolve_read_path(path)
    if not p.exists():
        return f"Path does not exist: {path}", []
    if not p.is_dir():
        return f"Not a directory: {path}", []
    items = sorted(os.listdir(p))
    output = (
        "\n".join(f"• {item}" for item in items) if items else f"Empty directory: {p}"
    )
    return output, []


def tool_read_file(path: str) -> tuple[str, list[dict[str, Any]]]:
    p = _resolve_read_path(path)
    if not p.exists() or not p.is_file():
        return f"File not found: {path}", []
    if p.stat().st_size > 500_000:
        return f"File too large (>500 KB): {path}", []
    text = p.read_text(encoding="utf-8", errors="ignore")
    citation = {
        "type": "repo",
        "title": p.name,
        "source": str(p),
        "pages": [],
        "url": None,
        "snippet": text[:280],
    }
    return text, [citation]


def tool_write_file(path: str, content: str) -> tuple[str, list[dict[str, Any]]]:
    p = _resolve_write_path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")
    return f"Written {len(content)} chars to {p}", []


def tool_run_command(command: str) -> tuple[str, list[dict[str, Any]]]:
    cmd = (command or "").strip()
    if not cmd:
        raise ValueError("Command cannot be empty.")
    WORKSPACE_DIR.mkdir(parents=True, exist_ok=True)
    shell = (
        (shutil.which("pwsh") or shutil.which("powershell"))
        if os.name == "nt"
        else shutil.which("sh")
    )
    if not shell:
        raise RuntimeError("No supported shell is installed.")
    argv = (
        [shell, "-NoProfile", "-NonInteractive", "-Command", cmd]
        if os.name == "nt"
        else [shell, "-c", cmd]
    )
    result = run_process(argv, WORKSPACE_DIR, timeout=20)
    return json.dumps(result, ensure_ascii=False), []


def tool_web_search(query: str) -> tuple[str, list[dict[str, Any]]]:
    from ddgs import DDGS

    results = []
    for attempt in range(3):
        try:
            with DDGS() as ddgs:
                results = list(ddgs.text(query, max_results=5))
            if results:
                break
        except Exception as exc:
            logger.warning("DDG attempt %d failed: %s", attempt + 1, exc)
            time.sleep(1.5 * (attempt + 1))

    if not results:
        try:
            with DDGS() as ddgs:
                results = [
                    {
                        "title": r.get("title", ""),
                        "body": r.get("body", ""),
                        "href": r.get("url", ""),
                    }
                    for r in ddgs.news(query, max_results=5)
                ]
        except Exception:
            pass

    if not results:
        return f"No web results found for: {query}", []

    parts = []
    citations = []
    for r in results:
        title = r.get("title", "Web Result")
        body = r.get("body", "") or r.get("snippet", "")
        link = r.get("href", "") or r.get("url", "")
        if body:
            parts.append(f"**{title}**\n{body}\nSource: {link}")
        if link:
            citations.append(
                {
                    "type": "web",
                    "title": title,
                    "source": link,
                    "pages": [],
                    "url": link,
                    "snippet": body[:240],
                }
            )
    return "\n\n".join(parts), citations


def _format_news_items(
    articles: list[dict[str, Any]], header: str
) -> tuple[str, list[dict[str, Any]]]:
    lines = [header, ""]
    citations = []
    for a in articles:
        title = a.get("title", "No title")
        desc = (a.get("description") or a.get("summary") or "")[:200]
        link = a.get("url") or a.get("link") or ""
        src = a.get("source_name") or (
            a.get("source", {}).get("name", "")
            if isinstance(a.get("source"), dict)
            else ""
        )
        date = (a.get("publishedAt") or "")[:10]
        lines.append(f"- **{title}** ({src} {date})\n  {desc}\n  {link}")
        if link:
            citations.append(
                {
                    "type": "news",
                    "title": title,
                    "source": src or "News",
                    "pages": [],
                    "url": link,
                    "snippet": desc,
                }
            )
    return "\n".join(lines), citations


def tool_get_latest_news(source: str = "ai") -> tuple[str, list[dict[str, Any]]]:
    s = get_settings()
    src = source.lower().strip()
    if src not in NEWSAPI_CATEGORIES:
        raise ValueError(
            f"Unknown news source '{source}'. Options: {', '.join(NEWSAPI_CATEGORIES)}"
        )

    if s.news_api_key:
        try:
            params = NEWSAPI_CATEGORIES[src].copy()
            params["apiKey"] = s.news_api_key
            params["pageSize"] = 5
            params["language"] = "en"
            if "q" in params:
                url = "https://newsapi.org/v2/everything"
            else:
                url = "https://newsapi.org/v2/top-headlines"
                params["country"] = "us"
            resp = requests.get(url, params=params, timeout=10)
            resp.raise_for_status()
            data = resp.json()
            if data.get("status") == "ok" and data.get("articles"):
                return _format_news_items(data["articles"], f"NewsAPI — {src.upper()}")
        except Exception as exc:
            logger.warning("NewsAPI failed (%s), trying RSS fallback", exc)

    if src in RSS_FALLBACK:
        import feedparser

        feed = feedparser.parse(RSS_FALLBACK[src])
        if feed.entries:
            articles = [
                {
                    "title": e.get("title", "No title"),
                    "summary": e.get("summary", ""),
                    "link": e.get("link", ""),
                    "source_name": f"RSS:{src}",
                }
                for e in feed.entries[:5]
            ]
            return _format_news_items(articles, f"RSS — {src.upper()}")

    return (
        f"No news available for '{src}' (NEWS_API_KEY missing or feeds unreachable).",
        [],
    )


def tool_search_news(
    query: str, days_back: int = 3
) -> tuple[str, list[dict[str, Any]]]:
    s = get_settings()
    if not s.news_api_key:
        return tool_web_search(f"{query} news")

    date_from = (datetime.now(timezone.utc) - timedelta(days=days_back)).strftime(
        "%Y-%m-%d"
    )
    resp = requests.get(
        "https://newsapi.org/v2/everything",
        params={
            "q": query,
            "from": date_from,
            "sortBy": "publishedAt",
            "language": "en",
            "pageSize": 5,
            "apiKey": s.news_api_key,
        },
        timeout=10,
    )
    resp.raise_for_status()
    data = resp.json()
    if data.get("status") != "ok":
        raise RuntimeError(data.get("message", "NewsAPI error"))
    articles = data.get("articles", [])
    if not articles:
        return f"No news articles found for '{query}' in last {days_back} days.", []
    return _format_news_items(articles, f"News: '{query}' (last {days_back} days)")


def hard_rule_match(prompt: str) -> list[dict[str, Any]] | None:
    p = prompt.lower().strip()
    words = p.split()

    if words and words[0] in ("ls", "dir"):
        return [{"tool": "list_directory", "args": {"path": "."}}]
    if any(x in p for x in ("list directory", "current directory", "show files")):
        return [{"tool": "list_directory", "args": {"path": "."}}]

    m = re.search(r'read\s+(?:file\s+)?["\']?([^\s"\']+\.\w+)["\']?', p)
    if m:
        return [{"tool": "read_file", "args": {"path": m.group(1)}}]

    if words and words[0] in ("run", "execute"):
        cmd = prompt[len(words[0]) :].strip()
        return [{"tool": "run_command", "args": {"command": cmd}}]

    m = re.search(
        r'(?:search|find).*?news.*?(?:about|for|on)?\s+"?([a-zA-Z0-9 _-]+)"?', p
    )
    if m:
        query = m.group(1).strip()
        days = 5
        dm = re.search(r"last\s+(\d+)\s+days?", p)
        if dm:
            days = int(dm.group(1))
        steps: list[dict[str, Any]] = [
            {"tool": "search_news", "args": {"query": query, "days_back": days}}
        ]
        sm = re.search(r"save.*?(?:as|to)\s+([^\s]+\.(?:md|txt))", p)
        if sm:
            steps.append(
                {
                    "tool": "write_file",
                    "args": {"path": sm.group(1), "content": "{step_1_output}"},
                }
            )
        return steps

    for source in [
        "ai",
        "tech",
        "security",
        "hackernews",
        "agritech",
        "science",
        "business",
        "general",
    ]:
        if source in p and "news" in p and "search" not in p:
            steps = [{"tool": "get_latest_news", "args": {"source": source}}]
            sm = re.search(r"save.*?(?:as|to)\s+([^\s]+\.(?:md|txt))", p)
            if sm:
                steps.append(
                    {
                        "tool": "write_file",
                        "args": {"path": sm.group(1), "content": "{step_1_output}"},
                    }
                )
            return steps

    return None


async def plan_tools(
    prompt: str,
    model_choice: str = "2",
    provider_id: str | None = None,
    model_id: str | None = None,
) -> list[dict[str, Any]]:
    steps = hard_rule_match(prompt)
    if steps is not None:
        return steps

    tool_desc = "\n".join(
        f"- {t['name']}({t['args']}): {t['description']}" for t in TOOL_CATALOG
    )
    sys_msg = SystemMessage(
        content=(
            "You are a task planner. Output ONLY valid JSON with a 'steps' array of {tool, args}.\n"
            f"Available tools:\n{tool_desc}\n"
            'Example: {"steps": [{"tool": "web_search", "args": {"query": "LangGraph"}}]}'
        )
    )
    try:
        raw = await invoke_utility_llm(
            [sys_msg, HumanMessage(content=prompt)],
            model_choice=model_choice,
            role="planner",
            provider_id=provider_id,
            model_override=model_id,
        )
        cleaned = re.sub(
            r"^```(?:json)?|```$", "", raw.strip(), flags=re.MULTILINE
        ).strip()
        parsed = json.loads(cleaned)
        steps = parsed.get("steps", [])
        if steps:
            return steps
    except Exception as exc:
        logger.warning("Tool planner fallback to web_search: %s", exc)

    return [{"tool": "web_search", "args": {"query": prompt}}]


def execute_tool(
    tool: str, args: dict[str, Any], confirmed: bool = False
) -> dict[str, Any]:
    if tool in CONSEQUENTIAL_TOOLS and not confirmed:
        return {
            "requires_confirmation": True,
            "tool": tool,
            "args": args,
            "summary": f"Approve `{tool}` with args {json.dumps(args)}?",
        }

    from .developer_service import apply_file_change, run_project_command

    def external_tool(arguments):
        import asyncio
        from .mcp_client_service import call_mcp_tool

        result = asyncio.run(
            call_mcp_tool(
                arguments["server_id"],
                arguments["name"],
                arguments.get("arguments", {}),
            )
        )
        return json.dumps(result, ensure_ascii=False)[:32_000], []

    handlers = {
        "mcp_call": external_tool,
        "developer_write_file": apply_file_change,
        "developer_run_command": run_project_command,
        "list_directory": lambda a: tool_list_directory(str(a.get("path", "."))),
        "read_file": lambda a: tool_read_file(str(a.get("path", ""))),
        "write_file": lambda a: tool_write_file(
            str(a.get("path", "")), str(a.get("content", ""))
        ),
        "run_command": lambda a: tool_run_command(str(a.get("command", ""))),
        "web_search": lambda a: tool_web_search(str(a.get("query", ""))),
        "get_latest_news": lambda a: tool_get_latest_news(str(a.get("source", "ai"))),
        "search_news": lambda a: tool_search_news(
            str(a.get("query", "")), int(a.get("days_back", 3))
        ),
    }
    if tool not in handlers:
        raise ValueError(f"Unknown tool: {tool}")

    output, citations = handlers[tool](args)
    return {
        "requires_confirmation": False,
        "tool": tool,
        "output": output,
        "citations": citations,
    }
