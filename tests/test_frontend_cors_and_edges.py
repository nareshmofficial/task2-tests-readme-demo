"""Tests for CORS configuration, frontend security/serving, and service edge cases."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.auth import mask_api_key
from app.config import Settings, get_settings
from app.cost import calculate_cost_usd, count_text_tokens
from app.llm import _build_mock_reply
from tests.conftest import KEY_1


def test_cors_allows_configured_origin_and_exposes_retry_after(client: TestClient) -> None:
    origin = "http://localhost:5173"
    preflight = client.options(
        "/sessions/demo/chat",
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "X-API-Key, Content-Type",
        },
    )
    assert preflight.status_code == 200
    assert preflight.headers.get("access-control-allow-origin") == origin

    actual = client.get("/health", headers={"X-API-Key": KEY_1, "Origin": origin})
    assert actual.status_code == 200
    assert actual.headers.get("access-control-allow-origin") == origin
    assert "retry-after" in actual.headers.get("access-control-expose-headers", "").lower()

    blocked = client.get("/health", headers={"X-API-Key": KEY_1, "Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in blocked.headers


def test_frontend_served_without_hardcoded_api_keys(client: TestClient) -> None:
    resp = client.get("/")
    assert resp.status_code == 200
    html = resp.text
    # Ensure no default API key literal is embedded in frontend source
    assert "dev-key-123" not in html
    assert "second-key-456" not in html
    assert KEY_1 not in html
    # Ensure required UX elements exist
    assert "Stop generating" in html
    assert "settingsModal" in html
    assert "AbortController" in html


def test_list_sessions_and_health_endpoints(client: TestClient) -> None:
    headers = {"X-API-Key": KEY_1}
    health = client.get("/health", headers=headers)
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    client.post("/sessions", json={"title": "First"}, headers=headers)
    client.post("/sessions", json={"title": "Second"}, headers=headers)
    listed = client.get("/sessions", headers=headers)
    assert listed.status_code == 200
    titles = {s["title"] for s in listed.json()}
    assert {"First", "Second"} <= titles


def test_config_auth_and_cost_helpers() -> None:
    assert mask_api_key("short") == "***"
    assert mask_api_key("abcdefghij") == "abcd***ij"

    assert count_text_tokens("") == 0
    assert count_text_tokens("hello world", "unknown-model-xyz") > 0
    assert calculate_cost_usd(1000, 1000, "unknown-model-xyz") > 0

    s_auto_mock = Settings(llm_provider="auto", openai_api_key="")
    assert s_auto_mock.resolved_llm_provider() == "mock"
    s_auto_placeholder = Settings(llm_provider="auto", openai_api_key="your-openai-api-key-here")
    assert s_auto_placeholder.resolved_llm_provider() == "mock"
    s_auto_openai = Settings(llm_provider="auto", openai_api_key="sk-live-example")
    assert s_auto_openai.resolved_llm_provider() == "openai"
    assert "http://localhost:8000" in get_settings().parsed_cors_origins()


def test_mock_reply_covers_secret_favorite_and_city_memory() -> None:
    history = [
        {"role": "user", "content": "My project is Helios."},
        {"role": "user", "content": "My favorite color is teal."},
        {"role": "user", "content": "I live in Pune."},
    ]
    assert "Helios" in _build_mock_reply([*history, {"role": "user", "content": "What is my project?"}])
    assert "teal" in _build_mock_reply([*history, {"role": "user", "content": "What is my favorite color?"}])
    assert "Pune" in _build_mock_reply([*history, {"role": "user", "content": "Where do I live?"}])
    assert "don't see your city" in _build_mock_reply([{"role": "user", "content": "Where do I live?"}]).lower()
    assert "haven't told me" in _build_mock_reply([{"role": "user", "content": "What is my favorite food?"}]).lower()
