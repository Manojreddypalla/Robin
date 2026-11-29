"""SQLite persistence for threads, messages, local memory fallback, and tool confirmations."""

from __future__ import annotations

import json
import sqlite3
import uuid
import threading
import hashlib
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from .config import DB_PATH

_sqlite_override: ContextVar[Path | None] = ContextVar(
    "robin_sqlite_override", default=None
)


@contextmanager
def use_sqlite(path: Path):
    token = _sqlite_override.set(path)
    try:
        yield
    finally:
        _sqlite_override.reset(token)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def init_db(db_path: Path | None = None) -> None:
    db_path = db_path or _sqlite_override.get()
    from ..persistence.postgres import database_url, check_schema

    if db_path is None and database_url():
        check_schema(database_url())
        return
    db_path = db_path if db_path is not None else DB_PATH
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path, timeout=10)
    try:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS threads (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                model_choice TEXT NOT NULL DEFAULT '2',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS messages (
                id TEXT PRIMARY KEY,
                thread_id TEXT NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                citations_json TEXT NOT NULL DEFAULT '[]',
                pipeline_json TEXT NOT NULL DEFAULT '[]',
                attachments_json TEXT NOT NULL DEFAULT '[]',
                stopped INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                FOREIGN KEY (thread_id) REFERENCES threads(id) ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_messages_thread_created
                ON messages(thread_id, created_at);

            CREATE TABLE IF NOT EXISTS memories (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                content TEXT NOT NULL,
                source TEXT NOT NULL DEFAULT 'conversation',
                synced_to_mem0 INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_memories_user_created
                ON memories(user_id, created_at);

            CREATE TABLE IF NOT EXISTS pending_confirmations (
                id TEXT PRIMARY KEY,
                thread_id TEXT NOT NULL,
                tool_name TEXT NOT NULL,
                args_json TEXT NOT NULL,
                summary TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                result_text TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS books_catalog (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                author TEXT NOT NULL DEFAULT '',
                filename TEXT NOT NULL,
                file_path TEXT NOT NULL UNIQUE,
                content_hash TEXT NOT NULL DEFAULT '',
                page_count INTEGER NOT NULL DEFAULT 0,
                toc_json TEXT NOT NULL DEFAULT '[]',
                status TEXT NOT NULL DEFAULT 'cataloged',
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS repos_catalog (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                origin_url TEXT NOT NULL DEFAULT '',
                local_path TEXT NOT NULL UNIQUE,
                branch TEXT NOT NULL DEFAULT '',
                commit_sha TEXT NOT NULL DEFAULT '',
                is_dirty INTEGER NOT NULL DEFAULT 0,
                languages_json TEXT NOT NULL DEFAULT '{}',
                status TEXT NOT NULL DEFAULT 'registered',
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS research_runs (
                id TEXT PRIMARY KEY,
                thread_id TEXT NOT NULL DEFAULT '',
                query TEXT NOT NULL,
                mode TEXT NOT NULL DEFAULT 'standard',
                status TEXT NOT NULL DEFAULT 'running',
                plan_json TEXT NOT NULL DEFAULT '[]',
                sources_json TEXT NOT NULL DEFAULT '[]',
                report_md TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS mcp_servers (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL UNIQUE,
                transport TEXT NOT NULL DEFAULT 'stdio',
                command_or_url TEXT NOT NULL,
                args_json TEXT NOT NULL DEFAULT '[]',
                cwd TEXT NOT NULL DEFAULT '',
                enabled INTEGER NOT NULL DEFAULT 1,
                approved INTEGER NOT NULL DEFAULT 0,
                timeout_sec INTEGER NOT NULL DEFAULT 20,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS jobs (
                id TEXT PRIMARY KEY,
                kind TEXT NOT NULL,
                target TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'queued',
                progress INTEGER NOT NULL DEFAULT 0,
                message TEXT NOT NULL DEFAULT '',
                result_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS audit_logs (
                id TEXT PRIMARY KEY,
                event_type TEXT NOT NULL,
                actor TEXT NOT NULL DEFAULT 'user',
                target TEXT NOT NULL DEFAULT '',
                detail TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS providers (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                provider_type TEXT NOT NULL,
                base_url TEXT NOT NULL DEFAULT '',
                api_key_enc TEXT NOT NULL DEFAULT '',
                default_model TEXT NOT NULL DEFAULT '',
                models_json TEXT NOT NULL DEFAULT '[]',
                enabled INTEGER NOT NULL DEFAULT 1,
                is_local INTEGER NOT NULL DEFAULT 0,
                last_status TEXT NOT NULL DEFAULT 'untested',
                last_error TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS book_bookmarks (
                id TEXT PRIMARY KEY,
                book_id TEXT NOT NULL,
                page_num INTEGER NOT NULL,
                label TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS memory_tombstones (
                user_id TEXT NOT NULL,
                content_hash TEXT NOT NULL,
                created_at TEXT NOT NULL,
                PRIMARY KEY (user_id, content_hash)
            );
            """
        )
        # Safe additive migrations for existing DBs
        migrations = (
            "ALTER TABLE threads ADD COLUMN temporary INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE threads ADD COLUMN provider_id TEXT",
            "ALTER TABLE threads ADD COLUMN model_id TEXT",
            "ALTER TABLE memories ADD COLUMN category TEXT NOT NULL DEFAULT 'episodic'",
            "ALTER TABLE memories ADD COLUMN project_scope TEXT NOT NULL DEFAULT 'global'",
            "ALTER TABLE memories ADD COLUMN content_hash TEXT NOT NULL DEFAULT ''",
            "ALTER TABLE books_catalog ADD COLUMN file_size INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE books_catalog ADD COLUMN mtime_ns INTEGER NOT NULL DEFAULT 0",
        )
        for stmt in migrations:
            parts = stmt.split()
            table, column = parts[2], parts[5]
            columns = {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
            if column not in columns:
                conn.execute(stmt)
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_confirmation_status ON pending_confirmations(status, created_at)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_memories_category ON memories(user_id, category, created_at)"
        )
        conn.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_memories_dedup ON memories(user_id, content_hash) WHERE content_hash <> ''"
        )
        conn.commit()
    finally:
        conn.close()


_db_initialized_paths: set[str] = set()
_db_initialization_lock = threading.RLock()


@contextmanager
def get_conn(db_path: Path | None = None) -> Iterator[sqlite3.Connection]:
    db_path = db_path or _sqlite_override.get()
    from ..persistence.postgres import database_url, transaction

    if db_path is None and database_url():
        with transaction(database_url()) as connection:
            yield connection
        return
    db_path = db_path if db_path is not None else DB_PATH
    key = str(db_path.resolve())
    with _db_initialization_lock:
        if key not in _db_initialized_paths or not db_path.exists():
            init_db(db_path)
            _db_initialized_paths.add(key)
    conn = sqlite3.connect(db_path, check_same_thread=False, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON;")
    try:
        yield conn
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()


# ============================================================
# THREADS & MESSAGES
# ============================================================


def create_thread(
    title: str = "New Chat",
    model_choice: str = "2",
    thread_id: str | None = None,
    db_path: Path | None = None,
) -> dict[str, Any]:
    tid = thread_id or str(uuid.uuid4())
    now = _utc_now()
    with get_conn(db_path) as conn:
        conn.execute(
            "INSERT INTO threads (id, title, model_choice, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
            (tid, title, model_choice, now, now),
        )
    return {
        "id": tid,
        "title": title,
        "model_choice": model_choice,
        "created_at": now,
        "updated_at": now,
        "message_count": 0,
    }


def list_threads(db_path: Path | None = None) -> list[dict[str, Any]]:
    with get_conn(db_path) as conn:
        rows = conn.execute(
            """
            SELECT t.id, t.title, t.model_choice, t.created_at, t.updated_at,
                   COUNT(m.id) AS message_count
            FROM threads t
            LEFT JOIN messages m ON m.thread_id = t.id
            GROUP BY t.id
            ORDER BY t.updated_at DESC
            """
        ).fetchall()
    return [dict(r) for r in rows]


def get_thread(thread_id: str, db_path: Path | None = None) -> dict[str, Any] | None:
    with get_conn(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM threads WHERE id = ?", (thread_id,)
        ).fetchone()
        if not row:
            return None
        msgs = conn.execute(
            "SELECT * FROM messages WHERE thread_id = ? ORDER BY created_at ASC",
            (thread_id,),
        ).fetchall()
    thread = dict(row)
    thread["messages"] = [_row_to_message(m) for m in msgs]
    return thread


def recent_messages(
    thread_id: str, limit: int = 10, db_path: Path | None = None
) -> list[dict[str, Any]]:
    with get_conn(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM messages WHERE thread_id = ? ORDER BY created_at DESC, id DESC LIMIT ?",
            (thread_id, max(0, min(limit, 100))),
        ).fetchall()
    return [_row_to_message(row) for row in reversed(rows)]


def store_thread_model(
    thread_id: str, provider_id: str | None, model_id: str | None
) -> None:
    with get_conn() as conn:
        conn.execute(
            "UPDATE threads SET provider_id=?, model_id=? WHERE id=?",
            (provider_id, model_id, thread_id),
        )


def update_thread(
    thread_id: str,
    title: str | None = None,
    model_choice: str | None = None,
    db_path: Path | None = None,
) -> dict[str, Any] | None:
    now = _utc_now()
    with get_conn(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM threads WHERE id = ?", (thread_id,)
        ).fetchone()
        if not row:
            return None
        new_title = title if title is not None else row["title"]
        new_model = model_choice if model_choice is not None else row["model_choice"]
        conn.execute(
            "UPDATE threads SET title = ?, model_choice = ?, updated_at = ? WHERE id = ?",
            (new_title, new_model, now, thread_id),
        )
    return get_thread(thread_id, db_path)


def delete_thread(thread_id: str, db_path: Path | None = None) -> bool:
    with get_conn(db_path) as conn:
        cur = conn.execute("DELETE FROM threads WHERE id = ?", (thread_id,))
        return cur.rowcount > 0


def add_message(
    thread_id: str,
    role: str,
    content: str,
    citations: list[dict[str, Any]] | None = None,
    pipeline_steps: list[dict[str, Any]] | None = None,
    attachments: list[dict[str, Any]] | None = None,
    stopped: bool = False,
    db_path: Path | None = None,
) -> dict[str, Any]:
    msg_id = str(uuid.uuid4())
    now = _utc_now()
    citations_json = json.dumps(citations or [])
    pipeline_json = json.dumps(pipeline_steps or [])
    attachments_json = json.dumps(attachments or [])

    with get_conn(db_path) as conn:
        exists = conn.execute(
            "SELECT id, title FROM threads WHERE id = ?", (thread_id,)
        ).fetchone()
        if not exists:
            conn.execute(
                "INSERT INTO threads (id, title, model_choice, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
                (thread_id, "New Chat", "2", now, now),
            )
            current_title = "New Chat"
        else:
            current_title = exists["title"]

        conn.execute(
            """
            INSERT INTO messages (id, thread_id, role, content, citations_json, pipeline_json, attachments_json, stopped, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                msg_id,
                thread_id,
                role,
                content,
                citations_json,
                pipeline_json,
                attachments_json,
                int(stopped),
                now,
            ),
        )

        # Auto-title thread from first user message
        if role == "user" and current_title == "New Chat" and content.strip():
            auto_title = content.strip().splitlines()[0][:60]
            conn.execute(
                "UPDATE threads SET title = ?, updated_at = ? WHERE id = ?",
                (auto_title, now, thread_id),
            )
        else:
            conn.execute(
                "UPDATE threads SET updated_at = ? WHERE id = ?", (now, thread_id)
            )

    return {
        "id": msg_id,
        "thread_id": thread_id,
        "role": role,
        "content": content,
        "citations": citations or [],
        "pipeline_steps": pipeline_steps or [],
        "attachments": attachments or [],
        "stopped": stopped,
        "created_at": now,
    }


def _row_to_message(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "thread_id": row["thread_id"],
        "role": row["role"],
        "content": row["content"],
        "citations": json.loads(row["citations_json"] or "[]"),
        "pipeline_steps": json.loads(row["pipeline_json"] or "[]"),
        "attachments": json.loads(row["attachments_json"] or "[]"),
        "stopped": bool(row["stopped"]),
        "created_at": row["created_at"],
    }


# ============================================================
# MEMORIES (LOCAL FALLBACK & AUDIT)
# ============================================================


def memory_content_hash(content: str) -> str:
    return hashlib.sha256(
        " ".join(content.casefold().split()).encode("utf-8")
    ).hexdigest()


def save_local_memory(
    user_id: str,
    content: str,
    source: str = "conversation",
    synced_to_mem0: bool = False,
    db_path: Path | None = None,
    category: str = "episodic",
    project_scope: str = "global",
) -> dict[str, Any]:
    mem_id, now = str(uuid.uuid4()), _utc_now()
    digest = memory_content_hash(content)
    with get_conn(db_path) as conn:
        existing = conn.execute(
            "SELECT * FROM memories WHERE user_id=? AND (content_hash=? OR content=?)",
            (user_id, digest, content),
        ).fetchone()
        if existing:
            return {
                **dict(existing),
                "synced_to_mem0": bool(existing["synced_to_mem0"]),
                "deduplicated": True,
            }
        result = conn.execute(
            """INSERT INTO memories(id,user_id,content,source,synced_to_mem0,created_at,category,project_scope,content_hash)
               VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT DO NOTHING""",
            (
                mem_id,
                user_id,
                content,
                source,
                int(synced_to_mem0),
                now,
                category,
                project_scope,
                digest,
            ),
        )
        conn.execute(
            "DELETE FROM memory_tombstones WHERE user_id=? AND content_hash=?",
            (user_id, digest),
        )
        if result.rowcount == 0:
            existing = conn.execute(
                "SELECT * FROM memories WHERE user_id=? AND content_hash=?",
                (user_id, digest),
            ).fetchone()
            return {
                **dict(existing),
                "synced_to_mem0": bool(existing["synced_to_mem0"]),
                "deduplicated": True,
            }
    return {
        "id": mem_id,
        "user_id": user_id,
        "content": content,
        "source": source,
        "synced_to_mem0": synced_to_mem0,
        "created_at": now,
        "category": category,
        "project_scope": project_scope,
        "deduplicated": False,
    }


def list_local_memories(
    user_id: str, query: str = "", limit: int = 50, db_path: Path | None = None
) -> list[dict[str, Any]]:
    with get_conn(db_path) as conn:
        if query.strip():
            like = f"%{query.strip()}%"
            rows = conn.execute(
                "SELECT * FROM memories WHERE user_id = ? AND content LIKE ? ORDER BY created_at DESC LIMIT ?",
                (user_id, like, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM memories WHERE user_id = ? ORDER BY created_at DESC LIMIT ?",
                (user_id, limit),
            ).fetchall()
    return [
        {
            "id": r["id"],
            "user_id": r["user_id"],
            "content": r["content"],
            "source": r["source"],
            "synced_to_mem0": bool(r["synced_to_mem0"]),
            "created_at": r["created_at"],
        }
        for r in rows
    ]


def delete_local_memory(memory_id: str, db_path: Path | None = None) -> bool:
    with get_conn(db_path) as conn:
        row = conn.execute("SELECT * FROM memories WHERE id=?", (memory_id,)).fetchone()
        if not row:
            return False
        digest = row["content_hash"] or memory_content_hash(row["content"])
        conn.execute(
            "INSERT INTO memory_tombstones(user_id,content_hash,created_at) VALUES(?,?,?) ON CONFLICT DO NOTHING",
            (row["user_id"], digest, _utc_now()),
        )
        conn.execute("DELETE FROM memories WHERE id=?", (memory_id,))
        return True


def deleted_memory_hashes(user_id: str) -> set[str]:
    with get_conn() as conn:
        return {
            row["content_hash"]
            for row in conn.execute(
                "SELECT content_hash FROM memory_tombstones WHERE user_id=?", (user_id,)
            )
        }


# ============================================================
# PENDING TOOL CONFIRMATIONS
# ============================================================


def create_confirmation(
    thread_id: str,
    tool_name: str,
    args: dict[str, Any],
    summary: str,
    db_path: Path | None = None,
) -> dict[str, Any]:
    cid = str(uuid.uuid4())
    now = _utc_now()
    with get_conn(db_path) as conn:
        conn.execute(
            """
            INSERT INTO pending_confirmations (id, thread_id, tool_name, args_json, summary, status, created_at)
            VALUES (?, ?, ?, ?, ?, 'pending', ?)
            """,
            (cid, thread_id, tool_name, json.dumps(args), summary, now),
        )
    return {
        "id": cid,
        "thread_id": thread_id,
        "tool_name": tool_name,
        "args": args,
        "summary": summary,
        "status": "pending",
        "created_at": now,
    }


def get_confirmation(
    confirmation_id: str, db_path: Path | None = None
) -> dict[str, Any] | None:
    with get_conn(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM pending_confirmations WHERE id = ?", (confirmation_id,)
        ).fetchone()
    if not row:
        return None
    return {
        "id": row["id"],
        "thread_id": row["thread_id"],
        "tool_name": row["tool_name"],
        "args": json.loads(row["args_json"]),
        "summary": row["summary"],
        "status": row["status"],
        "result_text": row["result_text"],
        "created_at": row["created_at"],
    }


def resolve_confirmation(
    confirmation_id: str,
    status: str,
    result_text: str = "",
    db_path: Path | None = None,
) -> dict[str, Any] | None:
    with get_conn(db_path) as conn:
        conn.execute(
            "UPDATE pending_confirmations SET status = ?, result_text = ? WHERE id = ?",
            (status, result_text, confirmation_id),
        )
    return get_confirmation(confirmation_id, db_path)


def claim_confirmation(
    confirmation_id: str, approved: bool, db_path: Path | None = None
) -> dict[str, Any] | None:
    """Reserve a pending action atomically so concurrent approvals cannot replay it."""
    with get_conn(db_path) as conn:
        result = conn.execute(
            "UPDATE pending_confirmations SET status=? WHERE id=? AND status='pending'",
            ("executing" if approved else "rejected", confirmation_id),
        )
        if result.rowcount != 1:
            return None
    return get_confirmation(confirmation_id, db_path)
