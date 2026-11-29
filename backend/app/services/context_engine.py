"""Deterministic token-budget context manager for small local models."""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Sequence

from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage
from ..core.runtime import message_text


def estimate_tokens(text: str) -> int:
    if not text:
        return 0
    return math.ceil(len(text) / 4)


def truncate_to_tokens(text: str, max_tokens: int) -> tuple[str, bool]:
    if max_tokens <= 0:
        return "", bool(text)
    max_chars = max_tokens * 4
    if len(text) <= max_chars:
        return text, False
    marker = "\n[truncated]"
    return (
        text[: max_chars - len(marker)] + marker
        if max_chars >= len(marker)
        else text[:max_chars]
    ), True


@dataclass(frozen=True)
class ContextBudget:
    total_tokens: int = 4096
    system_tokens: int = 700
    memory_tokens: int = 350
    evidence_tokens: int = 1600
    history_tokens: int = 650
    response_headroom: int = 796


def build_budgeted_messages(
    system_prompt: str,
    user_query: str,
    history: Sequence[BaseMessage],
    evidence_blocks: list[str] | None = None,
    memory_lines: list[str] | None = None,
    budget: ContextBudget | None = None,
) -> tuple[list[BaseMessage], dict[str, int]]:
    b = budget or ContextBudget()
    if (
        b.total_tokens <= b.response_headroom
        or min(
            b.response_headroom,
            b.system_tokens,
            b.memory_tokens,
            b.evidence_tokens,
            b.history_tokens,
        )
        < 0
    ):
        raise ValueError("Context limits must be nonnegative and leave input capacity.")
    remaining = b.total_tokens - b.response_headroom
    query, _ = truncate_to_tokens(
        user_query, max(1, remaining - min(b.system_tokens, remaining // 2))
    )
    remaining -= estimate_tokens(query)
    system, _ = truncate_to_tokens(system_prompt, min(b.system_tokens, remaining))
    remaining -= estimate_tokens(system)
    parts = [system]
    for title, value, limit in (
        ("VERIFIED EVIDENCE", "\n\n".join(evidence_blocks or []), b.evidence_tokens),
        ("PERSONAL MEMORY", "\n".join(memory_lines or []), b.memory_tokens),
    ):
        if not value or remaining <= 0:
            continue
        block, _ = truncate_to_tokens(
            f"\n\n--- {title} ---\n{value}", min(limit, remaining)
        )
        parts.append(block)
        remaining -= estimate_tokens(block)
    combined = "".join(parts)
    available_history = min(
        b.history_tokens,
        b.total_tokens
        - b.response_headroom
        - estimate_tokens(query)
        - estimate_tokens(combined),
    )
    selected: list[BaseMessage] = []
    used = 0
    for message in reversed(history):
        tokens = estimate_tokens(message_text(message.content))
        if used + tokens > available_history:
            break
        selected.append(message)
        used += tokens
    selected.reverse()
    messages: list[BaseMessage] = [
        SystemMessage(content=combined),
        *selected,
        HumanMessage(content=query),
    ]
    stats = {
        "system_and_evidence_tokens": estimate_tokens(combined),
        "history_tokens": used,
        "query_tokens": estimate_tokens(query),
        "budget_total": b.total_tokens,
        "response_headroom": b.response_headroom,
        "input_tokens": estimate_tokens(combined) + used + estimate_tokens(query),
    }
    return messages, stats
