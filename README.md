# PulseChat — Persistent Streaming Chat Application

A full-stack AI chat application built with FastAPI and SQLAlchemy. It supports persistent chat sessions, Server-Sent Events (SSE) streaming, sliding-window conversation memory, API-key authentication, database-backed rate limiting, token and cost tracking, retry handling, and a browser interface with a **Stop generating** button.

> **Repository:** `task2-tests-readme-demo`  
> **Development branch:** `feature/tests-readme-demo`

## Features

- Create, list, load, and delete chat sessions.
- Persist user and assistant messages in the database.
- Stream assistant responses progressively using SSE.
- Authenticate API requests using the `X-API-Key` header.
- Store only hashed API keys where supported by the application.
- Keep full conversation history in the database and send only a bounded recent window to the LLM.
- Enforce a configurable per-API-key rate limit and return `429` with `Retry-After`.
- Track input/output tokens and estimated USD cost by message, session, and API key.
- Retry transient LLM errors with exponential backoff using Tenacity.
- Stop an in-progress browser request with `AbortController`.
- Run automated tests with pytest.

## Architecture

```text
+---------------------------+       HTTPS / SSE        +---------------------------+
|       Browser UI          |  <-------------------->  |       FastAPI API         |
|      frontend/index.html  |       X-API-Key          |         app/main.py       |
|                           |                           |                           |
| - API key settings        |                           | - Authentication          |
| - Session list            |                           | - Session/message routes  |
| - Streaming chat          |                           | - Rate limiting           |
| - Stop generating         |                           | - Sliding-window memory   |
+---------------------------+                           | - Token/cost tracking     |
                                                        | - LLM retries             |
                                                        +-------------+-------------+
                                                                      |
                                             +------------------------+----------------------+
                                             |                                               |
                                  +----------v-----------+                       +-----------v----------+
                                  | PostgreSQL / SQLite  |                       |     LLM provider      |
                                  | sessions, messages   |                       | OpenAI or mock mode   |
                                  +----------------------+                       +----------------------+
```

## Project structure

```text
chat-app/
├── app/
│   ├── __init__.py
│   ├── auth.py          # API-key validation and hashing
│   ├── config.py        # Environment-based settings
│   ├── cost.py          # Token counting and cost calculation
│   ├── database.py      # SQLAlchemy engine and session management
│   ├── llm.py           # Streaming LLM client and retry logic
│   ├── main.py          # FastAPI application, lifespan and CORS
│   ├── memory.py        # Sliding-window conversation trimming
│   ├── models.py        # Session and message ORM models
│   ├── rate_limit.py    # Database-backed request limiter
│   ├── routes.py        # REST and streaming endpoints
│   └── schemas.py       # Pydantic schemas
├── frontend/
│   └── index.html       # Browser chat interface
├── tests/
│   ├── conftest.py
│   ├── test_sessions.py
│   ├── test_chat_streaming.py
│   ├── test_rate_limit_usage.py
│   └── test_frontend_cors_and_edges.py
├── .env.example
├── docker-compose.yml
├── pytest.ini
├── requirements.txt
└── schema.sql
```

## Requirements

- Python 3.10 or newer (Python 3.12 recommended)
- Git
- Docker Desktop (only if using the PostgreSQL option)
- An OpenAI API key for live model responses; mock mode can be used for local development and tests

## Setup

### 1. Clone the repository

```bash
git clone https://github.com/nareshmofficial/task2-tests-readme-demo.git
cd task2-tests-readme-demo
```

### 2. Create and activate a virtual environment

**Windows PowerShell:**

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
```

**macOS/Linux:**

```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 3. Install dependencies

```bash
python -m pip install --upgrade pip
pip install -r requirements.txt
```

### 4. Configure environment variables

**Windows PowerShell:**

```powershell
Copy-Item .env.example .env
```

**macOS/Linux:**

```bash
cp .env.example .env
```

Edit `.env` and set your own API keys and database configuration. Do not commit `.env` or real credentials to GitHub.

## Environment configuration

The following settings are documented in `.env.example`. Check that file for the exact defaults used by this repository.

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | PostgreSQL or local SQLite connection string |
| `API_KEYS` | Comma-separated development API keys accepted by the API |
| `CORS_ORIGINS` | Allowed browser origins |
| `LLM_PROVIDER` | Select automatic, OpenAI, or mock provider mode |
| `OPENAI_API_KEY` | Secret key for the OpenAI provider; keep it server-side |
| `DEFAULT_MODEL` | Default model name |
| `LLM_MAX_RETRIES` | Maximum retry attempts for transient provider failures |
| `SLIDING_WINDOW_MAX_MESSAGES` | Maximum recent conversation messages sent to the model |
| `SLIDING_WINDOW_MAX_TOKENS` | Token budget for the conversation window |
| `RATE_LIMIT_MAX_MESSAGES` | Maximum user messages allowed per API key in the configured window |
| `RATE_LIMIT_WINDOW_SECONDS` | Rate-limit window duration in seconds |

