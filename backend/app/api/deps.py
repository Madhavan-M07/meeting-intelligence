"""Dependency injection: the one place that picks implementations for the service interfaces.

Settings, the engine and the session factory are created in `create_app` and kept on `app.state`.
"""

from collections.abc import AsyncIterator, Callable
from typing import Annotated, cast

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.ai.router import QuestionRouter as LLMQuestionRouter
from app.config import Settings
from app.db.chunk_repository import SqlChunkRepository
from app.db.conversation_repository import SqlConversationRepository
from app.db.health import SqlDatabaseProbe
from app.db.meeting_repository import SqlMeetingRepository
from app.db.outcome_repository import SqlOutcomeRepository
from app.retrieval.hybrid import HybridRetriever
from app.services.chat import ChatService
from app.services.conversations import ConversationService
from app.services.ingestion import IngestionService
from app.services.meetings import MeetingService
from app.services.ports import (
    ConversationRepository,
    DatabaseProbe,
    Embedder,
    LLMClient,
    MeetingRepository,
    OutcomeRepository,
    Transcriber,
    UnitOfWork,
)
from app.services.processing import MeetingProcessor
from app.services.transcription import TranscriptionService


def get_settings(request: Request) -> Settings:
    return cast(Settings, request.app.state.settings)


def get_engine(request: Request) -> AsyncEngine:
    return cast(AsyncEngine, request.app.state.engine)


def get_session_factory(request: Request) -> async_sessionmaker[AsyncSession]:
    return cast(async_sessionmaker[AsyncSession], request.app.state.session_factory)


async def get_session(
    factory: Annotated[async_sessionmaker[AsyncSession], Depends(get_session_factory)],
) -> AsyncIterator[AsyncSession]:
    """One transaction per request: committed if the handler succeeds, rolled back if it raises."""
    async with factory.begin() as session:
        yield session


# scope="function": commit *before* the response is sent, so a failed commit can't return success
Session = Annotated[AsyncSession, Depends(get_session, scope="function")]


def get_database_probe(engine: Annotated[AsyncEngine, Depends(get_engine)]) -> DatabaseProbe:
    return SqlDatabaseProbe(engine)


def get_meeting_repository(session: Session) -> MeetingRepository:
    return SqlMeetingRepository(session)


def get_ingestion_service(
    meetings: Annotated[MeetingRepository, Depends(get_meeting_repository)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> IngestionService:
    return IngestionService(meetings, max_upload_bytes=settings.max_upload_bytes)


def get_outcome_repository(session: Session) -> OutcomeRepository:
    return SqlOutcomeRepository(session)


def get_conversation_repository(session: Session) -> ConversationRepository:
    return SqlConversationRepository(session)


def get_meeting_service(
    meetings: Annotated[MeetingRepository, Depends(get_meeting_repository)],
    outcomes: Annotated[OutcomeRepository, Depends(get_outcome_repository)],
    conversations: Annotated[ConversationRepository, Depends(get_conversation_repository)],
) -> MeetingService:
    return MeetingService(meetings, outcomes, conversations)


def get_meeting_processor(request: Request) -> MeetingProcessor:
    return cast(MeetingProcessor, request.app.state.processor)


def get_embedder(request: Request) -> Embedder:
    return cast(Embedder, request.app.state.embedder)


def get_llm(request: Request) -> LLMClient:
    return cast(LLMClient, request.app.state.llm)


def get_unit_of_work_factory(request: Request) -> Callable[[], UnitOfWork]:
    """For work after the request transaction has ended, e.g. saving a streamed answer."""
    return cast(Callable[[], UnitOfWork], request.app.state.unit_of_work)


def get_chat_service(
    session: Session,
    embedder: Annotated[Embedder, Depends(get_embedder)],
    llm: Annotated[LLMClient, Depends(get_llm)],
    unit_of_work: Annotated[Callable[[], UnitOfWork], Depends(get_unit_of_work_factory)],
) -> ChatService:
    return ChatService(
        meetings=SqlMeetingRepository(session),
        outcomes=SqlOutcomeRepository(session),
        conversations=SqlConversationRepository(session),
        retriever=HybridRetriever(SqlChunkRepository(session), embedder),
        router=LLMQuestionRouter(llm),
        llm=llm,
        unit_of_work=unit_of_work,
    )


def get_conversation_service(session: Session) -> ConversationService:
    return ConversationService(SqlConversationRepository(session))


def get_transcriber(request: Request) -> Transcriber | None:
    """None when no Gemini key is set: voice transcription is then unavailable (ADR 0011)."""
    return cast(Transcriber | None, request.app.state.transcriber)


def get_transcription_service(
    transcriber: Annotated[Transcriber | None, Depends(get_transcriber)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> TranscriptionService:
    return TranscriptionService(transcriber, max_audio_bytes=settings.max_audio_bytes)
