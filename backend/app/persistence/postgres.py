"""Explicit PostgreSQL selection behind the existing transaction API; no silent fallback."""

from __future__ import annotations
import os
from contextlib import contextmanager
from contextvars import ContextVar
from functools import lru_cache
from typing import Any
from sqlalchemy import create_engine, text

_override: ContextVar[str | None] = ContextVar("robin_database_override", default=None)


def database_url() -> str | None:
    return _override.get() or os.environ.get("ROBIN_DATABASE_URL") or None


@contextmanager
def use_database(url: str):
    token = _override.set(url)
    try:
        yield
    finally:
        _override.reset(token)


@lru_cache(maxsize=4)
def get_engine(url: str):
    if not url.startswith(("postgresql://", "postgresql+psycopg://")):
        raise ValueError("ROBIN_DATABASE_URL must be a PostgreSQL psycopg URL.")
    if url.startswith("postgresql://"):
        url = url.replace("postgresql://", "postgresql+psycopg://", 1)
    return create_engine(
        url,
        pool_pre_ping=True,
        pool_size=3,
        max_overflow=2,
        pool_timeout=10,
        hide_parameters=True,
        connect_args={"connect_timeout": 5},
    )


def check_schema(url: str) -> None:
    with get_engine(url).connect() as connection:
        revision = connection.scalar(
            text("SELECT version_num FROM robin_schema_version")
        )
    if revision != "app_0001":
        raise RuntimeError(
            "Application database schema is not current. Run the main project's Alembic migration."
        )


class CompatRow(dict):
    def __getitem__(self, key):
        return (
            list(self.values())[key]
            if isinstance(key, int)
            else super().__getitem__(key)
        )


class Result:
    def __init__(self, result):
        self.result = result
        self.rowcount = result.rowcount

    def fetchone(self):
        row = self.result.mappings().fetchone()
        return CompatRow(row) if row is not None else None

    def fetchall(self):
        return [CompatRow(row) for row in self.result.mappings().fetchall()]

    def __iter__(self):
        return iter(self.fetchall())


def bind_parameters(statement: str, values: tuple) -> tuple[Any, dict]:
    """Translate controlled qmark templates, respecting quoted SQL literals."""
    output, quote, index, offset = [], None, 0, 0
    while offset < len(statement):
        character = statement[offset]
        if quote:
            output.append(character)
            if character == quote:
                if offset + 1 < len(statement) and statement[offset + 1] == quote:
                    output.append(statement[offset + 1])
                    offset += 1
                else:
                    quote = None
        elif character in {"'", '"'}:
            quote = character
            output.append(character)
        elif character == "?":
            output.append(f":p{index}")
            index += 1
        else:
            output.append(character)
        offset += 1
    if index != len(values):
        raise ValueError("SQL parameter count mismatch.")
    return text("".join(output)), {
        f"p{number}": value for number, value in enumerate(values)
    }


class Transaction:
    def __init__(self, connection):
        self.connection = connection

    def execute(self, statement: str, values: tuple = ()) -> Result:
        query, parameters = bind_parameters(statement, values)
        return Result(self.connection.execute(query, parameters))


@contextmanager
def transaction(url: str):
    with get_engine(url).begin() as connection:
        yield Transaction(connection)
