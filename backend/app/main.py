"""Application factory: builds the FastAPI app and wires routers, middleware and resources.

Run with: `uvicorn app.main:create_app --factory`
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.ai.embedder import FastEmbedEmbedder
from app.ai.fallback import FallbackLLMClient, ModelClient
from app.ai.gemini import GeminiClient
from app.ai.ollama import OllamaClient
from app.api.errors import register_error_handlers
from app.api.routes import chat, conversations, health, meetings
from app.config import Settings, get_settings
from app.db.session import create_engine, create_session_factory
from app.db.unit_of_work import SqlUnitOfWork
from app.services.ports import Embedder, LLMClient
from app.services.processing import MeetingProcessor


def create_app(
    settings: Settings | None = None,
    embedder: Embedder | None = None,
    llm: LLMClient | None = None,
) -> FastAPI:
    """`embedder` and `llm` are for tests; by default they are built from settings."""
    settings = settings or get_settings()
    engine = create_engine(settings.database_url)  # lazy: connects on first use
    owned_llm = None if llm else FallbackLLMClient(_model_clients(settings))
    llm = llm or owned_llm

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        if owned_llm:  # close only what this app created (HTTP connection pools)
            await owned_llm.aclose()
        await engine.dispose()

    app = FastAPI(
        title="Meeting Intelligence API",
        version="0.1.0",
        description="Upload meeting transcripts and ask grounded, cited questions about them.",
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.engine = engine
    session_factory = create_session_factory(engine)
    app.state.session_factory = session_factory
    embedder = embedder or FastEmbedEmbedder(  # one per app: the model loads once, on first use
        settings.embedding_model,
        settings.embedding_dimension,
        settings.embedding_query_prefix,
        settings.embedding_cache_dir,
    )
    app.state.embedder = embedder
    app.state.llm = llm
    app.state.unit_of_work = lambda: SqlUnitOfWork(session_factory)
    app.state.processor = MeetingProcessor(app.state.unit_of_work, embedder)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    register_error_handlers(app)
    app.include_router(health.router)
    app.include_router(meetings.router)
    app.include_router(chat.router)
    app.include_router(conversations.router)
    return app


def _model_clients(settings: Settings) -> list[ModelClient]:
    """Gemini first if a key is set, then the local Ollama model (ADR 0010)."""
    clients: list[ModelClient] = []
    if settings.gemini_api_key:
        clients.append(
            GeminiClient(
                settings.gemini_api_key.get_secret_value(),
                settings.gemini_model,
                settings.llm_timeout_s,
            )
        )
    clients.append(
        OllamaClient(settings.ollama_base_url, settings.ollama_model, settings.llm_timeout_s)
    )
    return clients
