"""Pydantic request and response schemas."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class SessionCreate(BaseModel):
    title: str = Field(default="New Chat", min_length=1, max_length=255)
    model: str | None = Field(default=None, min_length=1, max_length=100)


class SessionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    title: str
    model: str
    input_tokens: int
    output_tokens: int
    total_tokens: int
    total_cost_usd: float
    created_at: datetime
    updated_at: datetime


class MessageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    session_id: str
    role: str
    content: str
    tokens: int
    cost_usd: float
    model: str | None = None
    created_at: datetime


class SessionMessagesResponse(BaseModel):
    session_id: str
    title: str
    model: str
    message_count: int
    input_tokens: int
    output_tokens: int
    total_tokens: int
    total_cost_usd: float
    messages: list[MessageResponse]


class DeleteSessionResponse(BaseModel):
    deleted: bool
    session_id: str


class ChatRequest(BaseModel):
    message: str = Field(
        ...,
        min_length=1,
        max_length=16000,
        description="User message to send in the chat session.",
    )
    model: str | None = Field(default=None, min_length=1, max_length=100)
    system_prompt: str | None = Field(default=None, min_length=1, max_length=4000)


class RateLimitStatus(BaseModel):
    limit: int
    used: int
    remaining: int
    window_seconds: int
    reset_in_seconds: int


class SessionUsageItem(BaseModel):
    session_id: str
    title: str
    model: str
    message_count: int
    input_tokens: int
    output_tokens: int
    total_tokens: int
    total_cost_usd: float


class UsageResponse(BaseModel):
    api_key_prefix: str
    total_sessions: int
    total_messages: int
    user_messages: int
    assistant_messages: int
    total_input_tokens: int
    total_output_tokens: int
    total_tokens: int
    total_cost_usd: float
    rate_limit: RateLimitStatus
    by_session: list[SessionUsageItem]
