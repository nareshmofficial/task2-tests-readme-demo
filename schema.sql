-- PostgreSQL Schema for Chat Application (Task 1 & Task 2 + Bonus)
-- Compatible with PostgreSQL 14+

CREATE TABLE IF NOT EXISTS sessions (
    id              VARCHAR(36) PRIMARY KEY,
    api_key_hash    VARCHAR(64) NOT NULL,
    title           VARCHAR(255) NOT NULL DEFAULT 'New Chat',
    model           VARCHAR(100) NOT NULL DEFAULT 'gpt-4o-mini',
    input_tokens    INTEGER NOT NULL DEFAULT 0,
    output_tokens   INTEGER NOT NULL DEFAULT 0,
    total_tokens    INTEGER NOT NULL DEFAULT 0,
    total_cost_usd  NUMERIC(12, 8) NOT NULL DEFAULT 0,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS ix_sessions_api_key_hash
    ON sessions (api_key_hash);

CREATE TABLE IF NOT EXISTS messages (
    id          SERIAL PRIMARY KEY,
    session_id  VARCHAR(36) NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    role        VARCHAR(20) NOT NULL CHECK (role IN ('system', 'user', 'assistant')),
    content     TEXT NOT NULL,
    tokens      INTEGER NOT NULL DEFAULT 0,
    cost_usd    NUMERIC(12, 8) NOT NULL DEFAULT 0,
    model       VARCHAR(100),
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS ix_messages_session_id
    ON messages (session_id);

CREATE INDEX IF NOT EXISTS ix_messages_session_created
    ON messages (session_id, created_at, id);

CREATE INDEX IF NOT EXISTS ix_messages_role_created
    ON messages (role, created_at);
