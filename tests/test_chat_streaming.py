"""Task 2 tests: streaming + persistence, session isolation, sliding window from DB, tenacity retries."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app import llm
from app.config import get_settings
from tests.conftest import KEY_1, parse_sse_events


def test_streaming_chat_persists_messages_and_tracks_tokens_and_cost(client: TestClient) -> None:
    headers = {"X-API-Key": KEY_1}
    sid = client.post("/sessions", json={"title": "Stream Test"}, headers=headers).json()["id"]

    resp = client.post(
        f"/sessions/{sid}/chat",
        json={"message": "Hello! My name is Aarav."},
        headers=headers,
    )
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/event-stream")

    events = parse_sse_events(resp.text)
    assert events[0]["type"] == "start"
    deltas = [e["content"] for e in events if e["type"] == "delta"]
    assert len(deltas) >= 2
    streamed_text = "".join(deltas).strip()

    done = events[-1]
    assert done["type"] == "done"
    assert done["failed"] is False
    assert done["usage"]["input_tokens"] > 0
    assert done["usage"]["output_tokens"] > 0
    assert done["usage"]["cost_usd"] > 0

    history = client.get(f"/sessions/{sid}/messages", headers=headers).json()
    assert history["message_count"] == 2
    assert history["messages"][0]["content"] == "Hello! My name is Aarav."
    assert history["messages"][1]["content"] == streamed_text
    assert history["total_tokens"] == done["usage"]["total_tokens"]
    sum_msg_cost = round(sum(m["cost_usd"] for m in history["messages"]), 8)
    assert sum_msg_cost == pytest.approx(history["total_cost_usd"], abs=1e-8)


def test_sessions_are_strictly_isolated(client: TestClient) -> None:
    headers = {"X-API-Key": KEY_1}
    s1 = client.post("/sessions", json={"title": "Session 1"}, headers=headers).json()["id"]
    s2 = client.post("/sessions", json={"title": "Session 2"}, headers=headers).json()["id"]

    r1 = client.post(
        f"/sessions/{s1}/chat",
        json={"message": "My name is Priya and my secret is ALPHA-99."},
        headers=headers,
    )
    assert r1.status_code == 200

    # Session 1 remembers name and secret
    r1_q = client.post(
        f"/sessions/{s1}/chat",
        json={"message": "What is my name?"},
        headers=headers,
    )
    s1_answer = "".join(e["content"] for e in parse_sse_events(r1_q.text) if e["type"] == "delta")
    assert "Priya" in s1_answer

    # Session 2 does NOT see Session 1's history
    r2_q = client.post(
        f"/sessions/{s2}/chat",
        json={"message": "What is my name?"},
        headers=headers,
    )
    s2_answer = "".join(e["content"] for e in parse_sse_events(r2_q.text) if e["type"] == "delta")
    assert "Priya" not in s2_answer
    assert "don't know" in s2_answer.lower()


def test_sliding_window_applied_to_full_db_history(client: TestClient) -> None:
    # conftest sets SLIDING_WINDOW_MAX_MESSAGES=6
    headers = {"X-API-Key": KEY_1}
    sid = client.post("/sessions", json={"title": "Window Test"}, headers=headers).json()["id"]

    client.post(f"/sessions/{sid}/chat", json={"message": "My name is Vikram."}, headers=headers)
    client.post(f"/sessions/{sid}/chat", json={"message": "Message two."}, headers=headers)
    client.post(f"/sessions/{sid}/chat", json={"message": "Message three."}, headers=headers)
    client.post(f"/sessions/{sid}/chat", json={"message": "Message four."}, headers=headers)

    # Now there are 8 prior messages + 1 new user message = 9 in DB; window keeps last 6 -> trimmed=3
    resp = client.post(f"/sessions/{sid}/chat", json={"message": "What is my name?"}, headers=headers)
    events = parse_sse_events(resp.text)
    start_evt = events[0]
    assert start_evt["window"]["total_history"] == 9
    assert start_evt["window"]["kept"] == 6
    assert start_evt["window"]["trimmed"] == 3

    answer = "".join(e["content"] for e in events if e["type"] == "delta")
    assert "Vikram" not in answer  # trimmed out of LLM context

    # Yet ALL 10 messages remain persisted in the database
    history = client.get(f"/sessions/{sid}/messages", headers=headers).json()
    assert history["message_count"] == 10
    assert history["messages"][0]["content"] == "My name is Vikram."


def test_empty_message_returns_422(client: TestClient) -> None:
    headers = {"X-API-Key": KEY_1}
    sid = client.post("/sessions", json={"title": "Validation"}, headers=headers).json()["id"]
    assert client.post(f"/sessions/{sid}/chat", json={"message": ""}, headers=headers).status_code == 422
    assert client.post(f"/sessions/{sid}/chat", json={"message": "   "}, headers=headers).status_code == 422


def test_tenacity_retries_succeed_on_third_attempt(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-fake")
    monkeypatch.setenv("LLM_MAX_RETRIES", "3")
    get_settings.cache_clear()

    attempts = {"count": 0}

    def fake_open_stream(messages, model, settings):
        attempts["count"] += 1
        if attempts["count"] < 3:
            raise llm.TransientLLMError(f"Temporary blip #{attempts['count']}")
        return iter(["Hello ", "after ", "retry!"])

    monkeypatch.setattr(llm, "_open_openai_stream", fake_open_stream)
    chunks = list(llm._create_stream_with_retry([{"role": "user", "content": "hi"}], "gpt-4o-mini", get_settings()))
    assert attempts["count"] == 3
    assert "".join(chunks) == "Hello after retry!"


def test_exhausted_retries_return_friendly_error_message(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-fake")
    monkeypatch.setenv("LLM_MAX_RETRIES", "2")
    get_settings.cache_clear()

    attempts = {"count": 0}

    def always_fail(messages, model, settings):
        attempts["count"] += 1
        raise llm.TransientLLMError("Upstream 503 Service Unavailable")

    monkeypatch.setattr(llm, "_open_openai_stream", always_fail)

    headers = {"X-API-Key": KEY_1}
    sid = client.post("/sessions", json={"title": "Retry Fail"}, headers=headers).json()["id"]
    resp = client.post(f"/sessions/{sid}/chat", json={"message": "Hello?"}, headers=headers)
    assert resp.status_code == 200
    assert attempts["count"] == 2

    events = parse_sse_events(resp.text)
    error_evt = next(e for e in events if e["type"] == "error")
    assert error_evt["content"] == llm.FRIENDLY_ERROR_MESSAGE
    assert "503" not in error_evt["content"]

    done_evt = events[-1]
    assert done_evt["failed"] is True
    assert done_evt["usage"]["cost_usd"] == 0.0
    assert done_evt["usage"]["output_tokens"] == 0

    history = client.get(f"/sessions/{sid}/messages", headers=headers).json()
    assert history["messages"][-1]["content"] == llm.FRIENDLY_ERROR_MESSAGE
