# Task 2 — 5-Minute Demo Script & Prepared Q&A

## 5-Minute Demo Checklist

1. **0:00–0:45 · New Session & Auth**
   - Start server: `uvicorn app.main:app --reload --port 8000`
   - Open `http://127.0.0.1:8000/`, open **Settings**, enter your `X-API-Key` from `.env`, and click **Save Settings**.
   - Click **+ New Session**.

2. **0:45–1:45 · Streaming Answer & Stop Generating**
   - Send: `My name is Priya and my secret is ALPHA-99.`
   - Highlight progressive token streaming, sliding-window metadata, and the red **■ Stop generating** button.

3. **1:45–2:30 · History Reload & Session Isolation**
   - Reload the page / reopen the session to prove messages persist from the database.
   - Create a second session and ask `What is my name?` to prove strict session isolation.

4. **2:30–3:45 · Rate Limit (`429`)**
   - Send 20 messages within an hour (or temporarily set `RATE_LIMIT_MAX_MESSAGES=3` in `.env`).
   - Show the 21st message returns HTTP `429 {"detail": "Rate limit exceeded"}` with `Retry-After` and the amber countdown banner.

5. **3:45–4:30 · Usage Report (`GET /usage`)**
   - Show the sidebar Usage & Quota meter and call `GET /usage` (via Swagger `/docs` or `curl`).
   - Point out masked key prefix, sessions, messages, input/output tokens, USD cost, and per-session breakdown.

6. **4:30–5:00 · Automated Tests & Coverage**
   - Run `pytest -v` showing **18 passed** and **95% coverage** (exceeds the 80% minimum).

## Prepared Q&A

### 1. What if the LLM is down?
- `app/llm.py` retries transient errors (`RateLimitError`, `APITimeoutError`, `APIConnectionError`, `InternalServerError`, `TimeoutError`, `ConnectionError`) using **`tenacity`** exponential backoff (`LLM_MAX_RETRIES=3`), while disabling hidden SDK retries (`max_retries=0`) to avoid retry storms.
- Calls enforce `LLM_TIMEOUT_SECONDS` (default `30s`).
- If all retries fail, the stream emits a structured SSE `error` event with a friendly message instead of leaking stack traces or 5xx payloads.
- Failed turns are stored with `tokens=0` and `cost_usd=0.0` so users are not billed for provider outages, and the real exception is logged server-side for alerting.
- Production hardening: add a circuit breaker, a secondary provider fallback (e.g., Anthropic/Gemini), and health monitoring.

### 2. How do you control cost?
- **Sliding-window memory (`app/memory.py`)**: full history stays in the DB, while each LLM call sends only the system prompt plus recent messages within `SLIDING_WINDOW_MAX_MESSAGES` (10) and `SLIDING_WINDOW_MAX_TOKENS` (2000).
- **Rate limiting (`app/rate_limit.py`)**: DB-backed rolling cap of 20 user messages/API key/hour (`429` + `Retry-After`) blocks runaway loops or abuse before reaching the LLM.
- **Cost-efficient default model**: defaults to `gpt-4o-mini` ($0.15/1M input, $0.60/1M output).
- **Token & USD tracking (`app/cost.py`, `GET /usage`)**: counts tokens with `tiktoken` and aggregates cost per message, per session, and per API key for visibility.
- **Client-side cancellation**: the **Stop generating** button aborts streams via `AbortController`.
- **Production extensions**: hard daily/monthly USD caps per key, exact/semantic response caching, and explicit `max_tokens` output limits.
