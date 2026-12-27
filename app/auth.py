"""API key authentication dependency using constant-time comparison."""

from __future__ import annotations

import hashlib
import hmac
from dataclasses import dataclass

from fastapi import Header, HTTPException, status

from app.config import get_settings


@dataclass(frozen=True)
class AuthenticatedKey:
    """Represents a verified API key without exposing raw secrets in DB rows."""

    key_hash: str
    key_prefix: str


def hash_api_key(api_key: str) -> str:
    """Return a deterministic SHA-256 hex digest for storing/scoping per key."""
    return hashlib.sha256(api_key.encode("utf-8")).hexdigest()


def mask_api_key(api_key: str) -> str:
    """Return a masked display string safe for logs and /usage responses."""
    if len(api_key) <= 6:
        return "***"
    return f"{api_key[:4]}***{api_key[-2:]}"


def verify_api_key(
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
) -> AuthenticatedKey:
    """Validate the X-API-Key header against configured API_KEYS."""
    if not x_api_key:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing API key",
            headers={"WWW-Authenticate": "ApiKey"},
        )

    valid_keys = get_settings().parsed_api_keys()
    matched = any(hmac.compare_digest(x_api_key, allowed) for allowed in valid_keys)
    if not matched:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing API key",
            headers={"WWW-Authenticate": "ApiKey"},
        )

    return AuthenticatedKey(
        key_hash=hash_api_key(x_api_key),
        key_prefix=mask_api_key(x_api_key),
    )
