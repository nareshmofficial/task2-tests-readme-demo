"""Application settings loaded from environment variables / .env."""

from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Database (PostgreSQL URL recommended; sqlite:///./chat_app.db for local dev)
    database_url: str = "sqlite:///./chat_app.db"

    # Auth: comma-separated API keys
    api_keys: str = "dev-key-123,second-key-456"

    # CORS: comma-separated allowed browser origins
    cors_origins: str = (
        "http://127.0.0.1:8000,http://localhost:8000,"
        "http://127.0.0.1:5173,http://localhost:5173,"
        "http://127.0.0.1:3000,http://localhost:3000"
    )

    # LLM configuration
    llm_provider: str = "auto"  # "auto" | "openai" | "mock"
    openai_api_key: str = ""
    default_model: str = "gpt-4o-mini"
    llm_timeout_seconds: float = 30.0
    llm_max_retries: int = 3
    mock_stream_delay_seconds: float = 0.02

    # Sliding window memory configuration
    sliding_window_max_messages: int = 10
    sliding_window_max_tokens: int = 2000
    default_system_prompt: str = (
        "You are a helpful AI assistant. Answer concisely and use the conversation history accurately."
    )

    # Rate limiting: max user messages per API key per rolling window
    rate_limit_max_messages: int = 20
    rate_limit_window_seconds: int = 3600

    def parsed_api_keys(self) -> list[str]:
        return [key.strip() for key in self.api_keys.split(",") if key.strip()]

    def parsed_cors_origins(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    def resolved_llm_provider(self) -> str:
        provider = self.llm_provider.strip().lower()
        if provider in {"openai", "mock"}:
            return provider
        # "auto": use OpenAI only if a non-placeholder key is set
        key = self.openai_api_key.strip()
        if key and not key.startswith("your-"):
            return "openai"
        return "mock"


@lru_cache
def get_settings() -> Settings:
    return Settings()
