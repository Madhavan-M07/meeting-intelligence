"""Application factory: builds the FastAPI app and wires routers and middleware.

Run with: `uvicorn app.main:create_app --factory`
"""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import health
from app.config import Settings, get_settings


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()

    app = FastAPI(
        title="Meeting Intelligence API",
        version="0.1.0",
        description="Upload meeting transcripts and ask grounded, cited questions about them.",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(health.router)
    return app
