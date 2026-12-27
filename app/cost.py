"""Token counting and per-model cost calculation."""

from __future__ import annotations

from functools import lru_cache

# Prices per 1M tokens (USD)
MODEL_PRICING: dict[str, dict[str, float]] = {
    "gpt-4o-mini": {"input_per_1m": 0.15, "output_per_1m": 0.60},
    "gpt-4o": {"input_per_1m": 2.50, "output_per_1m": 10.00},
    "gpt-4.1-mini": {"input_per_1m": 0.40, "output_per_1m": 1.60},
    "gpt-4.1": {"input_per_1m": 2.00, "output_per_1m": 8.00},
    "gpt-3.5-turbo": {"input_per_1m": 0.50, "output_per_1m": 1.50},
}

DEFAULT_PRICING = MODEL_PRICING["gpt-4o-mini"]


@lru_cache(maxsize=8)
def _get_encoding(model: str):
    try:
        import tiktoken

        try:
            return tiktoken.encoding_for_model(model)
        except KeyError:
            return tiktoken.get_encoding("cl100k_base")
    except Exception:
        return None


def count_text_tokens(text: str, model: str = "gpt-4o-mini") -> int:
    """Count tokens for a text string using tiktoken (with offline fallback)."""
    if not text:
        return 0
    enc = _get_encoding(model)
    if enc is not None:
        return len(enc.encode(text))
    # Conservative fallback estimate (~4 chars per token)
    return max(1, (len(text) + 3) // 4)


def count_messages_tokens(messages: list[dict[str, str]], model: str = "gpt-4o-mini") -> int:
    """Estimate chat-completion prompt tokens across a list of role/content dicts."""
    tokens_per_message = 3
    total = 3  # reply priming overhead
    for msg in messages:
        total += tokens_per_message
        total += count_text_tokens(msg.get("role", ""), model)
        total += count_text_tokens(msg.get("content", ""), model)
    return total


def calculate_cost_usd(
    input_tokens: int,
    output_tokens: int,
    model: str = "gpt-4o-mini",
) -> float:
    """Compute USD cost for input and output token counts."""
    pricing = MODEL_PRICING.get(model, DEFAULT_PRICING)
    cost = (
        (max(0, input_tokens) / 1_000_000.0) * pricing["input_per_1m"]
        + (max(0, output_tokens) / 1_000_000.0) * pricing["output_per_1m"]
    )
    return round(cost, 8)
