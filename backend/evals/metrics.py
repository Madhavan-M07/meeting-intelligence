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


@dataclass(frozen=True, slots=True)
class Scores:
    """Precision, recall and F1 of a set of extracted items against labelled ones (ADR 0007).
    None where the count it divides by is zero.
    """

    matched: int
    extracted: int
    gold: int

    @property
    def precision(self) -> float | None:
        return self.matched / self.extracted if self.extracted else None

    @property
    def recall(self) -> float | None:
        return self.matched / self.gold if self.gold else None

    @property
    def f1(self) -> float | None:
        p, r = self.precision, self.recall
        if p is None or r is None:
            return None
        return 2 * p * r / (p + r) if p + r else 0.0


def match_by_source(
    extracted: Sequence[frozenset[int]], gold: Sequence[frozenset[int]]
) -> list[tuple[int, int]]:
    """Pair extracted items with labelled ones of the same meeting that cite a common line.

    Each item is used at most once, so a duplicate counts as a false positive. Pairs sharing the
    most lines are taken first. Returns (extracted index, gold index) pairs.
    """
    candidates = sorted(
        (
            (len(e & g), ei, gi)
            for ei, e in enumerate(extracted)
            for gi, g in enumerate(gold)
            if e & g
        ),
        key=lambda c: (-c[0], c[1], c[2]),
    )
    used_extracted: set[int] = set()
    used_gold: set[int] = set()
    pairs = []
    for _, ei, gi in candidates:
        if ei not in used_extracted and gi not in used_gold:
            used_extracted.add(ei)
            used_gold.add(gi)
            pairs.append((ei, gi))
    return pairs
