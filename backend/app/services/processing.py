"""Background processing of an uploaded meeting (ADR 0001-0003, 0006):
chunk → embed → store → `ready`, then write the summary.

Runs after the upload response is sent. Everything for indexing is stored in one transaction,
so a meeting is never `ready` with only part of its chunks. On any failure the meeting is marked
`failed` (in a separate transaction) with a short reason, and the error is logged in full.

The summary comes after `ready`, so questions can be asked while the model writes it. Its own
status (`summary_status`) says whether it is pending, ready or failed; a failed one can be retried.
No transaction is held open while the model is working.
"""

import logging
from collections.abc import Callable
from uuid import UUID

from app.domain.errors import MeetingNotFoundError
from app.domain.meeting import MeetingStatus, SummaryStatus
from app.ingestion.chunker import chunk_utterances
from app.services.ports import Embedder, Summarizer, UnitOfWork

logger = logging.getLogger(__name__)


class MeetingProcessor:
    def __init__(
        self,
        unit_of_work: Callable[[], UnitOfWork],
        embedder: Embedder,
        summarizer: Summarizer,
    ) -> None:
        self._unit_of_work = unit_of_work
        self._embedder = embedder
        self._summarizer = summarizer

    async def process(self, meeting_id: UUID) -> None:
        """Never raises: there is no caller to report to. The outcome is the meeting's status."""
        try:
            chunk_count = await self._index(meeting_id)
        except MeetingNotFoundError:
            logger.warning("Meeting %s was deleted before it could be processed", meeting_id)
            return
        except Exception as error:  # any failure must end as `failed`, never stuck in `processing`
            logger.exception("Processing failed for meeting %s", meeting_id)
            async with self._unit_of_work() as uow:
                await uow.meetings.set_status(
                    meeting_id, MeetingStatus.FAILED, f"Processing failed ({type(error).__name__})"
                )
            return
        logger.info("Meeting %s is ready: %d chunks indexed", meeting_id, chunk_count)
        await self.summarize(meeting_id)

    async def summarize(self, meeting_id: UUID) -> None:
        """Write and store the summary. Never raises; the outcome is `summary_status`."""
        try:
            async with self._unit_of_work() as uow:
                utterances = await uow.meetings.all_utterances(meeting_id)
            summary = await self._summarizer.summarize(utterances)
            async with self._unit_of_work() as uow:
                if summary is None:
                    logger.warning("No usable summary for meeting %s", meeting_id)
                    await uow.meetings.set_summary_status(meeting_id, SummaryStatus.FAILED)
                else:
                    await uow.meetings.save_summary(meeting_id, summary, self._summarizer.version)
                    await uow.outcomes.replace_for_meeting(
                        meeting_id, summary.decisions, summary.action_items
                    )
        except Exception:  # e.g. every model failed: the summary can be retried later
            logger.exception("Summary failed for meeting %s", meeting_id)
            async with self._unit_of_work() as uow:
                await uow.meetings.set_summary_status(meeting_id, SummaryStatus.FAILED)
        else:
            if summary is not None:
                logger.info("Meeting %s has a summary", meeting_id)

    async def _index(self, meeting_id: UUID) -> int:
        async with self._unit_of_work() as uow:
            meeting = await uow.meetings.get(meeting_id)
            if meeting is None:
                raise MeetingNotFoundError(meeting_id)
            utterances = await uow.meetings.all_utterances(meeting_id)
            chunks = chunk_utterances(utterances, meeting.title, meeting.meeting_date)
            vectors = await self._embedder.embed_documents([c.embedding_text for c in chunks])
            await uow.chunks.replace_for_meeting(
                meeting_id, chunks, vectors, self._embedder.model_name
            )
            await uow.meetings.set_status(meeting_id, MeetingStatus.READY)
            return len(chunks)
