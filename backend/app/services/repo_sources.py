"""Local GitIngest extraction with original-file identities and bounded snapshots."""

from __future__ import annotations

import ast
import hashlib
import json
import os
import re
import tempfile
import sys
from pathlib import Path

from ..core.runtime import RunCancelled
from ..core.security import managed_path, protected_component
from ..core.config import ROOT_DIR
from ..core.processes import run_process

SKIP_DIRS = {
    ".git",
    ".opencode",
    ".codex",
    ".claude",
    "node_modules",
    "venv",
    ".venv",
    "__pycache__",
    "dist",
    "build",
    "target",
    ".next",
    ".rebuild",
    ".idea",
    ".vs",
}
SKIP_FILES = {"opencode.json", "opencode.jsonc"}
MAX_FILES = 3000
MAX_BYTES = 24_000_000


def extract_repository(root: Path, destination: Path, cancel=None) -> dict:
    """Run the actual pinned library against a bounded, credential-filtered copy.

    GitIngest decides which staged source files are included. Original paths and
    line numbers are retained separately from its flattened presentation digest.
    """
    root = root.resolve()
    destination.mkdir(parents=True, exist_ok=True)
    offered = {}
    total = 0
    truncated = False
    with tempfile.TemporaryDirectory(prefix="robin-gitingest-") as temp:
        stage = Path(temp)
        visited = set()
        for directory, dirs, files in os.walk(root, followlinks=False):
            resolved = Path(directory).resolve()
            if resolved in visited or len(Path(directory).relative_to(root).parts) > 20:
                dirs[:] = []
                continue
            visited.add(resolved)
            dirs[:] = sorted(
                d
                for d in dirs
                if d not in SKIP_DIRS
                and not protected_component(d)
                and not (Path(directory) / d).is_symlink()
                and root in (Path(directory) / d).resolve().parents
            )
            for name in sorted(files):
                if cancel and cancel.is_set():
                    raise RunCancelled()
                if protected_component(name) or name in SKIP_FILES:
                    continue
                original = Path(directory) / name
                if original.is_symlink() or root not in original.resolve().parents:
                    continue
                if original.stat().st_size > 200_000:
                    continue
                raw = original.read_bytes()
                try:
                    content = raw.decode("utf-8")
                except UnicodeDecodeError:
                    continue
                if b"\0" in raw:
                    continue
                if len(offered) >= MAX_FILES or total + len(raw) > MAX_BYTES:
                    truncated = True
                    break
                relative = original.relative_to(root).as_posix()
                copy = stage / relative
                copy.parent.mkdir(parents=True, exist_ok=True)
                copy.write_bytes(raw)
                offered[relative] = {
                    "sha256": hashlib.sha256(raw).hexdigest(),
                    "lines": len(content.splitlines()),
                    "bytes": len(raw),
                    "newline": "crlf"
                    if b"\r\n" in raw and raw.count(b"\n") == raw.count(b"\r\n")
                    else "lf",
                }
                total += len(raw)
            if truncated:
                break
        output = stage.parent / (stage.name + "-result.json")
        try:
            result = run_process(
                [
                    sys.executable,
                    "-B",
                    "-m",
                    "backend.app.services.repo_ingest_worker",
                    str(stage),
                    str(output),
                ],
                ROOT_DIR,
                timeout=90,
                max_output_bytes=32000,
                cancel_event=cancel,
            )
            if result["cancelled"]:
                raise RunCancelled()
            if result["exit_code"] != 0 or not output.is_file():
                raise RuntimeError(
                    "Pinned GitIngest extraction failed or timed out. Originals were preserved."
                )
            extracted = json.loads(output.read_text(encoding="utf-8"))
            summary, tree, digest = (
                extracted["summary"],
                extracted["tree"],
                extracted["digest"],
            )
        finally:
            output.unlink(missing_ok=True)
        included = set(re.findall(r"^FILE: (.+)$", digest, re.M))
        manifest = {}
        for relative in sorted(included.intersection(offered)):
            if cancel and cancel.is_set():
                raise RunCancelled()
            source = managed_path(stage, relative)
            target = managed_path(destination, relative)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(source.read_bytes())
            manifest[relative] = offered[relative]
        # Preserve ignore rules for tools, without treating them as source evidence.
        if (stage / ".gitignore").is_file() and not (
            destination / ".gitignore"
        ).exists():
            (destination / ".gitignore").write_bytes(
                (stage / ".gitignore").read_bytes()
            )
    fingerprint = hashlib.sha256(
        json.dumps(manifest, sort_keys=True).encode()
    ).hexdigest()
    return {
        "engine": "gitingest",
        "version": "0.3.1",
        "summary": summary,
        "tree": tree,
        "manifest": manifest,
        "fingerprint": fingerprint,
        "truncated": truncated,
        "bytes": total,
    }


