"""Streaming LLM client with tenacity retries and deterministic offline mock mode."""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import AsyncIterator, Iterator

from tenacity import (
    Retrying,
    before_sleep_log,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from app.config import Settings

logger = logging.getLogger(__name__)

FRIENDLY_ERROR_MESSAGE = (
    "I'm sorry, I'm having trouble connecting to the AI service right now. "
    "Please try again in a moment."
)


class TransientLLMError(Exception):
    """Represents a temporary LLM provider failure safe to retry."""


def _retryable_exceptions() -> tuple[type[BaseException], ...]:
    excs: list[type[BaseException]] = [
        TransientLLMError,
        TimeoutError,
        ConnectionError,
    ]
    try:
        import openai

        for name in ("RateLimitError", "APITimeoutError", "APIConnectionError", "InternalServerError"):
            cls = getattr(openai, name, None)
            if isinstance(cls, type) and issubclass(cls, BaseException):
                excs.append(cls)
    except ImportError:
        pass
    return tuple(excs)


def _extract_session_facts(messages: list[dict[str, str]]) -> dict[str, str]:
    """Extract simple user-provided facts from the provided sliding-window history.

    Used ONLY by the offline mock provider so multi-turn memory, sliding-window
    trimming, and session isolation can be demonstrated clearly without an API key.
    """
    facts: dict[str, str] = {}
    for msg in messages:
        if msg.get("role") != "user":
            continue
        text = msg.get("content", "")

        m = re.search(
            r"\bmy name is\s+([A-Za-z][A-Za-z0-9'\- ]{0,40}?)(?:\s+and\b|[.!?,]|$)",
            text,
            re.I,
        )
        if m:
            facts["name"] = m.group(1).strip()

        m = re.search(r"\b(?:secret|code|password|project)\s*(?:is|:)\s*([A-Za-z0-9_\-]{2,40})", text, re.I)
        if m:
            facts["secret"] = m.group(1).strip()

        m = re.search(r"\bfavorite\s+([a-z]+)\s+is\s+([A-Za-z0-9'\- ]{1,30}?)(?:[.!?,]|$)", text, re.I)
        if m:
            facts[f"favorite_{m.group(1).lower()}"] = m.group(2).strip()

        m = re.search(r"\blive in\s+([A-Za-z][A-Za-z'\- ]{1,30}?)(?:[.!?,]|$)", text, re.I)
        if m:
            facts["city"] = m.group(1).strip()

    return facts


def _build_mock_reply(messages: list[dict[str, str]]) -> str:
    """Build a deterministic reply derived strictly from the supplied window messages."""
    history = [m for m in messages if m.get("role") in {"user", "assistant"}]
    last_user = next((m["content"] for m in reversed(history) if m["role"] == "user"), "")
    lower = last_user.lower()
    facts = _extract_session_facts(history)
    turn_count = sum(1 for m in history if m["role"] == "user")

    if "what is my name" in lower or "who am i" in lower or "remember my name" in lower:
        if "name" in facts:
            return f"Your name is {facts['name']} (from this session's memory window of {len(history)} messages)."
        return "I don't know your name in this session's current context window."

    if "secret" in lower or "code" in lower or "project" in lower:
        if "secret" in facts and ("what" in lower or "tell" in lower or "remember" in lower):
            return f"In this session, the code/project you mentioned is {facts['secret']}."
        if "secret" in facts:
            return f"Got it — I've noted {facts['secret']} in this session only (turn #{turn_count})."

    if "favorite" in lower and ("what" in lower or "remember" in lower):
        favs = [f"{k.replace('favorite_', '')}: {v}" for k, v in facts.items() if k.startswith("favorite_")]
        if favs:
            return f"From this session's history, I remember your favorite {', '.join(favs)}."
        return "You haven't told me that favorite in this session yet."

    if "city" in lower or "where do i live" in lower:
        if "city" in facts:
            return f"You mentioned you live in {facts['city']}."
        return "I don't see your city in this session's current context window."

    if "name" in facts:
        return (
            f"Hi {facts['name']}! I received your message (#{turn_count} in this session's window of "
            f"{len(history)} messages): \"{last_user}\"."
        )

    return (
        f"Assistant reply (mock mode, window={len(history)} messages, turn #{turn_count}): "
        f"I received \"{last_user}\"."
    )


def _open_openai_stream(
    messages: list[dict[str, str]],
    model: str,
    settings: Settings,
) -> Iterator[str]:
    """Create and return a chunk iterator from OpenAI Chat Completions streaming API."""
    from openai import OpenAI

    client = OpenAI(
        api_key=settings.openai_api_key,
        timeout=settings.llm_timeout_seconds,
        max_retries=0,  # We handle retries explicitly with tenacity below
    )
    stream = client.chat.completions.create(
        model=model,
        messages=messages,  # type: ignore[arg-type]
        stream=True,
    )

    def _iter_chunks() -> Iterator[str]:
        for chunk in stream:
            if not chunk.choices:
                continue
            delta = chunk.choices[0].delta
            if delta and delta.content:
                yield delta.content

    return _iter_chunks()


def _create_stream_with_retry(
    messages: list[dict[str, str]],
    model: str,
    settings: Settings,
) -> Iterator[str]:
    """Call the LLM provider wrapped in tenacity exponential-backoff retries."""
    retryer = Retrying(
        stop=stop_after_attempt(max(1, settings.llm_max_retries)),
        wait=wait_exponential(multiplier=0.5, min=0.2, max=4.0),
        retry=retry_if_exception_type(_retryable_exceptions()),
        before_sleep=before_sleep_log(logger, logging.WARNING),
        reraise=True,
    )

    for attempt in retryer:
        with attempt:
            return _open_openai_stream(messages, model, settings)

    # Unreachable due to reraise=True
    raise TransientLLMError("Exhausted LLM retries")


def _chunk_text_words(text: str) -> list[str]:
    """Split text into whitespace-preserving token-like chunks for streaming."""
    return re.findall(r"\S+\s*", text) or ([text] if text else [])


async def stream_llm_response(
    messages: list[dict[str, str]],
    *,
    model: str,
    settings: Settings,
) -> AsyncIterator[str]:
    """Yield assistant text chunks using OpenAI (with tenacity retries) or mock mode.

    Raises the underlying exception only if a non-retryable or exhausted retry happens;
    the route catches it and emits `FRIENDLY_ERROR_MESSAGE`.
    """
    provider = settings.resolved_llm_provider()

    if provider == "mock":
        reply = _build_mock_reply(messages)
        for chunk in _chunk_text_words(reply):
            yield chunk
            if settings.mock_stream_delay_seconds > 0:
                await asyncio.sleep(settings.mock_stream_delay_seconds)
        return

    chunk_iter = await asyncio.to_thread(_create_stream_with_retry, messages, model, settings)
    for chunk in chunk_iter:
        yield chunk
        await asyncio.sleep(0)
