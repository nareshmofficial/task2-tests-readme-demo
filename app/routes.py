"""API routes protected by API key authentication."""

from __future__ import annotations

import json
import logging
from collections.abc import AsyncIterator
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth import AuthenticatedKey, verify_api_key
from app.config import get_settings
from app.cost import calculate_cost_usd, count_text_tokens
from app.database import SessionLocal, get_db
from app.llm import FRIENDLY_ERROR_MESSAGE, stream_llm_response
from app.memory import apply_sliding_window
from app.models import ChatSession, Message
from app.rate_limit import enforce_rate_limit, get_rate_limit_status
from app.schemas import (
    ChatRequest,
    DeleteSessionResponse,
    MessageResponse,
    RateLimitStatus,
    SessionCreate,
    SessionMessagesResponse,
    SessionResponse,
    SessionUsageItem,
    UsageResponse,
)

logger = logging.getLogger(__name__)

# Every route on this router enforces X-API-Key authentication.
router = APIRouter(dependencies=[Depends(verify_api_key)])


def _get_owned_session(db: Session, session_id: str, auth: AuthenticatedKey) -> ChatSession:
    """Fetch a session belonging to the authenticated API key using a parameterised query."""
    stmt = select(ChatSession).where(
        ChatSession.id == session_id,
        ChatSession.api_key_hash == auth.key_hash,
    )
    chat_session = db.execute(stmt).scalar_one_or_none()
    if chat_session is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Session '{session_id}' not found",
        )
    return chat_session


def _sse_event(payload: dict) -> str:
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"


@router.post(
    "/sessions",
    response_model=SessionResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Sessions"],
)
def create_session(
    payload: SessionCreate | None = None,
    db: Session = Depends(get_db),
    auth: AuthenticatedKey = Depends(verify_api_key),
) -> ChatSession:
    """Create a new chat session owned by the caller's API key."""
    settings = get_settings()
    title = payload.title.strip() if payload and payload.title else "New Chat"
    model = (payload.model.strip() if payload and payload.model else None) or settings.default_model

    now = datetime.now(timezone.utc)
    chat_session = ChatSession(
        api_key_hash=auth.key_hash,
        title=title or "New Chat",
        model=model,
        created_at=now,
        updated_at=now,
    )
    db.add(chat_session)
    db.commit()
    db.refresh(chat_session)
    return chat_session


@router.get(
    "/sessions",
    response_model=list[SessionResponse],
    tags=["Sessions"],
)
def list_sessions(
    db: Session = Depends(get_db),
    auth: AuthenticatedKey = Depends(verify_api_key),
) -> list[ChatSession]:
    """List all chat sessions owned by the caller's API key."""
    stmt = (
        select(ChatSession)
        .where(ChatSession.api_key_hash == auth.key_hash)
        .order_by(ChatSession.updated_at.desc(), ChatSession.created_at.desc())
    )
    return list(db.execute(stmt).scalars().all())


@router.get(
    "/sessions/{session_id}/messages",
    response_model=SessionMessagesResponse,
    tags=["Sessions"],
)
def get_session_messages(
    session_id: str,
    db: Session = Depends(get_db),
    auth: AuthenticatedKey = Depends(verify_api_key),
) -> SessionMessagesResponse:
    """Return full persisted message history and usage totals for a session."""
    chat_session = _get_owned_session(db, session_id, auth)
    stmt = (
        select(Message)
        .where(Message.session_id == chat_session.id)
        .order_by(Message.created_at.asc(), Message.id.asc())
    )
    messages = list(db.execute(stmt).scalars().all())

    return SessionMessagesResponse(
        session_id=chat_session.id,
        title=chat_session.title,
        model=chat_session.model,
        message_count=len(messages),
        input_tokens=chat_session.input_tokens,
        output_tokens=chat_session.output_tokens,
        total_tokens=chat_session.total_tokens,
        total_cost_usd=round(float(chat_session.total_cost_usd or 0.0), 8),
        messages=[MessageResponse.model_validate(m) for m in messages],
    )


@router.delete(
    "/sessions/{session_id}",
    response_model=DeleteSessionResponse,
    tags=["Sessions"],
)
def delete_session(
    session_id: str,
    db: Session = Depends(get_db),
    auth: AuthenticatedKey = Depends(verify_api_key),
) -> DeleteSessionResponse:
    """Delete a session and cascade-delete all of its persisted messages."""
    chat_session = _get_owned_session(db, session_id, auth)
    db.delete(chat_session)
    db.commit()
    return DeleteSessionResponse(deleted=True, session_id=session_id)


