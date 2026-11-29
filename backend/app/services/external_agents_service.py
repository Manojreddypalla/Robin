"""External CLI coding agent adapters (Codex CLI, Gemini CLI, Claude Code)."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

from ..core.config import REPOS_DIR, WORKSPACE_DIR
from ..core.processes import run_process

AGENT_DEFS = {
    "codex": {"binary": "codex", "label": "OpenAI Codex CLI"},
    "gemini": {"binary": "gemini", "label": "Gemini CLI"},
    "claude": {"binary": "claude", "label": "Claude Code CLI"},
}


def detect_external_agents() -> list[dict[str, Any]]:
    results = []
    for agent_id, meta in AGENT_DEFS.items():
        path = shutil.which(meta["binary"])
        results.append(
            {
                "id": agent_id,
                "label": meta["label"],
                "installed": bool(path),
                "executable": path or "",
            }
        )
    return results


def _validate_workdir(workdir: str | None) -> Path:
    WORKSPACE_DIR.mkdir(parents=True, exist_ok=True)
    if not workdir or workdir.strip() in ("", "."):
        return WORKSPACE_DIR.resolve()
    cand = Path(workdir).resolve()
    allowed = [WORKSPACE_DIR.resolve(), REPOS_DIR.resolve()]
    if not any(cand == r or r in cand.parents for r in allowed):
        raise PermissionError(
            "External agent working directory must be inside workspace/ or repos/."
        )
    if not cand.exists() or not cand.is_dir():
        raise FileNotFoundError(f"Working directory not found: {workdir}")
    return cand


def run_external_agent(
    agent_id: str,
    prompt: str,
    workdir: str | None = None,
    confirmed: bool = False,
) -> dict[str, Any]:
    if agent_id not in AGENT_DEFS:
        raise ValueError(f"Unknown external agent: {agent_id}")
    binary = shutil.which(AGENT_DEFS[agent_id]["binary"])
    if not binary:
        raise RuntimeError(f"{AGENT_DEFS[agent_id]['label']} is not installed on PATH.")

    target_dir = _validate_workdir(workdir)
    if not confirmed:
        return {
            "requires_confirmation": True,
            "agent_id": agent_id,
            "workdir": str(target_dir),
            "summary": f"Approve running `{AGENT_DEFS[agent_id]['label']}` in `{target_dir}`?",
        }

    if agent_id == "codex":
        cmd = [binary, "exec", "--skip-git-repo-check", prompt]
    elif agent_id == "gemini":
        cmd = [binary, "-p", prompt]
    else:
        cmd = [binary, "-p", prompt]

    result = run_process(cmd, target_dir, timeout=90)
    return {
        "requires_confirmation": False,
        "agent_id": agent_id,
        "workdir": str(target_dir),
        **result,
    }
