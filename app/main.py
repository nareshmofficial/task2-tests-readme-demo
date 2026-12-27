"""FastAPI application entrypoint."""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.auth import verify_api_key
from app.config import get_settings
from app.database import SessionLocal, init_db
from app.routes import router as api_router

BASE_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIR = BASE_DIR / "frontend"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    yield


def create_app() -> FastAPI:
    application = FastAPI(
        title="Persistent Streaming Chat API",
        description=(
            "FastAPI chat backend with PostgreSQL/SQLAlchemy persistence, API key auth, "
            "sliding window memory, SSE streaming, DB rate limiting, tenacity retries, "
            "and token/cost tracking."
        ),
        version="1.0.0",
        lifespan=lifespan,
    )
    application.state.session_factory = SessionLocal

    settings = get_settings()
    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.parsed_cors_origins(),
        allow_credentials=False,
        allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
        allow_headers=["X-API-Key", "Content-Type", "Accept"],
        expose_headers=["Retry-After"],
    )

    application.include_router(api_router)

    @application.get("/health", tags=["System"], dependencies=[Depends(verify_api_key)])
    def health() -> dict[str, str]:
        settings = get_settings()
        db_kind = "postgresql" if settings.database_url.startswith("postgresql") else "sqlite"
        return {
            "status": "ok",
            "database": db_kind,
            "llm_provider": settings.resolved_llm_provider(),
        }

    if FRONTEND_DIR.exists():
        application.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")

        @application.get("/", include_in_schema=False)
        def serve_frontend() -> FileResponse:
            return FileResponse(str(FRONTEND_DIR / "index.html"))

    return application


app = create_app()
