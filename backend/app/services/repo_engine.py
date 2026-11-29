"""Code Archaeologist: repository catalog, AST symbol indexing, deterministic search, and git history."""

from __future__ import annotations

import ast
import json
import os
import re
import subprocess
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..core.config import REPOS_DIR
from ..core.db import get_conn
from ..core.security import managed_path, protected_component

IGNORE_DIRS = {
    ".git",
    "node_modules",
    "__pycache__",
    "dist",
    "build",
    ".venv",
    "venv",
    ".next",
    "target",
}
TEXT_EXTS = {
    ".py",
    ".ts",
    ".tsx",
    ".js",
    ".jsx",
    ".rs",
    ".go",
    ".c",
    ".cpp",
    ".h",
    ".hpp",
    ".java",
    ".md",
    ".json",
    ".yaml",
    ".yml",
    ".toml",
    ".sql",
    ".sh",
    ".ps1",
}


def _git_info(repo_dir: Path) -> dict[str, Any]:
    info = {"origin_url": "", "branch": "", "commit_sha": "", "is_dirty": False}
    if not (repo_dir / ".git").exists():
        return info
    try:
        info["branch"] = subprocess.check_output(
            [
                "git",
                "-c",
                f"safe.directory={repo_dir}",
                "-C",
                str(repo_dir),
                "rev-parse",
                "--abbrev-ref",
                "HEAD",
            ],
            text=True,
            timeout=3,
            stderr=subprocess.DEVNULL,
        ).strip()
        info["commit_sha"] = subprocess.check_output(
            [
                "git",
                "-c",
                f"safe.directory={repo_dir}",
                "-C",
                str(repo_dir),
                "rev-parse",
                "--short",
                "HEAD",
            ],
            text=True,
            timeout=3,
            stderr=subprocess.DEVNULL,
        ).strip()
        info["origin_url"] = subprocess.check_output(
            [
                "git",
                "-c",
                f"safe.directory={repo_dir}",
                "-C",
                str(repo_dir),
                "config",
                "--get",
                "remote.origin.url",
            ],
            text=True,
            timeout=3,
            stderr=subprocess.DEVNULL,
        ).strip()
        dirty = subprocess.check_output(
            [
                "git",
                "-c",
                f"safe.directory={repo_dir}",
                "-C",
                str(repo_dir),
                "status",
                "--porcelain",
            ],
            text=True,
            timeout=3,
            stderr=subprocess.DEVNULL,
        ).strip()
        info["is_dirty"] = bool(dirty)
    except Exception:
        pass
    return info


