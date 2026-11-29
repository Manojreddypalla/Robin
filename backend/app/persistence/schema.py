"""Versioned SQLAlchemy schema preserving the existing application data contract."""

from __future__ import annotations
import json
from pathlib import Path
from sqlalchemy import (
    Column,
    ForeignKey,
    Index,
    BigInteger,
    MetaData,
    Table,
    Text,
    text,
)


def application_metadata() -> MetaData:
    metadata = MetaData()
    specifications = json.loads(
        Path(__file__).with_name("schema_v1.json").read_text(encoding="utf-8")
    )
    for name, specification in specifications.items():
        foreign_keys = {row[3]: row for row in specification["foreign_keys"]}
        columns = []
        for _, column, kind, required, default, primary_key in specification["columns"]:
            constraints = []
            if column in foreign_keys:
                relation = foreign_keys[column]
                constraints.append(
                    ForeignKey(
                        f"{relation[2]}.{relation[4]}",
                        ondelete=relation[6] if relation[6] != "NO ACTION" else None,
                    )
                )
            columns.append(
                Column(
                    column,
                    BigInteger if kind.upper() == "INTEGER" else Text,
                    *constraints,
                    primary_key=bool(primary_key),
                    nullable=not required and not primary_key,
                    server_default=text(default) if default is not None else None,
                )
            )
        table = Table(name, metadata, *columns)
        for index in specification["indexes"]:
            if index["name"].startswith("sqlite_autoindex"):
                if all(table.c[column].primary_key for column in index["columns"]):
                    continue
                index_name = f"uq_{name}_{'_'.join(index['columns'])}"
            else:
                index_name = index["name"]
            options = (
                {"postgresql_where": text("content_hash <> ''")}
                if index["partial"]
                else {}
            )
            Index(
                index_name,
                *(table.c[column] for column in index["columns"]),
                unique=index["unique"],
                **options,
            )
    return metadata
