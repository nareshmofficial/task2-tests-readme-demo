"""Shared pytest fixtures with an isolated temporary database per test."""

from __future__ import annotations

import json
from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings
from app.database import Base, get_db
from app.main import create_app

KEY_1 = "test-key-alpha-111"
KEY_2 = "test-key-beta-222"


@pytest.fixture()
def test_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    db_file = tmp_path / "test_chat.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_file.as_posix()}")
    monkeypatch.setenv("API_KEYS", f"{KEY_1},{KEY_2}")
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    monkeypatch.setenv("MOCK_STREAM_DELAY_SECONDS", "0")
    monkeypatch.setenv("SLIDING_WINDOW_MAX_MESSAGES", "6")
    monkeypatch.setenv("SLIDING_WINDOW_MAX_TOKENS", "1000")
    monkeypatch.setenv("RATE_LIMIT_MAX_MESSAGES", "20")
    monkeypatch.setenv("RATE_LIMIT_WINDOW_SECONDS", "3600")
    monkeypatch.setenv("LLM_MAX_RETRIES", "3")
    get_settings.cache_clear()

    engine = create_engine(
        f"sqlite:///{db_file.as_posix()}",
        connect_args={"check_same_thread": False},
    )

    @event.listens_for(engine, "connect")
    def _enable_sqlite_fk(dbapi_connection, _connection_record) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    from app import models  # noqa: F401

    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(
        bind=engine,
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
    )

    yield engine, TestingSessionLocal

    engine.dispose()
    get_settings.cache_clear()


@pytest.fixture()
def db_session(test_env) -> Generator[Session, None, None]:
    _engine, session_factory = test_env
    session = session_factory()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def client(test_env) -> Generator[TestClient, None, None]:
    _engine, session_factory = test_env
    application = create_app()
    application.state.session_factory = session_factory

    def _override_get_db() -> Generator[Session, None, None]:
        db = session_factory()
        try:
            yield db
        finally:
            db.close()

    application.dependency_overrides[get_db] = _override_get_db

    with TestClient(application) as test_client:
        yield test_client


def parse_sse_events(raw_body: str) -> list[dict]:
    """Parse SSE `data: {...}` lines from a StreamingResponse body."""
    events: list[dict] = []
    for line in raw_body.splitlines():
        if line.startswith("data: "):
            events.append(json.loads(line[6:]))
    return events
