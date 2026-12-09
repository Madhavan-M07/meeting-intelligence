"""A per-query trace: how one question was answered (docs/data-model.md, query_traces).

Enough to explain a bad answer afterwards: the route, what was retrieved, which model answered,
how long each stage took and whether the citations held up. No transcript text.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from uuid import UUID

from app.domain.routing import Route


@dataclass(frozen=True, slots=True)
class RetrievedChunk:
    """One search hit, in rank order (the first is rank 1)."""

    chunk_id: UUID
    meeting_id: UUID
    rrf_score: float


@dataclass(frozen=True, slots=True)
class QueryTrace:
    id: UUID  # also sent to the client, so a reported answer can be looked up
    message_id: UUID  # the saved answer
    standalone_question: str  # after rewriting follow-ups; the original is the saved question
    route: Route
    speaker: str | None
    scope_meeting_ids: tuple[UUID, ...]  # empty: all meetings
    retrieved: tuple[RetrievedChunk, ...]  # search hits
    outcome_lines: int  # lines taken from stored decisions / action items (ADR 0006)
    context_lines: int  # every line the answer model was given
    answer_model: str | None  # None: the model was not called (nothing found)
    latency_ms: Mapping[str, int]  # "route", "retrieve", "generate", "total"
    answered: bool
    citations: int  # valid citations in the answer
    invalid_citations: int  # labels removed because no such line was given (guardrail)
