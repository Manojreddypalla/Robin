"""Isolate GitIngest's process-global logging setup from the application."""

from __future__ import annotations

import json
import sys
from importlib.metadata import version
from pathlib import Path


def main():
    if version("gitingest") != "0.3.1":
        raise RuntimeError("Robin requires the pinned gitingest==0.3.1 library.")
    from gitingest import ingest

    summary, tree, digest = ingest(
        sys.argv[1],
        max_file_size=200_000,
        exclude_patterns={".opencode", ".codex", ".claude", ".env*", "*.pem", "*.key"},
        output=None,
    )
    Path(sys.argv[2]).write_text(
        json.dumps({"summary": summary, "tree": tree, "digest": digest}),
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
