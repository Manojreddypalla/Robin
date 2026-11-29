"""Shared credential redaction and managed-path authorization."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Iterable

_CREDENTIAL = re.compile(r"(?:AIza[\w-]{15,}|(?:sk-|nvapi-)[\w-]{12,})")


def redact(value: object, secrets: Iterable[str] = ()) -> str:
    text = str(value)
    for secret in sorted((s for s in secrets if s), key=len, reverse=True):
        text = text.replace(secret, "[redacted]")
    text = _CREDENTIAL.sub("[redacted]", text)
    text = re.sub(
        r"(?i)(authorization\s*[:=]\s*(?:bearer\s+)?)[^\s,;]+", r"\1[redacted]", text
    )
    text = re.sub(
        r"(?i)((?:api[_-]?key|access_token|password|secret)\s*[=:]\s*)[^\s&\"'<>]+",
        r"\1[redacted]",
        text,
    )
    return text


def protected_component(name: str) -> bool:
    lowered = name.lower()
    return (
        lowered in {".git", ".ssh", "id_rsa", "id_ed25519"}
        or lowered == ".env"
        or lowered.startswith(".env.")
        or lowered.endswith((".pem", ".key"))
    )


def managed_path(root: Path, relative_path: str, allow_root: bool = False) -> Path:
    root = root.resolve()
    candidate = Path(relative_path)
    if candidate.is_absolute() or candidate.drive or ":" in relative_path:
        raise PermissionError(
            "A relative path inside the selected workspace is required."
        )
    if any(protected_component(part) for part in candidate.parts):
        raise PermissionError("Protected file or directory.")
    result = (root / candidate).resolve()
    if result == root and allow_root:
        return result
    if root not in result.parents:
        raise PermissionError("Path is outside the selected workspace.")
    if any(protected_component(part) for part in result.relative_to(root).parts):
        raise PermissionError("Protected file or directory.")
    return result
