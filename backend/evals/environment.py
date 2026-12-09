"""What an eval run needs: its own database with the sample meetings indexed, and model clients
that record which model answered each call.

The eval database is separate from the app's (`meetings_eval` on the same Postgres) and is
rebuilt from scratch on every run, so results never depend on what was uploaded in the app.
"""

import asyncio
from collections import Counter
from collections.abc import AsyncIterator, Callable, Mapping, Sequence
from pathlib import Path
from typing import Any
from uuid import UUID

from alembic import command
from alembic.config import Config
from sqlalchemy import make_url, text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from app.ai.fallback import ModelClient
from app.ai.gemini import GeminiClient
from app.ai.ollama import OllamaClient
from app.config import Settings
from app.domain.chat import ChatMessage
from app.domain.meeting import MeetingStatus, MeetingSummary
from app.domain.transcript import Utterance
from app.services.ingestion import IngestionService
from app.services.ports import Embedder, Summarizer, UnitOfWork
from app.services.processing import MeetingProcessor
from evals.dataset import SAMPLE_TRANSCRIPTS_DIR, SampleMeeting

EVAL_DATABASE_NAME = "meetings_eval"
ALEMBIC_INI = Path(__file__).resolve().parents[1] / "alembic.ini"


class EvalSetupError(RuntimeError):
    """The eval environment could not be prepared (e.g. a sample meeting failed to index)."""


def eval_database_url(app_database_url: str) -> str:
    """The app's connection settings, pointed at the eval database."""
    url = make_url(app_database_url).set(database=EVAL_DATABASE_NAME)
    return url.render_as_string(hide_password=False)


def reset_database(url: str) -> None:
    """Create the eval database if needed, then migrate it from empty to the latest schema.

    Synchronous on purpose: Alembic runs its own event loop, so call this before asyncio.run.
    """
    asyncio.run(_create_database_if_missing(url))
    config = Config(ALEMBIC_INI)
    config.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    config.attributes["configure_logger"] = False
    command.downgrade(config, "base")
    command.upgrade(config, "head")


async def _create_database_if_missing(url: str) -> None:
    target = make_url(url)
    admin = create_async_engine(
        target.set(database="postgres"), poolclass=NullPool, isolation_level="AUTOCOMMIT"
    )
    try:
        async with admin.connect() as connection:
            exists = await connection.scalar(
                text("SELECT 1 FROM pg_database WHERE datname = :name"), {"name": target.database}
            )
            if not exists:
                await connection.execute(text(f'CREATE DATABASE "{target.database}"'))
    finally:
        await admin.dispose()


class NoSummary:
    """For a retrieval-only run: skipping the summary and outcomes keeps loading free of model
    calls. The decisions and action items routes then fall back to search.
    """

    version = "eval-skip"

    async def summarize(self, utterances: Sequence[Utterance]) -> MeetingSummary | None:
        return None


async def load_meetings(
    meetings: Mapping[str, SampleMeeting],
    unit_of_work: Callable[[], UnitOfWork],
    embedder: Embedder,
    summarizer: Summarizer,
    settings: Settings,
) -> dict[str, UUID]:
    """Upload and index every sample meeting with the app's own services, then write its
    summary and outcomes with `summarizer` (one model call per meeting, as in the app).
    Returns the database id per meeting key.
    """
    processor = MeetingProcessor(unit_of_work, embedder, summarizer)
    ids: dict[str, UUID] = {}
    for key, sample in meetings.items():
        content = (SAMPLE_TRANSCRIPTS_DIR / sample.filename).read_bytes()
        async with unit_of_work() as uow:
            service = IngestionService(uow.meetings, settings.max_upload_bytes)
            uploaded = await service.upload(content, sample.filename)
        meeting_id = uploaded.meeting.id
        await processor.process(meeting_id)
        async with unit_of_work() as uow:
            meeting = await uow.meetings.get(meeting_id)
        if meeting is None or meeting.status != MeetingStatus.READY:
            raise EvalSetupError(f"sample meeting {sample.filename} did not index")
        ids[key] = meeting_id
    return ids


class RecordingModel:
    """Wraps one model client and counts the calls it answered, so the report shows when
    Gemini ran out of quota and the fallback (or the router's plain-search default) took over.
    """

    def __init__(self, client: ModelClient, answered: Counter[str]) -> None:
        self._client = client
        self._answered = answered

    @property
    def model_name(self) -> str:
        return self._client.model_name

    async def generate_json(
        self, system: str, messages: Sequence[ChatMessage], schema: Mapping[str, Any]
    ) -> dict[str, Any]:
        reply = await self._client.generate_json(system, messages, schema)
        self._answered[self.model_name] += 1
        return reply

    async def stream_text(self, system: str, messages: Sequence[ChatMessage]) -> AsyncIterator[str]:
        async for piece in self._client.stream_text(system, messages):
            yield piece
        self._answered[self.model_name] += 1

    async def aclose(self) -> None:
        await self._client.aclose()


def model_clients(settings: Settings, answered: Counter[str]) -> list[ModelClient]:
    """The same models, in the same order, as the app (ADR 0010), each one recorded."""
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
    return [RecordingModel(client, answered) for client in clients]
