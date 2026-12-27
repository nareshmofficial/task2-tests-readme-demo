# PulseChat â€” Persistent Streaming Chat Application

Full-stack AI chat application with FastAPI, SQLAlchemy (PostgreSQL schema + SQLite local mirror), SSE streaming, sliding-window memory, DB-backed rate limiting, `tenacity` retries, per-session and per-API-key cost tracking, a secure browser UI (with a **Stop generating** button), and automated tests.

Folder: `task2-tests-readme-demo` · Branch: `feature/tests-readme-demo`

## Architecture

```text
â”Œâ”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”      HTTPS / SSE (X-API-Key)      â”Œâ”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”
â”‚   Browser Frontend     â”‚ â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â–º â”‚       FastAPI Backend        â”‚
â”‚  frontend/index.html   â”‚ â—„â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€ â”‚         app/main.py          â”‚
â”‚                        â”‚   text/event-stream + Retry-After â”‚                              â”‚
â”‚ â€¢ Settings modal       â”‚                                   â”‚ â€¢ CORS allowlist             â”‚
â”‚   (localStorage key)   â”‚                                   â”‚ â€¢ X-API-Key auth (SHA-256)   â”‚
â”‚ â€¢ Session list         â”‚                                   â”‚ â€¢ DB rate limiter (20/hr)    â”‚
â”‚ â€¢ Progressive stream   â”‚                                   â”‚ â€¢ Sliding-window memory      â”‚
â”‚ â€¢ Stop generating      â”‚                                   â”‚ â€¢ Token & USD cost tracker   â”‚
â”‚   (AbortController)    â”‚                                   â”‚ â€¢ tenacity retries           â”‚
â””â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”˜                                   â””â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”¬â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”˜
                                                                            â”‚
                                                  â”Œâ”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”´â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”
                                                  â–¼                                                   â–¼
                                     â”Œâ”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”                        â”Œâ”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”
                                     â”‚ PostgreSQL / SQLite DB â”‚                        â”‚   LLM Provider Layer     â”‚
                                     â”‚  sessions & messages   â”‚                        â”‚ OpenAI stream / mock     â”‚
                                     â”‚  parameterised queries â”‚                        â”‚ (tenacity exp. backoff)  â”‚
                                     â””â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”˜                        â””â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”˜
```

## Project Structure

```text
chat-app/
â”œâ”€â”€ app/
â”‚   â”œâ”€â”€ __init__.py
â”‚   â”œâ”€â”€ auth.py          # Constant-time X-API-Key check + SHA-256 hashing
â”‚   â”œâ”€â”€ config.py        # Settings via pydantic-settings (.env)
â”‚   â”œâ”€â”€ cost.py          # tiktoken counting + per-model USD pricing
â”‚   â”œâ”€â”€ database.py      # SQLAlchemy engine, SessionLocal, Base, init_db()
â”‚   â”œâ”€â”€ llm.py           # Streaming LLM client (OpenAI + mock) & tenacity retries
â”‚   â”œâ”€â”€ main.py          # FastAPI app factory, CORS, lifespan, static frontend
â”‚   â”œâ”€â”€ memory.py        # Sliding-window trimmer applied to full DB history
â”‚   â”œâ”€â”€ models.py        # ORM models: sessions & messages
â”‚   â”œâ”€â”€ rate_limit.py    # DB-backed 20 msgs / API key / hour limiter (429 + Retry-After)
â”‚   â”œâ”€â”€ routes.py        # Protected REST & SSE endpoints
â”‚   â””â”€â”€ schemas.py       # Pydantic request/response schemas
â”œâ”€â”€ frontend/
â”‚   â””â”€â”€ index.html       # Progressive SSE chat UI (Settings modal + Stop generating)
â”œâ”€â”€ tests/
â”‚   â”œâ”€â”€ conftest.py
â”‚   â”œâ”€â”€ test_sessions.py
â”‚   â”œâ”€â”€ test_chat_streaming.py
â”‚   â”œâ”€â”€ test_rate_limit_usage.py
â”‚   â””â”€â”€ test_frontend_cors_and_edges.py
â”œâ”€â”€ .env.example
â”œâ”€â”€ docker-compose.yml   # PostgreSQL 16 service
â”œâ”€â”€ pytest.ini           # Coverage + pytest-asyncio configuration
â”œâ”€â”€ requirements.txt
â””â”€â”€ schema.sql           # Explicit PostgreSQL DDL
```