def sync_repos_catalog() -> list[dict[str, Any]]:
    REPOS_DIR.mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone.utc).isoformat()

    for d in sorted(REPOS_DIR.iterdir()):
        if not d.is_dir():
            continue
        local_path = str(d.resolve())
        g = _git_info(d)
        langs: dict[str, int] = {}
        for root, dirs, files in os.walk(d):
            dirs[:] = [x for x in dirs if x not in IGNORE_DIRS]
            for fn in files:
                ext = Path(fn).suffix.lower()
                if ext in TEXT_EXTS:
                    langs[ext] = langs.get(ext, 0) + 1

        with get_conn() as conn:
            existing = conn.execute(
                "SELECT id FROM repos_catalog WHERE local_path = ?", (local_path,)
            ).fetchone()
            rid = existing["id"] if existing else str(uuid.uuid4())
            if existing:
                conn.execute(
                    """
                    UPDATE repos_catalog
                    SET name=?, origin_url=?, branch=?, commit_sha=?, is_dirty=?, languages_json=?, updated_at=?
                    WHERE id=?
                    """,
                    (
                        d.name,
                        g["origin_url"],
                        g["branch"],
                        g["commit_sha"],
                        int(g["is_dirty"]),
                        json.dumps(langs),
                        now,
                        rid,
                    ),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO repos_catalog (id, name, origin_url, local_path, branch, commit_sha, is_dirty, languages_json, status, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'registered', ?)
                    """,
                    (
                        rid,
                        d.name,
                        g["origin_url"],
                        local_path,
                        g["branch"],
                        g["commit_sha"],
                        int(g["is_dirty"]),
                        json.dumps(langs),
                        now,
                    ),
                )

    return list_repos_catalog()


def list_repos_catalog() -> list[dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute("SELECT * FROM repos_catalog ORDER BY name ASC").fetchall()
    return [
        {
            "id": r["id"],
            "name": r["name"],
            "origin_url": r["origin_url"],
            "local_path": r["local_path"],
            "branch": r["branch"],
            "commit_sha": r["commit_sha"],
            "is_dirty": bool(r["is_dirty"]),
            "languages": json.loads(r["languages_json"] or "{}"),
            "status": r["status"],
            "updated_at": r["updated_at"],
        }
        for r in rows
    ]


def get_repo(repo_id_or_name: str) -> dict[str, Any] | None:
    repos = list_repos_catalog() or sync_repos_catalog()
    q = repo_id_or_name.strip().lower()
    for r in repos:
        if r["id"] == repo_id_or_name or r["name"].lower() == q:
            return r
    return None


def list_repo_tree_children(
    repo_id_or_name: str, rel_dir: str = ""
) -> list[dict[str, Any]]:
    """Lazy directory listing for VS Code-style tree (immediate children only)."""
    repo = get_repo(repo_id_or_name)
    if not repo:
        raise FileNotFoundError(f"Repository '{repo_id_or_name}' not found.")
    root = Path(repo["local_path"]).resolve()
    target = managed_path(root, rel_dir or ".", allow_root=True)
    if target != root and root not in target.parents:
        raise PermissionError("Path traversal outside repository root denied.")
    if not target.is_dir():
        return []

    dirs_out: list[dict[str, Any]] = []
    files_out: list[dict[str, Any]] = []
    for entry in sorted(target.iterdir(), key=lambda p: p.name.lower()):
        if (
            entry.name in IGNORE_DIRS
            or protected_component(entry.name)
            or root not in entry.resolve().parents
        ):
            continue
        rel = str(entry.relative_to(root)).replace("\\", "/")
        if entry.is_dir():
            dirs_out.append({"name": entry.name, "path": rel, "kind": "dir"})
        elif entry.is_file() and entry.suffix.lower() in TEXT_EXTS:
            files_out.append(
                {
                    "name": entry.name,
                    "path": rel,
                    "kind": "file",
                    "size": entry.stat().st_size,
                }
            )
    return dirs_out + files_out


def list_repo_files(repo_id_or_name: str, limit: int = 300) -> list[str]:
    repo = get_repo(repo_id_or_name)
    if not repo:
        raise FileNotFoundError(f"Repository '{repo_id_or_name}' not found.")
    root_dir = Path(repo["local_path"])
    results: list[str] = []
    for root, dirs, files in os.walk(root_dir):
        dirs[:] = sorted(d for d in dirs if d not in IGNORE_DIRS)
        for fn in sorted(files):
            fp = Path(root) / fn
            if (
                fp.suffix.lower() in TEXT_EXTS
                and not protected_component(fp.name)
                and root_dir.resolve() in fp.resolve().parents
            ):
                results.append(str(fp.relative_to(root_dir)).replace("\\", "/"))
                if len(results) >= limit:
                    return results
    return results


def read_repo_file_lines(
    repo_id_or_name: str, rel_path: str, start_line: int = 1, end_line: int = 120
) -> dict[str, Any]:
    repo = get_repo(repo_id_or_name)
    if not repo:
        raise FileNotFoundError(f"Repository '{repo_id_or_name}' not found.")
    root = Path(repo["local_path"]).resolve()
    target = managed_path(root, rel_path)
    if root not in target.parents and target != root:
        raise PermissionError("Path traversal outside repository root denied.")
    if not target.is_file():
        raise FileNotFoundError(f"File not found: {rel_path}")
    if any(part.lower() in {".env", ".git"} for part in target.parts):
        raise PermissionError("Protected file denied.")

    if target.stat().st_size > 2_000_000:
        raise ValueError("Source file exceeds the 2 MB inspection limit.")
    lines = target.read_text(encoding="utf-8", errors="replace").splitlines()
    s = max(1, start_line)
    e = min(len(lines), max(s, end_line), s + 999)
    excerpt = "\n".join(f"{i}: {lines[i - 1]}" for i in range(s, e + 1))
    return {
        "repo": repo["name"],
        "path": rel_path,
        "start_line": s,
        "end_line": e,
        "total_lines": len(lines),
        "content": excerpt,
    }


def extract_python_symbols(file_path: Path) -> list[dict[str, Any]]:
    try:
        src = file_path.read_text(encoding="utf-8", errors="ignore")
        tree = ast.parse(src)
    except Exception:
        return []
    symbols: list[dict[str, Any]] = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            kind = "class" if isinstance(node, ast.ClassDef) else "function"
            symbols.append(
                {
                    "name": node.name,
                    "kind": kind,
                    "start_line": node.lineno,
                    "end_line": getattr(node, "end_lineno", node.lineno),
                }
            )
    return symbols


def search_repo_identifiers(
    repo_id_or_name: str, pattern: str, max_hits: int = 25
) -> list[dict[str, Any]]:
    """Fast deterministic regex/identifier search across original repository files with exact line numbers."""
    repo = get_repo(repo_id_or_name)
    if not repo:
        raise FileNotFoundError(f"Repository '{repo_id_or_name}' not found.")
    root_dir = Path(repo["local_path"]).resolve()
    regex = re.compile(re.escape(pattern), re.IGNORECASE)
    hits: list[dict[str, Any]] = []

    for root, dirs, files in os.walk(root_dir):
        dirs[:] = [d for d in dirs if d not in IGNORE_DIRS]
        for fn in files:
            fp = Path(root) / fn
            if protected_component(fp.name) or root_dir not in fp.resolve().parents:
                continue
            if fp.suffix.lower() not in TEXT_EXTS or fp.stat().st_size > 250_000:
                continue
            rel = str(fp.relative_to(root_dir)).replace("\\", "/")
            try:
                for lineno, line in enumerate(
                    fp.read_text(encoding="utf-8", errors="ignore").splitlines(), 1
                ):
                    if regex.search(line):
                        hits.append(
                            {
                                "repo": repo["name"],
                                "path": rel,
                                "line": lineno,
                                "text": line.strip()[:220],
                            }
                        )
                        if len(hits) >= max_hits:
                            return hits
            except Exception:
                continue
    return hits


def get_repo_git_log(repo_id_or_name: str, limit: int = 12) -> list[str]:
    repo = get_repo(repo_id_or_name)
    if not repo:
        raise FileNotFoundError(f"Repository '{repo_id_or_name}' not found.")
    root = Path(repo["local_path"])
    if not (root / ".git").exists():
        return []
    try:
        out = subprocess.check_output(
            [
                "git",
                "-c",
                f"safe.directory={root}",
                "-C",
                str(root),
                "log",
                f"-n{limit}",
                "--oneline",
            ],
            text=True,
            timeout=4,
            stderr=subprocess.DEVNULL,
        )
        return [line.strip() for line in out.splitlines() if line.strip()]
    except Exception:
        return []


def _build_repo_overview_evidence(
    repo: dict[str, Any],
) -> tuple[str, list[dict[str, Any]]]:
    """Build deterministic repository map + README/manifest/entry-point excerpts for a specific repo."""
    children = list_repo_tree_children(repo["id"], "")
    tree_summary = "\n".join(
        f"{'[DIR] ' if c['kind'] == 'dir' else '[FILE] '}{c['path']}"
        for c in children[:40]
    )

    evidence: list[str] = [
        f"[{repo['name']} — Top-Level Structure (branch={repo.get('branch')}, commit={repo.get('commit_sha')})]\n{tree_summary}"
    ]
    citations: list[dict[str, Any]] = []

    priority_files = [
        "README.md",
        "readme.md",
        "package.json",
        "pyproject.toml",
        "Cargo.toml",
        "requirements.txt",
        "index.js",
        "index.ts",
        "main.py",
        "app.py",
        "src/App.tsx",
        "src/App.jsx",
        "src/App.js",
        "src/index.tsx",
        "src/index.js",
        "src/main.tsx",
        "src/main.py",
        "src/main.rs",
    ]
    all_files = set(list_repo_files(repo["id"], limit=300))
    chosen: list[str] = [pf for pf in priority_files if pf in all_files]
    if len(chosen) < 3:
        for f in sorted(all_files):
            if f not in chosen and not f.endswith((".lock", ".svg", ".png")):
                chosen.append(f)
            if len(chosen) >= 4:
                break

    total_chars = len(evidence[0])
    for rel in chosen[:5]:
        if total_chars > 5200:
            break
        try:
            excerpt = read_repo_file_lines(repo["id"], rel, 1, 70)
            block = f"[{repo['name']}/{rel} L1-L{excerpt['end_line']}]\n{excerpt['content'][:1400]}"
            evidence.append(block)
            total_chars += len(block)
            citations.append(
                {
                    "type": "repo",
                    "title": f"{repo['name']}/{rel}",
                    "source": f"{rel}:1-{excerpt['end_line']}",
                    "pages": [],
                    "url": None,
                    "snippet": excerpt["content"][:220],
                }
            )
        except Exception:
            continue

    return "CODEBASE CONTEXT:\n\n" + "\n\n".join(evidence), citations


def query_code_archaeologist(
    query: str, repo_name: str | None = None
) -> tuple[str, list[dict[str, Any]]]:
    """Combine exact identifier search + deterministic repo map + original source reading."""
    repos = sync_repos_catalog()
    target_repos = [get_repo(repo_name)] if repo_name else repos
    target_repos = [r for r in target_repos if r is not None]
    if not target_repos:
        return "CODEBASE CONTEXT:\n\n[No repositories registered in repos/]", []

    # If user asks about architecture/overview/entry point of a specific repo, inspect its actual tree/manifests/entry files
    is_overview = bool(
        re.search(
            r"\b(architecture|overview|structure|entry\s*point|how does this|explain this repo|what is this)\b",
            query,
            re.IGNORECASE,
        )
    )
    if repo_name and is_overview:
        return _build_repo_overview_evidence(target_repos[0])

    stop_words = {
        "how",
        "does",
        "what",
        "where",
        "the",
        "this",
        "code",
        "work",
        "explain",
        "repo",
        "architecture",
        "project",
        "active",
        "file",
    }
    terms = [
        t
        for t in re.findall(r"[A-Za-z_][A-Za-z0-9_]{2,}", query)
        if t.lower() not in stop_words
    ]
    all_hits: list[dict[str, Any]] = []
    for r in target_repos[:4]:
        for term in terms[:3]:
            all_hits.extend(search_repo_identifiers(r["id"], term, max_hits=5))

    if not all_hits:
        if repo_name:
            return _build_repo_overview_evidence(target_repos[0])
        return (
            "CODEBASE CONTEXT:\n\n[No exact identifier matches found in local repositories.]",
            [],
        )

    evidence: list[str] = []
    citations: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for h in all_hits[:6]:
        key = (h["repo"], h["path"])
        if key in seen:
            continue
        seen.add(key)
        try:
            excerpt = read_repo_file_lines(
                h["repo"], h["path"], max(1, h["line"] - 10), h["line"] + 25
            )
            evidence.append(
                f"[{h['repo']}/{h['path']} L{excerpt['start_line']}-L{excerpt['end_line']}]\n{excerpt['content']}"
            )
            citations.append(
                {
                    "type": "repo",
                    "title": f"{h['repo']}/{h['path']}",
                    "source": f"{h['path']}:{excerpt['start_line']}-{excerpt['end_line']}",
                    "pages": [],
                    "url": None,
                    "snippet": h["text"],
                }
            )
        except Exception:
            continue

    return "CODEBASE CONTEXT:\n\n" + "\n\n".join(evidence), citations
