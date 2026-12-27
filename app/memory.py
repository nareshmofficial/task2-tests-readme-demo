"""Sliding window memory trimming applied to full persisted chat history."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from app.cost import count_messages_tokens


@dataclass(frozen=True)
class SlidingWindowResult:
    messages: list[dict[str, str]]
    total_history_count: int
    kept_history_count: int
    trimmed_count: int
    estimated_tokens: int


def apply_sliding_window(
    full_history: Sequence[dict[str, str]],
    *,
    system_prompt: str,
    max_messages: int = 10,
    max_tokens: int = 2000,
    model: str = "gpt-4o-mini",
) -> SlidingWindowResult:
    """Trim the full DB conversation history to fit message and token windows.

    Always preserves:
    1. The system prompt at index 0.
    2. At least the single most recent message (the current user prompt).
    """
    total = len(full_history)
    normalized = [
        {"role": msg["role"], "content": msg["content"]}
        for msg in full_history
        if msg.get("role") in {"user", "assistant"}
    ]

    # Step 1: Apply message-count sliding window (keep the last N messages)
    if max_messages > 0 and len(normalized) > max_messages:
        kept = normalized[-max_messages:]
    else:
        kept = list(normalized)

    system_msg = {"role": "system", "content": system_prompt}

    # Step 2: Apply token-budget sliding window (drop oldest until within budget)
    while len(kept) > 1 and count_messages_tokens([system_msg, *kept], model) > max_tokens:
        kept.pop(0)

    final_messages = [system_msg, *kept]
    estimated = count_messages_tokens(final_messages, model)

    return SlidingWindowResult(
        messages=final_messages,
        total_history_count=total,
        kept_history_count=len(kept),
        trimmed_count=max(0, total - len(kept)),
        estimated_tokens=estimated,
    )