## Setup & `.env.example`

```bash
pip install -r requirements.txt
cp .env.example .env
```

Key settings in [`.env.example`](./.env.example):

| Variable | Default in `.env.example` | Description |
| --- | --- | --- |
| `DATABASE_URL` | `postgresql+psycopg2://postgres:postgres@localhost:5432/chat_app` | PostgreSQL DSN (use `sqlite:///./chat_app.db` for local dev without Docker) |
| `API_KEYS` | `dev-key-123,second-key-456` | Comma-separated allowed keys for `X-API-Key` |
| `CORS_ORIGINS` | `http://127.0.0.1:8000,http://localhost:8000,...` | Explicit CORS origin allowlist (`Retry-After` is exposed) |
| `LLM_PROVIDER` | `auto` | `auto` (OpenAI if key set, else mock), `openai`, or `mock` |
| `OPENAI_API_KEY` | `your-openai-api-key-here` | Provider key (never committed or sent to browser) |
| `DEFAULT_MODEL` | `gpt-4o-mini` | Default chat model |
| `LLM_MAX_RETRIES` | `3` | `tenacity` retry attempts for transient LLM errors |
| `SLIDING_WINDOW_MAX_MESSAGES` | `10` | Max recent messages sent to LLM |
| `SLIDING_WINDOW_MAX_TOKENS` | `2000` | Max prompt tokens kept in sliding window |
| `RATE_LIMIT_MAX_MESSAGES` | `20` | Max user messages per API key per window |
| `RATE_LIMIT_WINDOW_SECONDS` | `3600` | Rolling rate-limit window (1 hour) |

## Run Commands

```bash
# Option A: Start PostgreSQL via Docker
docker compose up -d

# Option B: Quick local dev without Docker (SQLite mirror of schema.sql)
# Set DATABASE_URL=sqlite:///./chat_app.db in .env

# Start FastAPI server
uvicorn app.main:app --reload --port 8000

# Open UI & Swagger docs
# Frontend: http://127.0.0.1:8000/
# API Docs: http://127.0.0.1:8000/docs

# Run test suite with coverage report (target >= 80%)
pytest -v
```

> **Note:** On first load in the browser, open **Settings** and enter an API key from your `.env` (no key is hardcoded in `frontend/index.html`).

## Database Schema (PostgreSQL)

See [`schema.sql`](./schema.sql) and [`app/models.py`](./app/models.py):

- **`sessions`**: `id`, `api_key_hash`, `title`, `model`, `input_tokens`, `output_tokens`, `total_tokens`, `total_cost_usd`, `created_at`, `updated_at`
- **`messages`**: `id`, `session_id` (FK â†’ `sessions.id` `ON DELETE CASCADE`), `role`, `content`, `tokens`, `cost_usd`, `model`, `created_at`

## API List

All API endpoints below require the `X-API-Key` header (`401 Unauthorized` if missing or invalid).

| Method | Endpoint | Description |
| --- | --- | --- |
| `POST` | `/sessions` | Create a new chat session (`201 Created`) |
| `GET` | `/sessions` | List sessions owned by the caller's API key |
| `GET` | `/sessions/{id}/messages` | Load full persisted history + session token/cost totals |
| `DELETE` | `/sessions/{id}` | Delete a session and cascade-delete its messages |
| `POST` | `/sessions/{id}/chat` | Enforce rate limit, save user message, apply sliding window to full DB history, stream SSE reply (`StreamingResponse`), persist final assistant message & usage |
| `GET` | `/usage` | *(Bonus)* Per-API-key usage summary: sessions, messages, tokens, USD cost, and rate-limit quota |
| `GET` | `/health` | Health check (database dialect & active LLM provider) |

