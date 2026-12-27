"""Database-backed sliding-window rate limiter (20 messages / API key / hour)."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import ChatSession, Message


def _as_utc(dt: datetime) -> datetime:
    """Normalize naive datetimes (e.g. from SQLite) to timezone-aware UTC."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


@dataclass(frozen=True)
class RateLimitInfo:
    limit: int
    used: int
    remaining: int
    window_seconds: int
    reset_in_seconds: int


def get_rate_limit_status(
    db: Session,
    api_key_hash: str,
    *,
    max_messages: int = 20,
    window_seconds: int = 3600,
    now: datetime | None = None,
) -> RateLimitInfo:
    """Query DB with parameterised SQLAlchemy statements for rolling-window usage.

    Counts user messages (`role = 'user'`) across all sessions owned by `api_key_hash`
    within the trailing `window_seconds`.
    """
    current_time = now or datetime.now(timezone.utc)
    cutoff = current_time - timedelta(seconds=window_seconds)

    # Parameterised query via SQLAlchemy Core / ORM
    stmt = (
        select(
            func.count(Message.id),
            func.min(Message.created_at),
        )
        .select_from(Message)
        .join(ChatSession, Message.session_id == ChatSession.id)
        .where(
            ChatSession.api_key_hash == api_key_hash,
            Message.role == "user",
            Message.created_at >= cutoff,
        )
    )
    count, oldest_at = db.execute(stmt).one()
    used = int(count or 0)
    remaining = max(0, max_messages - used)

    reset_in_seconds = 0
    if used > 0 and oldest_at is not None:
        expires_at = _as_utc(oldest_at) + timedelta(seconds=window_seconds)
        delta = (expires_at - current_time).total_seconds()
        reset_in_seconds = max(1, int(math.ceil(delta)))

    return RateLimitInfo(
        limit=max_messages,
        used=used,
        remaining=remaining,
        window_seconds=window_seconds,
        reset_in_seconds=reset_in_seconds,
    )


def enforce_rate_limit(
    db: Session,
    api_key_hash: str,
    *,
    max_messages: int = 20,
    window_seconds: int = 3600,
) -> RateLimitInfo:
    """Raise HTTP 429 with Retry-After when an API key exceeds its rolling quota.

    Note: Deleting sessions removes their messages in this two-table schema. For strict
    anti-abuse billing limits in production, add an append-only rate_limit_events table
    or a Redis sorted-set counter.
    """
    info = get_rate_limit_status(
        db,
        api_key_hash,
        max_messages=max_messages,
        window_seconds=window_seconds,
    )
    if info.used >= info.limit:
        retry_after = max(1, info.reset_in_seconds or window_seconds)
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Rate limit exceeded",
            headers={"Retry-After": str(retry_after)},
        )
    return info