## Database

The repository includes `schema.sql` for the PostgreSQL schema and SQLAlchemy models in `app/models.py`.

Main tables:

- **`sessions`** — session ID, owning API-key hash, title/model, token totals, estimated cost, and timestamps.
- **`messages`** — message ID, session foreign key, role, content, token count, estimated cost, model, and creation timestamp.

The `messages.session_id` foreign key references `sessions.id` and is configured for cascading deletion in the schema. SQLite can be used for local development; PostgreSQL can be started with Docker Compose.

### Start PostgreSQL (optional)

```bash
docker compose up -d
```

For local development without Docker, configure `DATABASE_URL` in `.env` to use SQLite, for example:

```env
DATABASE_URL=sqlite:///./chat_app.db
```

## Run the application

From the project root, with the virtual environment activated:

```bash
uvicorn app.main:app --reload --port 8000
```

Open these URLs:

- Browser app: `http://127.0.0.1:8000/`
- Interactive API documentation: `http://127.0.0.1:8000/docs`
- Health check: `http://127.0.0.1:8000/health`

When the browser UI first opens, use **Settings** to enter an API key configured in `.env`. Do not put secret API keys directly into frontend source code.

## API endpoints

All application endpoints except the health check require the `X-API-Key` request header.

| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/sessions` | Create a chat session |
| `GET` | `/sessions` | List sessions belonging to the caller |
| `GET` | `/sessions/{id}/messages` | Retrieve persisted messages and session usage totals |
| `DELETE` | `/sessions/{id}` | Delete a session and its messages |
| `POST` | `/sessions/{id}/chat` | Submit a message and receive a streamed SSE response |
| `GET` | `/usage` | View API-key usage and rate-limit information |
| `GET` | `/health` | Check application health and provider/database information |

Example authenticated request:

```bash
curl -H "X-API-Key: YOUR_API_KEY" http://127.0.0.1:8000/sessions
```

## Conversation memory

Every chat request loads the persisted conversation history from the database. The sliding-window logic then selects a bounded recent portion of that history according to the configured message and token limits before sending it to the LLM. This keeps prompts within a predictable budget while retaining the full history for later reloads.

## Rate limiting and cost tracking

The rate limiter applies a configurable rolling quota per API key. When the quota is exceeded, the API returns HTTP `429` and a `Retry-After` header. Token usage and estimated cost are tracked at message and session level and are summarized by the usage endpoint.

Cost estimates depend on the model and pricing configuration; they should be treated as estimates rather than provider invoices.

## Run tests and coverage

```bash
pytest -v
pytest --cov=app --cov-report=term-missing
```

The project task target is **at least 80% coverage**. Report the actual coverage printed by your local test run rather than assuming a percentage.

## Five-minute demo plan

1. **Authentication and settings:** Open the browser app and enter a valid API key in Settings.
2. **New session and streaming:** Create a session, send a prompt, and show the response arriving progressively.
3. **Stop generating:** Start a longer response and click **Stop generating** to demonstrate client-side cancellation.
4. **History reload and isolation:** Refresh the page and show that the session history reloads. Create another session and verify its conversation is separate.
5. **Rate limit and usage:** Demonstrate the configured rate limit and the `429` response, then open `/usage` to show token and cost information.
6. **Tests:** Run `pytest -v` and `pytest --cov=app --cov-report=term-missing` and show the actual results.

## Prepared Q&A

### What if the LLM is down?

The application retries transient provider failures with exponential backoff using Tenacity. If the provider remains unavailable after the configured attempts, the application should return a controlled error to the client rather than expose internal stack traces. In a production deployment, useful next steps include a circuit breaker, provider fallback, alerting, and health monitoring.

### How do you control cost?

- Use sliding-window memory to limit the number of messages and tokens sent with each request.
- Apply per-API-key rate limits to reduce excessive or abusive usage.
- Choose a cost-efficient model appropriate for the task.
- Track input/output tokens and estimated cost per message, session, and API key.
- Set output-token limits and daily/monthly spending budgets for production use.
- Cache repeated requests where safe and appropriate.

## Security notes

- Never commit `.env`, provider keys, passwords, or production credentials.
- Use strong, unique API keys outside local development.
- Serve the application over HTTPS in production.
- Restrict CORS to trusted frontend origins.
- Review logs to ensure they do not contain secrets or sensitive user content.

## License

Add the license selected for this project before distributing it publicly.
