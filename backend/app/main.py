"""Application factory: builds the FastAPI app and wires routers, middleware and resources.

Run with: `uvicorn app.main:create_app --factory`
"""

import logging
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.ai.embedder import FastEmbedEmbedder
from app.ai.fallback import FallbackLLMClient, ModelClient
from app.ai.gemini import GeminiClient
from app.ai.ollama import OllamaClient
from app.ai.summarizer import MeetingSummarizer
from app.ai.transcriber import AudioTranscriber, FallbackTranscriber, GeminiTranscriber
from app.ai.whisper import WhisperTranscriber
from app.api.errors import register_error_handlers
from app.api.routes import chat, conversations, health, meetings, transcriptions
from app.config import Settings, get_settings
from app.db.session import create_engine, create_session_factory
from app.db.unit_of_work import SqlUnitOfWork
from app.observability.log_setup import configure_logging
from app.services.ports import Embedder, LLMClient, Transcriber, UnitOfWork
from app.services.processing import MeetingProcessor

logger = logging.getLogger(__name__)


def create_app(
    settings: Settings | None = None,
    embedder: Embedder | None = None,
    llm: LLMClient | None = None,
    transcriber: Transcriber | None = None,
) -> FastAPI:
    """`embedder`, `llm` and `transcriber` are for tests; by default built from settings."""
    settings = settings or get_settings()
    configure_logging(settings.log_level)
    engine = create_engine(settings.database_url)  # lazy: connects on first use
    owned_llm: FallbackLLMClient | None = None
    if llm is None:
        llm = owned_llm = FallbackLLMClient(_model_clients(settings))
    owned_audio_model: GeminiClient | None = None
    if transcriber is None:
        owned_audio_model, transcriber = _transcriber(settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        await _fail_interrupted_summaries(app.state.unit_of_work)
        yield
        if owned_llm:  # close only what this app created (HTTP connection pools)
            await owned_llm.aclose()
        if owned_audio_model:
            await owned_audio_model.aclose()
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
    app.state.transcriber = transcriber
    app.state.unit_of_work = lambda: SqlUnitOfWork(session_factory)
    app.state.processor = MeetingProcessor(app.state.unit_of_work, embedder, MeetingSummarizer(llm))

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
    app.include_router(transcriptions.router)
    return app


async def _fail_interrupted_summaries(unit_of_work: Callable[[], UnitOfWork]) -> None:
    """Background work dies with the process: a summary still `pending` at startup will never
    finish. Marking it failed lets the UI offer a retry. The database may not be up yet; then
    this is skipped (the health check reports the database).
    """
    try:
        async with unit_of_work() as uow:
            count = await uow.meetings.fail_interrupted_summaries()
    except Exception:
        logger.warning("Could not check for interrupted summaries at startup", exc_info=True)
        return
    if count:
        logger.warning("%d summaries were interrupted by a restart; marked failed", count)


def _transcriber(settings: Settings) -> tuple[GeminiClient | None, Transcriber | None]:
    """Gemini first if a key is set, then local Whisper if configured (ADR 0011). Also returns
    the Gemini client, which the app must close.
    """
    audio_model: GeminiClient | None = None
    transcribers: list[AudioTranscriber] = []
    if settings.gemini_api_key:
        audio_model = GeminiClient(
            settings.gemini_api_key.get_secret_value(),
            settings.transcription_model,
            settings.transcription_timeout_s,
        )
        transcribers.append(GeminiTranscriber(audio_model))
    if settings.whisper_model:
        transcribers.append(WhisperTranscriber(settings.whisper_model, settings.whisper_cache_dir))
    return audio_model, FallbackTranscriber(transcribers) if transcribers else None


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
