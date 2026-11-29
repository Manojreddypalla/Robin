"""Non-destructive SQLite -> PostgreSQL copy with dry-run, idempotency and checksums."""

from __future__ import annotations
import argparse
import hashlib
import json
import os
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sqlalchemy import select, func
from sqlalchemy.dialects.postgresql import insert
from backend.app.persistence.postgres import get_engine, check_schema
from backend.app.persistence.schema import application_metadata


def checksum(rows: list[dict]) -> str:
    canonical = sorted(
        json.dumps(row, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        for row in rows
    )
    return hashlib.sha256("\n".join(canonical).encode("utf-8")).hexdigest()


def migrate(source: Path, url: str, apply: bool = False) -> dict:
    source = source.resolve(strict=True)
    engine = get_engine(url)
    if (
        engine.url.database in {"postgres", "template0", "template1"}
        or "nexus" in (engine.url.database or "").lower()
    ):
        raise ValueError("Choose a dedicated Robin application database.")
    check_schema(url)
    metadata = application_metadata()
    with closing(
        sqlite3.connect(f"file:{source.as_posix()}?mode=ro", uri=True)
    ) as legacy:
        legacy.row_factory = sqlite3.Row
        legacy.execute("BEGIN")
        existing = {
            row[0]
            for row in legacy.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }
        data = {
            table.name: [
                dict(row) for row in legacy.execute(f'SELECT * FROM "{table.name}"')
            ]
            for table in metadata.sorted_tables
            if table.name in existing
        }
    report = {"mode": "apply" if apply else "dry_run", "tables": {}, "verified": False}
    with engine.begin() as destination:
        for table in metadata.sorted_tables:
            rows = data.get(table.name, [])
            columns = list(rows[0]) if rows else list(table.c.keys())
            count = destination.scalar(select(func.count()).select_from(table))
            expected = checksum(rows)
            if count:
                present = [
                    dict(row)
                    for row in destination.execute(
                        select(*(table.c[name] for name in columns))
                    ).mappings()
                ]
                if len(present) != len(rows) or checksum(present) != expected:
                    raise ValueError(
                        f"Destination {table.name} contains differing data; migration refuses to overwrite it."
                    )
            if apply and not count:
                for offset in range(0, len(rows), 500):
                    destination.execute(
                        insert(table).on_conflict_do_nothing(),
                        rows[offset : offset + 500],
                    )
            copied = [
                dict(row)
                for row in destination.execute(
                    select(*(table.c[name] for name in columns))
                ).mappings()
            ]
            matches = len(copied) == len(rows) and checksum(copied) == expected
            report["tables"][table.name] = {
                "source_count": len(rows),
                "destination_count": len(copied),
                "source_sha256": expected,
                "destination_sha256": checksum(copied),
                "matches": matches,
            }
            if apply and not matches:
                raise ValueError(
                    f"Reconciliation failed for {table.name}; destination transaction rolled back."
                )
        report["verified"] = all(
            table["matches"] for table in report["tables"].values()
        )
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--url-env", default="ROBIN_MIGRATION_DATABASE_URL")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    url = os.environ.get(args.url_env)
    if not url:
        parser.error(f"Set {args.url_env} to the dedicated destination URL.")
    result = migrate(args.source, url, args.apply)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {
                "mode": result["mode"],
                "verified": result["verified"],
                "counts": {
                    name: value["source_count"]
                    for name, value in result["tables"].items()
                },
                "report": str(args.report),
            }
        )
    )