def repository_documents(root: Path, cancel=None):
    from langchain_text_splitters import RecursiveCharacterTextSplitter

    with tempfile.TemporaryDirectory(prefix="robin-repo-index-") as temp:
        snapshot = Path(temp)
        extraction = extract_repository(root, snapshot, cancel)
        documents = []
        splitter = RecursiveCharacterTextSplitter(
            chunk_size=1200, chunk_overlap=150, add_start_index=True
        )
        for relative, record in extraction["manifest"].items():
            content = (snapshot / relative).read_text(encoding="utf-8")
            chunks = splitter.create_documents([content])
            for chunk in chunks:
                start = chunk.metadata["start_index"]
                chunk.metadata.update(
                    source=str(root.resolve() / relative),
                    repo_path=relative,
                    repo_root=str(root.resolve()),
                    type="repo",
                    ingestion_engine="gitingest",
                    content_hash=record["sha256"],
                    start_line=content[:start].count("\n") + 1,
                    end_line=content[: start + len(chunk.page_content)].count("\n") + 1,
                )
                chunk.metadata["end_line"] = min(
                    len(content.splitlines()) or 1, chunk.metadata["end_line"]
                )
                chunk.metadata.update(
                    file_name=Path(relative).name,
                    extension=Path(relative).suffix.lower(),
                )
            documents.extend(chunks)
        return extraction, documents


def source_map(snapshot: Path, manifest: dict, query: str, limit=6000) -> str:
    """Bounded structural orientation; original reads remain the citation source."""
    stop = {
        "the",
        "and",
        "this",
        "that",
        "with",
        "from",
        "what",
        "how",
        "explain",
        "please",
    }
    terms = set(
        term
        for term in re.findall(r"[A-Za-z_][A-Za-z_0-9]{2,}", query[:4000].lower())
        if term not in stop
    )
    terms = set(sorted(terms, key=len, reverse=True)[:12])
    entries = []
    for path in manifest:
        score = sum(term in path.lower() for term in terms)
        if Path(path).name.lower() in {
            "readme.md",
            "package.json",
            "pyproject.toml",
            "cargo.toml",
            "go.mod",
        }:
            score += 3
        definitions = []
        content = (snapshot / path).read_text(encoding="utf-8")
        score += min(8, sum(content.lower().count(term) for term in terms))
        if path.endswith(".py"):
            try:
                tree = ast.parse((snapshot / path).read_text(encoding="utf-8"))
                definitions = [
                    f"{node.name}:L{node.lineno}"
                    for node in ast.walk(tree)
                    if isinstance(
                        node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
                    )
                ][:20]
                score += sum(
                    any(term in name.lower() for term in terms) for name in definitions
                )
            except (SyntaxError, OSError):
                pass
        entries.append(
            (score, path + (" — " + ", ".join(definitions) if definitions else ""))
        )
    return "\n".join(item for _, item in sorted(entries, reverse=True))[:limit]


def vector_candidates(root: Path, manifest: dict, query: str) -> tuple[list[str], str]:
    """Treat semantic hits as file candidates; reject other repos and stale content."""
    import socket
    from urllib.parse import urlparse
    from ..core.config import get_settings
    from ..persistence.postgres import database_url
    from .rag_service import get_repo_vault

    if not database_url():
        parsed = urlparse(get_settings().qdrant_url)
        try:
            with socket.create_connection(
                (parsed.hostname, parsed.port or 6333), timeout=0.3
            ):
                pass
        except OSError:
            return (
                [],
                "Vector store unavailable; using GitIngest, lexical search and original files.",
            )
    try:
        documents = get_repo_vault().similarity_search(query, k=8)
        candidates = []
        for doc in documents:
            metadata = doc.metadata
            original = Path(metadata.get("source", ""))
            try:
                relative = original.resolve().relative_to(root.resolve()).as_posix()
            except (OSError, ValueError):
                continue
            record = manifest.get(relative)
            if (
                record
                and metadata.get("content_hash") == record["sha256"]
                and relative not in candidates
            ):
                candidates.append(relative)
        return (
            candidates,
            f"{len(candidates)} current, repository-scoped semantic file candidates.",
        )
    except Exception:
        return (
            [],
            "Semantic retrieval failed; using GitIngest, lexical search and original files.",
        )
