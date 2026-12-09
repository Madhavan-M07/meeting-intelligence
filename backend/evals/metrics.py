"""Retrieval and classification metrics (ADR 0007). Pure functions, no I/O.

A retrieved chunk is *relevant* when it contains at least one gold evidence line: same meeting,
and the line's seq lies within the chunk's [first_seq, last_seq].
"""

from collections.abc import Sequence
from dataclasses import dataclass
from uuid import UUID

K = 5  # ADR 0007: recall@5, precision@5


@dataclass(frozen=True, slots=True)
class ChunkSpan:
    meeting_id: UUID
    first_seq: int
    last_seq: int


@dataclass(frozen=True, slots=True)
class GoldLine:
    meeting_id: UUID
    seq: int


def relevance(chunks: Sequence[ChunkSpan], gold: Sequence[GoldLine]) -> list[bool]:
    """For each retrieved chunk, best first: does it contain a gold line?"""
    return [
        any(
            line.meeting_id == chunk.meeting_id and chunk.first_seq <= line.seq <= chunk.last_seq
            for line in gold
        )
        for chunk in chunks
    ]


def hit_at_k(relevant: Sequence[bool], k: int = K) -> float:
    """1.0 if any of the top k chunks is relevant. Averaged over questions this is recall@k
    as ADR 0007 defines it: the share of questions whose evidence was retrieved.
    """
    return 1.0 if any(relevant[:k]) else 0.0


def precision_at_k(relevant: Sequence[bool], k: int = K) -> float:
    """Share of the top k chunks that are relevant. Divides by the chunks actually returned,
    since a search scoped to one short meeting can have fewer than k.
    """
    top = relevant[:k]
    return sum(top) / len(top) if top else 0.0


def reciprocal_rank(relevant: Sequence[bool]) -> float:
    """1 / rank of the first relevant chunk; 0.0 if none is relevant."""
    for rank, is_relevant in enumerate(relevant, start=1):
        if is_relevant:
            return 1.0 / rank
    return 0.0


def mean(values: Sequence[float]) -> float | None:
    """None for an empty list, so a stage that did not run is shown as missing, not as 0."""
    return sum(values) / len(values) if values else None