## 5-Minute Demo Script

1. **0:00â€“0:45 Â· Auth & Settings**: Open `http://127.0.0.1:8000/`, show the empty **API key not set** state (and confirm no key is hardcoded in DevTools â†’ View Source). Open **Settings**, enter a valid key, and save.
2. **0:45â€“1:45 Â· New Session & Streaming Answer**: Click **+ New Session**, send `"My name is Priya and my secret is ALPHA-99."`, and point out progressive token streaming, blinking cursor, sliding-window metadata, and the red **â–  Stop generating** button (trigger it once on a second prompt to demonstrate `AbortController`).
3. **1:45â€“2:30 Â· History Reload & Session Isolation**: Refresh the page or click a second session to show messages reload from the database, then ask `"What is my name?"` in Session B to prove sessions are strictly isolated.
4. **2:30â€“3:45 Â· Rate Limit (`429`)**: Send messages until hitting the 21st message in an hour (or set `RATE_LIMIT_MAX_MESSAGES=3` temporarily). Show the amber rate-limit banner with the live `Retry-After` countdown and HTTP `429 {"detail": "Rate limit exceeded"}`.
5. **3:45â€“4:30 Â· Usage Report (`GET /usage`)**: Show the sidebar quota meter and call `GET /usage` (or Swagger `/docs`) displaying masked key prefix, total sessions/messages, input/output tokens, USD cost, and per-session breakdown.
6. **4:30â€“5:00 Â· Tests & Q&A**: Run `pytest -v` showing passing tests and >80% coverage, then address the architecture Q&A below.

## Prepared Q&A

### What if the LLM is down?
- **Automatic retries with backoff**: `app/llm.py` wraps provider calls with `tenacity` (`stop_after_attempt`, `wait_exponential`) for transient errors (`RateLimitError`, `APITimeoutError`, `APIConnectionError`, `InternalServerError`, `TimeoutError`, `ConnectionError`).
- **Timeouts & fail-fast**: OpenAI client requests enforce `LLM_TIMEOUT_SECONDS` (default 30s) with `max_retries=0` so retries are controlled solely by `tenacity` (avoiding multiplied retry storms).
- **Graceful user experience**: If retries are exhausted, the stream emits a structured SSE `error` event with a friendly message (*"I'm sorry, I'm having trouble connecting to the AI service right now. Please try again in a moment."*) â€” never leaking stack traces or upstream 5xx bodies.
- **Billing & history safety**: Failed assistant turns persist with `tokens=0` and `cost_usd=0.0`, while server-side logs capture the real exception for debugging and alerting.
- **Next steps in production**: Add a circuit breaker, a secondary fallback provider (e.g., Anthropic/Gemini when OpenAI is degraded), and a `/health` probe.

### How do you control cost?
- **Sliding-window memory (`app/memory.py`)**: Every call sends only the system prompt plus the most recent messages within both `SLIDING_WINDOW_MAX_MESSAGES` (10) and `SLIDING_WINDOW_MAX_TOKENS` (2000), preventing unbounded quadratic prompt growth while still keeping full history persisted in the DB.
- **Per-API-key rate limiting (`app/rate_limit.py`)**: Rolling database quota caps each key at 20 user messages/hour and returns `429` + `Retry-After`, stopping runaway scripts or abusive clients before calling the LLM.
- **Default cost-efficient model**: Uses `gpt-4o-mini` ($0.15/1M input, $0.60/1M output) instead of heavier models unless explicitly selected.
- **Accurate token & USD tracking (`app/cost.py`, `GET /usage`)**: Counts tokens with `tiktoken`, tracks `input_tokens`, `output_tokens`, and `cost_usd` per message, per session, and per API key so spikes are visible immediately.
- **User-initiated cancellation**: The **Stop generating** button aborts the stream client-side via `AbortController` when the user already has what they need.
- **Production extensions**: Enforce daily/monthly hard USD budgets per key, add semantic/exact response caching, and set explicit `max_tokens` output caps per request.
