"""Task 1 tests: API key auth, session CRUD, cascade delete, sliding window, SQL safety."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.memory import apply_sliding_window
from tests.conftest import KEY_1, KEY_2, parse_sse_events


def test_all_protected_routes_require_api_key(client: TestClient) -> None:
    endpoints = [
        ("GET", "/health"),
        ("POST", "/sessions"),
        ("GET", "/sessions"),
        ("GET", "/sessions/fake-id/messages"),
        ("DELETE", "/sessions/fake-id"),
        ("POST", "/sessions/fake-id/chat"),
        ("GET", "/usage"),
    ]
    for method, path in endpoints:
        resp_missing = client.request(method, path)
        assert resp_missing.status_code == 401, f"{method} {path} should reject missing key"

        resp_bad = client.request(method, path, headers={"X-API-Key": "wrong-key"})
        assert resp_bad.status_code == 401, f"{method} {path} should reject invalid key"


def test_session_create_list_get_delete_cascade(client: TestClient) -> None:
    headers = {"X-API-Key": KEY_1}

    create_resp = client.post("/sessions", json={"title": "Onboarding Chat"}, headers=headers)
    assert create_resp.status_code == 201
    session_data = create_resp.json()
    sid = session_data["id"]
    assert session_data["title"] == "Onboarding Chat"
    assert session_data["total_tokens"] == 0

    # Send one chat turn so messages exist in DB
    chat_resp = client.post(
        f"/sessions/{sid}/chat",
        json={"message": "Hello, I am testing persistence."},
        headers=headers,
    )
    assert chat_resp.status_code == 200

    get_resp = client.get(f"/sessions/{sid}/messages", headers=headers)
    assert get_resp.status_code == 200
    body = get_resp.json()
    assert body["session_id"] == sid
    assert body["message_count"] == 2
    assert [m["role"] for m in body["messages"]] == ["user", "assistant"]

    # Another API key cannot read or delete this session
    other_headers = {"X-API-Key": KEY_2}
    assert client.get(f"/sessions/{sid}/messages", headers=other_headers).status_code == 404
    assert client.delete(f"/sessions/{sid}", headers=other_headers).status_code == 404

    # Owner deletes session -> messages cascade deleted
    del_resp = client.delete(f"/sessions/{sid}", headers=headers)
    assert del_resp.status_code == 200
    assert del_resp.json() == {"deleted": True, "session_id": sid}
    assert client.get(f"/sessions/{sid}/messages", headers=headers).status_code == 404


def test_sliding_window_trims_by_message_count_and_token_budget() -> None:
    history = [
        {"role": "user" if i % 2 == 0 else "assistant", "content": f"Message number {i} " + ("word " * 12)}
        for i in range(12)
    ]

    result = apply_sliding_window(
        history,
        system_prompt="You are concise.",
        max_messages=4,
        max_tokens=5000,
    )
    assert result.total_history_count == 12
    assert result.kept_history_count == 4
    assert result.trimmed_count == 8
    assert result.messages[0]["role"] == "system"
    assert result.messages[-1]["content"] == history[-1]["content"]

    # Now force tight token budget so it trims even fewer than max_messages while keeping last message
    tight = apply_sliding_window(
        history,
        system_prompt="You are concise.",
        max_messages=10,
        max_tokens=60,
    )
    assert tight.kept_history_count >= 1
    assert tight.kept_history_count < 10
    assert tight.messages[-1]["content"] == history[-1]["content"]


def test_sql_injection_payload_is_stored_safely(client: TestClient) -> None:
    headers = {"X-API-Key": KEY_1}
    sid = client.post("/sessions", json={"title": "Safety"}, headers=headers).json()["id"]
    payload = "'; DROP TABLE messages; --"

    resp = client.post(f"/sessions/{sid}/chat", json={"message": payload}, headers=headers)
    assert resp.status_code == 200
    events = parse_sse_events(resp.text)
    assert any(e["type"] == "done" for e in events)

    history = client.get(f"/sessions/{sid}/messages", headers=headers).json()
    assert history["message_count"] == 2
    assert history["messages"][0]["content"] == payload
