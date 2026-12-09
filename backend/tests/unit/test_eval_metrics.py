from uuid import uuid4

import pytest

from evals.metrics import (
    ChunkSpan,
    GoldLine,
    hit_at_k,
    mean,
    precision_at_k,
    reciprocal_rank,
    relevance,
)

MEETING = uuid4()
OTHER = uuid4()


def test_a_chunk_is_relevant_when_it_contains_a_gold_line_of_the_same_meeting() -> None:
    chunks = [
        ChunkSpan(MEETING, 0, 4),
        ChunkSpan(MEETING, 4, 9),  # seq 4 at the edge counts: chunks overlap by one line
        ChunkSpan(OTHER, 0, 9),  # same seqs, different meeting
        ChunkSpan(MEETING, 10, 12),
    ]

    assert relevance(chunks, [GoldLine(MEETING, 4)]) == [True, True, False, False]


def test_retrieval_metrics() -> None:
    relevant = [False, True, False, True, False, True]

    assert hit_at_k(relevant) == 1.0
    assert hit_at_k(relevant, k=1) == 0.0
    assert precision_at_k(relevant) == pytest.approx(2 / 5)
    assert reciprocal_rank(relevant) == pytest.approx(1 / 2)


def test_short_or_empty_results() -> None:
    assert precision_at_k([True, False]) == pytest.approx(1 / 2)  # only 2 chunks came back
    assert precision_at_k([]) == 0.0
    assert hit_at_k([]) == 0.0
    assert reciprocal_rank([False, False]) == 0.0


def test_mean_of_nothing_is_missing_not_zero() -> None:
    assert mean([]) is None
    assert mean([1.0, 0.0]) == pytest.approx(0.5)