@router.post("/sessions/{session_id}/chat", tags=["Chat"])
async def chat_stream(
    session_id: str,
    payload: ChatRequest,
    request: Request,
    db: Session = Depends(get_db),
    auth: AuthenticatedKey = Depends(verify_api_key),
) -> StreamingResponse:
    """Persist user message, apply sliding window to full DB history, stream answer, persist usage."""
    settings = get_settings()
    user_text = payload.message.strip()
    if not user_text:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Message must not be blank",
        )

    chat_session = _get_owned_session(db, session_id, auth)

    # Enforce DB-backed rolling rate limit (default: 20 user messages / API key / hour)
    enforce_rate_limit(
        db,
        auth.key_hash,
        max_messages=settings.rate_limit_max_messages,
        window_seconds=settings.rate_limit_window_seconds,
    )

    model = (payload.model.strip() if payload.model else None) or chat_session.model or settings.default_model
    system_prompt = (
        payload.system_prompt.strip()
        if payload.system_prompt
        else settings.default_system_prompt
    )

    # 1. Persist the user message BEFORE calling the LLM
    user_tokens = count_text_tokens(user_text, model)
    now = datetime.now(timezone.utc)
    user_msg = Message(
        session_id=chat_session.id,
        role="user",
        content=user_text,
        tokens=user_tokens,
        cost_usd=0.0,
        model=model,
        created_at=now,
    )
    db.add(user_msg)
    if chat_session.title == "New Chat":
        chat_session.title = user_text[:60] + ("..." if len(user_text) > 60 else "")
    chat_session.model = model
    chat_session.updated_at = now
    db.commit()

    # 2. Load the FULL conversation history from the database for every LLM call
    history_stmt = (
        select(Message)
        .where(Message.session_id == chat_session.id)
        .order_by(Message.created_at.asc(), Message.id.asc())
    )
    full_db_messages = list(db.execute(history_stmt).scalars().all())
    full_history = [{"role": m.role, "content": m.content} for m in full_db_messages]

    # 3. Apply sliding window trimming
    window = apply_sliding_window(
        full_history,
        system_prompt=system_prompt,
        max_messages=settings.sliding_window_max_messages,
        max_tokens=settings.sliding_window_max_tokens,
        model=model,
    )

    session_factory = getattr(request.app.state, "session_factory", None) or SessionLocal
    provider = settings.resolved_llm_provider()
    target_session_id = chat_session.id
    api_key_hash = auth.key_hash

    async def event_generator() -> AsyncIterator[str]:
        yield _sse_event(
            {
                "type": "start",
                "session_id": target_session_id,
                "model": model,
                "provider": provider,
                "window": {
                    "total_history": window.total_history_count,
                    "kept": window.kept_history_count,
                    "trimmed": window.trimmed_count,
                    "input_tokens": window.estimated_tokens,
                },
            }
        )

        chunks: list[str] = []
        failed = False
        try:
            async for delta in stream_llm_response(
                window.messages,
                model=model,
                settings=settings,
            ):
                chunks.append(delta)
                yield _sse_event({"type": "delta", "content": delta})
        except Exception as exc:
            failed = True
            logger.exception("LLM streaming failed for session %s: %s", target_session_id, exc)
            assistant_text = FRIENDLY_ERROR_MESSAGE
            yield _sse_event({"type": "error", "content": FRIENDLY_ERROR_MESSAGE})
        else:
            assistant_text = "".join(chunks).strip()
            if not assistant_text:
                assistant_text = FRIENDLY_ERROR_MESSAGE
                failed = True

        # 4. Calculate usage & cost and persist assistant answer in a fresh DB session
        if failed:
            prompt_tokens = 0
            output_tokens = 0
            turn_cost = 0.0
        else:
            prompt_tokens = window.estimated_tokens
            output_tokens = count_text_tokens(assistant_text, model)
            turn_cost = calculate_cost_usd(prompt_tokens, output_tokens, model)

        persist_db = session_factory()
        try:
            done_at = datetime.now(timezone.utc)
            assistant_msg = Message(
                session_id=target_session_id,
                role="assistant",
                content=assistant_text,
                tokens=output_tokens,
                cost_usd=turn_cost,
                model=model,
                created_at=done_at,
            )
            persist_db.add(assistant_msg)

            sess = persist_db.execute(
                select(ChatSession).where(ChatSession.id == target_session_id)
            ).scalar_one_or_none()

            session_totals = {
                "input_tokens": 0,
                "output_tokens": 0,
                "total_tokens": 0,
                "total_cost_usd": 0.0,
            }
            if sess is not None:
                sess.input_tokens = int(sess.input_tokens or 0) + prompt_tokens
                sess.output_tokens = int(sess.output_tokens or 0) + output_tokens
                sess.total_tokens = int(sess.total_tokens or 0) + prompt_tokens + output_tokens
                sess.total_cost_usd = round(float(sess.total_cost_usd or 0.0) + turn_cost, 8)
                sess.updated_at = done_at
                session_totals = {
                    "input_tokens": sess.input_tokens,
                    "output_tokens": sess.output_tokens,
                    "total_tokens": sess.total_tokens,
                    "total_cost_usd": sess.total_cost_usd,
                }

            persist_db.commit()
            persist_db.refresh(assistant_msg)

            rl = get_rate_limit_status(
                persist_db,
                api_key_hash,
                max_messages=settings.rate_limit_max_messages,
                window_seconds=settings.rate_limit_window_seconds,
            )

            yield _sse_event(
                {
                    "type": "done",
                    "session_id": target_session_id,
                    "message_id": assistant_msg.id,
                    "failed": failed,
                    "usage": {
                        "input_tokens": prompt_tokens,
                        "output_tokens": output_tokens,
                        "total_tokens": prompt_tokens + output_tokens,
                        "cost_usd": turn_cost,
                    },
                    "session_totals": session_totals,
                    "rate_limit": {
                        "limit": rl.limit,
                        "used": rl.used,
                        "remaining": rl.remaining,
                        "reset_in_seconds": rl.reset_in_seconds,
                    },
                }
            )
        finally:
            persist_db.close()

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get(
    "/usage",
    response_model=UsageResponse,
    tags=["Usage"],
)
def get_usage(
    db: Session = Depends(get_db),
    auth: AuthenticatedKey = Depends(verify_api_key),
) -> UsageResponse:
    """Bonus: Return aggregated token, cost, message, and rate-limit usage per API key."""
    settings = get_settings()

    sessions_stmt = (
        select(ChatSession)
        .where(ChatSession.api_key_hash == auth.key_hash)
        .order_by(ChatSession.updated_at.desc())
    )
    sessions = list(db.execute(sessions_stmt).scalars().all())

    msg_counts_stmt = (
        select(Message.session_id, Message.role, func.count(Message.id))
        .select_from(Message)
        .join(ChatSession, Message.session_id == ChatSession.id)
        .where(ChatSession.api_key_hash == auth.key_hash)
        .group_by(Message.session_id, Message.role)
    )
    counts_by_session: dict[str, dict[str, int]] = {}
    user_messages = 0
    assistant_messages = 0
    total_messages = 0

    for sid, role, count in db.execute(msg_counts_stmt).all():
        c = int(count)
        total_messages += c
        if role == "user":
            user_messages += c
        elif role == "assistant":
            assistant_messages += c
        bucket = counts_by_session.setdefault(sid, {"total": 0})
        bucket["total"] += c

    by_session: list[SessionUsageItem] = []
    total_input = 0
    total_output = 0
    total_tokens = 0
    total_cost = 0.0

    for sess in sessions:
        total_input += int(sess.input_tokens or 0)
        total_output += int(sess.output_tokens or 0)
        total_tokens += int(sess.total_tokens or 0)
        cost = round(float(sess.total_cost_usd or 0.0), 8)
        total_cost = round(total_cost + cost, 8)

        by_session.append(
            SessionUsageItem(
                session_id=sess.id,
                title=sess.title,
                model=sess.model,
                message_count=counts_by_session.get(sess.id, {}).get("total", 0),
                input_tokens=int(sess.input_tokens or 0),
                output_tokens=int(sess.output_tokens or 0),
                total_tokens=int(sess.total_tokens or 0),
                total_cost_usd=cost,
            )
        )

    rl = get_rate_limit_status(
        db,
        auth.key_hash,
        max_messages=settings.rate_limit_max_messages,
        window_seconds=settings.rate_limit_window_seconds,
    )

    return UsageResponse(
        api_key_prefix=auth.key_prefix,
        total_sessions=len(sessions),
        total_messages=total_messages,
        user_messages=user_messages,
        assistant_messages=assistant_messages,
        total_input_tokens=total_input,
        total_output_tokens=total_output,
        total_tokens=total_tokens,
        total_cost_usd=total_cost,
        rate_limit=RateLimitStatus(
            limit=rl.limit,
            used=rl.used,
            remaining=rl.remaining,
            window_seconds=rl.window_seconds,
            reset_in_seconds=rl.reset_in_seconds,
        ),
        by_session=by_session,
    )
