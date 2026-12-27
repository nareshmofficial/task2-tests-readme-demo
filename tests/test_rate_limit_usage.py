"""Task 2 & Bonus tests: DB rate limiting (20/hr -> 429 + Retry-After) and GET /usage per key."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy import update
from sqlalchemy.orm import Session

from app.models import Message
from tests.conftest import KEY_1, KEY_2


def test_21st_message_in_hour_returns_429_with_retry_after(client: TestClient) -> None:
    headers_1 = {"X-API-Key": KEY_1}
    headers_2 = {"X-API-Key": KEY_2}

    sid_1 = client.post("/sessions", json={"title": "Limit Test"}, headers=headers_1).json()["id"]
    sid_2 = client.post("/sessions", json={"title": "Other Key"}, headers=headers_2).json()["id"]

    # Messages 1..20 succeed
    for i in range(1, 21):
        resp = client.post(
            f"/sessions/{sid_1}/chat",
            json={"message": f"Msg {i}"},
            headers=headers_1,
        )
        assert resp.status_code == 200, f"Message {i} failed unexpectedly: {resp.text}"

    # 21st message returns 429 {"detail": "Rate limit exceeded"} with Retry-After header
    blocked = client.post(
        f"/sessions/{sid_1}/chat",
        json={"message": "Msg 21 should be blocked"},
        headers=headers_1,
    )
    assert blocked.status_code == 429
    assert blocked.json() == {"detail": "Rate limit exceeded"}
    assert "Retry-After" in blocked.headers
    retry_after = int(blocked.headers["Retry-After"])
    assert 1 <= retry_after <= 3600

    # A second API key has its own independent rate limit
    other_ok = client.post(
        f"/sessions/{sid_2}/chat",
        json={"message": "Still allowed for second key"},
        headers=headers_2,
    )
    assert other_ok.status_code == 200


def test_rate_limit_window_expires_after_one_hour(client: TestClient, db_session: Session) -> None:
    headers = {"X-API-Key": KEY_1}
    sid = client.post("/sessions", json={"title": "Expiry Test"}, headers=headers).json()["id"]

    for i in range(20):
        resp = client.post(f"/sessions/{sid}/chat", json={"message": f"Old {i}"}, headers=headers)
        assert resp.status_code == 200

    assert client.post(f"/sessions/{sid}/chat", json={"message": "Blocked"}, headers=headers).status_code == 429

    # Backdate messages by 61 minutes
    old_time = datetime.now(timezone.utc) - timedelta(minutes=61)
    db_session.execute(update(Message).values(created_at=old_time))
    db_session.commit()

    # Now allowed again
    allowed = client.post(f"/sessions/{sid}/chat", json={"message": "Fresh message"}, headers=headers)
    assert allowed.status_code == 200


def test_usage_endpoint_aggregates_strictly_per_api_key(client: TestClient) -> None:
    h1 = {"X-API-Key": KEY_1}
    h2 = {"X-API-Key": KEY_2}

    s1a = client.post("/sessions", json={"title": "K1 Session A"}, headers=h1).json()["id"]
    s1b = client.post("/sessions", json={"title": "K1 Session B"}, headers=h1).json()["id"]
    s2 = client.post("/sessions", json={"title": "K2 Session"}, headers=h2).json()["id"]

    client.post(f"/sessions/{s1a}/chat", json={"message": "First message"}, headers=h1)
    client.post(f"/sessions/{s1a}/chat", json={"message": "Second message"}, headers=h1)
    client.post(f"/sessions/{s1b}/chat", json={"message": "Third message in another session"}, headers=h1)
    client.post(f"/sessions/{s2}/chat", json={"message": "Key 2 only message"}, headers=h2)

    u1 = client.get("/usage", headers=h1).json()
    u2 = client.get("/usage", headers=h2).json()

    assert u1["api_key_prefix"] != KEY_1  # raw secret is masked
    assert u1["total_sessions"] == 2
    assert u1["user_messages"] == 3
    assert u1["assistant_messages"] == 3
    assert u1["total_messages"] == 6
    assert u1["total_tokens"] > 0
    assert u1["total_cost_usd"] > 0
    assert u1["rate_limit"]["limit"] == 20
    assert u1["rate_limit"]["used"] == 3
    assert u1["rate_limit"]["remaining"] == 17
    assert len(u1["by_session"]) == 2

    assert u2["total_sessions"] == 1
    assert u2["user_messages"] == 1
    assert u2["total_messages"] == 2
    assert u2["rate_limit"]["used"] == 1
    assert u2["rate_limit"]["remaining"] == 19
