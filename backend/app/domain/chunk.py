"""Chunk: the retrieval unit, a window of consecutive utterances (ADR 0001), and search results."""

from dataclasses import dataclass
from datetime import date
from uuid import UUID


@dataclass(frozen=True, slots=True)
class Chunk:
    """Consecutive utterances `first_seq..last_seq` (inclusive) of one meeting.

    `text` is what the user and the LLM see: one "Speaker: text" line per utterance.
    `embedding_text` is `text` with a context header in front; it is only used for embedding.
    """

    first_seq: int
    last_seq: int
    speakers: tuple[str, ...]  # in order of first appearance within the chunk
    start_s: float
    end_s: float
    text: str
    embedding_text: str


@dataclass(frozen=True, slots=True)
class SearchFilters:
    """Limits a search. An empty tuple means "no limit" for that field."""

    meeting_ids: tuple[UUID, ...] = ()
    speakers: tuple[str, ...] = ()  # chunks where at least one of these people speaks


@dataclass(frozen=True, slots=True)
class ChunkHit:
    """A stored chunk returned by a search, with what a citation needs (meeting, speakers, times).

    `score` means different things per search (cosine similarity, keyword rank, RRF score);
    only compare scores from the same search.
    """

    chunk_id: UUID
    meeting_id: UUID
    meeting_title: str
    meeting_date: date | None
    first_seq: int
    last_seq: int
    speakers: tuple[str, ...]
    start_s: float
    end_s: float
    text: str
    score: float
